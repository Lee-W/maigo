"""Tests for hooks.teammate_quality_check."""

from __future__ import annotations

import io
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import hooks.teammate_quality_check as tqc
import pytest

from tests.conftest import run_hook_main

CHECKLIST = (
    "## Checklist\n"
    + "\n".join(
        f"- [x] {item}"
        for item in (
            "acceptance match",
            "evidence per function",
            "edge case coverage",
            "convention conformance",
            "no unsafe pattern",
            "no unexplained magic",
            "no TODO evasion",
            "no defensive bloat",
            "no completeness theatre",
        )
    )
    + "\n"
)
MEMORY = "## Loaded memory entries\n（無相關 entry）\n"


@pytest.fixture(autouse=True)
def _redirect_soyo_log_base(monkeypatch: pytest.MonkeyPatch, tmp_path):
    """
    Redirect tqc._RETRY_LOG_BASE to tmp_path for every test in this module.

    Prevents the real .maigo/ from being polluted and makes tests
    deterministic regardless of prior runs.
    """
    monkeypatch.setattr(tqc, "_RETRY_LOG_BASE", tmp_path)


# ---------------------------------------------------------------------------
# check_raana
# ---------------------------------------------------------------------------


class TestCheckRaana:
    def test_with_memory_header_approves(self, capsys: pytest.CaptureFixture):
        with pytest.raises(SystemExit):
            tqc.check_raana("## Loaded memory entries\n（無相關 entry）\n")
        result = json.loads(capsys.readouterr().out.strip())
        assert result.get("decision") is None

    def test_missing_memory_header_blocks(self, capsys: pytest.CaptureFixture):
        with pytest.raises(SystemExit):
            tqc.check_raana("some exploration notes without header\n")
        result = json.loads(capsys.readouterr().out.strip())
        assert result["decision"] == "block"
        assert "Loaded memory entries" in result["reason"]


# ---------------------------------------------------------------------------
# check_tomori
# ---------------------------------------------------------------------------


class TestCheckTomori:
    def test_no_plan_path_blocks(self, capsys: pytest.CaptureFixture):
        with pytest.raises(SystemExit):
            tqc.check_tomori("no plan mentioned here\n## Goal\n## Steps\n")
        result = json.loads(capsys.readouterr().out.strip())
        assert result["decision"] == "block"

    @pytest.mark.parametrize(
        "path",
        [
            pytest.param(".maigo/pr/42/plan.md", id="pr"),
            pytest.param(".maigo/issue/42/plan-2.md", id="issue"),
            pytest.param(".maigo/topic/some-topic/plan.md", id="topic"),
        ],
    )
    def test_tomori_nested_plan_paths_are_accepted(
        self,
        path: str,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture,
    ):
        monkeypatch.chdir(tmp_path)
        out = f"## Loaded memory entries\n（無相關 entry）\n{path}\n## Goal\n## Steps\n"
        with pytest.raises(SystemExit):
            tqc.check_tomori(out)
        result = json.loads(capsys.readouterr().out.strip())
        assert result.get("decision") is None

    def test_tomori_block_message_names_nested_plan_shapes(
        self, capsys: pytest.CaptureFixture
    ):
        out = "## Loaded memory entries\n（無相關 entry）\nno path here\n## Goal\n"
        with pytest.raises(SystemExit):
            tqc.check_tomori(out)
        result = json.loads(capsys.readouterr().out.strip())
        assert result["decision"] == "block"
        for shape in (
            ".maigo/pr/<id>/plan.md",
            ".maigo/issue/<id>/plan.md",
            ".maigo/topic/<slug>/plan.md",
        ):
            assert shape in result["reason"]

    def test_plan_path_but_no_heading_blocks(self, capsys: pytest.CaptureFixture):
        with pytest.raises(SystemExit):
            tqc.check_tomori(".maigo/plan.md was written\n")
        result = json.loads(capsys.readouterr().out.strip())
        assert result["decision"] == "block"

    def test_path_and_heading_approves(self, capsys: pytest.CaptureFixture):
        with pytest.raises(SystemExit):
            tqc.check_tomori(
                "## Loaded memory entries\n（無相關 entry）\n.maigo/plan.md\n## Goal\n## Steps\n"
            )
        result = json.loads(capsys.readouterr().out.strip())
        assert result.get("decision") is None

    def test_chinese_headings_approves(self, capsys: pytest.CaptureFixture):
        with pytest.raises(SystemExit):
            tqc.check_tomori(
                "## Loaded memory entries\n（無相關 entry）\n.maigo/plan.md\n## 目標\n## 步驟\n"
            )
        result = json.loads(capsys.readouterr().out.strip())
        assert result.get("decision") is None

    def test_missing_memory_header_blocks(self, capsys: pytest.CaptureFixture):
        with pytest.raises(SystemExit):
            tqc.check_tomori(".maigo/plan.md\n## Goal\n## Steps\n")
        result = json.loads(capsys.readouterr().out.strip())
        assert result["decision"] == "block"
        assert "Loaded memory entries" in result["reason"]

    def test_pr_draft_mode_approves(self, capsys: pytest.CaptureFixture):
        # describe-pr 模式：有 PR title + description 兩塊就過，不要求 plan.md
        with pytest.raises(SystemExit):
            tqc.check_tomori(
                "## Loaded memory entries\n（無相關 entry）\n"
                "## Suggested PR title\nReject empty emails at signup\n"
                "## Suggested PR description\n## Summary\n...\n"
            )
        result = json.loads(capsys.readouterr().out.strip())
        assert result.get("decision") is None
        assert "PR 草稿" in result["reason"]

    def test_pr_draft_missing_description_blocks(self, capsys: pytest.CaptureFixture):
        with pytest.raises(SystemExit):
            tqc.check_tomori(
                "## Loaded memory entries\n（無相關 entry）\n"
                "## Suggested PR title\nReject empty emails at signup\n"
            )
        result = json.loads(capsys.readouterr().out.strip())
        assert result["decision"] == "block"
        assert "Suggested PR description" in result["reason"]

    def test_pr_draft_missing_memory_header_blocks(self, capsys: pytest.CaptureFixture):
        with pytest.raises(SystemExit):
            tqc.check_tomori(
                "## Suggested PR title\nx\n## Suggested PR description\n## Summary\ny\n"
            )
        result = json.loads(capsys.readouterr().out.strip())
        assert result["decision"] == "block"
        assert "Loaded memory entries" in result["reason"]

    def test_triage_rubric_with_category_approves(self, capsys: pytest.CaptureFixture):
        with pytest.raises(SystemExit):
            tqc.check_tomori(
                "## Loaded memory entries\n（無相關 entry）\n"
                "## Triage rubric\n"
                ".maigo/triage-rubric.md\n"
                "## Category\nbug\n"
            )
        result = json.loads(capsys.readouterr().out.strip())
        assert result.get("decision") is None

    def test_triage_path_but_no_category_heading_blocks(
        self, capsys: pytest.CaptureFixture
    ):
        with pytest.raises(SystemExit):
            tqc.check_tomori(
                "## Loaded memory entries\n（無相關 entry）\n"
                ".maigo/triage-rubric.md\n"  # path mentioned, no structural heading
            )
        result = json.loads(capsys.readouterr().out.strip())
        assert result["decision"] == "block"
        assert "結構" in result["reason"]

    def test_review_rubric_with_rubric_heading_approves(
        self, capsys: pytest.CaptureFixture
    ):
        with pytest.raises(SystemExit):
            tqc.check_tomori(
                "## Loaded memory entries\n（無相關 entry）\n.maigo/review-rubric-71380.md\n## Rubric\n"
            )
        result = json.loads(capsys.readouterr().out.strip())
        assert result.get("decision") is None

    def test_nested_review_rubric_path_approves(self, capsys: pytest.CaptureFixture):
        with pytest.raises(SystemExit):
            tqc.check_tomori(
                "## Loaded memory entries\n（無相關 entry）\n.maigo/review/58543/rubric.md\n## Rubric\n"
            )
        result = json.loads(capsys.readouterr().out.strip())
        assert result.get("decision") is None

    def test_pr_group_review_rubric_path_approves(self, capsys: pytest.CaptureFixture):
        with pytest.raises(SystemExit):
            tqc.check_tomori(
                "## Loaded memory entries\n（無相關 entry）\n.maigo/pr/42/rubric.md\n## Rubric\n"
            )
        result = json.loads(capsys.readouterr().out.strip())
        assert result.get("decision") is None

    def test_nested_triage_rubric_path_approves(self, capsys: pytest.CaptureFixture):
        with pytest.raises(SystemExit):
            tqc.check_tomori(
                "## Loaded memory entries\n（無相關 entry）\n.maigo/issue/12/rubric-2.md\n## Category\nbug\n"
            )
        result = json.loads(capsys.readouterr().out.strip())
        assert result.get("decision") is None

    def test_review_report_path_alone_blocks(self, capsys: pytest.CaptureFixture):
        """`review`（報告，非 rubric）不是燈 (Tomori) 追蹤的 kind——只提它必須擋。"""
        with pytest.raises(SystemExit):
            tqc.check_tomori(
                "## Loaded memory entries\n（無相關 entry）\n.maigo/review/58543/review.md\n## Rubric\n"
            )
        result = json.loads(capsys.readouterr().out.strip())
        assert result["decision"] == "block"


