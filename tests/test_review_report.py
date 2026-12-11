"""Review publication and local completion must preserve source identity and recency."""

import io
import json
import os
from pathlib import Path
import re

import pytest

from scripts import board_state as board
from scripts import review_report as report

URL = "https://github.com/owner/project/pull/42"
HEAD = "a" * 40
BODY = "## Context\nA fix.\n\n## Verdict\nAPPROVE\n\n### Evidence\nTests passed.\n"


def publish(root, **kwargs):
    return report.publish(
        root,
        URL,
        "owner/project",
        kwargs.pop("title", "Fix ranges"),
        kwargs.pop("body", BODY),
        kwargs.pop("head_sha", HEAD),
        "APPROVE",
        owner=kwargs.pop("owner", "others"),
        **kwargs,
    )


def _outside_fences(text):
    fence = None
    for line in text.splitlines():
        marker = re.match(r"^\s{0,3}(`{3,}|~{3,})", line)
        if marker:
            fence = None if fence == marker[1][0] else marker[1][0]
            continue
        if fence is None:
            yield line


def test_publish_keeps_body_headings_verbatim_without_anchors_or_toc(tmp_path):
    body = BODY + "\n```md\n## Example only\n```\n\n## Context\nRepeated.\n"
    result = publish(tmp_path, body=body)
    text = Path(result["path"]).read_text()
    assert text.startswith("# Review: Fix ranges\n")
    assert "**最後 review：** " + result["reviewed_at"] in text
    assert text.endswith("\n" + body.strip() + "\n")
    prose = list(_outside_fences(text))
    assert [line for line in prose if line.startswith("## ")] == [
        "## Context",
        "## Verdict",
        "## Context",
    ]
    assert report.metadata(text)["head_sha"] == HEAD
    assert "TOC" not in text and "review-section" not in text
    html_lines = [line for line in prose if line.lstrip().startswith("<")]
    assert len(html_lines) == 1 and report._METADATA.match(html_lines[0])


def test_same_source_reads_legacy_pr_line_bare_or_autolink():
    for written in (URL, f"<{URL}>", f"<{URL}/>"):
        legacy = f"# Review: Fix\n\n**PR:** {written}\n\n## Context\nA fix.\n"
        assert report.same_source(legacy, URL)
    assert not report.same_source("# Review: Fix\n\n**PR:** <" + URL + "9>\n", URL)


def test_published_header_writes_url_source_as_autolink_and_branch_as_is(tmp_path):
    text = Path(publish(tmp_path)["path"]).read_text()
    assert f"\n**Source:** <{URL}>\n" in text
    assert report.same_source(text, URL)
    branch = Path(
        report.publish(
            tmp_path,
            "feature/x",
            "owner/project",
            "Branch review",
            BODY,
            HEAD,
            "APPROVE",
        )["path"]
    ).read_text()
    assert "\n**Source:** feature/x\n" in branch


def test_legacy_report_with_anchors_and_toc_still_parses_and_acknowledges(tmp_path):
    path = Path(publish(tmp_path)["path"])
    record = report.metadata(path.read_text())
    legacy = (
        "# Review: Fix ranges\n\n"
        f"<!-- maigo-review: {json.dumps(record, ensure_ascii=False)} -->\n\n"
        f"**Source:** {URL}\n\n"
        "**已看完：** 尚未確認\n\n"
        "## TOC\n\n- [Context](#review-section-1)\n\n"
        '<a id="review-section-1"></a>\n\n## Context\nA fix.\n'
    )
    path.write_text(legacy)
    assert report.same_source(legacy, URL)
    result = report.acknowledge(
        tmp_path, URL, "owner/project", HEAD, "reviewer", owner="others"
    )
    updated = path.read_text()
    assert result["acknowledged_by"] == "reviewer"
    assert "**已看完：** " + result["acknowledged_at"] in updated
    assert '<a id="review-section-1"></a>' in updated
    assert report.metadata(updated)["acknowledged_by"] == "reviewer"


def test_publish_replaces_same_pr_even_after_title_change_and_clears_ack(tmp_path):
    first = publish(tmp_path)
    report.acknowledge(tmp_path, URL, "owner/project", HEAD, "reviewer", owner="others")
    second = publish(tmp_path, title="Renamed PR")
    assert second["path"] == first["path"]
    assert "acknowledged_at" not in report.metadata(Path(second["path"]).read_text())
    assert "Renamed PR" in Path(second["path"]).read_text()


def test_only_superseded_owned_reports_are_deleted_after_publish(tmp_path):
    initial = publish(tmp_path)
    current = Path(initial["path"])
    old_text = current.read_text()
    same = current.with_name("review-2.md")
    same.write_text(old_text)
    flat = tmp_path / ".maigo/review-42.md"
    flat.write_text(f"# Review: Previous title\n\n**PR:** {URL}\nold\n")
    foreign = current.with_name("review-3.md")
    foreign.write_text(old_text.replace(URL, URL + "0"))
    unknown = current.with_name("review-notes.md")
    unknown.write_text("handwritten notes")
    draft = current.with_name("draft.md")
    draft.write_text("unsent draft")
    result = publish(tmp_path)
    assert set(result["removed"]) == {str(same), str(flat)}
    assert foreign.exists() and unknown.exists() and draft.exists() and current.exists()
    assert not same.exists() and not flat.exists()


