"""Exercise the explicit verification entry point with real child processes."""

from __future__ import annotations

import json
import shlex
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts/verify_task.py"


def verify(cwd: Path, command: str | None = None) -> tuple[int, dict]:
    argv = [sys.executable, str(SCRIPT), "--cwd", str(cwd)]
    if command is not None:
        argv.extend(["--command", command])
    proc = subprocess.run(argv, cwd=cwd.parent, capture_output=True, text=True)
    assert not proc.stderr, proc.stderr
    return proc.returncode, json.loads(proc.stdout)


@pytest.mark.parametrize("code", [0, 1, 7])
def test_records_actual_command_result(tmp_path, code):
    command = shlex.join(
        [sys.executable, "-c", f"print('evidence'); raise SystemExit({code})"]
    )
    rc, result = verify(tmp_path, command)
    assert rc == (0 if code == 0 else 1)
    assert result["status"] == ("passed" if code == 0 else "failed")
    assert result["exit_code"] == code
    assert result["output"] == "evidence\n"
    assert result["cwd"] == str(tmp_path.resolve())
    assert result["command"] == shlex.split(command)
    assert result["schema_version"] == 1
    assert result["finished_at"] >= result["started_at"]


def test_runs_in_clean_repository_without_session_hook(tmp_path):
    subprocess.run(["git", "init", "--quiet"], cwd=tmp_path, check=True)
    rc, result = verify(tmp_path, shlex.join([sys.executable, "-c", "print('ran')"]))
    assert rc == 0
    assert result["output"] == "ran\n"


@pytest.mark.parametrize(
    "command", [None, "", "'unclosed", "missing-maigo-test-runner"]
)
def test_unavailable_is_not_success(tmp_path, command):
    rc, result = verify(tmp_path, command)
    assert rc == 2
    assert result["status"] == "unavailable"


def test_explicit_skip_is_distinct(tmp_path):
    config = tmp_path / ".claude"
    config.mkdir()
    (config / "skip-test-verification").write_text("manual hardware check required\n")
    rc, result = verify(tmp_path)
    assert rc == 3
    assert result["status"] == "skipped"
    assert result["exit_code"] is None
    assert "manual hardware" in result["reason"]


def test_missing_cwd_returns_structured_unavailable(tmp_path):
    rc, result = verify(tmp_path / "missing")
    assert rc == 2
    assert result["status"] == "unavailable"
    assert result["exit_code"] is None
    assert "not a directory" in result["reason"]


def test_known_failures_are_not_pass(tmp_path):
    config = tmp_path / ".claude"
    config.mkdir()
    (config / "known-test-failures").write_text("tests/example.py::test_old\n")
    rc, result = verify(
        tmp_path,
        shlex.join(
            [
                sys.executable,
                "-c",
                "print('FAILED tests/example.py::test_old'); raise SystemExit(1)",
            ]
        ),
    )
    assert rc == 4
    assert result["status"] == "known_failures"
    assert result["exit_code"] == 1


def test_build_environment_failure_is_unavailable(tmp_path):
    rc, result = verify(
        tmp_path,
        shlex.join(
            [
                sys.executable,
                "-c",
                "print('CMake configuration failed'); raise SystemExit(1)",
            ]
        ),
    )
    assert rc == 2
    assert result["status"] == "unavailable"


def test_legacy_config_command_still_runs(tmp_path):
    config = tmp_path / ".claude"
    config.mkdir()
    (config / "test-command").write_text(
        shlex.join([sys.executable, "-c", "print('configured')"])
    )
    rc, result = verify(tmp_path)
    assert rc == 0
    assert result["output"] == "configured\n"