# ---------------------------------------------------------------------------
# check_tomori — plan 驗收條件的字面 grep 判準（教訓家族「字面 grep 當判準」）
# ---------------------------------------------------------------------------


class TestTomoriPlanCriteria:
    OUT = "## Loaded memory entries\n（無相關 entry）\n.maigo/plan-x.md\n## Steps\n"

    @staticmethod
    def _write_plan(tmp_path, body: str) -> None:
        plan_dir = tmp_path / ".maigo"
        plan_dir.mkdir(exist_ok=True)
        (plan_dir / "plan-x.md").write_text(body, encoding="utf-8")

    def test_literal_grep_criterion_in_plan_blocks(
        self, tmp_path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
    ):
        self._write_plan(
            tmp_path, "## Acceptance\n- [ ] `grep -c old_field .` 必須回 0\n"
        )
        monkeypatch.chdir(tmp_path)
        with pytest.raises(SystemExit):
            tqc.check_tomori(self.OUT)
        result = json.loads(capsys.readouterr().out.strip())
        assert result["decision"] == "block"
        assert "字面 grep 當判準" in result["reason"]

    def test_scoped_grep_criterion_in_plan_approves(
        self, tmp_path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
    ):
        self._write_plan(
            tmp_path,
            "## Acceptance\n- [ ] `git diff` 的新增行中 `grep -c old_field` 為 0\n",
        )
        monkeypatch.chdir(tmp_path)
        with pytest.raises(SystemExit):
            tqc.check_tomori(self.OUT)
        result = json.loads(capsys.readouterr().out.strip())
        assert result.get("decision") is None

    def test_bare_git_diff_grep_criterion_in_plan_blocks(
        self, tmp_path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
    ):
        self._write_plan(
            tmp_path, "## Acceptance\n- [ ] `git diff | grep -c old_field` 為 0\n"
        )
        monkeypatch.chdir(tmp_path)
        with pytest.raises(SystemExit):
            tqc.check_tomori(self.OUT)
        result = json.loads(capsys.readouterr().out.strip())
        assert result["decision"] == "block"
        assert "字面 grep 當判準" in result["reason"]

    def test_missing_plan_file_fails_open(
        self, tmp_path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
    ):
        monkeypatch.chdir(tmp_path)
        with pytest.raises(SystemExit):
            tqc.check_tomori(self.OUT)
        result = json.loads(capsys.readouterr().out.strip())
        assert result.get("decision") is None

    def test_literal_grep_criterion_in_nested_rubric_blocks(
        self, tmp_path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
    ):
        rubric_dir = tmp_path / ".maigo" / "review" / "58543"
        rubric_dir.mkdir(parents=True)
        (rubric_dir / "rubric.md").write_text(
            "## Acceptance\n- [ ] `grep -c old_field .` 必須回 0\n", encoding="utf-8"
        )
        monkeypatch.chdir(tmp_path)
        out = "## Loaded memory entries\n（無相關 entry）\n.maigo/review/58543/rubric.md\n## Rubric\n"
        with pytest.raises(SystemExit):
            tqc.check_tomori(out)
        result = json.loads(capsys.readouterr().out.strip())
        assert result["decision"] == "block"
        assert "字面 grep 當判準" in result["reason"]


# ---------------------------------------------------------------------------
# _TOMORI_ARTIFACT_RE — accepts both the old fixed filenames and the new
# identifier-suffixed ones (`.maigo/plan-maigo-artifact-collision.md` Step 11)
# ---------------------------------------------------------------------------


class TestTomoriArtifactRegex:
    @pytest.mark.parametrize(
        "text",
        [
            pytest.param(".maigo/plan.md", id="old-plan"),
            pytest.param(".maigo/review-rubric.md", id="old-review-rubric"),
            pytest.param(".maigo/triage-rubric.md", id="old-triage-rubric"),
            pytest.param(".maigo/plan-fix-dag-run-stall.md", id="new-plan"),
            pytest.param(".maigo/review-rubric-71380.md", id="new-review-rubric"),
            pytest.param(
                ".maigo/triage-rubric-airflow-9201.md", id="new-triage-rubric"
            ),
            pytest.param(".maigo/review/58543/rubric.md", id="nested-review-rubric"),
            pytest.param(".maigo/pr/42/rubric.md", id="pr-group-review-rubric"),
            pytest.param(".maigo/issue/12/rubric-2.md", id="nested-triage-rubric"),
        ],
    )
    def test_matches_old_and_new_forms(self, text: str):
        assert tqc._TOMORI_ARTIFACT_RE.search(text)

    @pytest.mark.parametrize(
        "text",
        [
            pytest.param(".maigo/plan-.md", id="empty-identifier"),
            pytest.param(".maigo/plan--x.md", id="hyphen-leading-identifier"),
        ],
    )
    def test_rejects_malformed_identifier(self, text: str):
        assert tqc._TOMORI_ARTIFACT_RE.search(text) is None


