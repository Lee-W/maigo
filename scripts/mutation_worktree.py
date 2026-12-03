#!/usr/bin/env python3
"""Create, list and remove throwaway worktrees for mutation checks.

背景：變異驗證（暫時改壞 → 確認新測試會紅 → 還原）若直接在共用工作樹裡做，
別人讀到的是變異中的狀態（2026-08-06）、換檔靜默沒發生（2026-08-13）、commit 落進
重新變異的視窗（2026-09-19）。改成從目前工作樹（含未 commit 的修改）複製出一個拋棄式
worktree，變異只在那裡做，共用工作樹從頭到尾沒被改過。

跑（CLI）：

```
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/mutation_worktree.py" create --cwd DIR --label NAME
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/mutation_worktree.py" remove --cwd DIR --path PATH
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/mutation_worktree.py" list --cwd DIR
```

exit code：0 成功；2 前置條件不成立（不是 git repo、`.worktrees/` 沒被忽略、空間不足、
拒絕移除不是本 script 建的 worktree）；3 git 操作或複製驗證失敗（已清理）。

只讀來源工作樹，不寫入它：寫入只發生在目的地與 git 共用目錄的 worktree metadata。
被忽略的檔（虛擬環境、`node_modules`、build 產物）不複製，也刻意不提供 link 選項：
把來源的虛擬環境接過去，editable install 會讓目的地的測試 import 到來源那一份程式碼，
變異就靜默不生效。submodule 與 Git LFS 不處理，只在 JSON 標 `submodules_not_initialized`。
"""

from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import os
import shutil
import subprocess
import sys
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from artifact_path import slugify

MARKER_NAME = "maigo-mutation.json"
IGNORED_LISTING_LIMIT = 20
SPACE_FACTOR = 2

EXIT_PRECONDITION = 2
EXIT_GIT_FAILURE = 3


class _Failure(Exception):
    """A step failed; ``code`` is the exit code to report."""

    def __init__(self, message: str, code: int) -> None:
        super().__init__(message)
        self.code = code


def _git(
    repo: str | Path, *args: str, stdin: bytes | None = None
) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run(
        ["git", "-C", str(repo), *args], input=stdin, capture_output=True, check=False
    )


def _git_ok(repo: str | Path, *args: str, stdin: bytes | None = None) -> bytes:
    done = _git(repo, *args, stdin=stdin)
    if done.returncode != 0:
        detail = done.stderr.decode(errors="replace").strip()
        raise _Failure(f"git {' '.join(args)} 失敗：{detail}", EXIT_GIT_FAILURE)
    return done.stdout


def _split_z(raw: bytes) -> list[str]:
    return [
        os.fsdecode(item) for item in raw.split(b"\0") if item
    ]  # `-z` output ends with a NUL


def _toplevel(cwd: str) -> str:
    done = _git(cwd, "rev-parse", "--show-toplevel")
    if done.returncode != 0:
        raise _Failure(f"{cwd} 不是 git repo", EXIT_PRECONDITION)
    return done.stdout.decode().strip()


def _digest(path: Path) -> str:
    """Content digest of a file, a symlink (its target string) or a directory tree."""
    sha = hashlib.sha256()
    if path.is_symlink():
        sha.update(b"L:" + os.fsencode(os.readlink(path)))
    elif path.is_dir():
        for child in sorted(path.iterdir(), key=lambda p: p.name):
            sha.update(os.fsencode(child.name) + b"=" + _digest(child).encode() + b"\n")
    else:
        sha.update(b"F:" + path.read_bytes())
    return sha.hexdigest()


def _tree_size(top: str, names: list[str]) -> int:
    total = 0
    for name in names:
        try:
            total += os.lstat(os.path.join(top, name)).st_size
        except OSError:
            continue  # tracked but deleted in the working tree
    return total


def _worktree_paths(cwd: str) -> list[str]:
    raw = _git_ok(cwd, "worktree", "list", "--porcelain").decode()
    return [
        os.path.realpath(line[len("worktree ") :])
        for line in raw.splitlines()
        if line.startswith("worktree ")
    ]


def _marker_file(worktree: str) -> Path | None:
    done = _git(worktree, "rev-parse", "--absolute-git-dir")
    if done.returncode != 0:
        return None
    marker = Path(done.stdout.decode().strip()) / MARKER_NAME
    return marker if marker.is_file() else None