def test_publish_conflict_preserves_both_current_and_history(tmp_path):
    path = Path(publish(tmp_path)["path"])
    other = path.read_text().replace(URL, URL + "0")
    path.write_text(other)
    old = path.with_name("review-2.md")
    old.write_text(other)
    with pytest.raises(ValueError, match="ownership conflict"):
        publish(tmp_path)
    assert path.read_text() == old.read_text() == other


def test_newer_current_report_cannot_be_overwritten(tmp_path):
    path = Path(publish(tmp_path)["path"])
    record = report.metadata(path.read_text())
    record["reviewed_at"] = "2099-01-01T00:00:00+00:00"
    original = report.render_report("Newer report", BODY, record)
    path.write_text(original)
    with pytest.raises(ValueError, match="newer review"):
        publish(tmp_path)
    assert path.read_text() == original


def test_cross_repo_collision_is_not_mistaken_for_same_review(tmp_path):
    first = report.publish(
        tmp_path, URL, "home/repo", "First PR", BODY, HEAD, "APPROVE", owner="others"
    )
    assert Path(first["path"]).parent.name == "project-42"
    with pytest.raises(ValueError, match="ownership conflict"):
        report.publish(
            tmp_path,
            URL.replace("owner/", "another/"),
            "home/repo",
            "Other PR",
            BODY,
            HEAD,
            "APPROVE",
            owner="others",
        )
    assert report.metadata(Path(first["path"]).read_text())["source"] == URL


@pytest.mark.parametrize("source", ["feature/review-flow", "main..feature"])
def test_local_source_keeps_one_report_per_branch_or_range(tmp_path, source):
    first = report.publish(tmp_path, source, "", "Local review", BODY, HEAD, "APPROVE")
    second = report.publish(tmp_path, source, "", "Local review", BODY, HEAD, "APPROVE")
    assert first["path"] == second["path"]
    assert "/pr/" in first["path"]
    assert report.metadata(Path(second["path"]).read_text())["source"] == source


@pytest.mark.parametrize(
    "body", ["No headings", "# Wrong H1\n" + BODY, "## Context\n```\nunfinished"]
)
def test_invalid_report_cannot_replace_previous_report(tmp_path, body):
    path = Path(publish(tmp_path)["path"])
    previous = path.read_text()
    with pytest.raises(ValueError):
        publish(tmp_path, body=body)
    assert path.read_text() == previous


def test_newer_or_malformed_reports_are_not_deleted(tmp_path):
    path = Path(publish(tmp_path)["path"])
    record = report.metadata(path.read_text())
    record["reviewed_at"] = "2099-01-01T00:00:00+00:00"
    newer = path.with_name("review-2.md")
    newer.write_text(report.render_report("Future", BODY, record))
    malformed = path.with_name("review-3.md")
    malformed.write_text("<!-- maigo-review: broken -->")
    result = publish(tmp_path)
    assert set(result["retained"]) == {str(newer), str(malformed)}
    assert not result["removed"]


def test_failed_atomic_publish_does_not_clean_history(tmp_path, monkeypatch):
    path = Path(publish(tmp_path)["path"])
    previous = path.read_text()
    old = path.with_name("review-2.md")
    old.write_text(previous)

    def fail_replace(self, target):
        raise OSError("disk failure")

    monkeypatch.setattr(Path, "replace", fail_replace)
    with pytest.raises(OSError, match="disk failure"):
        publish(tmp_path)
    assert path.read_text() == old.read_text() == previous
    assert sorted(p.name for p in path.parent.iterdir()) == ["review-2.md", "review.md"]


def test_symlink_and_busy_lock_do_not_allow_overwrite(tmp_path):
    path = Path(publish(tmp_path)["path"])
    previous = path.read_text()
    with report.report_lock(path), pytest.raises(ValueError, match="being updated"):
        publish(tmp_path)
    assert path.read_text() == previous
    path.unlink()
    target = tmp_path / "notes.md"
    target.write_text(previous)
    path.symlink_to(target)
    with pytest.raises(ValueError, match="escapes"):
        publish(tmp_path)
    assert target.read_text() == previous


def test_acknowledgement_preserves_review_time_rejects_stale_head_and_can_undo(
    tmp_path,
):
    first = publish(tmp_path)
    path = Path(first["path"])
    with pytest.raises(ValueError, match="head changed"):
        report.acknowledge(
            tmp_path, URL, "owner/project", "b" * 40, "reviewer", owner="others"
        )
    result = report.acknowledge(
        tmp_path, URL, "owner/project", HEAD, "reviewer", owner="others"
    )
    assert result["reviewed_at"] == first["reviewed_at"]
    assert result["acknowledged_by"] == "reviewer"
    assert "**已看完：** " + result["acknowledged_at"] in path.read_text()
    os.utime(path, (2000000000, 2000000000))
    assert (
        board._auto_local_verdict_at(URL, "owner/project", str(tmp_path))
        == first["reviewed_at"]
    )
    result = report.acknowledge(
        tmp_path, URL, "owner/project", HEAD, "reviewer", undo=True, owner="others"
    )
    assert "acknowledged_at" not in result
    assert "**已看完：** 尚未確認" in path.read_text()
    assert result["reviewed_at"] == first["reviewed_at"]