# ---------------------------------------------------------------------------
# check_soyo
# ---------------------------------------------------------------------------


class TestCheckSoyo:
    def _run(self, text: str, capsys: pytest.CaptureFixture):
        with pytest.raises(SystemExit):
            tqc.check_soyo(text)
        return json.loads(capsys.readouterr().out.strip())

    def test_no_verdict_blocks(self, capsys):
        result = self._run("Some review without verdict\n[x] item done\n", capsys)
        assert result["decision"] == "block"

    def test_verdict_but_no_checklist_blocks(self, capsys):
        result = self._run("APPROVED but no checklist items", capsys)
        assert result["decision"] == "block"

    def test_needs_changes_without_must_fix_blocks(self, capsys):
        result = self._run("NEEDS_CHANGES\n[x] checked\n[ ] not done\n", capsys)
        assert result["decision"] == "block"

    def test_approved_with_checklist_approves(self, capsys):
        result = self._run(
            "## Loaded memory entries\n（無相關 entry）\nAPPROVED\n" + CHECKLIST,
            capsys,
        )
        assert result.get("decision") is None

    def test_blocked_with_checklist_and_must_fix_approves(self, capsys):
        result = self._run(
            "## Loaded memory entries\n（無相關 entry）\nBLOCKED\n"
            + CHECKLIST
            + "must-fix: broken import\n",
            capsys,
        )
        assert result.get("decision") is None

    def test_missing_memory_header_blocks(self, capsys):
        result = self._run("APPROVED\n[x] all good\n[x] verified\n", capsys)
        assert result["decision"] == "block"
        assert "Loaded memory entries" in result["reason"]

    def test_blocked_with_checklist_without_must_fix_blocks(self, capsys):
        result = self._run("BLOCKED\n[x] done\n[ ] pending\n", capsys)
        assert result["decision"] == "block"

    @pytest.mark.parametrize(
        ("mode", "required"),
        [
            pytest.param("full", set(range(1, 10)), id="full"),
            pytest.param("quick", {1, 4, 5, 7}, id="quick"),
            pytest.param("design-preview", {1, 4}, id="design-preview"),
            pytest.param("compliance-only", {4, 5, 6, 7, 8}, id="compliance-only"),
            pytest.param("test-only", {1, 2, 3, 4, 6}, id="test-only"),
            pytest.param("triage", {1, 5, 6, 7, 8, 9}, id="triage"),
        ],
    )
    @pytest.mark.parametrize(
        "skip_required", [False, True], ids=["valid", "missing-required"]
    )
    def test_mode_checklists(self, mode, required, skip_required, capsys):
        rows = CHECKLIST.splitlines()
        for index in range(1, 10):
            if index not in required or (skip_required and index == min(required)):
                rows[index] = (
                    rows[index].replace("[x]", "[—]") + f" — skipped by mode={mode}"
                )
        verdict = "READY" if mode == "triage" else "APPROVED"
        result = self._run(
            MEMORY + f"## Verdict\n{verdict}\n" + "\n".join(rows), capsys
        )
        assert result.get("decision") == ("block" if skip_required else None)

    @pytest.mark.parametrize(
        "reason",
        [
            pytest.param("", id="missing-reason"),
            pytest.param(" — skipped by mode=unknown", id="unknown-mode"),
            pytest.param(" — skipped by mode=design-preview", id="mixed-modes"),
        ],
    )
    def test_skip_reasons_must_agree(self, reason, capsys):
        rows = CHECKLIST.splitlines()
        rows[2] = rows[2].replace("[x]", "[—]") + " — skipped by mode=quick"
        rows[3] = rows[3].replace("[x]", "[—]") + reason
        result = self._run(MEMORY + "## Verdict\nAPPROVED\n" + "\n".join(rows), capsys)
        assert result["decision"] == "block"

    def test_prose_verdict_does_not_override_final_verdict(self, capsys):
        result = self._run(
            MEMORY + "Previous report: BLOCKED\n## Verdict\nAPPROVED\n" + CHECKLIST,
            capsys,
        )
        assert result.get("decision") is None
        assert "(verdict=APPROVED)" in result["reason"]


# ---------------------------------------------------------------------------
# Soyo retry count (must-fix persistence)


def test_must_fix_log_lands_under_internal_log_from_subdir_cwd(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
):
    subprocess.run(["git", "init"], cwd=tmp_path, capture_output=True, check=True)
    sub = tmp_path / "scripts"
    sub.mkdir()
    monkeypatch.setattr(tqc, "_RETRY_LOG_BASE", None)
    monkeypatch.chdir(sub)

    with pytest.raises(SystemExit):
        tqc.check_soyo(TestSoyoRetryCount._BLOCKED_OUTPUT)

    log = tmp_path / ".maigo" / "_internal" / "log" / "soyo-must-fix.jsonl"
    assert log.is_file()
    assert not (tmp_path / ".maigo" / ".maigo").exists()
    assert not (sub / ".maigo").exists()


# ---------------------------------------------------------------------------


