"""Tests for scripts.artifact_path — `.maigo/` artifact naming + ownership guard."""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

import pytest

from scripts import artifact_path as ap


def _init_git_repo(path: Path) -> None:
    subprocess.run(["git", "init", "-q"], cwd=path, check=True)
    subprocess.run(
        ["git", "config", "user.email", "test@example.com"], cwd=path, check=True
    )
    subprocess.run(["git", "config", "user.name", "Test"], cwd=path, check=True)
    subprocess.run(
        ["git", "commit", "--allow-empty", "-q", "-m", "init"], cwd=path, check=True
    )


# ---------------------------------------------------------------------------
# slugify()
# ---------------------------------------------------------------------------


class TestSlugify:
    def test_empty_string_returns_none(self):
        assert ap.slugify("") is None

    def test_cjk_only_returns_none(self):
        # 全部字元都在 [a-z0-9._-] 之外，替換後收成單一 "-"，去頭尾後變空字串。
        assert ap.slugify("繁體中文字") is None

    def test_lowercases_and_replaces_invalid_chars(self):
        assert ap.slugify("Fix/DAG Run_Stall!!") == "fix-dag-run_stall"

    def test_strips_leading_and_trailing_underscores(self):
        assert ap.slugify("_x") == "x"
        assert ap.slugify("__x_y__") == "x_y"

    def test_truncates_to_40_chars(self):
        result = ap.slugify("a" * 50)
        assert result == "a" * 40
        assert len(result) == 40


# ---------------------------------------------------------------------------
# artifact_path() / legacy_path() — pure naming
# ---------------------------------------------------------------------------


class TestNaming:
    def test_artifact_path_format(self):
        assert (
            ap.artifact_path("plan", "fix-dag-run-stall")
            == ".maigo/topic/fix-dag-run-stall/plan.md"
        )

    def test_legacy_path_format(self):
        assert ap.legacy_path("plan") == ".maigo/plan.md"

    def test_review_artifact_path_format(self):
        assert (
            ap.artifact_path("review", "x", owner="others")
            == ".maigo/review/x/review.md"
        )

    def test_review_legacy_path_format(self):
        assert ap.legacy_path("review") == ".maigo/review.md"

    @pytest.mark.parametrize(
        "kind",
        [
            "not-a-kind",
            "../../../../tmp/pwned",
            "plan/../../../etc",
        ],
    )
    def test_unknown_kind_raises_value_error(self, kind):
        with pytest.raises(ValueError):
            ap.artifact_path(kind, "42")

    @pytest.mark.parametrize(
        "kind, expected",
        [
            ("plan", ".maigo/topic/58543/plan.md"),
            ("review", ".maigo/review/58543/review.md"),
            ("review-rubric", ".maigo/review/58543/rubric.md"),
            ("review-draft", ".maigo/review/58543/draft.md"),
            ("pr-comments", ".maigo/review/58543/pr-comments.md"),
            ("reply-draft", ".maigo/review/58543/reply-draft.md"),
            ("inline-comments", ".maigo/review/58543/inline-comments.md"),
            ("pr-update-draft", ".maigo/review/58543/pr-update-draft.md"),
            ("triage-rubric", ".maigo/issue/58543/rubric.md"),
        ],
    )
    def test_artifact_path_per_kind_nested_or_flat(self, kind, expected):
        owner = "others" if kind in ap._OWNER_SPLIT_KINDS else None
        assert ap.artifact_path(kind, "58543", owner=owner) == expected

    @pytest.mark.parametrize("kind", sorted(ap._OWNER_SPLIT_KINDS))
    def test_split_kind_routes_mine_to_pr_and_others_to_review(self, kind):
        stem = ap._NESTED_LAYOUT[kind][1]
        assert ap.artifact_path(kind, "7", owner="mine") == f".maigo/pr/7/{stem}.md"
        assert (
            ap.artifact_path(kind, "7", owner="others") == f".maigo/review/7/{stem}.md"
        )

    @pytest.mark.parametrize("kind", sorted(ap._OWNER_SPLIT_KINDS))
    def test_split_kind_without_owner_raises(self, kind):
        with pytest.raises(ValueError, match="owner"):
            ap.artifact_path(kind, "7")

    @pytest.mark.parametrize("kind", ["plan", "triage-rubric"])
    def test_non_split_kind_with_owner_raises(self, kind):
        with pytest.raises(ValueError, match="owner"):
            ap.artifact_path(kind, "7", owner="mine")

    def test_unknown_owner_raises(self):
        with pytest.raises(ValueError, match="owner"):
            ap.artifact_path("review", "7", owner="nobody")

    def test_reply_draft_path(self):
        assert (
            ap.artifact_path("reply-draft", "7", owner="mine")
            == ".maigo/pr/7/reply-draft.md"
        )

    def test_nested_locations(self):
        assert ap.nested_locations("review") == [("pr", "review"), ("review", "review")]
        assert ap.nested_locations("reply-draft") == [
            ("pr", "reply-draft"),
            ("review", "reply-draft"),
        ]
        assert ap.nested_locations("pr-update-draft") == [
            ("pr", "pr-update-draft"),
            ("review", "pr-update-draft"),
        ]
        assert ap.nested_locations("triage-rubric") == [("issue", "rubric")]
        assert ap.nested_locations("plan") == [
            ("pr", "plan"),
            ("issue", "plan"),
            ("topic", "plan"),
        ]

    def test_nested_layout_values_keep_group_stem_shape(self):
        # legacy hook / catalog destructure `(group, stem)`; a different shape
        # would make the hook fail open.
        for group, stem in ap._NESTED_LAYOUT.values():
            assert isinstance(group, str) and isinstance(stem, str)
        assert ap._NESTED_LAYOUT["review"] == ("review", "review")

    def test_attempt_2_suffix_is_on_filename_not_directory(self):
        assert ap.artifact_path(
            "review-rubric", "58543", attempt=2, owner="others"
        ) == (".maigo/review/58543/rubric-2.md")

    def test_plan_attempt_2_suffix(self):
        assert (
            ap.artifact_path("plan", "58543", attempt=2)
            == ".maigo/topic/58543/plan-2.md"
        )

    def test_attempt_below_1_raises_value_error(self):
        with pytest.raises(ValueError):
            ap.artifact_path("plan", "58543", attempt=0)

    @pytest.mark.parametrize("identifier", ["a/b", "..", "."])
    def test_invalid_identifier_raises_value_error(self, identifier):
        with pytest.raises(ValueError):
            ap.artifact_path("plan", identifier)

    def test_empty_identifier_raises_value_error(self):
        with pytest.raises(ValueError):
            ap.artifact_path("plan", "")

    def test_same_pr_review_and_rubric_share_parent_directory(self):
        review_path = Path(ap.artifact_path("review", "58543", owner="others"))
        rubric_path = Path(ap.artifact_path("review-rubric", "58543", owner="others"))
        assert review_path.parent == rubric_path.parent == Path(".maigo/review/58543")

    def test_known_stems_follow_known_kinds_order_without_duplicates(self):
        assert ap.known_stems() == (
            "plan",
            "summary",
            "rubric",
            "review",
            "draft",
            "pr-comments",
            "reply-draft",
            "inline-comments",
            "pr-update-draft",
        )

    def test_plan_nests_under_pr_issue_topic_groups(self):
        assert set(ap._NESTED_LAYOUT).issubset(set(ap._KNOWN_KINDS))
        # plan's group depends on the URL, so it is not a fixed `(group, stem)` row
        assert "plan" not in ap._NESTED_LAYOUT
        assert ap._PLAN_GROUPS == ("pr", "issue", "topic")
        for group in ap._PLAN_GROUPS:
            assert (
                ap.artifact_path("plan", "7", group=group)
                == f".maigo/{group}/7/plan.md"
            )
        assert ap.artifact_path("plan", "7", attempt=3, group="pr") == (
            ".maigo/pr/7/plan-3.md"
        )

    @pytest.mark.parametrize(
        ("group", "attempt", "expected"),
        [
            ("topic", 1, ".maigo/topic/7/summary.md"),
            ("pr", 1, ".maigo/pr/7/summary.md"),
            ("issue", 1, ".maigo/issue/7/summary.md"),
            ("pr", 3, ".maigo/pr/7/summary-3.md"),
        ],
    )
    def test_summary_is_plan_shaped(self, group, attempt, expected):
        assert "summary" not in ap._NESTED_LAYOUT
        assert ap.artifact_path("summary", "7", attempt, group=group) == expected
        assert ap.nested_locations("summary") == [
            ("pr", "summary"),
            ("issue", "summary"),
            ("topic", "summary"),
        ]

    def test_summary_defaults_to_topic_and_rejects_unknown_group(self):
        assert ap.artifact_path("summary", "7") == ".maigo/topic/7/summary.md"
        with pytest.raises(ValueError, match="group"):
            ap.artifact_path("summary", "7", group="review")

    def test_plan_group_from_pr_url_issue_url_and_none(self):
        assert ap.plan_group("https://github.com/o/r/pull/9", "o/r") == "pr"
        assert ap.plan_group("https://github.com/o/r/pull/9/", "") == "pr"
        assert ap.plan_group("https://github.com/o/r/issues/9", "o/r") == "issue"
        assert ap.plan_group(None, "o/r") == "topic"
        assert ap.plan_group("", "o/r") == "topic"
        assert ap.plan_group("https://example.com/o/r/pull/9", "o/r") == "topic"
        assert ap.plan_group("https://github.com/o/r/discussions/9", "o/r") == "topic"

    def test_unknown_plan_group_and_group_on_other_kinds_raise(self):
        with pytest.raises(ValueError, match="group"):
            ap.artifact_path("plan", "7", group="review")
        with pytest.raises(ValueError, match="group"):
            ap.artifact_path("review", "7", owner="mine", group="pr")

    def test_topic_slug_from_h1_strips_plan_prefix(self):
        assert ap.topic_slug_from_h1("Plan: Example topic") == "example-topic"
        assert ap.topic_slug_from_h1("plan：Example topic") == "example-topic"
        assert ap.topic_slug_from_h1("Example topic") == "example-topic"
        assert ap.topic_slug_from_h1("Plan: 純中文主題") is None