def test_cli_publish_acknowledge_and_board_review_filter(tmp_path, monkeypatch, capsys):
    body = tmp_path / "body.md"
    body.write_text(BODY)
    common = [
        "--cwd",
        str(tmp_path),
        "--source",
        URL,
        "--owner",
        "others",
        "--repo",
        "owner/project",
        "--head",
        HEAD,
    ]
    assert (
        report.main(
            [
                "publish",
                *common,
                "--title",
                "Fix ranges",
                "--body-file",
                str(body),
                "--verdict",
                "APPROVE",
            ]
        )
        == 0
    )
    capsys.readouterr()
    item = {
        "type": "👀",
        "url": URL,
        "gh_meta": {
            "state": "OPEN",
            "title": "Fix ranges",
            "author": {"login": "contributor"},
            "headRefOid": HEAD,
        },
    }
    args = [
        "--you",
        "reviewer",
        "--repo",
        "owner/project",
        "--maigo-root",
        str(tmp_path),
        "--reviews",
    ]
    monkeypatch.setattr("sys.stdin", io.StringIO(json.dumps([item])))
    assert board.main(args) == 0
    row = json.loads(capsys.readouterr().out)[0]
    assert row["needs_review"] and row["status"] == "待送出"
    assert "@contributor" in row["index_entry"] and "Fix ranges" in row["index_entry"]
    assert row["last_reviewed_at"]
    assert report.main(["acknowledge", *common, "--you", "reviewer"]) == 0
    capsys.readouterr()
    monkeypatch.setattr("sys.stdin", io.StringIO(json.dumps([item])))
    assert board.main(args) == 0
    assert json.loads(capsys.readouterr().out) == []
    item["gh_meta"]["headRefOid"] = "b" * 40
    monkeypatch.setattr("sys.stdin", io.StringIO(json.dumps([item])))
    assert board.main(args) == 0
    assert json.loads(capsys.readouterr().out)[0]["status"] == "↩︎ 回你的球"


def test_cli_failure_is_actionable_and_does_not_write(tmp_path, capsys):
    assert (
        report.main(
            [
                "acknowledge",
                "--cwd",
                str(tmp_path),
                "--source",
                URL,
                "--head",
                "bad",
                "--you",
                "reviewer",
            ]
        )
        == 1
    )
    assert "full commit hash" in capsys.readouterr().err
    assert not (tmp_path / ".maigo").exists()


def test_pr_source_report_has_author_line_after_source(tmp_path):
    text = Path(publish(tmp_path, author="contributor")["path"]).read_text()
    assert "**Author:** @contributor\n" in text
    assert text.index("**Source:**") < text.index("**Author:**")
    assert text.index("**Author:**") < text.index("**最後 review：**")
    assert report.metadata(text)["author"] == "contributor"
    assert report.metadata(text)["version"] == 1


def test_local_source_author_is_not_prefixed_with_at(tmp_path):
    result = report.publish(
        tmp_path,
        "feature/x",
        "",
        "Local",
        BODY,
        HEAD,
        "APPROVE",
        author="Ann, Bob",
    )
    assert "**Author:** Ann, Bob\n" in Path(result["path"]).read_text()


def test_report_without_author_has_no_author_line(tmp_path):
    text = Path(publish(tmp_path)["path"]).read_text()
    assert "**Author:**" not in text
    assert "author" not in report.metadata(text)


def test_acknowledge_preserves_author(tmp_path):
    path = Path(publish(tmp_path, author="contributor")["path"])
    report.acknowledge(tmp_path, URL, "owner/project", HEAD, "reviewer", owner="others")
    text = path.read_text()
    assert report.metadata(text)["author"] == "contributor"
    assert "**Author:** @contributor" in text


@pytest.mark.parametrize("bad", ["", "  ", 5, None, ["a"]])
def test_metadata_rejects_empty_or_non_string_author(bad):
    record = {
        "version": 1,
        "source": URL,
        "head_sha": HEAD,
        "verdict": "APPROVE",
        "reviewed_at": "2026-01-01T00:00:00+00:00",
        "author": bad,
    }
    with pytest.raises(ValueError, match="author"):
        report.metadata(f"<!-- maigo-review: {json.dumps(record)} -->")


def test_publish_rejects_blank_author(tmp_path):
    with pytest.raises(ValueError, match="author"):
        publish(tmp_path, author=" ")


def test_legacy_report_without_author_still_parses():
    record = {
        "version": 1,
        "source": URL,
        "head_sha": HEAD,
        "verdict": "APPROVE",
        "reviewed_at": "2026-01-01T00:00:00+00:00",
    }
    assert report.metadata(f"<!-- maigo-review: {json.dumps(record)} -->") == record