class TestSoyoRetryCount:
    """
    Tests for _extract_soyo_must_fix_keys, _soyo_log_path, _soyo_record_and_count,
    and the retry-count logic inside check_soyo.
    """

    _BLOCKED_OUTPUT = (
        "## Loaded memory entries\n（無相關 entry）\n"
        "BLOCKED\n" + CHECKLIST + "## Must-fix\n- `hooks/foo.py:10` — broken import\n"
    )

    def test_extract_must_fix_keys_with_file_ref(self):
        out = "## Must-fix\n- `hooks/foo.py` — something wrong\n"
        keys = tqc._extract_soyo_must_fix_keys(out)
        assert keys == {"hooks/foo.py"}

    def test_extract_must_fix_keys_strips_line_number(self):
        out = "## Must-fix\n- `foo.py:42` — broken import\n"
        keys = tqc._extract_soyo_must_fix_keys(out)
        assert keys == {"foo.py"}

    @pytest.mark.parametrize(
        "marker",
        [
            pytest.param("-", id="legacy-bullet"),
            pytest.param("*", id="legacy-star"),
            pytest.param("1.", id="legacy-number"),
            pytest.param("#1", id="agent-number"),
            pytest.param("#2", id="second-agent-number"),
            pytest.param("### #1", id="numbered-subheading"),
        ],
    )
    def test_numbered_findings_keep_file_keys(self, marker):
        out = f"## Must-fix\n{marker} `src/app.py:10` — broken import\n"
        assert tqc._extract_soyo_must_fix_keys(out) == {"src/app.py"}

    @pytest.mark.parametrize(
        "marker",
        [
            pytest.param("-", id="legacy-bullet"),
            pytest.param("1.", id="legacy-number"),
            pytest.param("#1", id="agent-number"),
            pytest.param("### #1", id="numbered-subheading"),
        ],
    )
    def test_numbered_findings_reach_retry_limit(self, marker, tmp_path, capsys):
        out = (
            MEMORY
            + "## Verdict\nNEEDS_CHANGES\n"
            + CHECKLIST
            + f"## Must-fix\n{marker} `src/app.py:10` — broken import\n"
        )
        scope = tqc.RetryScope("run", "review")
        results = []
        for _ in range(2):
            with pytest.raises(SystemExit):
                tqc.check_soyo(out, retry_scope=scope)
            results.append(json.loads(capsys.readouterr().out))
        assert [result.get("decision") for result in results] == [None, "block"]
        assert "RETRY LIMIT" in results[1]["reason"]
        assert tqc.PREMISE_CHECK_HINT in results[1]["reason"]
        entries = [
            json.loads(line)
            for line in (tmp_path / "soyo-must-fix.jsonl").read_text().splitlines()
        ]
        assert [entry["must_fix_keys"] for entry in entries] == [
            ["src/app.py"],
            ["src/app.py"],
        ]

    @pytest.mark.parametrize("verdict", ["NEEDS_CHANGES", "BLOCKED"])
    @pytest.mark.parametrize(
        "must_fix",
        [
            pytest.param("## Must-fix\n", id="empty-section"),
            pytest.param("## Must-fix\n（無）\n", id="none-chinese"),
            pytest.param("## Must-fix\n- 無 must-fix\n", id="no-finding-bullet"),
            pytest.param("## Must-fix\nNone\n", id="none-english"),
            pytest.param("無 mustfix。\n", id="no-section"),
        ],
    )
    def test_pending_evidence_does_not_reset_retry_streak(
        self, verdict, must_fix, tmp_path, capsys
    ):
        scope = tqc.RetryScope("run", "review")
        log = tmp_path / "soyo-must-fix.jsonl"
        tqc._soyo_record_and_count(log, {"src/app.py"}, scope)
        before = log.read_bytes()
        out = (
            MEMORY
            + f"## Verdict\n{verdict}\n"
            + CHECKLIST
            + must_fix
            + "## Evidence pending\n- test output 待補\n"
        )
        with pytest.raises(SystemExit):
            tqc.check_soyo(out, retry_scope=scope)
        assert json.loads(capsys.readouterr().out).get("decision") is None
        assert log.read_bytes() == before
        assert tqc._soyo_record_and_count(log, {"src/app.py"}, scope) == {
            "src/app.py": 2
        }

    @pytest.mark.parametrize(
        "finding",
        [
            pytest.param("fix the missing import in src/app.py", id="plain-prose"),
            pytest.param("#1", id="empty-numbered-finding"),
        ],
    )
    def test_unparsed_must_fix_blocks_without_recording_success(
        self, finding, tmp_path, capsys
    ):
        out = MEMORY + "NEEDS_CHANGES\n" + CHECKLIST + f"## Must-fix\n{finding}\n"
        with pytest.raises(SystemExit):
            tqc.check_soyo(out, retry_scope=tqc.RetryScope("run", "review"))
        result = json.loads(capsys.readouterr().out)
        assert result["decision"] == "block"
        assert "Must-fix" in result["reason"]
        assert not (tmp_path / "soyo-must-fix.jsonl").exists()

    @pytest.mark.parametrize("verdict", ["READY", "NEEDS_INFO", "DUP", "CLOSE"])
    def test_triage_never_records_reviewer_retry(self, verdict, tmp_path, capsys):
        out = (
            MEMORY
            + verdict
            + "\n"
            + CHECKLIST
            + "## Must-fix\n#1 `src/app.py:10` — broken import\n"
        )
        results = []
        for _ in range(2):
            with pytest.raises(SystemExit):
                tqc.check_soyo(out, retry_scope=tqc.RetryScope("run", "triage"))
            results.append(json.loads(capsys.readouterr().out))
        assert [result.get("decision") for result in results] == [None, None]
        assert not (tmp_path / "soyo-must-fix.jsonl").exists()

    def test_extract_must_fix_keys_fallback_no_file(self):
        out = "## Must-fix\n- must-fix: rename var X to Y\n"
        keys = tqc._extract_soyo_must_fix_keys(out)
        assert len(keys) == 1
        key = next(iter(keys))
        assert key != ""

    def test_extract_must_fix_keys_empty_returns_empty_set(self):
        assert tqc._extract_soyo_must_fix_keys("") == set()
        assert tqc._extract_soyo_must_fix_keys("APPROVED\n[x] ok\n") == set()

    def test_blocked_first_round_no_warning(
        self,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture,
        tmp_path,
    ):
        monkeypatch.setattr(tqc, "_RETRY_LOG_BASE", tmp_path)
        monkeypatch.chdir(tmp_path)
        with pytest.raises(SystemExit):
            tqc.check_soyo(self._BLOCKED_OUTPUT)
        result = json.loads(capsys.readouterr().out.strip())
        assert result.get("decision") is None
        # log file should exist with 1 line
        log_file = tmp_path / "soyo-must-fix.jsonl"
        assert log_file.is_file()
        lines = [line for line in log_file.read_text().splitlines() if line.strip()]
        assert len(lines) == 1

    def test_legacy_history_does_not_trigger_retry_warning(
        self,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture,
        tmp_path,
    ):
        monkeypatch.setattr(tqc, "_RETRY_LOG_BASE", tmp_path)
        monkeypatch.chdir(tmp_path)
        # Pre-write one log entry with the same key
        log_dir = tmp_path
        log_dir.mkdir(parents=True, exist_ok=True)
        log_file = log_dir / "soyo-must-fix.jsonl"
        import json as _json

        log_file.write_text(
            _json.dumps(
                {"ts": "2026-01-01T00:00:00Z", "must_fix_keys": ["hooks/foo.py"]}
            )
            + "\n"
        )
        with pytest.raises(SystemExit):
            tqc.check_soyo(self._BLOCKED_OUTPUT)
        result = json.loads(capsys.readouterr().out.strip())
        assert result.get("decision") is None
        assert "RETRY LIMIT" not in result["reason"]

    def test_approved_records_empty_keys_to_reset_streak(
        self,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture,
        tmp_path,
    ):
        monkeypatch.setattr(tqc, "_RETRY_LOG_BASE", tmp_path)
        monkeypatch.chdir(tmp_path)
        approved_output = (
            "## Loaded memory entries\n（無相關 entry）\nAPPROVED\n" + CHECKLIST
        )
        with pytest.raises(SystemExit):
            tqc.check_soyo(approved_output)
        result = json.loads(capsys.readouterr().out.strip())
        assert result.get("decision") is None
        # An approved result ends the previous failure streak.
        log_file = tmp_path / "soyo-must-fix.jsonl"
        assert json.loads(log_file.read_text())["must_fix_keys"] == []

    def test_corrupted_log_line_does_not_crash(
        self,
        monkeypatch: pytest.MonkeyPatch,
        tmp_path,
    ):
        monkeypatch.setattr(tqc, "_RETRY_LOG_BASE", tmp_path)
        import json as _json

        log_file = tmp_path / "soyo-must-fix.jsonl"
        # Write one corrupted line + one good line
        log_file.write_text(
            "{bad json\n"
            + _json.dumps({"ts": "2026-01-01T00:00:00Z", "must_fix_keys": ["foo.py"]})
            + "\n"
        )
        counts = tqc._soyo_record_and_count(log_file, {"foo.py"})
        # Historical entries have no task identity.
        assert counts["foo.py"] == 1