def _choose_destination(top: str, label: str) -> Path:
    base = Path(top) / ".worktrees" / f"mutation-{slugify(label) or 'unnamed'}"
    dest, counter = base, 1
    while dest.exists():
        counter += 1
        dest = base.with_name(f"{base.name}-{counter}")
    return dest


def _apply_patch(dest: Path, patch: bytes) -> None:
    # --index so files added in the source (staged) also show up in `git diff HEAD`
    # at the destination; plain apply would leave them untracked and unverifiable.
    _git_ok(dest, "apply", "--binary", "--index", stdin=patch)


def _copy_untracked(top: str, dest: Path, names: list[str]) -> None:
    for name in names:
        source = Path(top) / name.rstrip("/")
        target = dest / name.rstrip("/")
        target.parent.mkdir(parents=True, exist_ok=True)
        if source.is_symlink():
            os.symlink(os.readlink(source), target)
        elif source.is_dir():
            shutil.copytree(source, target, symlinks=True)
        else:
            shutil.copy2(source, target)


def _verify_copy(top: str, dest: Path, patch_sha: str, untracked: list[str]) -> None:
    diff = _git_ok(dest, "diff", "HEAD", "--binary")
    if hashlib.sha256(diff).hexdigest() != patch_sha:
        raise _Failure("目的地的 diff 與來源的 patch 不一致", EXIT_GIT_FAILURE)
    for name in untracked:
        relative = name.rstrip("/")
        copied = dest / relative
        if not (copied.exists() or copied.is_symlink()) or _digest(copied) != _digest(
            Path(top) / relative
        ):
            raise _Failure(
                f"未追蹤檔 {relative} 在目的地與來源不一致", EXIT_GIT_FAILURE
            )


def _marker_token(worktree: str | Path) -> str | None:
    marker = _marker_file(str(worktree))
    if marker is None:
        return None
    try:
        return str(json.loads(marker.read_text(encoding="utf-8")).get("token", ""))
    except (OSError, ValueError):
        return ""


def _write_marker(dest: Path, top: str, head: str, token: str) -> None:
    git_dir = _git_ok(dest, "rev-parse", "--absolute-git-dir").decode().strip()
    created = datetime.datetime.now(datetime.timezone.utc)  # noqa: UP017
    (Path(git_dir) / MARKER_NAME).write_text(
        json.dumps(
            {
                "source": top,
                "head": head,
                "created": created.strftime("%Y-%m-%dT%H:%M:%SZ"),
                "token": token,
            }
        ),
        encoding="utf-8",
    )


def _discard(top: str, dest: Path, token: str) -> None:
    """Remove a destination this create added; never one another create owns."""
    owner = _marker_token(dest)
    if owner is not None and owner != token:
        return  # marked by a different create: not ours to remove
    _git(top, "worktree", "remove", "--force", str(dest))
    _git(top, "worktree", "prune")
    if dest.exists():
        shutil.rmtree(dest, ignore_errors=True)


def _ignored_top_level(top: str) -> list[str]:
    raw = _git_ok(
        top, "ls-files", "-z", "--others", "--ignored", "--exclude-standard",
        "--directory",
    )  # fmt: skip
    entries = [e for e in _split_z(raw) if not e.startswith(".worktrees/")]
    return entries[:IGNORED_LISTING_LIMIT]