def test_cli_author_only_valid_for_publish(tmp_path, capsys):
    body = tmp_path / "body.md"
    body.write_text(BODY)
    common = [
        "--cwd",
        str(tmp_path),
        "--source",
        URL,
        "--owner",
        "others",
        "--repo",
        "owner/project",
    ]
    assert (
        report.main(
            [
                "publish",
                *common,
                "--head",
                HEAD,
                "--title",
                "T",
                "--body-file",
                str(body),
                "--verdict",
                "APPROVE",
                "--author",
                "dev",
            ]
        )
        == 0
    )
    capsys.readouterr()
    assert (
        report.main(
            ["acknowledge", *common, "--head", HEAD, "--you", "me", "--author", "dev"]
        )
        == 1
    )
    assert "--author" in capsys.readouterr().err


def test_mine_owner_publishes_under_pr_folder(tmp_path):
    result = publish(tmp_path, owner="mine")
    assert Path(result["path"]) == tmp_path / ".maigo/pr/42/review.md"


def test_pr_source_without_owner_is_rejected_and_points_to_pr_owner(tmp_path):
    with pytest.raises(ValueError, match="pr_owner.py"):
        report.publish(tmp_path, URL, "owner/project", "T", BODY, HEAD, "APPROVE")
    assert not (tmp_path / ".maigo").exists()


def test_cli_pr_source_without_owner_fails(tmp_path, capsys):
    body = tmp_path / "body.md"
    body.write_text(BODY)
    assert (
        report.main(
            [
                "publish",
                "--cwd",
                str(tmp_path),
                "--source",
                URL,
                "--head",
                HEAD,
                "--title",
                "T",
                "--body-file",
                str(body),
                "--verdict",
                "APPROVE",
            ]
        )
        == 1
    )
    assert "--owner" in capsys.readouterr().err


def test_publish_removes_same_source_report_from_other_group(tmp_path):
    old = Path(publish(tmp_path, owner="others")["path"])
    assert old.parent.parent.name == "review"
    result = publish(tmp_path, owner="mine")
    assert str(old) in result["removed"]
    assert not old.exists()
    assert Path(result["path"]).exists()


def test_publish_keeps_other_group_report_of_different_source(tmp_path):
    other = tmp_path / ".maigo/review/42/review.md"
    other.parent.mkdir(parents=True)
    other.write_text(
        Path(publish(tmp_path / "scratch", owner="others")["path"])
        .read_text()
        .replace(URL, URL + "0")
    )
    result = publish(tmp_path, owner="mine")
    assert other.exists()
    assert str(other) in result["retained"]
    assert str(other) not in result["removed"]


def test_acknowledge_finds_report_by_owner(tmp_path):
    path = Path(publish(tmp_path, owner="mine")["path"])
    result = report.acknowledge(
        tmp_path, URL, "owner/project", HEAD, "reviewer", owner="mine"
    )
    assert result["path"] == str(path)
    with pytest.raises(FileNotFoundError):
        report.acknowledge(
            tmp_path, URL, "owner/project", HEAD, "reviewer", owner="others"
        )


def test_publish_through_symlinked_maigo_dir(tmp_path):
    central = Path(os.environ["MAIGO_STATE_HOME"]) / "owner" / "repo"
    central.mkdir(parents=True)
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / ".maigo").symlink_to(central, target_is_directory=True)

    path = Path(publish(repo)["path"])

    assert path.resolve().is_relative_to(central.resolve())
    assert path.read_text().startswith("# Review: Fix ranges\n")


def test_symlinked_group_dir_inside_maigo_still_escapes(tmp_path):
    outside = tmp_path / "outside"
    outside.mkdir()
    (tmp_path / ".maigo").mkdir()
    (tmp_path / ".maigo" / "review").symlink_to(outside, target_is_directory=True)

    with pytest.raises(ValueError, match="escapes"):
        publish(tmp_path)
    assert list(outside.iterdir()) == []


def test_maigo_symlink_outside_state_root_is_refused(tmp_path):
    outside = tmp_path / "outside"
    outside.mkdir()
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / ".maigo").symlink_to(outside, target_is_directory=True)

    with pytest.raises(ValueError, match="escapes"):
        publish(repo)
    assert list(outside.iterdir()) == []


@pytest.mark.parametrize(
    ("old_mode", "items", "verification", "requested_mode", "current_head", "reason"),
    [
        pytest.param(
            "design-preview",
            [1, 4],
            "skipped",
            "full",
            HEAD,
            "checklist_incomplete",
            id="preview-to-full",
        ),
        pytest.param(
            "design-preview",
            [1, 4],
            "passed",
            "full",
            HEAD,
            "checklist_incomplete",
            id="preview-with-extra-validation",
        ),
        pytest.param(
            "design-preview",
            [1, 4],
            "skipped",
            "design-preview",
            HEAD,
            "covered",
            id="preview-covered",
        ),
        pytest.param(
            "full",
            list(range(1, 10)),
            "passed",
            "compliance-only",
            HEAD,
            "covered",
            id="full-covers-compliance",
        ),
        pytest.param(
            "compliance-only",
            [4, 5, 6, 7, 8],
            "passed",
            "full",
            HEAD,
            "checklist_incomplete",
            id="compliance-to-full",
        ),
        pytest.param(
            "full",
            [1, 4],
            "passed",
            "full",
            HEAD,
            "checklist_incomplete",
            id="partial-full",
        ),
        pytest.param(
            "full",
            list(range(1, 10)),
            "passed",
            "full",
            "b" * 40,
            "head_changed",
            id="new-head",
        ),
        *[
            pytest.param(
                "full",
                list(range(1, 10)),
                status,
                "full",
                HEAD,
                "covered" if status == "passed" else "verification_incomplete",
                id=f"verification-{status}",
            )
            for status in report.VERIFICATION_STATUSES
        ],
    ],
)
def test_coverage_reuse_requires_requested_checklist_and_verification(
    tmp_path, old_mode, items, verification, requested_mode, current_head, reason
):
    result = publish(
        tmp_path, mode=old_mode, checklist_items=items, verification=verification
    )
    record = report.metadata(Path(result["path"]).read_text())

    coverage = report.check_coverage(record, URL, current_head, requested_mode)

    assert coverage["reason"] == reason
    assert coverage["reusable"] is (reason == "covered")