# ---------------------------------------------------------------------------
# flat_path() — 分目錄前的扁平形，只供讀取退路與遷移
# ---------------------------------------------------------------------------


class TestSummaryForPlan:
    @pytest.mark.parametrize(
        ("plan_path", "expected"),
        [
            (".maigo/topic/feat-x/plan.md", ".maigo/topic/feat-x/summary.md"),
            (".maigo/topic/feat-x/plan-2.md", ".maigo/topic/feat-x/summary-2.md"),
            (".maigo/topic/feat-x/plan-10.md", ".maigo/topic/feat-x/summary-10.md"),
            (".maigo/topic/feat-x/plan-1.md", ".maigo/topic/feat-x/summary-1.md"),
            (".maigo/pr/9/plan.md", ".maigo/pr/9/summary.md"),
            (".maigo/issue/5/plan-3.md", ".maigo/issue/5/summary-3.md"),
            (".maigo/pr/r-9/plan-2.md", ".maigo/pr/r-9/summary-2.md"),
            (
                "/abs/repo/.maigo/topic/t/plan-2.md",
                "/abs/repo/.maigo/topic/t/summary-2.md",
            ),
            ("plan.md", "summary.md"),
        ],
    )
    def test_swaps_the_stem_and_keeps_directory_and_suffix(self, plan_path, expected):
        assert ap.summary_path_for_plan(plan_path) == expected

    @pytest.mark.parametrize(
        "bad",
        [
            ".maigo/topic/t/summary.md",
            ".maigo/topic/t/rubric.md",
            ".maigo/topic/t/plan-.md",
            ".maigo/topic/t/plan-x.md",
            ".maigo/topic/t/plan-0.md",
            ".maigo/topic/t/plan-01.md",
            ".maigo/topic/t/plan-00.md",
            ".maigo/topic/t/plan-2.txt",
            ".maigo/topic/t/myplan.md",
            ".maigo/topic/t/",
        ],
    )
    def test_rejects_non_plan_file_names(self, bad):
        with pytest.raises(ValueError, match="not a plan file name"):
            ap.summary_path_for_plan(bad)

    def test_cli_prints_the_path_for_plan_2(self, capsys):
        assert ap.main(["summary-for-plan", ".maigo/topic/feat-x/plan-2.md"]) == 0
        assert capsys.readouterr().out == "path: .maigo/topic/feat-x/summary-2.md\n"

    def test_cli_rejects_a_non_plan_file_with_exit_code_2(self, capsys):
        with pytest.raises(SystemExit) as excinfo:
            ap.main(["summary-for-plan", ".maigo/topic/feat-x/summary.md"])
        assert excinfo.value.code == 2
        assert "not a plan file name" in capsys.readouterr().err


class TestFlatPath:
    def test_flat_path_format(self):
        assert ap.flat_path("review-rubric", "58543") == ".maigo/review-rubric-58543.md"

    def test_unknown_kind_raises_value_error(self):
        with pytest.raises(ValueError):
            ap.flat_path("not-a-kind", "58543")

    @pytest.mark.parametrize("identifier", ["a/b", "..", ""])
    def test_invalid_identifier_raises_value_error(self, identifier):
        with pytest.raises(ValueError):
            ap.flat_path("review-rubric", identifier)


# ---------------------------------------------------------------------------
# artifact_path_regex()
# ---------------------------------------------------------------------------


