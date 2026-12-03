"""Tests for scripts.mutation_worktree — throwaway worktrees for mutation checks.

No real event exists for a bug in this script itself. The incidents it exists to
prevent are cited per test as date and shape: running a mutation inside the shared
working tree was observed mid-flight (2026-08-06), silently did not happen
(2026-08-13), and a commit landed inside a re-mutation window (2026-09-19).
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from scripts import mutation_worktree as mw


@pytest.fixture(autouse=True)
def isolated_git(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    empty = tmp_path / "gitconfig.empty"
    empty.write_text("", encoding="utf-8")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(empty))
    monkeypatch.setenv("GIT_CONFIG_SYSTEM", str(empty))
    monkeypatch.setenv("GIT_AUTHOR_NAME", "t")
    monkeypatch.setenv("GIT_AUTHOR_EMAIL", "t@t")
    monkeypatch.setenv("GIT_COMMITTER_NAME", "t")
    monkeypatch.setenv("GIT_COMMITTER_EMAIL", "t@t")


def git(cwd: Path, *args: str) -> str:
    done = subprocess.run(
        ["git", "-C", str(cwd), *args], capture_output=True, check=True, text=True
    )
    return done.stdout


def make_repo(path: Path, *, ignore: str = ".worktrees/\n.venv/\n") -> Path:
    path.mkdir(parents=True)
    git(path, "init", "-q", "-b", "main")
    if ignore:
        (path / ".gitignore").write_text(ignore, encoding="utf-8")
    (path / "a.txt").write_text("a\n", encoding="utf-8")
    (path / "b.txt").write_text("b\n", encoding="utf-8")
    git(path, "add", ".")
    git(path, "commit", "-q", "-m", "init")
    return path


def make_dirty(repo: Path) -> None:
    """Staged edit, unstaged edit, staged new file, untracked file, ignored venv."""
    (repo / "a.txt").write_text("a staged\n", encoding="utf-8")
    git(repo, "add", "a.txt")
    (repo / "b.txt").write_text("b unstaged\n", encoding="utf-8")
    (repo / "added.txt").write_text("added\n", encoding="utf-8")
    git(repo, "add", "added.txt")
    (repo / "nested").mkdir()
    (repo / "nested" / "untracked.txt").write_text("untracked\n", encoding="utf-8")
    (repo / ".venv").mkdir()
    (repo / ".venv" / "marker").write_text("venv\n", encoding="utf-8")


# Everything except .git and .worktrees (the ignored directory create adds to).
def snapshot(repo: Path) -> tuple[str, dict[str, str]]:
    status = git(repo, "status", "--porcelain=v1", "-uall")
    hashes = {
        str(p.relative_to(repo)): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(repo.rglob("*"))
        if p.is_file() and not {".git", ".worktrees"} & set(p.relative_to(repo).parts)
    }
    return status, hashes


def run(capsys: pytest.CaptureFixture, *argv: str) -> tuple[int, str, str]:
    code = mw.main(list(argv))
    captured = capsys.readouterr()
    return code, captured.out, captured.err


def create(capsys, repo: Path, label: str = "task") -> dict:
    code, out, err = run(capsys, "create", "--cwd", str(repo), "--label", label)
    assert code == 0, err
    return json.loads(out)


def worktree_paths(repo: Path) -> list[str]:
    return [
        os.path.realpath(line[len("worktree ") :])
        for line in git(repo, "worktree", "list", "--porcelain").splitlines()
        if line.startswith("worktree ")
    ]


def test_create_copies_every_kind_of_change_and_leaves_source_untouched(
    tmp_path, capsys
):
    repo = make_repo(tmp_path / "repo")
    make_dirty(repo)
    before = snapshot(repo)

    info = create(capsys, repo, "My Task")

    dest = Path(info["path"])
    assert dest.name == "mutation-my-task"
    assert git(dest, "diff", "HEAD") == git(repo, "diff", "HEAD")
    assert (dest / "added.txt").read_text() == "added\n"
    assert (dest / "nested" / "untracked.txt").read_text() == "untracked\n"
    assert not (dest / ".venv").exists()
    assert ".venv/" in info["ignored_not_copied"]
    assert info["untracked_copied"] == 1
    assert info["submodules_not_initialized"] is False
    assert snapshot(repo) == before


def test_intent_to_add_file_arrives_with_its_content(tmp_path, capsys):
    # Review evidence-pending item: `git add -N` leaves an empty index entry whose
    # content only exists in the working tree; the copy must still be identical.
    repo = make_repo(tmp_path / "repo")
    (repo / "planned.txt").write_text("planned\n", encoding="utf-8")
    git(repo, "add", "-N", "planned.txt")
    before = snapshot(repo)

    dest = Path(create(capsys, repo)["path"])

    assert (dest / "planned.txt").read_text() == "planned\n"
    assert git(dest, "diff", "HEAD") == git(repo, "diff", "HEAD")
    assert snapshot(repo) == before


def test_clean_working_tree_creates_an_identical_worktree(tmp_path, capsys):
    repo = make_repo(tmp_path / "repo")

    info = create(capsys, repo)

    dest = Path(info["path"])
    assert info["patch_sha256"] == hashlib.sha256(b"").hexdigest()
    assert git(dest, "diff", "HEAD") == ""
    assert git(dest, "rev-parse", "HEAD") == git(repo, "rev-parse", "HEAD")


def test_mutation_in_destination_never_reaches_the_source(tmp_path, capsys):
    # 2026-08-06 / 2026-09-19 shape: the shared tree was read or committed while a
    # mutation was in flight. The mutation must exist only in the throwaway tree.
    repo = make_repo(tmp_path / "repo")
    make_dirty(repo)
    info = create(capsys, repo)
    dest = Path(info["path"])
    source_hash = hashlib.sha256((repo / "a.txt").read_bytes()).hexdigest()
    before = git(repo, "status", "--porcelain=v1", "-uall")

    (dest / "a.txt").write_text("MUTATED\n", encoding="utf-8")

    assert hashlib.sha256((repo / "a.txt").read_bytes()).hexdigest() == source_hash
    assert git(repo, "status", "--porcelain=v1", "-uall") == before
    git(repo, "add", "a.txt", "b.txt", "added.txt")
    git(repo, "commit", "-q", "-m", "work")
    assert git(repo, "show", "HEAD:a.txt") == "a staged\n"


def test_silent_copy_failure_is_detected_and_cleaned_up(tmp_path, capsys, monkeypatch):
    # 2026-08-13 shape: the mutation step silently did not happen (an aliased cp
    # refused the overwrite) and the run looked like a real green. A patch apply
    # that does nothing must fail the checksum comparison, not pass quietly.
    repo = make_repo(tmp_path / "repo")
    make_dirty(repo)
    monkeypatch.setattr(mw, "_apply_patch", lambda dest, patch: None)

    code, out, err = run(capsys, "create", "--cwd", str(repo), "--label", "t")

    assert code == 3
    assert out == ""
    assert "拋棄式 worktree 建立失敗" in err
    assert "第 24 節" in err
    assert worktree_paths(repo) == [os.path.realpath(repo)]
    assert not (repo / ".worktrees" / "mutation-t").exists()


def test_untracked_file_with_wrong_content_is_detected(tmp_path, capsys, monkeypatch):
    # 2026-08-13 shape again, for the untracked-file half of the copy: a copy that
    # leaves different content behind must fail the checksum comparison too.
    repo = make_repo(tmp_path / "repo")
    make_dirty(repo)
    real_copy = mw._copy_untracked

    def corrupting_copy(top, dest, names):
        real_copy(top, dest, names)
        (dest / "nested" / "untracked.txt").write_text("stale\n", encoding="utf-8")

    monkeypatch.setattr(mw, "_copy_untracked", corrupting_copy)

    code, _, err = run(capsys, "create", "--cwd", str(repo), "--label", "t")

    assert code == 3
    assert "nested/untracked.txt" in err
    assert worktree_paths(repo) == [os.path.realpath(repo)]


def test_failed_add_never_touches_a_worktree_another_create_owns(
    tmp_path, capsys, monkeypatch
):
    # Review finding (2026-12-03, no field incident): two creates that pick the
    # same destination. The loser's `git worktree add` fails, and its cleanup must
    # not force-remove the winner's worktree or the work inside it.
    repo = make_repo(tmp_path / "repo")
    winner = Path(create(capsys, repo, "same")["path"])
    (winner / "a.txt").write_text("MUTATION IN PROGRESS\n", encoding="utf-8")
    monkeypatch.setattr(mw, "_choose_destination", lambda top, label: winner)

    code, _, err = run(capsys, "create", "--cwd", str(repo), "--label", "same")

    assert code == 3
    assert "拋棄式 worktree 建立失敗" in err
    assert (winner / "a.txt").read_text() == "MUTATION IN PROGRESS\n"
    assert os.path.realpath(winner) in worktree_paths(repo)
    assert mw._marker_file(os.path.realpath(winner)) is not None


def test_failed_add_never_touches_an_unmarked_worktree(tmp_path, capsys, monkeypatch):
    # Same collision, but the occupant carries no marker (another create that has
    # added its worktree and not yet written the marker, or a user's worktree).
    # Only the "this call added it" guard protects it, since the token check
    # passes over a destination with no marker.
    repo = make_repo(tmp_path / "repo")
    occupant = repo / ".worktrees" / "mutation-same"
    git(repo, "worktree", "add", "-q", "--detach", str(occupant))
    (occupant / "work.txt").write_text("IN PROGRESS\n", encoding="utf-8")
    monkeypatch.setattr(mw, "_choose_destination", lambda top, label: occupant)

    code, _, err = run(capsys, "create", "--cwd", str(repo), "--label", "same")

    assert code == 3
    assert "拋棄式 worktree 建立失敗" in err
    assert (occupant / "work.txt").read_text() == "IN PROGRESS\n"
    assert os.path.realpath(occupant) in worktree_paths(repo)


def test_cleanup_refuses_a_destination_marked_by_another_create(tmp_path, capsys):
    # Same hazard from the cleanup side: even after our own add succeeded, a
    # destination whose marker carries someone else's token is left alone.
    repo = make_repo(tmp_path / "repo")
    other = Path(create(capsys, repo, "other")["path"])

    mw._discard(str(repo), other, "not-the-token-of-that-create")

    assert other.is_dir()
    assert os.path.realpath(other) in worktree_paths(repo)


def test_refuses_when_worktrees_dir_is_not_ignored(tmp_path, capsys):
    repo = make_repo(tmp_path / "repo", ignore="")

    code, _, err = run(capsys, "create", "--cwd", str(repo), "--label", "t")

    assert code == 2
    assert "worktree-automation.md" in err
    assert worktree_paths(repo) == [os.path.realpath(repo)]


def test_refuses_outside_a_git_repo(tmp_path, capsys):
    code, _, err = run(capsys, "create", "--cwd", str(tmp_path), "--label", "t")

    assert code == 2
    assert "不是 git repo" in err


def test_refuses_when_disk_space_is_short(tmp_path, capsys, monkeypatch):
    repo = make_repo(tmp_path / "repo")
    monkeypatch.setattr(shutil, "disk_usage", lambda path: SimpleNamespace(free=0))

    code, _, err = run(capsys, "create", "--cwd", str(repo), "--label", "t")

    assert code == 2
    assert "磁碟空間不足" in err
    assert worktree_paths(repo) == [os.path.realpath(repo)]


def test_existing_destination_gets_a_numeric_suffix(tmp_path, capsys):
    repo = make_repo(tmp_path / "repo")

    first = create(capsys, repo, "same")
    second = create(capsys, repo, "same")
    third = create(capsys, repo, "same")

    assert [Path(i["path"]).name for i in (first, second, third)] == [
        "mutation-same",
        "mutation-same-2",
        "mutation-same-3",
    ]


def test_remove_refuses_a_worktree_it_did_not_create(tmp_path, capsys):
    repo = make_repo(tmp_path / "repo")
    mine = repo / ".worktrees" / "users-own"
    git(repo, "worktree", "add", "-q", "-b", "users-own", str(mine))

    code, _, err = run(capsys, "remove", "--cwd", str(repo), "--path", str(mine))

    assert code == 2
    assert "不是 mutation_worktree.py 建的 worktree" in err
    assert mine.is_dir()
    assert os.path.realpath(mine) in worktree_paths(repo)


def test_remove_deletes_a_dirty_throwaway_worktree_and_is_idempotent(tmp_path, capsys):
    repo = make_repo(tmp_path / "repo")
    info = create(capsys, repo)
    dest = Path(info["path"])
    (dest / "a.txt").write_text("MUTATED\n", encoding="utf-8")
    (dest / "scratch.txt").write_text("new\n", encoding="utf-8")

    code, out, _ = run(capsys, "remove", "--cwd", str(repo), "--path", str(dest))

    assert code == 0
    assert out.strip() == f"removed: {dest}"
    assert not dest.exists()
    assert worktree_paths(repo) == [os.path.realpath(repo)]

    code, out, _ = run(capsys, "remove", "--cwd", str(repo), "--path", str(dest))
    assert code == 0
    assert out.strip() == "already gone"


def test_list_shows_only_worktrees_made_by_create(tmp_path, capsys):
    repo = make_repo(tmp_path / "repo")
    git(
        repo,
        "worktree",
        "add",
        "-q",
        "-b",
        "users-own",
        str(repo / ".worktrees" / "users-own"),
    )
    info = create(capsys, repo)

    code, out, _ = run(capsys, "list", "--cwd", str(repo))

    assert code == 0
    rows = json.loads(out)
    assert [row["path"] for row in rows] == [os.path.realpath(info["path"])]
    assert rows[0]["head"] == info["head"]
    assert rows[0]["created"].endswith("Z")


def test_list_is_empty_when_nothing_was_created(tmp_path, capsys):
    repo = make_repo(tmp_path / "repo")

    code, out, _ = run(capsys, "list", "--cwd", str(repo))

    assert (code, json.loads(out)) == (0, [])