@pytest.mark.parametrize(
    "legacy", [False, True], ids=["metadata-without-coverage", "unmanaged-legacy"]
)
def test_old_publish_call_and_legacy_report_cannot_claim_full_coverage(
    tmp_path, legacy
):
    record = (
        {} if legacy else report.metadata(Path(publish(tmp_path)["path"]).read_text())
    )

    assert report.check_coverage(record, URL, HEAD, "full") == {
        "reusable": False,
        "reason": "report_missing_or_legacy" if legacy else "coverage_unknown",
        "missing_checklist_items": list(range(1, 10)),
    }


def test_coverage_reuse_rejects_other_source(tmp_path):
    record = publish(
        tmp_path, mode="full", checklist_items=list(range(1, 10)), verification="passed"
    )

    assert (
        report.check_coverage(record, URL + "0", HEAD, "full")["reason"]
        == "source_changed"
    )


@pytest.mark.parametrize(
    "coverage",
    [
        pytest.param({"mode": "full"}, id="missing-items-and-verification"),
        pytest.param(
            {"mode": "unknown", "checklist_items": [], "verification": "passed"},
            id="unknown-mode",
        ),
        pytest.param(
            {"mode": "full", "checklist_items": [1, 1], "verification": "passed"},
            id="duplicate-items",
        ),
        pytest.param(
            {"mode": "full", "checklist_items": [True], "verification": "passed"},
            id="boolean-item",
        ),
        pytest.param(
            {
                "mode": "design-preview",
                "checklist_items": [1, 2, 4],
                "verification": "skipped",
            },
            id="outside-mode",
        ),
        pytest.param(
            {"mode": "full", "checklist_items": [1], "verification": "green"},
            id="unknown-verification",
        ),
    ],
)
def test_invalid_publish_coverage_does_not_write(tmp_path, coverage):
    with pytest.raises(ValueError):
        publish(tmp_path, **coverage)
    assert not (tmp_path / ".maigo").exists()


def test_coverage_uses_shared_mode_mapping_instead_of_a_copied_subset(
    tmp_path, monkeypatch
):
    (tmp_path / "hooks").mkdir()
    (tmp_path / "hooks/review_modes.json").write_text(json.dumps({"full": [1, 4]}))
    monkeypatch.setattr(report, "__file__", str(tmp_path / "scripts/review_report.py"))
    record = {
        "source": URL,
        "head_sha": HEAD,
        "mode": "full",
        "checklist_items": [1, 4],
        "verification": "passed",
    }

    assert report.check_coverage(record, URL, HEAD, "full")["reusable"] is True


@pytest.mark.parametrize("undo", [False, True], ids=["acknowledge", "undo"])
def test_acknowledge_rejects_republished_same_head_inside_lock(tmp_path, undo):
    old = publish(tmp_path)
    current = publish(tmp_path)
    path = Path(current["path"])
    previous = path.read_text()

    with pytest.raises(report.ReviewChangedError, match="Review changed;"):
        report.acknowledge(
            tmp_path,
            URL,
            "owner/project",
            HEAD,
            "reviewer",
            undo=undo,
            owner="others",
            expected_reviewed_at=old["reviewed_at"],
        )

    assert path.read_text() == previous


def test_acknowledge_accepts_expected_report_version(tmp_path):
    current = publish(tmp_path)

    result = report.acknowledge(
        tmp_path,
        URL,
        "owner/project",
        HEAD,
        "reviewer",
        owner="others",
        expected_reviewed_at=current["reviewed_at"],
    )

    assert result["acknowledged_by"] == "reviewer"


def test_cli_publish_and_check_coverage_are_explicit_and_read_only(tmp_path, capsys):
    body = tmp_path / "body.md"
    body.write_text(BODY)
    common = [
        "--cwd",
        str(tmp_path),
        "--source",
        URL,
        "--repo",
        "owner/project",
        "--owner",
        "others",
        "--head",
        HEAD,
    ]
    assert (
        report.main(
            [
                "publish",
                *common,
                "--title",
                "Preview",
                "--body-file",
                str(body),
                "--verdict",
                "APPROVE",
                "--mode",
                "design-preview",
                "--checklist-items",
                "1",
                "4",
                "--verification",
                "skipped",
            ]
        )
        == 0
    )
    published = json.loads(capsys.readouterr().out)
    path = Path(published["path"])
    previous = path.read_text()

    assert report.main(["check-coverage", *common, "--mode", "full"]) == 0
    assert json.loads(capsys.readouterr().out)["reusable"] is False
    assert path.read_text() == previous