class TestArtifactPathRegex:
    _KINDS = ("plan", "review-rubric", "triage-rubric")

    @pytest.mark.parametrize(
        "path",
        [
            ".maigo/review/58543/rubric-2.md",
            ".maigo/issue/12/rubric.md",
            ".maigo/plan-x.md",
            ".maigo/review-rubric-42.md",
            ".maigo/plan.md",
            ".maigo/pr/58543/plan.md",
            ".maigo/issue/58543/plan-2.md",
            ".maigo/topic/some-slug/plan.md",
        ],
    )
    def test_matches_new_flat_and_legacy_shapes(self, path):
        pattern = ap.artifact_path_regex(self._KINDS)
        assert re.search(pattern, path)

    @pytest.mark.parametrize(
        "path",
        [
            ".maigo/review/58543/review.md",
            ".maigo/review/58543/notes.md",
            ".maigo/topic/some-slug/rubric.md",
        ],
    )
    def test_does_not_match_other_kinds_or_stems(self, path):
        pattern = ap.artifact_path_regex(self._KINDS)
        assert not re.search(pattern, path)

    @pytest.mark.parametrize(
        "path",
        [
            ".maigo/pr/58543/rubric.md",
            ".maigo/pr/58543/rubric-2.md",
            ".maigo/review/58543/rubric.md",
        ],
    )
    def test_split_kind_matches_both_groups(self, path):
        assert re.search(ap.artifact_path_regex(self._KINDS), path)

    def test_does_not_match_unknown_stem_under_pr(self):
        pattern = ap.artifact_path_regex(self._KINDS + ("review",))
        assert not re.search(pattern, ".maigo/pr/58543/unknown.md")

    def test_non_split_kind_does_not_match_under_pr(self):
        assert not re.search(
            ap.artifact_path_regex(("triage-rubric",)), ".maigo/pr/12/rubric.md"
        )


# ---------------------------------------------------------------------------
# resolve_identifier() — 四級來源鏈
# ---------------------------------------------------------------------------


