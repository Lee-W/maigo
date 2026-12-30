"""Shared refresh records, errors and identifiers."""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING
from . import board_sync as sync

if TYPE_CHECKING:
    from .board_checkout import LocalRefs


_SAME_REPO_DETAIL_RE = re.compile(r"^i/\d+\.md$")

_URL_RE = re.compile(
    r"^https://github\.com/(?P<owner>[^/]+)/(?P<repo>[^/]+)/(?P<kind>pull|issues)/(?P<number>\d+)/?$"
)
_SHORT_REF_RE = re.compile(r"^(?P<owner>[\w.-]+)/(?P<repo>[\w.-]+)#(?P<number>\d+)$")
CAS_MESSAGE = "{what}在刷新期間被改過，未寫任何檔；直接重跑即可"
CAS2_MESSAGE = (
    "{what}在刷新期間被改過；除了 review.md 的 ack 標記外未寫任何檔，直接重跑即可"
)


class RefreshError(Exception):
    """A refresh stop with a defined exit code (1 reject / 2 CAS / 3 write failure)."""

    def __init__(
        self, code: int, message: str, *, reason: str | None = None, **extra: object
    ) -> None:
        super().__init__(message)
        self.code = code
        self.reason = reason
        self.message = message
        self.extra = extra


@dataclass(frozen=True)
class WeightRule:
    """One `board-weights.txt` rule: exact author login, or a title regex."""

    kind: str  # "author" | "title"
    author: str = ""  # lowercased login (kind == "author")
    pattern: re.Pattern | None = None  # case-insensitive (kind == "title")


# --- data ----------------------------------------------------------------------


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


@dataclass
class Entry:
    origin: str  # "line" | "addition" | "manual"
    url: str
    line: dict | None = None
    plan_line: dict | None = None
    addition: dict | None = None
    excluded: bool = False
    fetch: dict = field(default_factory=dict)

    @property
    def key(self) -> tuple | None:
        return sync.ref_key(self.url)


@dataclass(frozen=True)
class BranchInfo:
    """A PR's head branch as this checkout sees it."""

    name: str
    local: bool | None  # None: not looked up
    worktree: str | None = None  # absolute path
    reused: bool = False  # `worktree` carried over from the old detail file


@dataclass
class Gathered:
    root: Path
    repo: str
    you: str
    now: datetime
    stale_days: int
    board_path: Path
    board_hash: str
    board_text: str
    plan: dict
    entries: list[Entry]
    details: dict[str, bytes | None]
    exclusions: dict
    manual_urls: list[str]
    local_refs: LocalRefs | None = None


@dataclass
class Built:
    board_text: str
    rows_by_section: dict[str, list[dict]]
    detail_writes: list[dict]
    detail_deletes: list[dict]
    ledger_events: list[dict]
    manual_revive_urls: list[str]
    ack_results: list[dict]
    warnings: list[str]
    pending_reviews: list[dict]
    learn_pending: int
    aged: list[dict]
    closed_drops: list[dict]
    snapshot_overrides: dict[str, bool | None] = field(default_factory=dict)
    capped: list[dict] = field(
        default_factory=list
    )  # subset of `aged`: cut by DONE_CAP
    learn_expiring: list[dict] = field(default_factory=list)
    draft_writes: list[dict] = field(default_factory=list)  # own-PR reply drafts
    draft_removals: list[dict] = field(default_factory=list)
    draft_skips: list[dict] = field(default_factory=list)  # label None: whole file
    # applied PR description drafts: url, path and the content hash planned against
    update_draft_deletes: list[dict] = field(default_factory=list)
    update_draft_skips: list[dict] = field(default_factory=list)  # path, state, reason