def test_cli_check_coverage_missing_report_does_not_create_state(tmp_path, capsys):
    assert (
        report.main(
            [
                "check-coverage",
                "--cwd",
                str(tmp_path),
                "--source",
                URL,
                "--repo",
                "owner/project",
                "--owner",
                "others",
                "--head",
                HEAD,
                "--mode",
                "full",
            ]
        )
        == 0
    )
    assert json.loads(capsys.readouterr().out)["reusable"] is False
    assert not (tmp_path / ".maigo").exists()


# ---------------------------------------------------------------------------
# findings counts: the verdict must follow from the number of findings
# ---------------------------------------------------------------------------


def _publish_counts(root, verdict, must_fix, should_fix, nit, **kwargs):
    return report.publish(
        root,
        URL,
        "owner/project",
        "Fix ranges",
        BODY,
        HEAD,
        verdict,
        owner="others",
        findings={"must_fix": must_fix, "should_fix": should_fix, "nit": nit},
        **kwargs,
    )


def _cli_publish(tmp_path, verdict, *counts):
    body = tmp_path / "body.md"
    body.write_text(BODY)
    return [
        "publish",
        "--cwd",
        str(tmp_path),
        "--source",
        URL,
        "--repo",
        "owner/project",
        "--owner",
        "others",
        "--head",
        HEAD,
        "--title",
        "Fix ranges",
        "--body-file",
        str(body),
        "--verdict",
        verdict,
        *counts,
    ]


def _review_md(tmp_path):
    return tmp_path / ".maigo" / "review" / "42" / "review.md"


def test_publish_rejects_needs_changes_without_must_fix(tmp_path, capsys):
    # The 77918 shape: 0 must-fix, 5 should-fix, verdict NEEDS_CHANGES.
    argv = _cli_publish(
        tmp_path,
        "NEEDS_CHANGES",
        "--must-fix",
        "0",
        "--should-fix",
        "5",
        "--nit",
        "0",
    )
    assert report.main(argv) == 1
    assert "requires at least one must-fix" in capsys.readouterr().err
    assert not _review_md(tmp_path).exists()
    with pytest.raises(ValueError, match="requires at least one must-fix"):
        _publish_counts(tmp_path, "BLOCKED", 0, 5, 0)


def test_publish_accepts_approve_with_nits_for_should_fix_and_records_findings(
    tmp_path, capsys
):
    argv = _cli_publish(
        tmp_path,
        "APPROVE_WITH_NITS",
        "--must-fix",
        "0",
        "--should-fix",
        "5",
        "--nit",
        "0",
    )
    assert report.main(argv) == 0
    capsys.readouterr()
    record = report.metadata(_review_md(tmp_path).read_text())
    assert record["findings"] == {"must_fix": 0, "should_fix": 5, "nit": 0}


@pytest.mark.parametrize("verdict", ["APPROVE", "APPROVE_WITH_NITS"])
def test_publish_rejects_must_fix_with_approve_verdicts(tmp_path, verdict):
    with pytest.raises(ValueError, match="must-fix"):
        _publish_counts(tmp_path, verdict, 1, 0, 0)
    assert not _review_md(tmp_path).exists()


@pytest.mark.parametrize("counts", [(0, 1, 0), (0, 0, 1), (0, 3, 2)])
def test_publish_requires_approve_with_nits_when_only_should_fix_or_nit(
    tmp_path, counts
):
    with pytest.raises(ValueError, match="APPROVE_WITH_NITS"):
        _publish_counts(tmp_path, "APPROVE", *counts)
    assert _publish_counts(tmp_path, "APPROVE_WITH_NITS", *counts)["findings"]


def test_publish_requires_approve_when_no_findings(tmp_path):
    with pytest.raises(ValueError, match="APPROVE"):
        _publish_counts(tmp_path, "APPROVE_WITH_NITS", 0, 0, 0)
    with pytest.raises(ValueError, match="no findings"):
        _publish_counts(tmp_path, "NEEDS_CHANGES", 0, 0, 0)
    assert _publish_counts(tmp_path, "APPROVE", 0, 0, 0)["findings"] == {
        "must_fix": 0,
        "should_fix": 0,
        "nit": 0,
    }


@pytest.mark.parametrize("verdict", ["NEEDS_CHANGES", "BLOCKED"])
def test_publish_accepts_blocking_verdicts_with_must_fix(tmp_path, verdict):
    assert _publish_counts(tmp_path, verdict, 2, 1, 0)["verdict"] == verdict


def test_republish_replaces_findings_instead_of_inheriting(tmp_path):
    _publish_counts(tmp_path, "NEEDS_CHANGES", 2, 0, 0)
    second = _publish_counts(tmp_path, "APPROVE", 0, 0, 0)
    assert report.metadata(Path(second["path"]).read_text())["findings"] == {
        "must_fix": 0,
        "should_fix": 0,
        "nit": 0,
    }
    third = publish(tmp_path)
    assert "findings" not in report.metadata(Path(third["path"]).read_text())