class TestResolveIdentifierChain:
    def test_level1_same_repo_url_uses_bare_number(self, tmp_path: Path):
        identifier = ap.resolve_identifier(
            tmp_path,
            url="https://github.com/Lee-W/maigo/issues/42",
            home_repo="Lee-W/maigo",
        )
        assert identifier == "42"

    def test_level1_cross_repo_url_prefixes_repo_name(self, tmp_path: Path):
        identifier = ap.resolve_identifier(
            tmp_path,
            url="https://github.com/other-owner/other-repo/pull/7",
            home_repo="Lee-W/maigo",
        )
        assert identifier == "other-repo-7"

    def test_level1_unparseable_url_falls_through_to_next_level(self, tmp_path: Path):
        target_dir = tmp_path / "my-scratch-dir"
        target_dir.mkdir()
        identifier = ap.resolve_identifier(target_dir, url="not a github url")
        assert identifier == "my-scratch-dir"

    def test_level2_uses_current_branch_slug(self, tmp_path: Path):
        _init_git_repo(tmp_path)
        subprocess.run(
            ["git", "checkout", "-q", "-b", "Fix/dag-run-stall"],
            cwd=tmp_path,
            check=True,
        )
        assert ap.resolve_identifier(tmp_path) == "fix-dag-run-stall"

    def test_level3_detached_head_uses_short_sha(self, tmp_path: Path):
        _init_git_repo(tmp_path)
        expected_sha = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=tmp_path,
            check=True,
            capture_output=True,
            text=True,
        ).stdout.strip()
        subprocess.run(
            ["git", "checkout", "-q", "--detach", "HEAD"], cwd=tmp_path, check=True
        )
        assert ap.resolve_identifier(tmp_path) == expected_sha

    def test_level2_skips_default_branch_and_uses_topic_slug(self, tmp_path: Path):
        _init_git_repo(tmp_path)
        subprocess.run(["git", "branch", "-M", "main"], cwd=tmp_path, check=True)
        assert ap.resolve_identifier(tmp_path, topic_slug="my-topic") == "my-topic"
        # without a topic slug the legacy chain is unchanged (other kinds)
        assert ap.resolve_identifier(tmp_path) == "main"

    @pytest.mark.parametrize("branch", sorted(ap.DEFAULT_BRANCHES))
    def test_every_default_branch_is_skipped(self, tmp_path: Path, branch: str):
        _init_git_repo(tmp_path)
        subprocess.run(["git", "branch", "-M", branch], cwd=tmp_path, check=True)
        assert ap.resolve_identifier(tmp_path, topic_slug="t") == "t"

    def test_level2_keeps_feature_branch_slug(self, tmp_path: Path):
        _init_git_repo(tmp_path)
        subprocess.run(
            ["git", "checkout", "-q", "-b", "feat/Tidy-Up"], cwd=tmp_path, check=True
        )
        assert ap.resolve_identifier(tmp_path, topic_slug="ignored") == "feat-tidy-up"
        assert (
            ap.resolve_for_write("plan", "Plan: something else", cwd=tmp_path).path
            == ".maigo/topic/feat-tidy-up/plan.md"
        )

    def test_level1_url_beats_topic_slug_on_default_branch(self, tmp_path: Path):
        _init_git_repo(tmp_path)
        subprocess.run(["git", "branch", "-M", "main"], cwd=tmp_path, check=True)
        assert (
            ap.resolve_identifier(
                tmp_path,
                url="https://github.com/o/r/pull/5",
                home_repo="o/r",
                topic_slug="t",
            )
            == "5"
        )

    def test_empty_topic_slug_on_default_branch_exits_nonzero(
        self, tmp_path: Path, capsys
    ):
        _init_git_repo(tmp_path)
        subprocess.run(["git", "branch", "-M", "main"], cwd=tmp_path, check=True)
        with pytest.raises(ValueError, match="slug"):
            ap.resolve_identifier(tmp_path, topic_slug="")
        with pytest.raises(ValueError, match="slug"):
            ap.resolve_for_write("plan", "Plan: 純中文主題", cwd=tmp_path)
        with pytest.raises(SystemExit) as excinfo:
            ap.main(["plan", "--topic", "Plan: 純中文主題", "--cwd", str(tmp_path)])
        assert excinfo.value.code != 0
        assert "slug" in capsys.readouterr().err

    def test_cli_plan_on_main_writes_topic_path(self, tmp_path: Path, capsys):
        _init_git_repo(tmp_path)
        subprocess.run(["git", "branch", "-M", "main"], cwd=tmp_path, check=True)
        assert (
            ap.main(["plan", "--topic", "Plan: Example topic", "--cwd", str(tmp_path)])
            == 0
        )
        assert capsys.readouterr().out.splitlines() == [
            "status: new",
            "path: .maigo/topic/example-topic/plan.md",
        ]

    def test_cli_slug_beats_h1_slug_and_rescues_cjk_topic(self, tmp_path: Path, capsys):
        _init_git_repo(tmp_path)
        subprocess.run(["git", "branch", "-M", "main"], cwd=tmp_path, check=True)
        assert (
            ap.main(
                [
                    "plan",
                    "--topic",
                    "Plan: 純中文主題",
                    "--slug",
                    "My Slug",
                    "--cwd",
                    str(tmp_path),
                ]
            )
            == 0
        )
        assert "path: .maigo/topic/my-slug/plan.md" in capsys.readouterr().out

    def test_cli_slug_with_leading_underscore_is_stripped(self, tmp_path: Path, capsys):
        _init_git_repo(tmp_path)
        subprocess.run(["git", "branch", "-M", "main"], cwd=tmp_path, check=True)
        assert (
            ap.main(
                [
                    "plan",
                    "--topic",
                    "Plan: 純中文主題",
                    "--slug",
                    "_x",
                    "--cwd",
                    str(tmp_path),
                ]
            )
            == 0
        )
        assert "path: .maigo/topic/x/plan.md" in capsys.readouterr().out

    def test_cli_summary_on_main_lands_next_to_plan(self, tmp_path: Path, capsys):
        _init_git_repo(tmp_path)
        subprocess.run(["git", "branch", "-M", "main"], cwd=tmp_path, check=True)
        common = ["--slug", "Example Topic", "--cwd", str(tmp_path)]
        assert ap.main(["plan", "--topic", "Plan: Example topic", *common]) == 0
        plan_out = capsys.readouterr().out.splitlines()
        assert ap.main(["summary", "--topic", "Example topic", *common]) == 0
        assert capsys.readouterr().out.splitlines() == [
            "status: new",
            "path: .maigo/topic/example-topic/summary.md",
        ]
        assert plan_out[1] == "path: .maigo/topic/example-topic/plan.md"

    @pytest.mark.parametrize(
        ("url", "repo", "expected"),
        [
            ("https://github.com/o/r/pull/9", "o/r", ".maigo/pr/9/summary.md"),
            ("https://github.com/o/r/issues/5", "o/r", ".maigo/issue/5/summary.md"),
            ("https://github.com/o/r/pull/9", "x/y", ".maigo/pr/r-9/summary.md"),
        ],
    )
    def test_cli_summary_follows_url_group_and_cross_repo_ident(
        self, tmp_path: Path, capsys, url, repo, expected
    ):
        args = ["--topic", "Task", "--url", url, "--repo", repo, "--cwd", str(tmp_path)]
        assert ap.main(["summary", *args]) == 0
        assert capsys.readouterr().out.splitlines() == [
            "status: new",
            f"path: {expected}",
        ]
        assert ap.main(["plan", *args]) == 0
        plan_path = capsys.readouterr().out.splitlines()[1].removeprefix("path: ")
        assert Path(plan_path).parent == Path(expected).parent

    def test_cli_summary_attempt_follows_conflict_suggestion(
        self, tmp_path: Path, capsys
    ):
        existing = tmp_path / ".maigo" / "pr" / "9" / "summary.md"
        existing.parent.mkdir(parents=True)
        existing.write_text("# Another task\n")
        args = [
            "--topic",
            "Task",
            "--url",
            "https://github.com/o/r/pull/9",
            "--repo",
            "o/r",
            "--cwd",
            str(tmp_path),
        ]
        assert ap.main(["summary", *args]) == 3
        assert "suggest: .maigo/pr/9/summary-2.md" in capsys.readouterr().out

    def test_cli_slug_is_rejected_for_other_kinds(self, tmp_path: Path):
        with pytest.raises(SystemExit) as excinfo:
            ap.main(["review-rubric", "--topic", "T", "--slug", "x"])
        assert excinfo.value.code == 2

    def test_cli_plan_with_pr_url_writes_pr_path(self, tmp_path: Path, capsys):
        assert (
            ap.main(
                [
                    "plan",
                    "--topic",
                    "Plan: X",
                    "--url",
                    "https://github.com/o/r/pull/9",
                    "--repo",
                    "o/r",
                    "--cwd",
                    str(tmp_path),
                ]
            )
            == 0
        )
        assert "path: .maigo/pr/9/plan.md" in capsys.readouterr().out

    def test_level4_non_git_repo_uses_cwd_dir_slug(self, tmp_path: Path):
        target_dir = tmp_path / "My Scratch Dir"
        target_dir.mkdir()
        assert ap.resolve_identifier(target_dir) == "my-scratch-dir"

    def test_level4_cjk_dir_name_falls_back_to_unnamed(self, tmp_path: Path):
        target_dir = tmp_path / "中文資料夾"
        target_dir.mkdir()
        assert ap.resolve_identifier(target_dir) == "unnamed"

    def test_level3_rebase_merge_uses_recorded_branch_name(self, tmp_path: Path):
        # merge backend（`git rebase` 預設）：`.git/rebase-merge/head-name`。
        _init_git_repo(tmp_path)
        subprocess.run(
            ["git", "checkout", "-q", "--detach", "HEAD"], cwd=tmp_path, check=True
        )
        rebase_merge_dir = tmp_path / ".git" / "rebase-merge"
        rebase_merge_dir.mkdir()
        (rebase_merge_dir / "head-name").write_text(
            "refs/heads/my-feature\n", encoding="utf-8"
        )
        assert ap.resolve_identifier(tmp_path) == "my-feature"

    def test_level3_rebase_apply_uses_recorded_branch_name(self, tmp_path: Path):
        # apply backend（`git rebase --apply`，patch-based）：
        # `.git/rebase-apply/head-name`。
        _init_git_repo(tmp_path)
        subprocess.run(
            ["git", "checkout", "-q", "--detach", "HEAD"], cwd=tmp_path, check=True
        )
        rebase_apply_dir = tmp_path / ".git" / "rebase-apply"
        rebase_apply_dir.mkdir()
        (rebase_apply_dir / "head-name").write_text(
            "refs/heads/my-feature\n", encoding="utf-8"
        )
        assert ap.resolve_identifier(tmp_path) == "my-feature"


# ---------------------------------------------------------------------------
# read_topic()
# ---------------------------------------------------------------------------


class TestReadTopic:
    def test_missing_file_returns_none(self, tmp_path: Path):
        assert ap.read_topic(tmp_path / "nope.md") is None

    def test_file_without_h1_returns_none(self, tmp_path: Path):
        p = tmp_path / "f.md"
        p.write_text("no heading here\n", encoding="utf-8")
        assert ap.read_topic(p) is None

    def test_normalizes_internal_whitespace(self, tmp_path: Path):
        p = tmp_path / "f.md"
        p.write_text("#   Plan:   fix   dag run stall  \n\nbody\n", encoding="utf-8")
        assert ap.read_topic(p) == "Plan: fix dag run stall"

    def test_permission_denied_raises_not_treated_as_new(self, tmp_path: Path):
        p = tmp_path / "f.md"
        p.write_text("# Plan: fix dag run stall\n", encoding="utf-8")
        p.chmod(0o000)
        try:
            with pytest.raises(PermissionError):
                ap.read_topic(p)
        finally:
            p.chmod(0o644)

    def test_binary_file_raises_not_treated_as_new(self, tmp_path: Path):
        p = tmp_path / "f.md"
        p.write_bytes(b"\xff\xfe\x00\x01binary-garbage-not-utf8")
        with pytest.raises(UnicodeDecodeError):
            ap.read_topic(p)


