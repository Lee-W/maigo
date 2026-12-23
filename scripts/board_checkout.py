"""Which local branch and worktree hold a board row's PR (read-only git queries).

"Could not look" and "looked and it is not there" are different answers: the first one
never renders `本機無` or `無worktree`.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from . import board_state, board_sync as sync
from .board_types import BranchInfo

# A PR opened from a fork's default branch would match your own checkout by name.
_DEFAULT_BRANCHES = frozenset({"main", "master"})

_BRANCH_FACT = re.compile(r"^- Branch：`([^`]+)`", re.MULTILINE)
_REUSED_SUFFIX = "（上次查到的值）"
# only a positive path is ever read back: `無`, `未查` and `有（…）` have no backticks
_WORKTREE_FACT = re.compile(
    rf"^- Worktree：`([^`]+)`(?:{_REUSED_SUFFIX})?$", re.MULTILINE
)


@dataclass(frozen=True)
class LocalRefs:
    branches: frozenset[str]
    worktrees: dict[str, str]  # branch -> worktree path


def load_local_refs(root: Path) -> LocalRefs | None:
    """Local heads and worktrees of the checkout at *root*; `None` when either query fails."""
    try:
        heads = sync.run(
            ["git", "-C", str(root), "for-each-ref",
             "--format=%(refname:lstrip=2)", "refs/heads"]
        )  # fmt: skip
        listing = sync.run(["git", "-C", str(root), "worktree", "list", "--porcelain"])
    except (RuntimeError, OSError, ValueError):
        return None
    worktrees: dict[str, str] = {}
    for block in listing.split("\n\n"):
        path = branch = None
        prunable = False
        for line in block.split("\n"):
            if line.startswith("worktree "):
                path = line.removeprefix("worktree ")
            elif line.startswith("branch refs/heads/"):
                branch = line.removeprefix("branch refs/heads/")
            elif line == "prunable" or line.startswith("prunable "):
                prunable = True  # the directory is gone
        if path and branch and not prunable:
            worktrees.setdefault(branch, path)
    return LocalRefs(frozenset(filter(None, heads.split("\n"))), worktrees)


def previous_checkout(facts: str) -> tuple[str | None, str | None]:
    """`(branch, worktree path)` recorded in an old detail file's fact section."""
    branch = _BRANCH_FACT.search(facts)
    worktree = _WORKTREE_FACT.search(facts)
    return (
        branch[1] if branch else None,
        worktree[1] if worktree else None,
    )


def resolve_branch(
    head_ref: object,
    base_ref: object,
    *,
    own: bool,
    same_repo: bool,
    refs: LocalRefs | None,
    previous: tuple[str | None, str | None] = (None, None),
) -> BranchInfo | None:
    """What a PR row may say about its branch; `None` means say nothing.

    Branches match by name only, never by SHA. The lookup does not apply to a cross-repo
    row or a default / base branch name; it is unavailable when *refs* is `None`, and only
    then is the path found last time carried over.
    """
    if not isinstance(head_ref, str) or not board_state.displayable_branch(head_ref):
        return None
    applies = same_repo and head_ref not in _DEFAULT_BRANCHES and head_ref != base_ref
    if applies and refs is not None:
        if head_ref in refs.branches:
            return BranchInfo(head_ref, True, refs.worktrees.get(head_ref))
        return BranchInfo(head_ref, False) if own else None
    old_branch, old_path = previous
    if applies and old_branch == head_ref and old_path:
        return BranchInfo(head_ref, None, old_path, reused=True)
    return BranchInfo(head_ref, None) if own else None


def checkout_marker(info: BranchInfo) -> str | None:
    """The token after `🌿<branch>` on the board line; `None` when nothing was looked up."""
    if info.worktree is not None:
        directory = Path(info.worktree).name
        if directory == info.name:
            return board_state.WORKTREE_GLYPH
        token = "".join(
            "_" if c.isspace() or not c.isprintable() else c for c in directory
        )
        return f"{board_state.WORKTREE_GLYPH}{token}"
    if info.local is None:
        return None
    return board_state.NO_WORKTREE if info.local else board_state.NO_LOCAL_BRANCH


def fact_lines(info: BranchInfo) -> list[str]:
    """The `- Branch：` / `- Worktree：` lines of a detail file."""
    missing = "（本機沒有）" if info.local is False else ""
    path = info.worktree
    if path is None:
        shown = "未查" if info.local is None else "無"
    elif not path.isprintable() or "`" in path:
        shown = "有（路徑含特殊字元，無法顯示）"
    else:
        shown = f"`{path}`" + (_REUSED_SUFFIX if info.reused else "")
    return [f"- Branch：`{info.name}`{missing}", f"- Worktree：{shown}"]