# No real event exists for the Dropped candidates section: it is new in 🟡 Soyo's
# report. These samples follow the shape in skills/strict-review/references/
# output-format.md, so the tests below pin the compatibility handling (the section
# is neither must-fix nor evidence), not a recorded mistake.
# The checklist rows are neutral on purpose: the real rows contain the word
# "evidence", which would satisfy the "listed must-fix or evidence" search by
# itself and hide whether the Dropped section is being excluded.
_NEUTRAL_CHECKLIST = (
    "## Checklist\n" + "\n".join(f"- [x] item {i}" for i in range(1, 10)) + "\n"
)
_DROPPED_WITH_KEYWORDS = (
    "## Dropped candidates\n"
    "- `other.py:88` — suspected a must-fix empty-string bypass — does not hold: "
    "`parse()` rejects it at `other.py:80` (read the code); no evidence needed\n"
)


class TestSoyoDroppedCandidates:
    def _logged_keys(self, tmp_path) -> list[list[str]]:
        log = tmp_path / "soyo-must-fix.jsonl"
        return [
            json.loads(line)["must_fix_keys"] for line in log.read_text().splitlines()
        ]

    def _run(self, out: str, capsys: pytest.CaptureFixture) -> dict:
        with pytest.raises(SystemExit):
            tqc.check_soyo(out)
        return json.loads(capsys.readouterr().out.strip())

    def test_keys_come_only_from_must_fix_section(self, tmp_path, capsys):
        out = (
            MEMORY
            + "## Verdict\nNEEDS_CHANGES\n"
            + _NEUTRAL_CHECKLIST
            + "## Must-fix\n- `src/app.py:10` — broken import\n"
            + _DROPPED_WITH_KEYWORDS
            + "## What's good\n- tests\n"
        )
        assert self._run(out, capsys).get("decision") is None
        assert self._logged_keys(tmp_path) == [["src/app.py"]]

    def test_fallback_does_not_turn_dropped_lines_into_keys(self, tmp_path, capsys):
        # No ## Must-fix heading: the fallback treats any line that mentions
        # must-fix as a finding, so the Dropped section must be excluded first.
        out = (
            MEMORY
            + "## Verdict\nNEEDS_CHANGES\n"
            + _NEUTRAL_CHECKLIST
            + "must-fix: broken import\n"
            + _DROPPED_WITH_KEYWORDS
            + "## What's good\n- tests\n"
        )
        assert self._run(out, capsys).get("decision") is None
        assert self._logged_keys(tmp_path) == [["must-fix: broken import"]]

    @pytest.mark.parametrize(
        "dropped",
        [
            pytest.param(_DROPPED_WITH_KEYWORDS, id="keywords-at-report-end"),
            pytest.param("## Dropped candidates\n(none)\n", id="none-at-report-end"),
        ],
    )
    def test_dropped_section_alone_does_not_satisfy_must_fix_requirement(
        self, dropped, capsys
    ):
        # Control: NEEDS_CHANGES that names no finding still blocks even when the
        # only must-fix/evidence wording sits inside the Dropped section.
        out = MEMORY + "## Verdict\nNEEDS_CHANGES\n" + _NEUTRAL_CHECKLIST + dropped
        result = self._run(out, capsys)
        assert result["decision"] == "block"
        assert "沒列 must-fix" in result["reason"]

    @pytest.mark.parametrize(
        "dropped",
        [
            pytest.param(_DROPPED_WITH_KEYWORDS, id="with-candidates"),
            pytest.param("## Dropped candidates\n(none)\n", id="none"),
        ],
    )
    def test_approved_with_dropped_section_approves(self, dropped, capsys):
        out = MEMORY + "## Verdict\nAPPROVED\n" + _NEUTRAL_CHECKLIST + dropped
        assert self._run(out, capsys).get("decision") is None


# ---------------------------------------------------------------------------
# check_taki
# ---------------------------------------------------------------------------


class TestCheckTaki:
    def _run(self, text: str, capsys: pytest.CaptureFixture):
        with pytest.raises(SystemExit):
            tqc.check_taki(text)
        return json.loads(capsys.readouterr().out.strip())

    def test_no_exit_code_blocks(self, capsys):
        result = self._run("PASS looks good", capsys)
        assert result["decision"] == "block"

    def test_exit_code_but_no_pass_fail_blocks(self, capsys):
        result = self._run("exit 0 but nothing else", capsys)
        assert result["decision"] == "block"

    def test_hedge_language_blocks(self, capsys):
        result = self._run("exit 0\nPASS\nshould work fine", capsys)
        assert result["decision"] == "block"

    def test_clean_pass_approves(self, capsys):
        result = self._run("exit 0\nPASS\nAll tests passed.", capsys)
        assert result.get("decision") is None

    @pytest.mark.parametrize("exit_code", [1, -1, 137])
    def test_pass_with_nonzero_exit_blocks(self, exit_code, capsys):
        result = self._run(f"PASS\nexit {exit_code}", capsys)
        assert result["decision"] == "block"

    @pytest.mark.parametrize(
        ("commands", "blocked"),
        [
            pytest.param(
                "- `lint` — exit 1\n- `pytest` — exit 0", True, id="lint-still-failing"
            ),
            pytest.param(
                "- `lint` — exit 0\n- `pytest` — exit 1", True, id="tests-still-failing"
            ),
            pytest.param(
                "- `lint` — exit 1\n- `pytest` — exit 0\n- `lint` — exit 0",
                False,
                id="same-check-fixed",
            ),
            pytest.param(
                "- `lint` — exit 0\n- `lint` — exit 1\n- `pytest` — exit 0",
                True,
                id="check-regressed",
            ),
            pytest.param(
                "- `lint --strict` — exit 1\n- `lint` — exit 0",
                True,
                id="different-check-cannot-clear",
            ),
            pytest.param(
                "- `lint` — exit 0\n- `pytest` — exit 0", False, id="all-pass"
            ),
            pytest.param(
                "- exit 1\n- `pytest` — exit 0", True, id="unattributed-failure"
            ),
            pytest.param(
                "- `lint` — skipped\n- `pytest` — exit 0", True, id="missing-result"
            ),
            pytest.param("- ` ` — exit 0", True, id="empty-command"),
        ],
    )
    def test_latest_result_per_command(self, commands, blocked, capsys):
        result = self._run(f"## Commands\n{commands}\n## Verdict\nPASS\n", capsys)
        assert result.get("decision") == ("block" if blocked else None)

    def test_previous_attempts_do_not_override_current_results(self, capsys):
        result = self._run(
            "## Commands\n- `lint` — exit 0\n## Previous attempts\n- `lint` — exit 1\n## Verdict\nPASS\n",
            capsys,
        )
        assert result.get("decision") is None

    def test_prose_verdict_does_not_override_final_verdict(self, capsys):
        result = self._run(
            "Previous report: FAIL\n## Commands\n- `lint` — exit 1\n## Verdict\nPASS\n",
            capsys,
        )
        assert result["decision"] == "block"

    def test_anonymous_results_cannot_clear_a_failure(self, capsys):
        result = self._run("exit 1\nexit 0\nPASS\n", capsys)
        assert result["decision"] == "block"