# ---------------------------------------------------------------------------
# resolve_for_write() — (c) 歸屬檢查，三態
# ---------------------------------------------------------------------------

_URL = "https://github.com/Lee-W/maigo/issues/42"
_HOME_REPO = "Lee-W/maigo"


class TestResolveForWrite:
    def test_new_when_target_path_absent(self, tmp_path: Path):
        result = ap.resolve_for_write(
            "plan",
            "Plan: fix dag run stall",
            url=_URL,
            home_repo=_HOME_REPO,
            cwd=tmp_path,
        )
        assert result.status == "new"
        assert result.path == ".maigo/issue/42/plan.md"
        assert result.existing_topic is None
        assert result.suggested_path is None
        assert result.legacy_path is None

    def test_new_for_review_kind_when_target_path_absent(self, tmp_path: Path):
        result = ap.resolve_for_write(
            "review",
            "Review: fix dag run stall",
            url=_URL,
            home_repo=_HOME_REPO,
            cwd=tmp_path,
            owner="others",
        )
        assert result.status == "new"
        assert result.path == ".maigo/review/42/review.md"
        assert result.existing_topic is None
        assert result.suggested_path is None
        assert result.legacy_path is None

    def test_same_repo_review_and_rubric_share_parent_dir(self, tmp_path: Path):
        review = ap.resolve_for_write(
            "review",
            "Review: fix dag run stall",
            url=_URL,
            home_repo=_HOME_REPO,
            cwd=tmp_path,
            owner="others",
        )
        rubric = ap.resolve_for_write(
            "review-rubric",
            "Review rubric: fix dag run stall",
            url=_URL,
            home_repo=_HOME_REPO,
            cwd=tmp_path,
            owner="others",
        )
        assert Path(review.path).parent == Path(rubric.path).parent
        assert Path(review.path).parent == Path(".maigo/review/42")

    def test_cross_repo_review_and_rubric_share_parent_dir(self, tmp_path: Path):
        cross_repo_url = "https://github.com/apache/airflow/pull/58543"
        review = ap.resolve_for_write(
            "review",
            "Review: something",
            url=cross_repo_url,
            home_repo="",
            cwd=tmp_path,
            owner="others",
        )
        rubric = ap.resolve_for_write(
            "review-rubric",
            "Review rubric: something",
            url=cross_repo_url,
            home_repo="",
            cwd=tmp_path,
            owner="others",
        )
        assert Path(review.path).parent == Path(rubric.path).parent
        assert Path(review.path).parent == Path(".maigo/review/airflow-58543")

    def test_nested_conflict_suggests_attempt_2_in_filename(self, tmp_path: Path):
        # canary A 的紅燈斷言：把 conflict 候選改回
        # `artifact_path(kind, f"{identifier}-2")` 會產生
        # `.maigo/review/42-2/rubric.md`（另開資料夾），必須紅在這裡。
        # 沒有 URL（branch slug 識別碼）時 H1 是唯一訊號，仍回 conflict。
        _init_git_repo(tmp_path)
        subprocess.run(
            ["git", "checkout", "-q", "-b", "feat-x"], cwd=tmp_path, check=True
        )
        target = tmp_path / ".maigo" / "review" / "feat-x" / "rubric.md"
        target.parent.mkdir(parents=True)
        target.write_text("# Review rubric: A\n", encoding="utf-8")
        result = ap.resolve_for_write(
            "review-rubric",
            "Review rubric: B",
            cwd=tmp_path,
            owner="others",
        )
        assert result.status == "conflict"
        assert result.path is None
        assert result.suggested_path == ".maigo/review/feat-x/rubric-2.md"

    @pytest.mark.parametrize("kind", sorted(ap._NESTED_LAYOUT))
    def test_same_source_when_url_identifies_nested_kind_and_h1_differs(
        self, tmp_path: Path, kind: str
    ):
        group, stem = ap._NESTED_LAYOUT[kind]
        pr_url = "https://github.com/Lee-W/maigo/pull/42"
        owner = "others" if kind in ap._OWNER_SPLIT_KINDS else None
        if group == "issue":
            pr_url = _URL
        expected = ap.artifact_path(kind, "42", owner=owner)
        target = tmp_path / expected
        target.parent.mkdir(parents=True)
        target.write_text("# Old title A\n", encoding="utf-8")
        result = ap.resolve_for_write(
            kind,
            "New title B",
            url=pr_url,
            home_repo=_HOME_REPO,
            cwd=tmp_path,
            owner=owner,
        )
        assert result.status == "same_source"
        assert result.path == expected
        assert result.existing_topic == "Old title A"
        assert result.suggested_path is None

    def test_same_source_rubric_example_from_plan(self, tmp_path: Path):
        target = tmp_path / ".maigo" / "review" / "42" / "rubric.md"
        target.parent.mkdir(parents=True)
        target.write_text("# Review rubric: A\n", encoding="utf-8")
        result = ap.resolve_for_write(
            "review-rubric",
            "Review rubric: B",
            url="https://github.com/Lee-W/maigo/pull/42",
            home_repo=_HOME_REPO,
            cwd=tmp_path,
            owner="others",
        )
        assert result.status == "same_source"
        assert result.path == ".maigo/review/42/rubric.md"
        assert result.existing_topic == "Review rubric: A"

    def test_same_source_keeps_cross_repo_prefix(self, tmp_path: Path):
        target = tmp_path / ".maigo" / "review" / "airflow-42" / "rubric.md"
        target.parent.mkdir(parents=True)
        target.write_text("# Review rubric: A\n", encoding="utf-8")
        # 同號但 home repo 的 PR 目錄（`42`）不受跨 repo 的 `airflow-42` 影響
        other = tmp_path / ".maigo" / "review" / "42" / "rubric.md"
        other.parent.mkdir(parents=True)
        other.write_text("# Review rubric: Z\n", encoding="utf-8")
        result = ap.resolve_for_write(
            "review-rubric",
            "Review rubric: B",
            url="https://github.com/apache/airflow/pull/42",
            home_repo=_HOME_REPO,
            cwd=tmp_path,
            owner="others",
        )
        assert result.status == "same_source"
        assert result.path == ".maigo/review/airflow-42/rubric.md"
        assert result.existing_topic == "Review rubric: A"

    def test_summary_still_conflicts_when_h1_differs_with_url(self, tmp_path: Path):
        target = tmp_path / ".maigo" / "issue" / "42" / "summary.md"
        target.parent.mkdir(parents=True)
        target.write_text("# Summary: A\n", encoding="utf-8")
        result = ap.resolve_for_write(
            "summary", "Summary: B", url=_URL, home_repo=_HOME_REPO, cwd=tmp_path
        )
        assert result.status == "conflict"
        assert result.suggested_path == ".maigo/issue/42/summary-2.md"

    def test_plan_still_conflicts_when_h1_differs_with_url(self, tmp_path: Path):
        target = tmp_path / ".maigo" / "issue" / "42" / "plan.md"
        target.parent.mkdir(parents=True)
        target.write_text("# Plan: A\n", encoding="utf-8")
        result = ap.resolve_for_write(
            "plan", "Plan: B", url=_URL, home_repo=_HOME_REPO, cwd=tmp_path
        )
        assert result.status == "conflict"
        assert result.suggested_path == ".maigo/issue/42/plan-2.md"

    def test_nested_kind_without_url_still_conflicts(self, tmp_path: Path):
        _init_git_repo(tmp_path)
        subprocess.run(
            ["git", "checkout", "-q", "-b", "feat-x"], cwd=tmp_path, check=True
        )
        target = tmp_path / ".maigo" / "review" / "feat-x" / "rubric.md"
        target.parent.mkdir(parents=True)
        target.write_text("# Review rubric: A\n", encoding="utf-8")
        result = ap.resolve_for_write(
            "review-rubric", "Review rubric: B", cwd=tmp_path, owner="others"
        )
        assert result.status == "conflict"
        assert result.path is None

    def test_flat_fallback_when_only_flat_file_exists(self, tmp_path: Path):
        flat = tmp_path / ".maigo" / "review-rubric-42.md"
        flat.parent.mkdir(parents=True)
        flat.write_text("# some other topic\n", encoding="utf-8")
        result = ap.resolve_for_write(
            "review-rubric",
            "Review rubric: fix dag run stall",
            url=_URL,
            home_repo=_HOME_REPO,
            cwd=tmp_path,
            owner="others",
        )
        assert result.status == "new"
        assert result.path == ".maigo/review/42/rubric.md"
        assert result.flat_path == ".maigo/review-rubric-42.md"

    def test_flat_path_none_when_absent_for_nested_kind(self, tmp_path: Path):
        result = ap.resolve_for_write(
            "review-rubric",
            "Review rubric: fix dag run stall",
            url=_URL,
            home_repo=_HOME_REPO,
            cwd=tmp_path,
            owner="others",
        )
        assert result.flat_path is None

    def test_flat_path_always_none_for_plan_kind(self, tmp_path: Path):
        # plan 的 group 取決於 URL，不在 `_NESTED_LAYOUT`；分目錄前的扁平形
        # （`.maigo/plan-42.md`）由遷移腳本處理，不是這裡的讀取退路。
        result = ap.resolve_for_write(
            "plan",
            "Plan: fix dag run stall",
            url=_URL,
            home_repo=_HOME_REPO,
            cwd=tmp_path,
        )
        assert result.flat_path is None

    def test_new_when_existing_file_has_no_h1(self, tmp_path: Path):
        target = tmp_path / ".maigo" / "issue" / "42" / "plan.md"
        target.parent.mkdir(parents=True)
        target.write_text("no h1 here\njust text\n", encoding="utf-8")
        result = ap.resolve_for_write(
            "plan",
            "Plan: fix dag run stall",
            url=_URL,
            home_repo=_HOME_REPO,
            cwd=tmp_path,
        )
        assert result.status == "new"
        assert result.path == ".maigo/issue/42/plan.md"

    def test_same_topic_when_h1_matches(self, tmp_path: Path):
        target = tmp_path / ".maigo" / "issue" / "42" / "plan.md"
        target.parent.mkdir(parents=True)
        target.write_text("# Plan: fix dag run stall\n\nbody\n", encoding="utf-8")
        result = ap.resolve_for_write(
            "plan",
            "Plan: fix dag run stall",
            url=_URL,
            home_repo=_HOME_REPO,
            cwd=tmp_path,
        )
        assert result.status == "same_topic"
        assert result.path == ".maigo/issue/42/plan.md"
        assert result.existing_topic == "Plan: fix dag run stall"
        assert result.suggested_path is None

    def test_conflict_when_h1_differs(self, tmp_path: Path):
        target = tmp_path / ".maigo" / "issue" / "42" / "plan.md"
        target.parent.mkdir(parents=True)
        target.write_text("# Plan: something else\n", encoding="utf-8")
        result = ap.resolve_for_write(
            "plan",
            "Plan: fix dag run stall",
            url=_URL,
            home_repo=_HOME_REPO,
            cwd=tmp_path,
        )
        assert result.status == "conflict"
        assert result.path is None
        assert result.existing_topic == "Plan: something else"
        assert result.suggested_path == ".maigo/issue/42/plan-2.md"

    def test_conflict_suggests_next_attempt_when_attempt_2_taken_by_other_topic(
        self, tmp_path: Path
    ):
        # T1：-2 已被另一個主題占用 → 候選不能再指向 -2，要遞增到 -3。
        maigo_dir = tmp_path / ".maigo"
        maigo_dir.mkdir()
        plan_dir = maigo_dir / "issue" / "42"
        plan_dir.mkdir(parents=True)
        (plan_dir / "plan.md").write_text("# Plan: A\n", encoding="utf-8")
        (plan_dir / "plan-2.md").write_text("# Plan: B\n", encoding="utf-8")
        result = ap.resolve_for_write(
            "plan", "Plan: C", url=_URL, home_repo=_HOME_REPO, cwd=tmp_path
        )
        assert result.status == "conflict"
        assert result.path is None
        assert result.suggested_path == ".maigo/issue/42/plan-3.md"

    def test_conflict_suggests_attempt_2_when_it_already_has_same_topic(
        self, tmp_path: Path
    ):
        # T2：-2 的 H1 與 incoming 相同 → 候選就是 -2，status 仍是 conflict
        # （-1 檔屬於別的主題；同意閘門不因找到同主題檔而放寬）。
        maigo_dir = tmp_path / ".maigo"
        maigo_dir.mkdir()
        plan_dir = maigo_dir / "issue" / "42"
        plan_dir.mkdir(parents=True)
        (plan_dir / "plan.md").write_text("# Plan: A\n", encoding="utf-8")
        (plan_dir / "plan-2.md").write_text("# Plan: C\n", encoding="utf-8")
        result = ap.resolve_for_write(
            "plan", "Plan: C", url=_URL, home_repo=_HOME_REPO, cwd=tmp_path
        )
        assert result.status == "conflict"
        assert result.path is None
        assert result.suggested_path == ".maigo/issue/42/plan-2.md"

    def test_nested_conflict_suggests_next_attempt_when_attempt_2_taken(
        self, tmp_path: Path
    ):
        # T3：巢狀 kind 同樣遞增，且留在同一個分目錄裡（rubric-3.md，不是 42-3/）。
        _init_git_repo(tmp_path)
        subprocess.run(
            ["git", "checkout", "-q", "-b", "feat-x"], cwd=tmp_path, check=True
        )
        folder = tmp_path / ".maigo" / "review" / "feat-x"
        folder.mkdir(parents=True)
        (folder / "rubric.md").write_text("# Review rubric: A\n", encoding="utf-8")
        (folder / "rubric-2.md").write_text("# Review rubric: B\n", encoding="utf-8")
        result = ap.resolve_for_write(
            "review-rubric",
            "Review rubric: C",
            cwd=tmp_path,
            owner="others",
        )
        assert result.status == "conflict"
        assert result.suggested_path == ".maigo/review/feat-x/rubric-3.md"

    def test_conflict_suggests_first_free_attempt_not_highest_plus_one(
        self, tmp_path: Path
    ):
        # T4：-2 被占用、-3 空著、-4 被占用 → 取第一個空號 -3，不是最大號 + 1。
        maigo_dir = tmp_path / ".maigo"
        maigo_dir.mkdir()
        plan_dir = maigo_dir / "issue" / "42"
        plan_dir.mkdir(parents=True)
        (plan_dir / "plan.md").write_text("# Plan: A\n", encoding="utf-8")
        (plan_dir / "plan-2.md").write_text("# Plan: B\n", encoding="utf-8")
        (plan_dir / "plan-4.md").write_text("# Plan: D\n", encoding="utf-8")
        result = ap.resolve_for_write(
            "plan", "Plan: C", url=_URL, home_repo=_HOME_REPO, cwd=tmp_path
        )
        assert result.suggested_path == ".maigo/issue/42/plan-3.md"

    def test_conflict_suggests_past_two_consecutive_taken_attempts(
        self, tmp_path: Path
    ):
        # T7：-2、-3 都被其他主題占用 → 要連續跳過，取 -4（抓「只跳一次」的實作）。
        maigo_dir = tmp_path / ".maigo"
        maigo_dir.mkdir()
        plan_dir = maigo_dir / "issue" / "42"
        plan_dir.mkdir(parents=True)
        for name, topic in (("", "A"), ("-2", "B"), ("-3", "D")):
            (plan_dir / f"plan{name}.md").write_text(
                f"# Plan: {topic}\n", encoding="utf-8"
            )
        result = ap.resolve_for_write(
            "plan", "Plan: C", url=_URL, home_repo=_HOME_REPO, cwd=tmp_path
        )
        assert result.suggested_path == ".maigo/issue/42/plan-4.md"

    def test_conflict_suggestion_treats_attempt_without_h1_as_available(
        self, tmp_path: Path
    ):
        # T5：-2 存在但沒有 H1 → 與主路徑 status="new" 的判準一致，視為可用。
        maigo_dir = tmp_path / ".maigo"
        maigo_dir.mkdir()
        plan_dir = maigo_dir / "issue" / "42"
        plan_dir.mkdir(parents=True)
        (plan_dir / "plan.md").write_text("# Plan: A\n", encoding="utf-8")
        (plan_dir / "plan-2.md").write_text("no heading here\n", encoding="utf-8")
        result = ap.resolve_for_write(
            "plan", "Plan: C", url=_URL, home_repo=_HOME_REPO, cwd=tmp_path
        )
        assert result.status == "conflict"
        assert result.suggested_path == ".maigo/issue/42/plan-2.md"

    def test_legacy_exists_flag_when_old_fixed_name_present(self, tmp_path: Path):
        maigo_dir = tmp_path / ".maigo"
        maigo_dir.mkdir()
        (maigo_dir / "plan.md").write_text("# old plan\n", encoding="utf-8")
        result = ap.resolve_for_write(
            "plan",
            "Plan: fix dag run stall",
            url=_URL,
            home_repo=_HOME_REPO,
            cwd=tmp_path,
        )
        assert result.legacy_path == ".maigo/plan.md"

    def test_legacy_path_none_when_absent(self, tmp_path: Path):
        result = ap.resolve_for_write(
            "plan",
            "Plan: fix dag run stall",
            url=_URL,
            home_repo=_HOME_REPO,
            cwd=tmp_path,
        )
        assert result.legacy_path is None

    def test_permission_denied_target_raises_not_new(self, tmp_path: Path):
        # must-fix #1 repro：真實內容 → chmod 000 → 呼叫，必須拋錯，不能變成
        # 可覆寫的 "new"。
        target = tmp_path / ".maigo" / "issue" / "42" / "plan.md"
        target.parent.mkdir(parents=True)
        target.write_text("# Plan: something else\n", encoding="utf-8")
        target.chmod(0o000)
        try:
            with pytest.raises(PermissionError):
                ap.resolve_for_write(
                    "plan",
                    "Plan: fix dag run stall",
                    url=_URL,
                    home_repo=_HOME_REPO,
                    cwd=tmp_path,
                )
        finally:
            target.chmod(0o644)

    def test_path_traversal_kind_raises_value_error(self, tmp_path: Path):
        # must-fix #2 repro：帶 `../` 的 kind 必須拋錯，不能算出跳出 .maigo/
        # 的穿越路徑。
        with pytest.raises(ValueError):
            ap.resolve_for_write(
                "../../../../tmp/pwned",
                "whatever",
                url=_URL,
                home_repo=_HOME_REPO,
                cwd=tmp_path,
            )