def test_bug_fix_changes_verification_from_failed_to_passed(tmp_path):
    source = tmp_path / "example.py"
    source.write_text("def normalize(text):\n    return text\n")
    (tmp_path / "test_example.py").write_text(
        "import unittest\nfrom example import normalize\n"
        "class TestNormalize(unittest.TestCase):\n"
        "    def test_trims_whitespace(self):\n"
        "        self.assertEqual(normalize(' hello '), 'hello')\n"
    )
    command = shlex.join([sys.executable, "-B", "-m", "unittest", "-v"])
    rc, before = verify(tmp_path, command)
    assert rc == 1
    assert before["status"] == "failed"
    assert "AssertionError" in before["output"]

    source.write_text("def normalize(text):\n    return text.strip()\n")
    rc, after = verify(tmp_path, command)
    assert rc == 0
    assert after["status"] == "passed"
    assert "Ran 1 test" in after["output"]


def test_retry_scope_is_reused_explicitly_and_success_resets(tmp_path):
    # Reuse one executable command so a passing run tests the same check scope.
    runner = tmp_path / "runner.py"
    runner.write_text(
        "from pathlib import Path\nprint('FAILED tests/x.py::test_a') if not Path('fixed').exists() else None\nraise SystemExit(0 if Path('fixed').exists() else 1)\n"
    )
    argv = [
        sys.executable,
        str(SCRIPT),
        "--cwd",
        str(tmp_path),
        "--command",
        shlex.join([sys.executable, str(runner)]),
    ]

    def run(extra=()):
        proc = subprocess.run([*argv, *extra], capture_output=True, text=True)
        return proc.returncode, json.loads(proc.stdout)

    rc, first = run()
    assert rc == 1 and "RETRY LIMIT" not in first["reason"]
    scope = ["--run-id", first["run_id"], "--task-id", first["task_id"]]
    rc, second = run(scope)
    assert rc == 1 and "RETRY LIMIT" in second["reason"]
    assert "RETRY LIMIT" not in run()[1]["reason"]  # New task by default.
    assert (
        "RETRY LIMIT"
        not in run(["--run-id", first["run_id"], "--task-id", "another-task"])[1][
            "reason"
        ]
    )
    (tmp_path / "fixed").touch()
    assert run(scope)[0] == 0
    (tmp_path / "fixed").unlink()
    assert "RETRY LIMIT" not in run(scope)[1]["reason"]


@pytest.mark.parametrize(
    "extra", [["--run-id", "r"], ["--task-id", "t"], ["--run-id", "", "--task-id", "t"]]
)
def test_incomplete_retry_scope_is_rejected(tmp_path, extra):
    proc = subprocess.run(
        [sys.executable, str(SCRIPT), "--cwd", str(tmp_path), *extra],
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 2
    assert not (tmp_path / ".maigo").exists()


def test_known_failure_does_not_hide_later_regression(tmp_path, monkeypatch):
    monkeypatch.setenv("PATH", str(Path(sys.executable).parent))
    (tmp_path / "pyproject.toml").touch()
    tests = tmp_path / "tests"
    tests.mkdir()
    (tests / "test_demo.py").write_text(
        "def test_old(): assert False\ndef test_new(): assert False\n"
    )
    config = tmp_path / ".claude"
    config.mkdir()
    (config / "known-test-failures").write_text("tests/test_demo.py::test_old\n")
    rc, result = verify(tmp_path)
    assert result["status"] == "failed", result
    assert rc == 1
    assert "tests/test_demo.py::test_new" in result["reason"]


def test_known_failure_cannot_mask_pytest_setup_error(tmp_path):
    config = tmp_path / ".claude"
    config.mkdir()
    (config / "known-test-failures").write_text("test_demo.py::test_old\n")
    (tmp_path / "test_demo.py").write_text(
        "def test_old(): assert False\ndef test_new(missing_fixture): pass\n"
    )
    rc, result = verify(tmp_path, shlex.join([sys.executable, "-m", "pytest", "-q"]))
    assert "FAILED test_demo.py::test_old" in result["output"]
    assert "ERROR test_demo.py::test_new" in result["output"]
    assert result["status"] == "failed"
    assert rc == 1
    assert "test_new" in result["reason"]