def test_cli_finding_counts_must_come_together(tmp_path, capsys):
    assert report.main(_cli_publish(tmp_path, "APPROVE", "--must-fix", "0")) == 1
    assert "together" in capsys.readouterr().err
    assert not _review_md(tmp_path).exists()
    acknowledge = [
        "acknowledge",
        "--cwd",
        str(tmp_path),
        "--source",
        URL,
        "--repo",
        "owner/project",
        "--owner",
        "others",
        "--head",
        HEAD,
        "--you",
        "me",
        "--must-fix",
        "0",
        "--should-fix",
        "0",
        "--nit",
        "0",
    ]
    assert report.main(acknowledge) == 1
    assert "only valid with publish" in capsys.readouterr().err


@pytest.mark.parametrize(
    "findings",
    [
        {"must_fix": -1, "should_fix": 0, "nit": 0},
        {"must_fix": 0, "should_fix": 0},
        {"must_fix": True, "should_fix": 0, "nit": 0},
        {"must_fix": 0, "should_fix": 0, "nit": 0, "extra": 1},
        [0, 0, 0],
    ],
)
def test_metadata_rejects_malformed_findings(findings):
    record = {
        "version": 1,
        "source": URL,
        "head_sha": HEAD,
        "verdict": "APPROVE",
        "reviewed_at": "2026-01-01T00:00:00+00:00",
        "findings": findings,
    }
    with pytest.raises(ValueError, match="findings"):
        report.metadata(f"<!-- maigo-review: {json.dumps(record)} -->")


def test_legacy_publish_without_findings_still_works(tmp_path):
    result = publish(tmp_path)
    assert "findings" not in result
    assert "findings" not in report.metadata(Path(result["path"]).read_text())


def test_legacy_report_without_findings_still_parses_and_ignores_consistency():
    record = {
        "version": 1,
        "source": URL,
        "head_sha": HEAD,
        "verdict": "NEEDS_CHANGES",
        "reviewed_at": "2026-01-01T00:00:00+00:00",
    }
    assert report.metadata(f"<!-- maigo-review: {json.dumps(record)} -->") == record
    # Reading never enforces consistency: only the write path does.
    record["findings"] = {"must_fix": 0, "should_fix": 5, "nit": 0}
    assert report.metadata(f"<!-- maigo-review: {json.dumps(record)} -->") == record


# ---------------------------------------------------------------------------
# send form: the gate's decision lives in one metadata field
# ---------------------------------------------------------------------------


def _set_form(root, form, head=HEAD, **kwargs):
    return report.set_send_form(
        root, URL, "owner/project", head, form, owner="others", **kwargs
    )


def _verdict_publish(root, verdict, head=HEAD):
    return report.publish(
        root, URL, "owner/project", "Fix ranges", BODY, head, verdict, owner="others"
    )


def _cli_set_form(tmp_path, *extra):
    return [
        "set-send-form",
        "--cwd",
        str(tmp_path),
        "--source",
        URL,
        "--repo",
        "owner/project",
        "--owner",
        "others",
        "--head",
        HEAD,
        *extra,
    ]


def test_published_header_shows_send_form_separately_from_verdict(tmp_path):
    text = Path(publish(tmp_path)["path"]).read_text()
    assert "\n**Verdict:** APPROVE\n\n**送出形式：** 尚未決定\n\n" in text
    assert "send_form" not in report.metadata(text)


def test_set_send_form_updates_metadata_and_header_only(tmp_path):
    # The #77139 shape: verdict NEEDS_CHANGES, the gate decided to approve.
    _verdict_publish(tmp_path, "NEEDS_CHANGES")
    report.acknowledge(tmp_path, URL, "owner/project", HEAD, "me", owner="others")
    before = _review_md(tmp_path).read_text()
    before_record = report.metadata(before)
    result = _set_form(tmp_path, "approve")
    after = _review_md(tmp_path).read_text()
    record = report.metadata(after)
    assert result["send_form"] == record["send_form"] == "approve"
    assert "**Verdict:** NEEDS_CHANGES\n\n**送出形式：** approve\n" in after
    assert record["reviewed_at"] == before_record["reviewed_at"]
    assert record["acknowledged_at"] == before_record["acknowledged_at"]
    ack_line = re.search(r"^\*\*已看完：\*\* .*$", before, re.MULTILINE)[0]
    assert ack_line in after
    assert {k: v for k, v in record.items() if k != "send_form"} == before_record
    # Setting twice keeps the last value.
    _set_form(tmp_path, "comment")
    assert report.metadata(_review_md(tmp_path).read_text())["send_form"] == "comment"


@pytest.mark.parametrize("verdict", ["APPROVE", "APPROVE_WITH_NITS"])
def test_set_send_form_rejects_request_changes_without_must_fix_verdict(
    tmp_path, verdict
):
    _verdict_publish(tmp_path, verdict)
    with pytest.raises(ValueError, match="request-changes"):
        _set_form(tmp_path, "request-changes")
    assert "send_form" not in report.metadata(_review_md(tmp_path).read_text())
    _verdict_publish(tmp_path, "BLOCKED")
    assert _set_form(tmp_path, "request-changes")["send_form"] == "request-changes"