class TestTakiZeroWorkRows:
    """A PASS row must show that something ran (`Passed` / `N passed`).

    The skip marker alone is neither proof of work nor a reason to block:
    only "marker on the row and no evidence of work on the same row" blocks.
    """

    def _run(self, text: str, capsys: pytest.CaptureFixture):
        with pytest.raises(SystemExit):
            tqc.check_taki(text)
        return json.loads(capsys.readouterr().out.strip())

    @staticmethod
    def _report(rows: str, extra: str = "") -> str:
        return f"## Commands\n{rows}\n{extra}## Verdict\nPASS\n"

    def test_all_hooks_skipped_blocks(self, capsys):
        # 2026-08-13 real event: the file list reached pre-commit as one
        # unexpanded path, every hook printed (no files to check)Skipped, exit 0,
        # and the run was read as "all passed". Nothing had been checked.
        row = (
            '- `uv run pre-commit run --files "$FILES"` — exit 0 — '
            "trim trailing whitespace (no files to check)Skipped; "
            "fix end of files (no files to check)Skipped; "
            "ruff (no files to check)Skipped"
        )
        result = self._run(self._report(row), capsys)
        assert result["decision"] == "block"
        assert "## Not checked" in result["reason"]
        assert "加引號" in result["reason"]

    def test_mixed_applicable_and_skipped_hooks_pass(self, capsys):
        # 2026-10-23 real event (the control for the one above): a correct run of
        # a multi-hook runner over JavaScript files. The hooks that do not apply
        # print the skip marker, the applicable ones print Passed. Blocking on
        # the marker alone would have failed this correct run.
        row = (
            "- `uv run pre-commit run --files a.js b.js` — exit 0 — "
            "trim trailing whitespace Passed; codespell Passed; "
            "ruff (no files to check)Skipped; mypy (no files to check)Skipped"
        )
        result = self._run(self._report(row), capsys)
        assert result.get("decision") is None

    def test_real_pass_rows_from_2026_12_03_stay_green(self, capsys):
        # 2026-12-03 real PASS rows from this repo's verifier. The fourth row
        # (empty output) is the correct result for `git status --short`; a rule
        # that read empty output as zero work would misfire on it.
        # The parenthetical note sits after the exit code: the sample file shows it
        # next to the command, which the existing row format (`command` — exit N)
        # never accepted, so it is moved to the summary here.
        rows = "\n".join(
            [
                "- `uv run --frozen python scripts/validate_plugin.py` — exit 0 — 「全部 24 checks 通過」",
                "- `uv run --frozen --group docs mkdocs build --strict` — exit 0 — 「Documentation built in 1.17 seconds」",
                "- `uv run --frozen pytest` — exit 0 — `2490 passed in 62.27s`",
                "- `git status --short` — exit 0 — 輸出為空（開始與結束各一次）",
                "- `git log --oneline 81a0410..HEAD` — exit 0 — 六顆 commit",
            ]
        )
        result = self._run(self._report(rows), capsys)
        assert result.get("decision") is None

    def test_marker_inside_not_checked_section_does_not_block(self, capsys):
        rows = "- `uv run pytest` — exit 0 — 12 passed in 1.0s"
        extra = (
            "## Not checked\n"
            "- `uv run pre-commit run --files docs/a.svg` — 這個檔型沒有適用的 hook，"
            "全部 (no files to check)Skipped\n"
        )
        result = self._run(self._report(rows, extra), capsys)
        assert result.get("decision") is None

    def test_pytest_collected_nothing_blocks(self, capsys):
        # Same criterion, second tool: pytest that collected nothing exits 0 only
        # for some invocations; either way no test ran. Shape rewritten from the
        # 2026-08-13 event (a generalisation, not a separate real event).
        row = "- `uv run pytest tests/missing` — exit 0 — collected 0 items"
        result = self._run(self._report(row), capsys)
        assert result["decision"] == "block"
        assert "collected 0 items" in result["reason"]

    def test_pytest_no_tests_ran_blocks(self, capsys):
        row = "- `uv run pytest -k nothing` — exit 0 — no tests ran in 0.01s"
        result = self._run(self._report(row), capsys)
        assert result["decision"] == "block"

    def test_legacy_report_without_commands_section_is_not_checked(self, capsys):
        # Old-format reports (no `## Commands`) keep today's behaviour.
        result = self._run("exit 0\nPASS\nno files to check", capsys)
        assert result.get("decision") is None

    def test_latest_row_wins_over_earlier_zero_work_row(self, capsys):
        rows = (
            "- `uv run pre-commit run --files a.py` — exit 0 — ruff (no files to check)Skipped\n"
            "- `uv run pre-commit run --files a.py` — exit 0 — ruff Passed"
        )
        result = self._run(self._report(rows), capsys)
        assert result.get("decision") is None

    def test_latest_zero_work_row_blocks_even_after_good_row(self, capsys):
        rows = (
            "- `uv run pre-commit run --files a.py` — exit 0 — ruff Passed\n"
            "- `uv run pre-commit run --files a.py` — exit 0 — ruff (no files to check)Skipped"
        )
        result = self._run(self._report(rows), capsys)
        assert result["decision"] == "block"

    def test_empty_summary_is_not_zero_work(self, capsys):
        result = self._run(self._report("- `git status --short` — exit 0"), capsys)
        assert result.get("decision") is None

    def test_zero_passed_is_not_evidence_of_work(self, capsys):
        row = "- `uv run pytest` — exit 0 — 0 passed, collected 0 items"
        result = self._run(self._report(row), capsys)
        assert result["decision"] == "block"

    def test_marker_match_is_case_insensitive(self, capsys):
        row = "- `prek run` — exit 0 — ruff (No Files To Check)Skipped"
        result = self._run(self._report(row), capsys)
        assert result["decision"] == "block"

    def test_nonzero_row_keeps_the_original_block_reason(self, capsys):
        row = "- `uv run pytest` — exit 1 — collected 0 items"
        result = self._run(self._report(row), capsys)
        assert result["decision"] == "block"
        assert "exit code 非 0" in result["reason"]