# ---------------------------------------------------------------------------
# CLI (main()) — status/path 契約 ＋ exit 3
# ---------------------------------------------------------------------------


class TestCli:
    def test_new_prints_status_and_path_exit_0(self, tmp_path: Path, capsys):
        exit_code = ap.main(
            [
                "plan",
                "--topic",
                "Plan: fix dag run stall",
                "--url",
                _URL,
                "--repo",
                _HOME_REPO,
                "--cwd",
                str(tmp_path),
            ]
        )
        out = capsys.readouterr().out.splitlines()
        assert exit_code == 0
        assert out == ["status: new", "path: .maigo/issue/42/plan.md"]

    def test_cli_same_source_exits_0_and_prints_existing_topic(
        self, tmp_path: Path, capsys
    ):
        target = tmp_path / ".maigo" / "review" / "42" / "rubric.md"
        target.parent.mkdir(parents=True)
        target.write_text("# Review rubric: A\n", encoding="utf-8")
        exit_code = ap.main(
            [
                "review-rubric",
                "--topic",
                "Review rubric: B",
                "--url",
                "https://github.com/Lee-W/maigo/pull/42",
                "--repo",
                _HOME_REPO,
                "--cwd",
                str(tmp_path),
                "--owner",
                "others",
            ]
        )
        out = capsys.readouterr().out.splitlines()
        assert exit_code == 0
        assert out[:3] == [
            "status: same_source",
            "path: .maigo/review/42/rubric.md",
            "existing_topic: Review rubric: A",
        ]
        assert not any(line.startswith("suggest:") for line in out)

    def test_conflict_exits_3_and_omits_path(self, tmp_path: Path, capsys):
        target = tmp_path / ".maigo" / "issue" / "42" / "plan.md"
        target.parent.mkdir(parents=True)
        target.write_text("# Plan: something else\n", encoding="utf-8")
        exit_code = ap.main(
            [
                "plan",
                "--topic",
                "Plan: fix dag run stall",
                "--url",
                _URL,
                "--repo",
                _HOME_REPO,
                "--cwd",
                str(tmp_path),
            ]
        )
        out = capsys.readouterr().out.splitlines()
        assert exit_code == 3
        assert out == [
            "status: conflict",
            "conflict_owner: Plan: something else",
            "suggest: .maigo/issue/42/plan-2.md",
        ]
        assert not any(line.startswith("path:") for line in out)

    def test_conflict_suggest_line_skips_taken_attempt(self, tmp_path: Path, capsys):
        # T6：CLI 路徑也拿到遞增後的候選；status / exit 3 / 不印 path: 不變。
        maigo_dir = tmp_path / ".maigo"
        maigo_dir.mkdir()
        plan_dir = maigo_dir / "issue" / "42"
        plan_dir.mkdir(parents=True)
        (plan_dir / "plan.md").write_text("# Plan: A\n", encoding="utf-8")
        (plan_dir / "plan-2.md").write_text("# Plan: B\n", encoding="utf-8")
        exit_code = ap.main(
            [
                "plan",
                "--topic",
                "Plan: C",
                "--url",
                _URL,
                "--repo",
                _HOME_REPO,
                "--cwd",
                str(tmp_path),
            ]
        )
        out = capsys.readouterr().out.splitlines()
        assert exit_code == 3
        assert "suggest: .maigo/issue/42/plan-3.md" in out
        assert out[0] == "status: conflict"
        assert not any(line.startswith("path:") for line in out)

    def test_legacy_exists_line_appended(self, tmp_path: Path, capsys):
        maigo_dir = tmp_path / ".maigo"
        maigo_dir.mkdir()
        (maigo_dir / "plan.md").write_text("# old plan\n", encoding="utf-8")
        exit_code = ap.main(
            [
                "plan",
                "--topic",
                "Plan: fix dag run stall",
                "--url",
                _URL,
                "--repo",
                _HOME_REPO,
                "--cwd",
                str(tmp_path),
            ]
        )
        out = capsys.readouterr().out.splitlines()
        assert exit_code == 0
        assert out == [
            "status: new",
            "path: .maigo/issue/42/plan.md",
            "legacy_exists: .maigo/plan.md",
        ]

    def test_flat_exists_line_appended_for_nested_kind(self, tmp_path: Path, capsys):
        maigo_dir = tmp_path / ".maigo"
        maigo_dir.mkdir()
        (maigo_dir / "review-rubric-42.md").write_text(
            "# old rubric\n", encoding="utf-8"
        )
        exit_code = ap.main(
            [
                "review-rubric",
                "--topic",
                "Review rubric: fix dag run stall",
                "--url",
                _URL,
                "--repo",
                _HOME_REPO,
                "--owner",
                "others",
                "--cwd",
                str(tmp_path),
            ]
        )
        out = capsys.readouterr().out.splitlines()
        assert exit_code == 0
        assert out == [
            "status: new",
            "path: .maigo/review/42/rubric.md",
            "flat_exists: .maigo/review-rubric-42.md",
        ]

    def test_missing_owner_with_url_exits_2_and_points_to_pr_owner(
        self, tmp_path: Path, capsys
    ):
        with pytest.raises(SystemExit) as exc:
            ap.main(
                [
                    "review",
                    "--topic",
                    "Review: X",
                    "--url",
                    _URL,
                    "--repo",
                    _HOME_REPO,
                    "--cwd",
                    str(tmp_path),
                ]
            )
        assert exc.value.code == 2
        assert "pr_owner.py" in capsys.readouterr().err

    def test_owner_on_non_split_kind_exits_2(self, tmp_path: Path):
        with pytest.raises(SystemExit) as exc:
            ap.main(["plan", "--topic", "P", "--owner", "mine", "--cwd", str(tmp_path)])
        assert exc.value.code == 2

    @pytest.mark.parametrize(
        "owner, expected",
        [("mine", ".maigo/pr/7/review.md"), ("others", ".maigo/review/7/review.md")],
    )
    def test_owner_selects_group(self, tmp_path: Path, capsys, owner, expected):
        exit_code = ap.main(
            [
                "review",
                "--topic",
                "T",
                "--url",
                "https://github.com/o/r/pull/7",
                "--repo",
                "o/r",
                "--owner",
                owner,
                "--cwd",
                str(tmp_path),
            ]
        )
        assert exit_code == 0
        assert capsys.readouterr().out.splitlines()[1] == f"path: {expected}"

    def test_other_group_exists_line_appended(self, tmp_path: Path, capsys):
        other = tmp_path / ".maigo" / "review" / "7" / "review.md"
        other.parent.mkdir(parents=True)
        other.write_text("# Review: old\n", encoding="utf-8")
        exit_code = ap.main(
            [
                "review",
                "--topic",
                "Review: new",
                "--url",
                "https://github.com/o/r/pull/7",
                "--repo",
                "o/r",
                "--owner",
                "mine",
                "--cwd",
                str(tmp_path),
            ]
        )
        assert exit_code == 0
        assert capsys.readouterr().out.splitlines() == [
            "status: new",
            "path: .maigo/pr/7/review.md",
            "other_group_exists: .maigo/review/7/review.md",
        ]


