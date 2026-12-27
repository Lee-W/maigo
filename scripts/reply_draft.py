"""
Drop the resolved inline threads from a reply draft. Pure: no file access, no `gh`.

A section goes only when it is a field list around at most one fence, every thread linked
outside the fence is resolved, and the last comment in each of them is yours; every
doubtful shape is kept. A leftover section costs a second look, a wrongly removed one
loses a reply that was never posted. The `— inline ·` heading and the `- **連結**：` line
come from the template in
`skills/github-reply-draft/references/comment-fetch-and-triage.md`.

Known limit: when a reply lacks its closing fence and a stray one follows later, the text
in between reads as part of the reply. It holds the section back only with a heading (`#`
to `######` and a space, or a `=` underline), a link to a thread that is not resolved, or
a link field. A `---` underline, `##` without a space or a bold line is not a heading.
Any other text goes with the section and is not listed; the draft's backup still has it.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from .board_render import _FENCE_LINE


_INLINE_MARK = "— inline ·"
# `**連結**：` or `**連結：**`, with either colon.
_LINK_FIELD_RE = re.compile(r"\s*- \*\*連結[：:]?\*\*")
_DISCUSSION_MARK = "#discussion_r"
_DISCUSSION_LINK_RE = re.compile(
    r"https://github\.com/(?P<owner>[^/\s<>()]+)/(?P<repo>[^/\s<>()]+)"
    r"/pull/(?P<number>\d+)#discussion_r(?P<id>\d+)(?!\w)"
)
# The `#r<id>` spellings of a review-comment link (files, changes, commits): they cannot
# be matched to a thread.
_SHORT_LINK_RE = re.compile(r"(?:github\.com/|/(?:files|changes))[^\s<>()]*#r\d")
_OTHER_ANCHORS = ("#issuecomment-", "#pullrequestreview-")
# A field is a bullet with a bold label and a colon, `**label**：` or `**label：**`.
# Drafts name their fields freely; any other line is taken to be hand-written.
_FIELD_RE = re.compile(r"- \*\*(?:(?!\*\*).)+?(?:[：:]\*\*|\*\*[：:])")
_HEADING_RE = re.compile(r"\s*#{1,6}(?:\s|$)")
_SETEXT_UNDERLINE_RE = re.compile(r"\s*=+\s*")
# How GitHub writes every time. Times of this one shape compare as strings.
_TIME_RE = re.compile(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ")
# `T1（R2）` is thread T1 in review round 2, not a second thread.
_ROUND_NOTE_RE = re.compile(r"[（(]\s*R\d+\s*[)）]")
_NO_REPLY_MARK = "不必回覆"
# Table rows are only ever removed from the preamble or from this section.
_INDEX_HEADING = "## 對照表"


@dataclass(frozen=True)
class RemovedSection:
    label: str
    comment_ids: tuple[str, ...]


@dataclass(frozen=True)
class KeptSection:
    """A section whose link is resolved but which something else holds back."""

    label: str
    reason: str


@dataclass(frozen=True)
class PruneResult:
    text: str
    removed: list[RemovedSection] = field(default_factory=list)
    removed_rows: int = 0
    kept: list[KeptSection] = field(default_factory=list)
    skipped: str | None = None  # why the whole file was left alone


@dataclass(frozen=True)
class _Line:
    raw: str
    bare: str
    kind: str  # "text" (outside fences) | "open" | "inside" | "close"


def _last_comment_is_by(you: str | None, comments: list[dict]) -> bool:
    """False as well when the login, an author or a usable time is missing."""
    times = [comment.get("createdAt") or "" for comment in comments]
    if not you or not times or not all(_TIME_RE.fullmatch(time) for time in times):
        return False
    newest = max(times)
    return all(
        ((comment.get("author") or {}).get("login") or "").lower() == you.lower()
        for comment, time in zip(comments, times)
        if time == newest
    )


class _Threads:
    """Comment links of one PR, mapped to their thread and its resolution."""

    def __init__(
        self, owner: str, repo: str, number: str, threads: list[dict], you: str | None
    ) -> None:
        self._pr = (owner.lower(), repo.lower(), str(number))
        self._thread_of: dict[str, int] = {}
        self.resolved: list[bool] = []
        self.answered: list[bool] = []  # whether the last comment is by `you`
        for index, thread in enumerate(threads):
            comments = thread.get("comments") or []
            self.resolved.append(thread.get("isResolved") is True)
            self.answered.append(_last_comment_is_by(you, comments))
            for comment in comments:
                for thread_link in self._links(comment.get("url") or ""):
                    self._thread_of[thread_link] = index

    def _links(self, text: str) -> list[str]:
        """Comment ids of the full links in *text* that belong to this PR."""
        return [
            m["id"]
            for m in _DISCUSSION_LINK_RE.finditer(text)
            if (m["owner"].lower(), m["repo"].lower(), m["number"]) == self._pr
        ]

    def linked(self, text: str) -> list[tuple[str, int]]:
        """(comment id, thread) for every link in *text* that matches a known thread."""
        return [
            (i, self._thread_of[i]) for i in self._links(text) if i in self._thread_of
        ]

    def all_resolved(self, line: str) -> bool:
        """Whether every `#discussion_r` in *line* is a link to a resolved thread."""
        found = self.linked(line)
        return len(found) == line.count(_DISCUSSION_MARK) and all(
            self.resolved[thread] for _, thread in found
        )

    def links_unresolved(self, line: str) -> bool:
        """Whether *line* links to a thread of this PR that is open or unknown."""
        return any(
            i not in self._thread_of or not self.resolved[self._thread_of[i]]
            for i in self._links(line)
        )


def _scan(text: str) -> list[_Line] | str:
    """Lines with their fence state, or why the fences cannot be trusted."""
    lines: list[_Line] = []
    fence: str | None = None
    for raw in re.findall(r"[^\n]*\n|[^\n]+$", text):
        bare = raw.rstrip("\r\n")
        marker = _FENCE_LINE.match(bare)
        kind = "text" if fence is None else "inside"
        if marker and fence is None:
            if marker[1][0] == "`" and "`" in marker[2]:
                return "有一行無法判定是不是 code fence"
            fence, kind = marker[1], "open"
        elif (
            marker
            and fence is not None
            and marker[1][0] == fence[0]
            and len(marker[1]) >= len(fence)
        ):
            # Either of these means a fence was probably not closed where it seems to.
            if marker[2].strip():
                return "code fence 裡又開了一個 code fence，前一個可能沒收好"
            indented = bare.expandtabs(4)
            if len(indented) - len(indented.lstrip()) >= 4:
                return "code fence 裡有縮排 4 格以上的收尾行，無法判定是不是收尾"
            fence, kind = None, "close"
        lines.append(_Line(raw, bare, kind))
    if fence is not None:
        return "code fence 沒有關閉"
    return lines


def _sections(lines: list[_Line]) -> list[range]:
    """One range per `## ` section; an H1 or the next H2 ends it."""
    starts = [
        i
        for i, line in enumerate(lines)
        if line.kind == "text" and line.bare.startswith(("# ", "## "))
    ]
    return [
        range(start, end)
        for start, end in zip(starts, starts[1:] + [len(lines)])
        if lines[start].bare.startswith("## ")
    ]


def _off_template(section: list[_Line]) -> str | None:
    """Why the lines around the fence are not a field list."""
    body = section[1:]
    filled = [i for i, line in enumerate(body) if line.bare.strip()]
    if filled and body[filled[-1]].bare.rstrip() == "---":
        del body[filled[-1]]  # one closing rule
    after_fence = in_field = False
    for line in body:
        if line.kind != "text" or not line.bare.strip():
            after_fence = after_fence or line.kind == "close"
            in_field = False
        elif after_fence:
            return "回覆區塊之後還有內容"
        elif _FIELD_RE.match(line.bare):
            in_field = True
        elif not (
            in_field
            and line.bare.startswith((" ", "\t"))
            and not line.bare.lstrip().startswith(("#", "|"))
        ):
            return "節內有欄位以外的內容"
    return None


def _has_heading(lines: list[str]) -> bool:
    return any(_HEADING_RE.match(line) for line in lines) or any(
        above.strip() and _SETEXT_UNDERLINE_RE.fullmatch(line)
        for above, line in zip(lines, lines[1:])
    )


def _is_thread_field(line: str) -> bool:
    """Whether a line found inside a fence looks like a field of the next section."""
    return bool(
        _LINK_FIELD_RE.match(line)
        or (
            _FIELD_RE.match(line.lstrip())
            and any(mark in line for mark in (_DISCUSSION_MARK, *_OTHER_ANCHORS))
        )
    )


def _blocker(section: list[_Line], threads: _Threads) -> str | None:
    """Why a section with a resolved link must still be kept."""
    outside = [line.bare for line in section if line.kind == "text"]
    if not all(threads.all_resolved(line) for line in outside):
        return "節內有未解決或對不上的 thread 連結"
    if not all(
        threads.answered[t] for line in outside for _, t in threads.linked(line)
    ):
        return "已 resolved，但 thread 最後一則不是你的留言（或無法確認是誰的）"
    title = _ROUND_NOTE_RE.sub("", outside[0].split(_INLINE_MARK)[0])
    if len(re.findall(r"\d+", title)) > 1:
        return "標題含兩個以上的編號"
    if any(anchor in line for line in outside for anchor in _OTHER_ANCHORS):
        return "節內有 conversation 或 review 摘要的連結"
    if any(_SHORT_LINK_RE.search(line) for line in outside):
        return "節內有其他寫法的 review comment 連結"
    if any("<!--" in line or "-->" in line for line in outside):
        return "節內有 HTML 註解標記"
    inside = [line.bare for line in section if line.kind == "inside"]
    if _has_heading(inside):
        return (
            "回覆區塊裡有標題，無法確定這一節到哪裡結束"
            "（`#` 加空白開頭的行都算，包括程式碼註解；`=` 底線也算）"
        )
    if any(threads.links_unresolved(line) for line in inside):
        return "回覆區塊裡連到還沒 resolved 或對不上的 thread，無法確定這一節到哪裡結束"
    if any(_is_thread_field(line) for line in inside):
        return "回覆區塊裡有另一節的欄位，code fence 可能沒收好"
    fences = sum(line.kind == "open" for line in section)
    if fences > 1:
        return "節內有多個 fenced block"
    if fences and any(_NO_REPLY_MARK in line for line in outside):
        return "標了不必回覆卻有 fenced block"
    return _off_template(section)


def prune(
    text: str,
    owner: str,
    repo: str,
    number: str,
    threads: list[dict],
    you: str | None,
) -> PruneResult:
    """
    Remove the inline sections and table rows whose threads are resolved.

    `threads` is the PR's complete `reviewThreads` list, each comment carrying its `url`,
    `author` and `createdAt`. `you` is your login; without it nothing is removed.
    Every line that survives is byte for byte the input line, in the input order.
    """
    lines = _scan(text)
    if isinstance(lines, str):
        return PruneResult(text, skipped=lines)
    known = _Threads(owner, repo, number, threads, you)

    removed: list[RemovedSection] = []
    kept: list[KeptSection] = []
    dropped: set[int] = set()  # line numbers
    removed_threads: set[int] = set()
    held_threads: set[int] = set()  # still linked by a section that stays
    for span in _sections(lines):
        section = [lines[i] for i in span]
        outside = [line.bare for line in section if line.kind == "text"]
        link_lines = [ln for ln in outside if _LINK_FIELD_RE.match(ln)]
        linked = [pair for line in link_lines for pair in known.linked(line)]
        own_threads = {thread for _, thread in linked}
        if len(own_threads) > 1 and not all(known.resolved[t] for t in own_threads):
            return PruneResult(text, skipped="有一節的連結同時指到未解決的 thread")

        heading = section[0].bare[3:]
        label = heading.split(_INLINE_MARK)[0].strip()
        eligible = (
            _INLINE_MARK in heading
            and linked
            and all(known.all_resolved(line) for line in link_lines)
        )
        reason = _blocker(section, known) if eligible else None
        touched = {
            thread
            for line in outside
            if not line.lstrip().startswith("|")
            for _, thread in known.linked(line)
        }
        if eligible and reason is None:
            ids = tuple(dict.fromkeys(comment_id for comment_id, _ in linked))
            removed.append(RemovedSection(label, ids))
            dropped.update(span)
            removed_threads |= touched
        else:
            held_threads |= touched
            if reason:
                kept.append(KeptSection(label, reason))

    gone = removed_threads - held_threads
    rows = 0
    under: str | None = None  # None: the preamble, before the first `## `
    for i, line in enumerate(lines):
        if line.kind != "text":
            continue
        bare = line.bare
        if bare.startswith("## ") or (bare.startswith("# ") and under is not None):
            under = bare.rstrip()
        if under not in (None, _INDEX_HEADING):
            continue
        if not bare.lstrip().startswith("|"):
            continue
        if not known.all_resolved(bare):
            continue
        linked = known.linked(bare)
        if (
            linked
            and all(thread in gone for _, thread in linked)
            and not any(anchor in bare for anchor in _OTHER_ANCHORS)
            and not _SHORT_LINK_RE.search(bare)
        ):
            dropped.add(i)
            rows += 1

    new_text = "".join(line.raw for i, line in enumerate(lines) if i not in dropped)
    return PruneResult(new_text, removed, rows, kept)