def test_set_send_form_rejects_other_head(tmp_path):
    publish(tmp_path)
    with pytest.raises(ValueError, match="head"):
        _set_form(tmp_path, "approve", head="b" * 40)
    with pytest.raises(report.ReviewChangedError):
        _set_form(tmp_path, "approve", expected_reviewed_at="2000-01-01T00:00:00+00:00")


def test_set_send_form_requires_a_published_report_and_a_free_lock(tmp_path):
    with pytest.raises(ValueError):
        _set_form(tmp_path, "approve")
    publish(tmp_path)
    (_review_md(tmp_path).parent / ".review-write-lock").mkdir()
    with pytest.raises(ValueError, match="being updated"):
        _set_form(tmp_path, "approve")


def test_set_send_form_inserts_line_into_report_without_it(tmp_path):
    path = Path(publish(tmp_path)["path"])
    path.write_text(path.read_text().replace("**送出形式：** 尚未決定\n\n", ""))
    assert "送出形式" not in path.read_text()
    _set_form(tmp_path, "comment")
    assert "**Verdict:** APPROVE\n\n**送出形式：** comment\n\n" in path.read_text()
    stripped = re.sub(
        r"^\*\*(Verdict|送出形式)：?:?.*\n\n", "", path.read_text(), flags=re.M
    )
    path.write_text(stripped)
    with pytest.raises(ValueError, match="Verdict"):
        _set_form(tmp_path, "approve")


def test_republish_same_head_and_verdict_keeps_send_form(tmp_path):
    _verdict_publish(tmp_path, "NEEDS_CHANGES")
    _set_form(tmp_path, "approve")
    second = _verdict_publish(tmp_path, "NEEDS_CHANGES")
    text = Path(second["path"]).read_text()
    assert report.metadata(text)["send_form"] == "approve"
    assert "**送出形式：** approve\n" in text
    # A re-publish with finding counts replaces findings but keeps the form.
    third = _publish_counts(tmp_path, "NEEDS_CHANGES", 1, 0, 0)
    assert report.metadata(Path(third["path"]).read_text())["send_form"] == "approve"


@pytest.mark.parametrize("change", ["head", "verdict"])
def test_republish_new_head_or_verdict_clears_send_form(tmp_path, change):
    _verdict_publish(tmp_path, "NEEDS_CHANGES")
    _set_form(tmp_path, "approve")
    second = _verdict_publish(
        tmp_path,
        "NEEDS_CHANGES" if change == "head" else "APPROVE_WITH_NITS",
        head="b" * 40 if change == "head" else HEAD,
    )
    text = Path(second["path"]).read_text()
    assert "send_form" not in report.metadata(text)
    assert "**送出形式：** 尚未決定\n" in text


def test_acknowledge_preserves_send_form(tmp_path):
    publish(tmp_path)
    _set_form(tmp_path, "approve")
    report.acknowledge(tmp_path, URL, "owner/project", HEAD, "me", owner="others")
    text = _review_md(tmp_path).read_text()
    assert report.metadata(text)["send_form"] == "approve"
    assert "**送出形式：** approve\n" in text
    report.acknowledge(
        tmp_path, URL, "owner/project", HEAD, "me", undo=True, owner="others"
    )
    assert report.metadata(_review_md(tmp_path).read_text())["send_form"] == "approve"


def test_cli_send_form_only_valid_with_set_send_form(tmp_path, capsys):
    publish(tmp_path)
    assert report.main(_cli_set_form(tmp_path, "--send-form", "approve")) == 0
    assert '"send_form": "approve"' in capsys.readouterr().out
    assert report.main(_cli_set_form(tmp_path)) == 1
    assert "--send-form" in capsys.readouterr().err
    bad = _cli_set_form(tmp_path, "--send-form", "approve", "--mode", "quick")
    assert report.main(bad) == 1
    assert "set-send-form" in capsys.readouterr().err
    counts = _cli_set_form(
        tmp_path,
        "--send-form",
        "approve",
        "--must-fix",
        "0",
        "--should-fix",
        "0",
        "--nit",
        "0",
    )
    assert report.main(counts) == 1
    capsys.readouterr()
    other = _cli_publish(tmp_path, "APPROVE", "--send-form", "approve")
    assert report.main(other) == 1
    assert "--send-form" in capsys.readouterr().err


def test_metadata_rejects_unknown_send_form():
    record = {
        "version": 1,
        "source": URL,
        "head_sha": HEAD,
        "verdict": "APPROVE",
        "reviewed_at": "2026-01-01T00:00:00+00:00",
        "send_form": "merge",
    }
    with pytest.raises(ValueError, match="send_form"):
        report.metadata(f"<!-- maigo-review: {json.dumps(record)} -->")
    record["send_form"] = "request-changes"
    assert report.metadata(f"<!-- maigo-review: {json.dumps(record)} -->") == record


def test_legacy_report_without_send_form_still_reads_and_acknowledges(tmp_path):
    path = Path(publish(tmp_path)["path"])
    path.write_text(path.read_text().replace("**送出形式：** 尚未決定\n\n", ""))
    assert "send_form" not in report.metadata(path.read_text())
    report.acknowledge(tmp_path, URL, "owner/project", HEAD, "me", owner="others")
    assert "send_form" not in report.metadata(path.read_text())