# ---------------------------------------------------------------------------
# opening-line slot (agents/*.md「開場一句話」)
# ---------------------------------------------------------------------------


class TestOpeningLineSlot:
    """The chat-layer opening line sits before the first `##` and must not trip any hook."""

    def _run(self, check, text: str, capsys: pytest.CaptureFixture):
        with pytest.raises(SystemExit):
            check(text)
        return json.loads(capsys.readouterr().out.strip())

    def test_raana_opening_line_approves(self, capsys):
        text = (
            "🐱 樂奈：只有 `quick.md` 沒走這條。差異在第 37 行，留給 🩵 燈。\n\n"
            + MEMORY
        )
        assert self._run(tqc.check_raana, text, capsys).get("decision") is None

    def test_soyo_opening_line_approves(self, capsys):
        text = (
            "🟡 爽世：這次證據齊了。兩個入口都照 acceptance 處理，可以放行。\n\n"
            + MEMORY
            + "\n## Verdict\nAPPROVED\n\n"
            + CHECKLIST
        )
        assert self._run(tqc.check_soyo, text, capsys).get("decision") is None

    def test_taki_opening_line_approves(self, capsys):
        text = (
            "🟣 立希：全綠。三條都 exit 0，通過。\n\n"
            "## Commands\n- `uv run pytest tests/` — exit 0 — 42 passed\n\n"
            "## Verdict\nPASS\n"
        )
        assert self._run(tqc.check_taki, text, capsys).get("decision") is None

    def test_taki_hedge_in_opening_line_blocks(self, capsys):
        text = (
            "🟣 立希：應該可以。三條都 exit 0。\n\n"
            "## Commands\n- `uv run pytest tests/` — exit 0 — 42 passed\n\n"
            "## Verdict\nPASS\n"
        )
        assert self._run(tqc.check_taki, text, capsys)["decision"] == "block"


# ---------------------------------------------------------------------------
# check_anon
# ---------------------------------------------------------------------------


class TestCheckAnon:
    def _run(self, text: str, capsys: pytest.CaptureFixture):
        with pytest.raises(SystemExit):
            tqc.check_anon(text)
        return json.loads(capsys.readouterr().out.strip())

    def test_no_file_path_blocks(self, capsys):
        result = self._run("改好了\n", capsys)
        assert result["decision"] == "block"
        assert "file path" in result["reason"] or "檔案路徑" in result["reason"]

    def test_with_py_path_approves(self, capsys):
        result = self._run("我動了 hooks/foo.py\n", capsys)
        assert result.get("decision") is None

    def test_with_md_path_approves(self, capsys):
        result = self._run("更新了 docs/reference/hooks.md\n", capsys)
        assert result.get("decision") is None

    def test_hedge_language_does_not_block(self, capsys):
        result = self._run(
            "可能要先確認 X 是否需要再動。我改了 commands/retro.md\n", capsys
        )
        assert result.get("decision") is None

    def test_no_memory_header_does_not_block(self, capsys):
        result = self._run("我改了 hooks/check.py\n", capsys)
        assert result.get("decision") is None

    def test_url_with_md_does_not_approve(self, capsys):
        result = self._run(
            "詳見 https://example.com/doc.md，未改任何本地檔案\n", capsys
        )
        assert result["decision"] == "block"


# ---------------------------------------------------------------------------
# main() dispatch
# ---------------------------------------------------------------------------


class TestMain:
    @pytest.mark.parametrize(
        ("role", "output", "blocked"),
        [
            ("maigo:Soyo", MEMORY + "APPROVED\n" + CHECKLIST, False),
            ("maigo:Soyo", MEMORY + "APPROVED\n## Checklist\n- [x] done", True),
            (
                "maigo:Soyo",
                MEMORY + "APPROVED\n" + CHECKLIST.replace("[x]", "[ ]", 1),
                True,
            ),
            ("maigo:Soyo", MEMORY + "READY\n" + CHECKLIST, False),
            ("maigo:Taki", "PASS\nexit 1", True),
            ("maigo:Taki", "PASS\nexit 0", False),
            ("maigo:Anon", "Updated src/example.py", False),
            ("maigo:Anon", "", True),
            ("other-plugin:Soyo", "", False),
        ],
    )
    def test_documented_subagent_stop_contract(self, role, output, blocked, tmp_path):
        root = Path(__file__).resolve().parents[1]
        payload = {
            "hook_event_name": "SubagentStop",
            "session_id": "test-session",
            "agent_id": "test-agent",
            "agent_type": role,
            "cwd": str(tmp_path),
            "stop_hook_active": False,
            "transcript_path": str(tmp_path / "parent.jsonl"),
            "agent_transcript_path": str(tmp_path / "agent.jsonl"),
            "last_assistant_message": output,
        }
        proc = subprocess.run(
            [sys.executable, str(root / "hooks/teammate_quality_check.py")],
            input=json.dumps(payload),
            capture_output=True,
            text=True,
            cwd=tmp_path,
        )
        assert proc.returncode == 0
        assert not proc.stderr
        result = json.loads(proc.stdout)
        assert result.get("decision") == ("block" if blocked else None)

    def test_registered_event_matches_maigo_only(self):
        root = Path(__file__).resolve().parents[1]
        hooks = json.loads((root / "hooks/hooks.json").read_text())["hooks"]
        assert "TeammateIdle" not in hooks
        matcher = hooks["SubagentStop"][0]["matcher"]
        for agent in (root / "agents").glob("*.md"):
            assert re.fullmatch(matcher, f"maigo:{agent.stem}")
        assert not re.fullmatch(matcher, "other-plugin:Soyo")

    @pytest.mark.parametrize(
        ("event", "index"),
        [
            pytest.param("SessionStart", 0, id="session-start"),
            pytest.param("PreToolUse", 0, id="delegation"),
            pytest.param("PreToolUse", 1, id="legacy-path"),
            pytest.param("PostToolUse", 0, id="token-usage"),
            pytest.param("SubagentStop", 0, id="subagent-stop"),
            pytest.param("SubagentStop", 1, id="subagent-stop-token-usage"),
            pytest.param("Stop", 0, id="stop"),
        ],
    )
    def test_hook_commands_support_spaces(self, event, index, tmp_path):
        root = Path(__file__).resolve().parents[1]
        plugin = tmp_path / "plugin with spaces"
        plugin.symlink_to(root, target_is_directory=True)
        hooks = json.loads((root / "hooks/hooks.json").read_text())["hooks"]
        command = hooks[event][index]["hooks"][0]["command"]
        proc = subprocess.run(
            ["/bin/sh", "-c", command],
            env={**os.environ, "CLAUDE_PLUGIN_ROOT": str(plugin)},
            input=json.dumps({"cwd": str(tmp_path)}),
            text=True,
            capture_output=True,
            cwd=tmp_path,
        )
        assert proc.returncode == 0, proc.stderr

    def test_quick_skips_only_optional_items(self, monkeypatch, capsys):
        rows = CHECKLIST.splitlines()
        for index in (2, 3, 6, 8, 9):
            rows[index] = rows[index].replace("[x]", "[—]") + " — skipped by mode=quick"
        output = MEMORY + "APPROVED\n" + "\n".join(rows)
        result = run_hook_main(
            tqc,
            {"agent_type": "maigo:Soyo", "last_assistant_message": output},
            monkeypatch,
            capsys,
        )
        assert result.get("decision") is None
        output = output.replace("[x] acceptance match", "[—] acceptance match")
        result = run_hook_main(
            tqc,
            {"agent_type": "maigo:Soyo", "last_assistant_message": output},
            monkeypatch,
            capsys,
        )
        assert result["decision"] == "block"

    def test_tomori_role_dispatches(
        self,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture,
    ):
        payload = {
            "agent_type": "Tomori",
            "last_assistant_message": (
                "## Loaded memory entries\n（無相關 entry）\n.maigo/plan.md\n## Goal\n## Steps\n"
            ),
        }
        result = run_hook_main(tqc, payload, monkeypatch, capsys)
        assert result.get("decision") is None

    def test_planner_alias_dispatches_to_tomori(
        self,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture,
    ):
        payload = {
            "agent_type": "planner",
            "last_assistant_message": (
                "## Loaded memory entries\n（無相關 entry）\n.maigo/plan.md\n## Goal\n## Steps\n"
            ),
        }
        result = run_hook_main(tqc, payload, monkeypatch, capsys)
        assert result.get("decision") is None

    def test_unknown_role_fail_open_approves(
        self,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture,
    ):
        payload = {
            "agent_type": "SomeUnknownRole",
            "last_assistant_message": "whatever",
        }
        result = run_hook_main(tqc, payload, monkeypatch, capsys)
        assert result.get("decision") is None

    def test_invalid_json_fail_open_approves(
        self,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture,
    ):
        monkeypatch.setattr("sys.stdin", io.StringIO("not json at all"))
        with pytest.raises(SystemExit):
            tqc.main()
        result = json.loads(capsys.readouterr().out.strip())
        assert result.get("decision") is None

    def test_anon_role_dispatches(
        self,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture,
    ):
        payload = {
            "agent_type": "Anon",
            "last_assistant_message": "我改了 hooks/teammate_quality_check.py",
        }
        result = run_hook_main(tqc, payload, monkeypatch, capsys)
        assert result.get("decision") is None


