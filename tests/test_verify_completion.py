"""Tests for hooks.verify_completion."""

from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

import pytest

from hooks import verify_completion
from tests.conftest import run_hook_main

# ---------------------------------------------------------------------------
# extract_failures
# ---------------------------------------------------------------------------


class TestExtractFailures:
    def test_pytest_failed_prefix(self):
        out = "FAILED tests/x.py::test_y"
        assert "tests/x.py::test_y" in verify_completion.extract_failures(out)

    def test_pytest_summary_suffix(self):
        out = "tests/x.py::test_y FAILED"
        assert "tests/x.py::test_y" in verify_completion.extract_failures(out)

    def test_jest_fail(self):
        out = "FAIL src/x.test.js"
        assert "src/x.test.js" in verify_completion.extract_failures(out)

    def test_cargo_failed(self):
        out = "test foo ... FAILED"
        assert "foo" in verify_completion.extract_failures(out)

    def test_go_fail(self):
        out = "--- FAIL: TestFoo"
        assert "TestFoo" in verify_completion.extract_failures(out)

    def test_empty_input(self):
        assert verify_completion.extract_failures("") == set()

    def test_mixed_multiple(self):
        out = "FAILED tests/a.py::test_1\nFAILED tests/b.py::test_2\n--- FAIL: TestBar"
        failures = verify_completion.extract_failures(out)
        assert "tests/a.py::test_1" in failures
        assert "tests/b.py::test_2" in failures
        assert "TestBar" in failures

    def test_pytest_prefix_param_with_space(self):
        out = "FAILED test_fmt.py::test_space[a b-c] - AssertionError: msg"
        failures = verify_completion.extract_failures(out)
        assert "test_fmt.py::test_space[a b-c]" in failures
        assert "test_fmt.py::test_space[a" not in failures

    def test_pytest_prefix_nested_brackets(self):
        out = "FAILED test_fmt.py::test_nested[n[1]-[2]] - assert False"
        failures = verify_completion.extract_failures(out)
        assert failures == {"test_fmt.py::test_nested[n[1]-[2]]"}

    def test_pytest_prefix_plain_with_message(self):
        out = "FAILED test_fmt.py::test_plain - assert False"
        failures = verify_completion.extract_failures(out)
        assert failures == {"test_fmt.py::test_plain"}

    def test_pytest_prefix_param_without_message(self):
        out = "FAILED test_fmt.py::test_space[a b-c]"
        assert verify_completion.extract_failures(out) == {
            "test_fmt.py::test_space[a b-c]"
        }

    def test_pytest_verbose_suffix_param_with_space(self):
        out = "test_fmt.py::test_space[a b-c] FAILED                                    [ 33%]"
        failures = verify_completion.extract_failures(out)
        assert failures == {"test_fmt.py::test_space[a b-c]"}
        assert "test_fmt.py::test_space[a" not in failures

    def test_pytest_id_containing_dash_separator(self):
        out = "FAILED test_x.py::test_x[a - b] - assert False"
        failures = verify_completion.extract_failures(out)
        assert failures == {"test_x.py::test_x[a - b]"}
        assert "test_x.py::test_x[a" not in failures

    def test_pytest_both_formats_dedupe(self):
        out = (
            "test_fmt.py::test_space[a b-c] FAILED   [ 33%]\n"
            "FAILED test_fmt.py::test_space[a b-c] - AssertionError: msg"
        )
        assert verify_completion.extract_failures(out) == {
            "test_fmt.py::test_space[a b-c]"
        }

    def test_pytest_multiple_ids_on_one_line(self):
        out = "a.py::t1 PASSED b.py::t2 FAILED"
        assert verify_completion.extract_failures(out) == {"b.py::t2"}

    def test_pytest_char_after_closing_bracket(self):
        prefix = verify_completion.extract_failures("FAILED t.py::test_y[a]x - boom")
        suffix = verify_completion.extract_failures("t.py::test_y[a]x FAILED")
        assert prefix == suffix == {"t.py::test_y[a]x"}

    def test_pytest_unbalanced_bracket_falls_back_to_nonspace(self):
        out = "FAILED test_x.py::test_x[a b - assert False"
        assert verify_completion.extract_failures(out) == {"test_x.py::test_x[a"}


# ---------------------------------------------------------------------------
# read_known_failures
# ---------------------------------------------------------------------------


class TestReadKnownFailures:
    def test_file_not_exists(self, tmp_path: Path):
        result = verify_completion.read_known_failures(tmp_path / "nonexistent")
        assert result == set()

    def test_normal_multiline(self, tmp_path: Path):
        p = tmp_path / "known"
        p.write_text("tests/a.py::test_x\ntests/b.py::test_y\n", encoding="utf-8")
        result = verify_completion.read_known_failures(p)
        assert result == {"tests/a.py::test_x", "tests/b.py::test_y"}

    def test_comments_and_blank_lines_filtered(self, tmp_path: Path):
        p = tmp_path / "known"
        p.write_text(
            "# this is a comment\n\ntests/a.py::test_x\n  \n# another comment\n",
            encoding="utf-8",
        )
        result = verify_completion.read_known_failures(p)
        assert result == {"tests/a.py::test_x"}