class TestOwnerResolution:
    _PR = "https://github.com/o/r/pull/7"

    def test_url_without_owner_raises_for_split_kind(self, tmp_path: Path):
        with pytest.raises(ValueError, match="owner"):
            ap.resolve_for_write(
                "review", "T", url=self._PR, home_repo="o/r", cwd=tmp_path
            )

    def test_no_url_defaults_to_mine(self, tmp_path: Path):
        _init_git_repo(tmp_path)
        subprocess.run(
            ["git", "checkout", "-q", "-b", "feat-x"], cwd=tmp_path, check=True
        )
        result = ap.resolve_for_write("review", "T", cwd=tmp_path)
        assert result.path == ".maigo/pr/feat-x/review.md"

    def test_other_group_path_set_only_when_other_group_has_file(self, tmp_path: Path):
        kwargs = dict(url=self._PR, home_repo="o/r", cwd=tmp_path)
        assert (
            ap.resolve_for_write("review", "T", owner="mine", **kwargs).other_group_path
            is None
        )
        other = tmp_path / ".maigo" / "review" / "7" / "review.md"
        other.parent.mkdir(parents=True)
        other.write_text("# T\n", encoding="utf-8")
        result = ap.resolve_for_write("review", "T", owner="mine", **kwargs)
        assert result.other_group_path == ".maigo/review/7/review.md"
        assert result.path == ".maigo/pr/7/review.md"

    def test_conflict_suggestion_stays_in_owner_group(self, tmp_path: Path):
        _init_git_repo(tmp_path)
        subprocess.run(
            ["git", "checkout", "-q", "-b", "feat-x"], cwd=tmp_path, check=True
        )
        target = tmp_path / ".maigo" / "pr" / "feat-x" / "reply-draft.md"
        target.parent.mkdir(parents=True)
        target.write_text("# Reply drafts: A\n", encoding="utf-8")
        result = ap.resolve_for_write(
            "reply-draft",
            "Reply drafts: B",
            cwd=tmp_path,
            owner="mine",
        )
        assert result.status == "conflict"
        assert result.suggested_path == ".maigo/pr/feat-x/reply-draft-2.md"