def test_real_subagent_events_scope_retry_and_approval_reset(tmp_path):
    script = Path(__file__).resolve().parents[1] / "hooks/teammate_quality_check.py"
    blocked = (
        MEMORY
        + "BLOCKED\n"
        + CHECKLIST
        + "## Must-fix\n- `src/app.py` — broken import\n"
    )
    approved = MEMORY + "APPROVED\n" + CHECKLIST

    def run(output=blocked, session="session", agent="review-task"):
        proc = subprocess.run(
            [sys.executable, str(script)],
            input=json.dumps(
                {
                    "hook_event_name": "SubagentStop",
                    "session_id": session,
                    "agent_id": agent,
                    "agent_type": "maigo:Soyo",
                    "cwd": str(tmp_path),
                    "last_assistant_message": output,
                }
            ),
            capture_output=True,
            text=True,
        )
        assert proc.returncode == 0 and not proc.stderr
        return json.loads(proc.stdout)

    assert "RETRY LIMIT" not in run()["reason"]
    assert "RETRY LIMIT" not in run(agent="another-task")["reason"]
    assert "RETRY LIMIT" not in run(session="another-session")["reason"]
    assert "RETRY LIMIT" in run()["reason"]
    assert run(approved).get("decision") is None
    assert "RETRY LIMIT" not in run()["reason"]


# ---------------------------------------------------------------------------
# SubagentStop transcript fallback (missing last_assistant_message)
# ---------------------------------------------------------------------------


def _write_transcript(tmp_path: Path, content: list[dict]) -> Path:
    path = tmp_path / "agent.jsonl"
    row = {"type": "assistant", "message": {"id": "m1", "content": content}}
    path.write_text(json.dumps(row) + "\n", encoding="utf-8")
    return path


def _handback(text: str) -> dict:
    return {"type": "tool_use", "name": "SubagentHandback", "input": {"message": text}}


class TestTranscriptFallback:
    def _run(self, monkeypatch, capsys, tmp_path, transcript, **extra):
        payload = {
            "agent_type": "maigo:Anon",
            "cwd": str(tmp_path),
            "agent_transcript_path": str(transcript),
            **extra,
        }
        return run_hook_main(tqc, payload, monkeypatch, capsys)

    def test_handback_content_reaches_handler_passing(
        self, monkeypatch, capsys, tmp_path
    ):
        path = _write_transcript(tmp_path, [_handback("Updated `src/example.py`")])
        result = self._run(monkeypatch, capsys, tmp_path, path)
        assert result.get("decision") is None

    def test_handback_content_reaches_handler_failing(
        self, monkeypatch, capsys, tmp_path
    ):
        path = _write_transcript(tmp_path, [_handback("改好了")])
        result = self._run(monkeypatch, capsys, tmp_path, path)
        assert result["decision"] == "block"
        assert "檔案路徑" in result["reason"]

    def test_text_only_transcript(self, monkeypatch, capsys, tmp_path):
        path = _write_transcript(
            tmp_path, [{"type": "text", "text": "Updated `src/example.py`"}]
        )
        result = self._run(monkeypatch, capsys, tmp_path, path)
        assert result.get("decision") is None

    def test_empty_last_message_also_falls_back(self, monkeypatch, capsys, tmp_path):
        path = _write_transcript(tmp_path, [_handback("Updated `src/example.py`")])
        result = self._run(
            monkeypatch, capsys, tmp_path, path, last_assistant_message="  "
        )
        assert result.get("decision") is None

    def test_nothing_available_keeps_original_block(
        self, monkeypatch, capsys, tmp_path
    ):
        path = _write_transcript(tmp_path, [{"type": "tool_use", "name": "Bash"}])
        result = self._run(monkeypatch, capsys, tmp_path, path)
        assert result["decision"] == "block"
        assert (
            result["reason"]
            == "maigo:Anon".removeprefix("maigo:")
            + " 的 SubagentStop 缺少 last_assistant_message，請補完角色輸出。"
        )

    def test_payload_message_wins_over_transcript(self, monkeypatch, capsys, tmp_path):
        path = _write_transcript(tmp_path, [_handback("Updated `src/example.py`")])
        result = self._run(
            monkeypatch, capsys, tmp_path, path, last_assistant_message="改好了"
        )
        assert result["decision"] == "block"