# ---------------------------------------------------------------------------
# read_config_line
# ---------------------------------------------------------------------------


class TestReadConfigLine:
    def test_file_not_exists(self, tmp_path: Path):
        assert verify_completion.read_config_line(tmp_path / "none") is None

    def test_first_line_returned(self, tmp_path: Path):
        p = tmp_path / "config"
        p.write_text("uv run pytest\n", encoding="utf-8")
        assert verify_completion.read_config_line(p) == "uv run pytest"

    def test_skips_comments_and_blank_lines(self, tmp_path: Path):
        p = tmp_path / "config"
        p.write_text("# skip me\n\nactual-line\n", encoding="utf-8")
        assert verify_completion.read_config_line(p) == "actual-line"


# ---------------------------------------------------------------------------
# detect_test_command
# ---------------------------------------------------------------------------


class TestDetectTestCommand:
    def test_uv_lock(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
        (tmp_path / "uv.lock").touch()
        monkeypatch.setattr(
            verify_completion.shutil, "which", lambda cmd: f"/usr/bin/{cmd}"
        )
        assert verify_completion.detect_test_command(tmp_path) == [
            "uv",
            "run",
            "pytest",
            "-x",
        ]

    def test_pyproject_with_tests_dir(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ):
        (tmp_path / "pyproject.toml").touch()
        (tmp_path / "tests").mkdir()
        monkeypatch.setattr(
            verify_completion.shutil, "which", lambda cmd: f"/usr/bin/{cmd}"
        )
        assert verify_completion.detect_test_command(tmp_path) == ["pytest", "-x"]

    def test_pyproject_without_tests_dir_falls_through(self, tmp_path: Path):
        (tmp_path / "pyproject.toml").touch()
        # no tests/ dir, no other markers
        assert verify_completion.detect_test_command(tmp_path) is None

    def test_package_json_with_test_script(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ):
        pkg = {"scripts": {"test": "jest"}}
        (tmp_path / "package.json").write_text(json.dumps(pkg), encoding="utf-8")
        monkeypatch.setattr(
            verify_completion.shutil, "which", lambda cmd: f"/usr/bin/{cmd}"
        )
        assert verify_completion.detect_test_command(tmp_path) == [
            "npm",
            "test",
            "--silent",
        ]

    def test_package_json_without_test_script_falls_through(self, tmp_path: Path):
        pkg = {"scripts": {"build": "tsc"}}
        (tmp_path / "package.json").write_text(json.dumps(pkg), encoding="utf-8")
        assert verify_completion.detect_test_command(tmp_path) is None

    def test_cargo_toml(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
        (tmp_path / "Cargo.toml").touch()
        monkeypatch.setattr(
            verify_completion.shutil, "which", lambda cmd: f"/usr/bin/{cmd}"
        )
        assert verify_completion.detect_test_command(tmp_path) == [
            "cargo",
            "test",
            "--quiet",
        ]

    def test_go_mod(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
        (tmp_path / "go.mod").touch()
        monkeypatch.setattr(
            verify_completion.shutil, "which", lambda cmd: f"/usr/bin/{cmd}"
        )
        assert verify_completion.detect_test_command(tmp_path) == [
            "go",
            "test",
            "-failfast",
            "./...",
        ]

    def test_empty_dir_returns_none(self, tmp_path: Path):
        assert verify_completion.detect_test_command(tmp_path) is None


# ---------------------------------------------------------------------------
# has_git_modifications
# ---------------------------------------------------------------------------


class TestHasGitModifications:
    def test_clean_repo_returns_false(self, tmp_path: Path):
        import subprocess

        subprocess.run(["git", "init"], cwd=tmp_path, capture_output=True)
        subprocess.run(
            ["git", "commit", "--allow-empty", "-m", "init"],
            cwd=tmp_path,
            capture_output=True,
            env={
                **__import__("os").environ,
                "GIT_AUTHOR_NAME": "t",
                "GIT_AUTHOR_EMAIL": "t@t",
                "GIT_COMMITTER_NAME": "t",
                "GIT_COMMITTER_EMAIL": "t@t",
            },
        )
        assert verify_completion.has_git_modifications(tmp_path) is False

    def test_untracked_file_returns_true(self, tmp_path: Path):
        import subprocess

        subprocess.run(["git", "init"], cwd=tmp_path, capture_output=True)
        (tmp_path / "new.py").write_text("x = 1")
        assert verify_completion.has_git_modifications(tmp_path) is True

    def test_staged_file_returns_true(self, tmp_path: Path):
        import subprocess

        subprocess.run(["git", "init"], cwd=tmp_path, capture_output=True)
        f = tmp_path / "f.py"
        f.write_text("x = 1")
        subprocess.run(["git", "add", "f.py"], cwd=tmp_path, capture_output=True)
        assert verify_completion.has_git_modifications(tmp_path) is True

    def test_non_git_dir_fails_open(self, tmp_path: Path):
        # tmp_path has no git repo → git status fails → fail-open (True)
        assert verify_completion.has_git_modifications(tmp_path) is True

    def test_git_not_found_fails_open(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ):
        import subprocess

        original_run = subprocess.run

        def raise_not_found(*args, **kwargs):
            if args and args[0][0] == "git":
                raise FileNotFoundError
            return original_run(*args, **kwargs)

        monkeypatch.setattr(subprocess, "run", raise_not_found)
        assert verify_completion.has_git_modifications(tmp_path) is True


# ---------------------------------------------------------------------------
# main() integration
# ---------------------------------------------------------------------------


class TestMain:
    def test_unavailable_command_still_blocks_stop(self, tmp_path, monkeypatch, capsys):
        monkeypatch.setattr(
            verify_completion, "has_git_modifications", lambda cwd: True
        )
        monkeypatch.setattr(
            verify_completion,
            "run_verification",
            lambda cwd: verify_completion.VerificationResult(
                "unavailable",
                "runner timed out",
                ["pytest"],
                None,
                "timeout",
            ),
        )
        result = run_hook_main(
            verify_completion, {"cwd": str(tmp_path)}, monkeypatch, capsys
        )
        assert result["decision"] == "block"

    def test_skip_test_verification(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture,
    ):
        claude_dir = tmp_path / ".claude"
        claude_dir.mkdir()
        (claude_dir / "skip-test-verification").write_text(
            "testing in progress", encoding="utf-8"
        )
        payload = {"cwd": str(tmp_path)}
        result = run_hook_main(verify_completion, payload, monkeypatch, capsys)
        assert result.get("decision") is None
        assert "跳過" in result["reason"]

    def test_no_test_command_detected(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture,
    ):
        # empty tmp_path — detect_test_command returns None
        payload = {"cwd": str(tmp_path)}
        result = run_hook_main(verify_completion, payload, monkeypatch, capsys)
        assert result.get("decision") is None
        assert "偵測不到" in result["reason"]

    def test_approve_includes_session_usage(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture,
    ):
        log = tmp_path / ".maigo" / "token-usage.jsonl"
        log.parent.mkdir()
        log.write_text(
            json.dumps(
                {
                    "session_id": "session-1",
                    "input_tokens": 1_200,
                    "output_tokens": 300,
                    "cache_creation_input_tokens": 0,
                    "cache_read_input_tokens": 500,
                }
            )
            + "\n",
            encoding="utf-8",
        )

        result = run_hook_main(
            verify_completion,
            {"cwd": str(tmp_path), "session_id": "session-1"},
            monkeypatch,
            capsys,
        )

        assert result.get("decision") is None
        assert "Token usage：input 1.2k" in result["reason"]
        assert "已追蹤 1 agents" in result["reason"]

    def test_approve_includes_usage_from_legacy_and_new_logs(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture,
    ):
        def row(agent_id: str, tokens: int) -> str:
            return (
                json.dumps(
                    {
                        "session_id": "session-1",
                        "agent_id": agent_id,
                        "input_tokens": tokens,
                        "output_tokens": 0,
                        "cache_creation_input_tokens": 0,
                        "cache_read_input_tokens": 0,
                    }
                )
                + "\n"
            )

        legacy = tmp_path / ".maigo" / "token-usage.jsonl"
        legacy.parent.mkdir()
        legacy.write_text(row("a1", 1_000), encoding="utf-8")
        new = tmp_path / ".maigo" / "_internal" / "log" / "token-usage.jsonl"
        new.parent.mkdir(parents=True)
        new.write_text(row("a2", 2_000), encoding="utf-8")

        result = run_hook_main(
            verify_completion,
            {"cwd": str(tmp_path), "session_id": "session-1"},
            monkeypatch,
            capsys,
        )

        assert "input 3.0k" in result["reason"]
        assert "已追蹤 2 agents" in result["reason"]

    def test_clean_tree_and_unmoved_head_skips(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture,
    ):
        # Read-only session: nothing to verify, so the suite must not run.
        (tmp_path / "uv.lock").touch()
        monkeypatch.setattr(
            verify_completion, "has_git_modifications", lambda cwd: False
        )
        monkeypatch.setattr(verify_completion, "head_moved", lambda cwd, sid: False)
        result = run_hook_main(
            verify_completion, {"cwd": str(tmp_path)}, monkeypatch, capsys
        )
        assert result.get("decision") is None
        assert "無檔案修改" in result["reason"]

    def test_clean_tree_but_moved_head_still_verifies(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture,
    ):
        # The session committed its work, so the tree is clean — the suite must
        # still run. Reaching *any* later branch proves the skip was not taken;
        # uv-not-in-PATH is the cheapest one that needs no test run.
        (tmp_path / "uv.lock").touch()
        monkeypatch.setattr(
            verify_completion, "has_git_modifications", lambda cwd: False
        )
        monkeypatch.setattr(verify_completion, "head_moved", lambda cwd, sid: True)
        monkeypatch.setattr(verify_completion.shutil, "which", lambda cmd: None)
        result = run_hook_main(
            verify_completion, {"cwd": str(tmp_path)}, monkeypatch, capsys
        )
        assert result.get("decision") is None
        assert "無檔案修改" not in result["reason"]
        assert "uv 不在 PATH" in result["reason"]

    def test_uv_lock_present_but_uv_not_in_path(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture,
    ):
        # uv.lock exists but uv is not in PATH — should approve with explicit message.
        # Isolate has_git_modifications so the early-return branch (no git changes)
        # cannot short-circuit before we reach the uv-not-in-PATH branch.
        (tmp_path / "uv.lock").touch()
        monkeypatch.setattr(
            verify_completion, "has_git_modifications", lambda cwd: True
        )
        monkeypatch.setattr(verify_completion.shutil, "which", lambda cmd: None)
        payload = {"cwd": str(tmp_path)}
        result = run_hook_main(verify_completion, payload, monkeypatch, capsys)
        assert result.get("decision") is None
        assert "uv 不在 PATH" in result["reason"]

    def test_run_command_succeeds(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture,
    ):
        (tmp_path / "uv.lock").touch()
        monkeypatch.setattr(verify_completion, "run_command", lambda cmd, cwd: (0, ""))
        payload = {"cwd": str(tmp_path)}
        result = run_hook_main(verify_completion, payload, monkeypatch, capsys)
        assert result.get("decision") is None


class TestRunCommandTimeout:
    @staticmethod
    def _alive(pid: int) -> bool:
        stat = subprocess.run(
            ["ps", "-o", "stat=", "-p", str(pid)],
            capture_output=True,
            text=True,
            check=False,
        ).stdout.strip()
        return bool(stat) and not stat.startswith("Z")

    def test_timeout_kills_grandchild_process_group(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ):
        monkeypatch.setattr(verify_completion, "TEST_TIMEOUT_SEC", 1)
        pidfile = tmp_path / "grandchild.pid"
        try:
            code, out = verify_completion.run_command(
                ["sh", "-c", f"sleep 300 & echo $! > {pidfile}; wait"], tmp_path
            )
            assert code == -1
            assert "timeout after" in out
            pid = int(pidfile.read_text().strip())
            deadline = time.monotonic() + 3
            while self._alive(pid) and time.monotonic() < deadline:
                time.sleep(0.1)
            assert not self._alive(pid), f"grandchild {pid} survived the timeout"
        finally:
            if pidfile.exists():
                try:
                    os.kill(int(pidfile.read_text().strip()), signal.SIGKILL)
                except (ProcessLookupError, ValueError):
                    pass

    def test_timeout_does_not_wait_for_grandchild_that_escaped_the_group(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ):
        monkeypatch.setattr(verify_completion, "TEST_TIMEOUT_SEC", 1)
        pidfile = tmp_path / "escaped.pid"
        code = (
            "import subprocess, time\n"
            "p = subprocess.Popen(['sleep', '8'], start_new_session=True)\n"
            f"open({str(pidfile)!r}, 'w').write(str(p.pid))\n"
            "time.sleep(60)\n"
        )
        try:
            started = time.monotonic()
            result = verify_completion.run_command(
                [sys.executable, "-c", code], tmp_path
            )
            elapsed = time.monotonic() - started
            assert result[0] == -1 and "timeout after" in result[1]
            assert elapsed < 4, (
                f"run_command blocked {elapsed:.1f}s on an escaped grandchild"
            )
        finally:
            if pidfile.exists():
                try:
                    os.kill(int(pidfile.read_text().strip()), signal.SIGKILL)
                except (ProcessLookupError, ValueError):
                    pass

    def test_timeout_survives_killpg_permission_error(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ):
        monkeypatch.setattr(verify_completion, "TEST_TIMEOUT_SEC", 1)

        def deny(pgid: int, sig: int) -> None:
            raise PermissionError(1, "Operation not permitted")

        monkeypatch.setattr(verify_completion.os, "killpg", deny)
        pidfile = tmp_path / "leader.pid"
        try:
            code, out = verify_completion.run_command(
                ["sh", "-c", f"echo $$ > {pidfile}; exec sleep 300"], tmp_path
            )
            assert code == -1 and "timeout after" in out
            pid = int(pidfile.read_text().strip())
            deadline = time.monotonic() + 3
            while self._alive(pid) and time.monotonic() < deadline:
                time.sleep(0.1)
            assert not self._alive(pid)
        finally:
            if pidfile.exists():
                try:
                    os.kill(int(pidfile.read_text().strip()), signal.SIGKILL)
                except (ProcessLookupError, ValueError):
                    pass

    def test_normal_run_returns_exit_code_and_output(self, tmp_path: Path):
        code, out = verify_completion.run_command(
            ["sh", "-c", "echo out; echo err >&2; exit 3"], tmp_path
        )
        assert code == 3
        assert "out" in out and "err" in out

    def test_missing_command_reports_not_found(self, tmp_path: Path):
        code, out = verify_completion.run_command(
            ["definitely-not-a-real-command-xyz"], tmp_path
        )
        assert code == -1
        assert "command not found" in out


# ---------------------------------------------------------------------------
# _retry_log_path
# ---------------------------------------------------------------------------


class TestCountRunningSubagents:
    def test_counts_only_subagent_type(self):
        data = {
            "background_tasks": [
                {"type": "subagent"},
                {"type": "shell"},
                {"type": "subagent", "status": "anything"},
                {"type": "monitor"},
            ]
        }
        assert verify_completion.count_running_subagents(data) == 2

    @pytest.mark.parametrize(
        "value",
        ["subagent", {"type": "subagent"}, None, 3, []],
    )
    def test_non_list_is_zero(self, value):
        assert (
            verify_completion.count_running_subagents({"background_tasks": value}) == 0
        )

    def test_missing_field_is_zero(self):
        assert verify_completion.count_running_subagents({}) == 0


class TestRunningSubagentSkip:
    @pytest.fixture
    def calls(self, monkeypatch: pytest.MonkeyPatch) -> list[Path]:
        recorded: list[Path] = []
        monkeypatch.setattr(
            verify_completion, "has_git_modifications", lambda cwd: True
        )

        def fake_run_verification(cwd):
            recorded.append(cwd)
            return verify_completion.VerificationResult("passed", "ok")

        monkeypatch.setattr(
            verify_completion, "run_verification", fake_run_verification
        )
        return recorded

    def test_running_subagent_skips_verification(
        self, tmp_path, monkeypatch, capsys, calls
    ):
        payload = {"cwd": str(tmp_path), "background_tasks": [{"type": "subagent"}]}
        result = run_hook_main(verify_completion, payload, monkeypatch, capsys)
        assert result.get("decision") is None
        assert "subagent" in result["reason"]
        assert calls == []

    def test_skip_message_reports_subagent_count(
        self, tmp_path, monkeypatch, capsys, calls
    ):
        payload = {
            "cwd": str(tmp_path),
            "background_tasks": [
                {"type": "subagent"},
                {"type": "subagent"},
                {"type": "shell"},
            ],
        }
        result = run_hook_main(verify_completion, payload, monkeypatch, capsys)
        assert "2 個 subagent" in result["reason"]
        assert calls == []

    def test_non_subagent_background_tasks_still_verify(
        self, tmp_path, monkeypatch, capsys, calls
    ):
        payload = {
            "cwd": str(tmp_path),
            "background_tasks": [
                {"type": "shell"},
                {"type": "monitor"},
                {"type": "workflow"},
            ],
        }
        run_hook_main(verify_completion, payload, monkeypatch, capsys)
        assert len(calls) == 1

    def test_missing_background_tasks_still_verifies(
        self, tmp_path, monkeypatch, capsys, calls
    ):
        run_hook_main(verify_completion, {"cwd": str(tmp_path)}, monkeypatch, capsys)
        assert len(calls) == 1

    def test_empty_background_tasks_still_verifies(
        self, tmp_path, monkeypatch, capsys, calls
    ):
        payload = {"cwd": str(tmp_path), "background_tasks": []}
        run_hook_main(verify_completion, payload, monkeypatch, capsys)
        assert len(calls) == 1

    @pytest.mark.parametrize(
        "value",
        [
            "subagent",
            {"type": "subagent"},
            None,
            [None, "x", 3, {}, {"type": 5}, {"type": None}],
        ],
    )
    def test_malformed_background_tasks_still_verifies(
        self, tmp_path, monkeypatch, capsys, calls, value
    ):
        payload = {"cwd": str(tmp_path), "background_tasks": value}
        run_hook_main(verify_completion, payload, monkeypatch, capsys)
        assert len(calls) == 1

    def test_subagent_skip_does_not_bypass_failures_when_none_running(
        self, tmp_path, monkeypatch, capsys
    ):
        monkeypatch.setattr(
            verify_completion, "has_git_modifications", lambda cwd: True
        )
        monkeypatch.setattr(
            verify_completion,
            "run_verification",
            lambda cwd: verify_completion.VerificationResult("failed", "boom"),
        )
        payload = {"cwd": str(tmp_path), "background_tasks": []}
        result = run_hook_main(verify_completion, payload, monkeypatch, capsys)
        assert result["decision"] == "block"


class TestRetryLogPath:
    def test_path_structure(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
        monkeypatch.setattr(verify_completion, "_RETRY_LOG_BASE", None)
        cwd = tmp_path
        result = verify_completion._retry_log_path(cwd)
        assert (
            result == tmp_path / ".maigo" / "_internal" / "log" / "test-failures.jsonl"
        )

    def test_path_lookup_does_not_create_directory(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ):
        monkeypatch.setattr(verify_completion, "_RETRY_LOG_BASE", None)
        cwd = tmp_path
        result = verify_completion._retry_log_path(cwd)
        assert not result.parent.exists()


# ---------------------------------------------------------------------------
# _record_and_count
# ---------------------------------------------------------------------------


class TestRecordAndCount:
    def test_first_append_count_is_one(self, tmp_path: Path):
        log = tmp_path / "test-failures.jsonl"
        counts = verify_completion._record_and_count(log, {"tests/x.py::test_a"})
        assert counts["tests/x.py::test_a"] == 1

    def test_unscoped_history_does_not_accumulate(self, tmp_path: Path):
        log = tmp_path / "test-failures.jsonl"
        verify_completion._record_and_count(log, {"tests/x.py::test_a"})
        counts = verify_completion._record_and_count(log, {"tests/x.py::test_a"})
        assert counts["tests/x.py::test_a"] == 1

    def test_different_ids_counted_independently(self, tmp_path: Path):
        log = tmp_path / "test-failures.jsonl"
        verify_completion._record_and_count(log, {"tests/x.py::test_a"})
        counts = verify_completion._record_and_count(log, {"tests/x.py::test_b"})
        assert counts == {"tests/x.py::test_b": 1}

    def test_corrupted_log_line_skipped(self, tmp_path: Path):
        log = tmp_path / "test-failures.jsonl"
        log.write_text(
            '{"ts": "2026-01-01T00:00:00Z", "failures": ["tests/x.py::test_a"]}\n'
            "not valid json at all\n",
            encoding="utf-8",
        )
        counts = verify_completion._record_and_count(log, {"tests/x.py::test_a"})
        # Legacy/unscoped history cannot be attributed to this task.
        assert counts["tests/x.py::test_a"] == 1

    def test_io_error_returns_empty_dict(self, tmp_path: Path):
        # Make log path unwritable by placing a file where the parent dir should be
        parent_blocker = tmp_path / "blocked-dir"
        parent_blocker.write_text("i am a file, not a dir")
        log = parent_blocker / "test-failures.jsonl"
        # log.open("a") will raise OSError since parent is a file, not a dir
        counts = verify_completion._record_and_count(log, {"tests/x.py::test_a"})
        assert counts == {}


# ---------------------------------------------------------------------------
# main() retry warning integration
# ---------------------------------------------------------------------------


class TestMainRetryWarning:
    def test_first_failure_no_warning(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture,
    ):
        (tmp_path / "uv.lock").touch()
        monkeypatch.setattr(
            verify_completion,
            "run_command",
            lambda cmd, cwd: (1, "FAILED tests/x.py::test_y"),
        )
        monkeypatch.setattr(
            verify_completion, "has_git_modifications", lambda cwd: True
        )
        monkeypatch.setattr(
            verify_completion, "_RETRY_LOG_BASE", tmp_path / "retry-log"
        )
        payload = {"cwd": str(tmp_path)}
        result = run_hook_main(verify_completion, payload, monkeypatch, capsys)
        assert result["decision"] == "block"
        assert "⚠️ RETRY LIMIT REACHED:" not in result["reason"]

    def test_stop_without_task_identity_never_reuses_history(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture,
    ):
        (tmp_path / "uv.lock").touch()
        monkeypatch.setattr(
            verify_completion,
            "run_command",
            lambda cmd, cwd: (1, "FAILED tests/x.py::test_y"),
        )
        monkeypatch.setattr(
            verify_completion, "has_git_modifications", lambda cwd: True
        )
        monkeypatch.setattr(
            verify_completion, "_RETRY_LOG_BASE", tmp_path / "retry-log"
        )
        payload = {"cwd": str(tmp_path)}

        # First run — no warning
        run_hook_main(verify_completion, payload, monkeypatch, capsys)
        # Stop does not identify the task, so this could be a different task.
        result = run_hook_main(verify_completion, payload, monkeypatch, capsys)
        assert result["decision"] == "block"
        assert "⚠️ RETRY LIMIT REACHED:" not in result["reason"]


def test_test_failures_log_lands_under_internal_log_from_subdir_cwd(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture,
):
    subprocess.run(["git", "init"], cwd=tmp_path, capture_output=True, check=True)
    sub = tmp_path / "scripts"
    sub.mkdir()
    (sub / "uv.lock").touch()
    monkeypatch.setattr(
        verify_completion,
        "run_command",
        lambda cmd, cwd: (1, "FAILED tests/x.py::test_y"),
    )
    monkeypatch.setattr(verify_completion, "has_git_modifications", lambda cwd: True)

    run_hook_main(verify_completion, {"cwd": str(sub)}, monkeypatch, capsys)

    log = tmp_path / ".maigo" / "_internal" / "log" / "test-failures.jsonl"
    assert log.is_file()
    assert not (tmp_path / ".maigo" / ".maigo").exists()
    assert not (sub / ".maigo").exists()


# ---------------------------------------------------------------------------
# main() collection / config error handling
# ---------------------------------------------------------------------------


class TestMainCollectionError:
    """A test command that errors during collection / config (suite never ran)
    must block with guidance. A Stop hook cannot verify completion when a
    uv-workspace monorepo root needs `--project` and bare `uv run pytest`
    never runs the suite.
    """

    CONFTEST_ERROR = (
        "Defining 'pytest_plugins' in a non-top-level conftest is no longer "
        "supported\n1 error in 0.30s\n"
    )

    @pytest.mark.parametrize(
        "output",
        [
            CONFTEST_ERROR,
            "no tests ran in 0.01s",
            "ERROR: file or directory not found: nope/",
            "ERROR: not found: tests/x.py::test_missing",
            "pytest: error: unrecognized arguments: --bogus",
        ],
    )
    def test_collection_error_blocks_with_guidance(
        self,
        output: str,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture,
    ):
        (tmp_path / "uv.lock").touch()
        monkeypatch.setattr(
            verify_completion, "run_command", lambda cmd, cwd: (1, output)
        )
        monkeypatch.setattr(
            verify_completion, "has_git_modifications", lambda cwd: True
        )
        monkeypatch.setattr(
            verify_completion, "_RETRY_LOG_BASE", tmp_path / "retry-log"
        )
        payload = {"cwd": str(tmp_path)}
        result = run_hook_main(verify_completion, payload, monkeypatch, capsys)
        assert result["decision"] == "block"
        assert "collection" in result["reason"]
        log = tmp_path / "retry-log" / "test-failures.jsonl"
        assert log.is_file()
        assert "__collection__:" in log.read_text(encoding="utf-8")

    def test_unscoped_collection_error_still_blocks_without_retry_warning(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture,
    ):
        (tmp_path / "uv.lock").touch()
        monkeypatch.setattr(
            verify_completion,
            "run_command",
            lambda cmd, cwd: (1, self.CONFTEST_ERROR),
        )
        monkeypatch.setattr(
            verify_completion, "has_git_modifications", lambda cwd: True
        )
        monkeypatch.setattr(
            verify_completion, "_RETRY_LOG_BASE", tmp_path / "retry-log"
        )
        payload = {"cwd": str(tmp_path)}
        run_hook_main(verify_completion, payload, monkeypatch, capsys)
        result = run_hook_main(verify_completion, payload, monkeypatch, capsys)
        assert result["decision"] == "block"
        assert "⚠️ RETRY LIMIT REACHED:" not in result["reason"]

    @pytest.mark.parametrize(
        "output",
        [
            "FAILED tests/x.py::test_y\n1 failed in 0.10s",
            # Mixed: a real failure AND collection errors in the same summary —
            # the failure must win (collection guard runs only when nothing was
            # parseable), so this must still block.
            "FAILED tests/x.py::test_y\n1 failed, 2 errors in 1.1s",
        ],
    )
    def test_real_test_failure_still_blocks(
        self,
        output: str,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture,
    ):
        # A genuine FAILED line must not be swallowed by the collection guard.
        (tmp_path / "uv.lock").touch()
        monkeypatch.setattr(
            verify_completion,
            "run_command",
            lambda cmd, cwd: (1, output),
        )
        monkeypatch.setattr(
            verify_completion, "has_git_modifications", lambda cwd: True
        )
        monkeypatch.setattr(
            verify_completion, "_RETRY_LOG_BASE", tmp_path / "retry-log"
        )
        payload = {"cwd": str(tmp_path)}
        result = run_hook_main(verify_completion, payload, monkeypatch, capsys)
        assert result["decision"] == "block"


# ---------------------------------------------------------------------------
# main() fatal import / syntax error retry log
# ---------------------------------------------------------------------------


class TestMainFatalError:
    def test_fatal_error_is_recorded(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture,
    ):
        (tmp_path / "uv.lock").touch()
        monkeypatch.setattr(
            verify_completion,
            "run_command",
            lambda cmd, cwd: (1, "ModuleNotFoundError: No module named 'x'"),
        )
        monkeypatch.setattr(
            verify_completion, "has_git_modifications", lambda cwd: True
        )
        monkeypatch.setattr(
            verify_completion, "_RETRY_LOG_BASE", tmp_path / "retry-log"
        )
        payload = {"cwd": str(tmp_path)}
        result = run_hook_main(verify_completion, payload, monkeypatch, capsys)
        assert result["decision"] == "block"
        assert "ModuleNotFoundError" in result["reason"]
        log = tmp_path / "retry-log" / "test-failures.jsonl"
        assert "__fatal__:ModuleNotFoundError" in log.read_text(encoding="utf-8")


# ---------------------------------------------------------------------------
# main() unparseable non-zero exit circuit-breaker
# ---------------------------------------------------------------------------


class TestMainUnparsedNonZero:
    """A non-zero exit with no parseable failures and no recognized error class
    blocks every time. After RETRY_LIMIT it adds a warning so the agent stops
    retrying blindly and asks for human intervention.
    """

    OPAQUE_FAILURE = "something went wrong but no test name here\nexit\n"

    def _setup(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
        (tmp_path / "uv.lock").touch()
        monkeypatch.setattr(
            verify_completion,
            "run_command",
            lambda cmd, cwd: (1, self.OPAQUE_FAILURE),
        )
        monkeypatch.setattr(
            verify_completion, "has_git_modifications", lambda cwd: True
        )
        monkeypatch.setattr(
            verify_completion, "_RETRY_LOG_BASE", tmp_path / "retry-log"
        )

    def test_first_unparsed_blocks(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture,
    ):
        self._setup(tmp_path, monkeypatch)
        payload = {"cwd": str(tmp_path)}
        result = run_hook_main(verify_completion, payload, monkeypatch, capsys)
        assert result["decision"] == "block"
        assert "無法 parse failure" in result["reason"]

    def test_unscoped_unparsed_error_still_blocks_without_retry_warning(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture,
    ):
        self._setup(tmp_path, monkeypatch)
        payload = {"cwd": str(tmp_path)}
        run_hook_main(verify_completion, payload, monkeypatch, capsys)
        result = run_hook_main(verify_completion, payload, monkeypatch, capsys)
        assert result["decision"] == "block"
        assert "⚠️ RETRY LIMIT REACHED:" not in result["reason"]


@pytest.mark.parametrize(
    "failure",
    [
        "FAILED tests/x.py::test_a",
        "ModuleNotFoundError: missing dependency",
        "no tests ran in 0.01s",
        "opaque nonzero error",
    ],
)
def test_all_failure_classes_use_explicit_scope(tmp_path, monkeypatch, failure):
    monkeypatch.setattr(verify_completion, "run_command", lambda cmd, cwd: (1, failure))
    scope = verify_completion.RetryScope("run", "task")
    first = verify_completion.run_verification(
        tmp_path, "runner one", retry_scope=scope
    )
    second = verify_completion.run_verification(
        tmp_path, "runner one", retry_scope=scope
    )
    other = verify_completion.run_verification(
        tmp_path, "runner two", retry_scope=scope
    )
    assert first.status == second.status == other.status == "failed"
    assert "RETRY LIMIT" not in first.reason
    assert "RETRY LIMIT" in second.reason
    # Every failure class (test id, import/collection, opaque nonzero) carries
    # the premise-check reminder once the limit is reached.
    assert verify_completion.PREMISE_CHECK_HINT in second.reason
    assert verify_completion.PREMISE_CHECK_HINT not in first.reason
    assert "RETRY LIMIT" not in other.reason


@pytest.mark.parametrize(
    ("project", "default"),
    [("go.mod", ["go", "test", "./..."]), ("uv.lock", ["uv", "run", "pytest"])],
)
def test_known_failures_only_change_automatic_flags(
    tmp_path, monkeypatch, project, default
):
    (tmp_path / project).touch()
    config = tmp_path / ".claude"
    config.mkdir()
    (config / "known-test-failures").write_text("old\n")
    monkeypatch.setattr(verify_completion.shutil, "which", lambda tool: tool)
    monkeypatch.setattr(verify_completion, "run_command", lambda cmd, cwd: (0, ""))
    assert verify_completion.run_verification(tmp_path).command == default
    assert verify_completion.run_verification(tmp_path, "pytest -x").command == [
        "pytest",
        "-x",
    ]


@pytest.mark.parametrize(
    "error",
    [
        "1 failed, 1 error in 0.02s",
        "ERROR tests/demo.py::test_setup",
        "ERROR collecting tests/demo.py",
    ],
)
def test_stop_blocks_errors_alongside_known_failures(
    tmp_path, monkeypatch, capsys, error
):
    config = tmp_path / ".claude"
    config.mkdir()
    (config / "test-command").write_text("pytest")
    (config / "known-test-failures").write_text("tests/demo.py::test_old")
    monkeypatch.setattr(verify_completion, "has_git_modifications", lambda cwd: True)
    monkeypatch.setattr(
        verify_completion,
        "run_command",
        lambda cmd, cwd: (1, "FAILED tests/demo.py::test_old\n" + error),
    )
    result = run_hook_main(
        verify_completion, {"cwd": str(tmp_path)}, monkeypatch, capsys
    )
    assert result["decision"] == "block"