def cmd_create(cwd: str, label: str) -> dict[str, object]:
    top = _toplevel(cwd)
    if _git(top, "check-ignore", "-q", ".worktrees/probe").returncode != 0:
        raise _Failure(
            ".worktrees/ 沒有被 git 忽略；先照 skills/git-workflow/references/"
            "worktree-automation.md 的前置檢查處理，再重試。",
            EXIT_PRECONDITION,
        )
    dest = _choose_destination(top, label)

    tracked = _split_z(_git_ok(top, "ls-files", "-z"))
    untracked = _split_z(
        _git_ok(top, "ls-files", "-z", "--others", "--exclude-standard")
    )
    needed = _tree_size(top, tracked + untracked)
    free = shutil.disk_usage(top).free
    if free < SPACE_FACTOR * needed:
        raise _Failure(
            f"磁碟空間不足：需要約 {SPACE_FACTOR * needed} bytes，可用 {free} bytes",
            EXIT_PRECONDITION,
        )

    head_run = _git(top, "rev-parse", "HEAD")
    if head_run.returncode != 0:
        raise _Failure("來源沒有 HEAD commit，無法建立 worktree", EXIT_PRECONDITION)
    head = head_run.stdout.decode().strip()
    patch = _git_ok(top, "diff", "HEAD", "--binary")
    patch_sha = hashlib.sha256(patch).hexdigest()
    ignored = _ignored_top_level(top)

    token = uuid.uuid4().hex
    added = False
    try:
        _git_ok(top, "worktree", "add", "--detach", str(dest), head)
        added = True
        _write_marker(dest, top, head, token)
        if patch:
            _apply_patch(dest, patch)
        _copy_untracked(top, dest, untracked)
        _verify_copy(top, dest, patch_sha, untracked)
    except (_Failure, OSError) as error:
        # Only a destination this call added may be cleaned up: when `add` itself
        # failed the path may belong to another create.
        if added:
            _discard(top, dest, token)
        if added and os.path.realpath(dest) in _worktree_paths(top):
            raise _Failure(
                f"拋棄式 worktree 建立失敗且清理不完整：{error}", EXIT_GIT_FAILURE
            ) from error
        raise _Failure(
            f"拋棄式 worktree 建立失敗：{error}。這次的變異改用 "
            "evidence-discipline 第 24 節的工作樹內做法，並在變異表註明 fallback 與原因。",
            EXIT_GIT_FAILURE,
        ) from error

    return {
        "path": str(dest),
        "head": head,
        "patch_sha256": patch_sha,
        "untracked_copied": len(untracked),
        "ignored_not_copied": ignored,
        "submodules_not_initialized": (Path(top) / ".gitmodules").exists(),
    }


def cmd_remove(cwd: str, path: str) -> str:
    top = _toplevel(cwd)
    target = os.path.realpath(path)
    if target not in _worktree_paths(top):
        if os.path.exists(target):
            raise _Failure(
                "這不是 mutation_worktree.py 建的 worktree，不移除", EXIT_PRECONDITION
            )
        return "already gone"
    if _marker_file(target) is None:
        raise _Failure(
            "這不是 mutation_worktree.py 建的 worktree，不移除", EXIT_PRECONDITION
        )
    _git_ok(top, "worktree", "remove", "--force", target)
    _git_ok(top, "worktree", "prune")
    if target in _worktree_paths(top) or os.path.exists(target):
        raise _Failure(f"移除後 {target} 仍在", EXIT_GIT_FAILURE)
    return f"removed: {path}"


def cmd_list(cwd: str) -> list[dict[str, str]]:
    top = _toplevel(cwd)
    rows: list[dict[str, str]] = []
    for worktree in _worktree_paths(top):
        marker = _marker_file(worktree)
        if marker is None:
            continue
        try:
            data = json.loads(marker.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        rows.append(
            {
                "path": worktree,
                "head": str(data.get("head", "")),
                "created": str(data.get("created", "")),
            }
        )
    return rows


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    create = sub.add_parser(
        "create", help="copy the working tree into a throwaway worktree"
    )
    create.add_argument("--cwd", required=True, help="working tree (absolute path)")
    create.add_argument("--label", required=True, help="short name for the task")
    remove = sub.add_parser("remove", help="remove a worktree made by `create`")
    remove.add_argument("--cwd", required=True, help="working tree (absolute path)")
    remove.add_argument("--path", required=True, help="path returned by `create`")
    listing = sub.add_parser("list", help="list worktrees made by `create`")
    listing.add_argument("--cwd", required=True, help="working tree (absolute path)")
    args = parser.parse_args(argv)

    try:
        if args.command == "create":
            print(json.dumps(cmd_create(args.cwd, args.label), ensure_ascii=False))
        elif args.command == "remove":
            print(cmd_remove(args.cwd, args.path))
        else:
            print(json.dumps(cmd_list(args.cwd), ensure_ascii=False))
    except _Failure as failure:
        print(str(failure), file=sys.stderr)
        return failure.code
    return 0


if __name__ == "__main__":
    sys.exit(main())
