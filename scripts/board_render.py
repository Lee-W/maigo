"""Render board rows, detail files and local notes."""

from __future__ import annotations

import os
import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Literal
from . import artifact_path, board_state, board_sync as sync
from .board_types import BranchInfo, _URL_RE
from .board_checkout import fact_lines


SECTIONS = ("🎯", "👀", "⏳", "✅")
SECTION_TITLES = {
    "🎯": "## 🎯 我的下一件",
    "👀": "## 👀 待我 review",
    "⏳": "## ⏳ 等別人",
    "✅": "## ✅ 最近結案",
}
ACTION_SECTIONS = ("🎯", "👀")  # numbered, rank-sorted; the other two are reference
# Display columns budget, measured as if the detail path still sat before ` — ` (the path now
# closes the line, but the threshold stays where it was; best effort).
LINE_BUDGET = 80
BADGE_ORDER = board_state.BADGE_ORDER

NOTE_MAX = 80
JUDGMENT_HEADING = "## 判斷"
_FENCE_LINE = re.compile(r"^\s*(`{3,}|~{3,})(.*)$")
NEW_PRESERVED = "## 判斷\n\n## 筆記\n\n<!-- 手寫區 -->\n"
UNREACHABLE = "抓不到"
ERROR_NOTE_PREFIX = "（gh 失敗："

# --- pure rendering (no I/O) ---------------------------------------------------


def _merge_author_pending(note: str | None, has_author: bool) -> str | None:
    """
    Fold `作者待補` into the one allowed `（旁註）`; drop it once an author is known.

    The body grammar admits a single note group, so the marker joins the existing
    note with `；` instead of sitting next to it. Idempotent.
    """
    parts = [part for part in sync.note_segments(note) if part != sync.AUTHOR_PENDING]
    if not has_author:
        parts.append(sync.AUTHOR_PENDING)
    return f"（{'；'.join(parts)}）" if parts else None


def strip_duplicate_verdict_note(note: str | None, verdict: str | None) -> str | None:
    """
    Drop the segments of a `（a；b）` note that merely repeat the report verdict.

    A segment goes only when, trimmed, it equals `本地 <verdict>` exactly (`verdict` is the
    report's current one). Everything else — `本地 NEEDS_CHANGES，must-fix 5`, a different
    verdict word, ASCII parens — stays byte for byte; remaining segments rejoin with `；`
    and an empty note disappears.
    """
    if not note or not verdict:
        return note
    segments = sync.note_segments(note)
    kept = [seg for seg in segments if seg.strip() != f"本地 {verdict}"]
    if len(kept) == len(segments):
        return note
    kept = [seg for seg in kept if seg.strip()]  # 退場後留下的空段不留空括號
    return f"（{'；'.join(kept)}）" if kept else None


def author_token(author: str | None) -> str:
    """`@login` when known, else the pending marker; never a bare `@`."""
    return f"@{author}" if author else f"（{sync.AUTHOR_PENDING}）"


def render_line(
    *,
    number: int | None,
    checked: bool,
    type: str,  # noqa: A002 - mirrors the grammar's field name
    status: str,
    note: str | None,
    author: str | None,
    badges: list[str],
    detail: str,
    title: str,
    action: str | None = None,
    size: str | None = None,
    ended: str | None = None,
    result: str | None = None,
    branch: str | None = None,
    checkout: str | None = None,
) -> str:
    """One board line per work-board references/format-spec.md §1「行文法」: `… — [<title> ]<detail>`.

    The detail path is the last token of the line (one ASCII space before it, nothing after
    it), so `$` then `gf` lands on it. `action` / `size` (🎯/👀 rows) and `ended` (✅ rows)
    sit between the badges and ` — `. The head plus ` <detail>` is kept within `LINE_BUDGET`
    display columns by dropping `→action` first; note, author, size, detail and title are
    never cut, so a line with a very long note can still run over (best effort).
    `result` (review verdict / 已核准, in the `→action` slot) takes priority over size: a row
    with a result drops `+A/-D` first when over budget and never cuts the result (nor its
    `上次 ` prefix, which would turn a stale verdict into a current-looking one).
    `🌿<branch>[ <checkout>]` closes the head; it is never cut and is not measured against the
    budget, so adding it changes nothing about what else is dropped.
    """
    prefix = f"{number}. " if number is not None else "- "
    note = _merge_author_pending(note, bool(author))
    line = f"{prefix}[{'x' if checked else ' '}] {type} {status}{note or ''}"
    if author:
        line += f" @{author}"
    shown = "".join(b for b in BADGE_ORDER if b in badges)
    if shown:
        line += f" {shown}"

    def head(act: str | None, shown_size: str | None = size) -> str:
        extras = [f"→{act}" if act else None, result, shown_size, ended]
        return line + "".join(f" {extra}" for extra in extras if extra)

    def measured(act: str | None, shown_size: str | None = size) -> int:
        return board_state.display_width(f"{head(act, shown_size)} {detail}")

    lead = head(action)
    if result:
        if measured(action) > LINE_BUDGET:
            lead = head(action, None)
    elif action and measured(action) > LINE_BUDGET:
        lead = head(None)
    if branch:
        lead += f" {board_state.BRANCH_GLYPH}{branch}"
        if checkout:
            lead += f" {checkout}"
    clean_title = " ".join(title.split())
    tail = f"{clean_title} {detail}" if clean_title else detail
    return f"{lead} — {tail}".rstrip()


def render_row(row: dict, number: int | None, section: str) -> str:
    """`render_line` for one row dict (shared by the board body and the summary).

    The section decides which derived fields show: `→action` and size only in 🎯/👀,
    the closing date only in ✅, none in ⏳. The branch field shows outside ✅ on PR rows.
    """
    actionable = section in ACTION_SECTIONS
    local = section != "✅" and row["type"] != "🐛"
    return render_line(
        number=number,
        checked=row["checked"],
        type=row["type"],
        status=row["status"],
        note=row.get("note"),
        author=row.get("author"),
        badges=row["badges"],
        detail=row["detail"],
        title=row["title"],
        action=row.get("action") if actionable else None,
        result=row.get("result") if actionable else None,
        size=row.get("size") if actionable else None,
        ended=row.get("ended") if section == "✅" else None,
        branch=row.get("branch") if local else None,
        checkout=row.get("checkout") if local else None,
    )


def count_learn_pending(rows: list[dict]) -> int:
    """Rows that are (`[x]` or `🔖`) and have no `🧠` (work-board references/format-spec.md §1, learning-gate.md §5)."""
    return sum(
        1
        for row in rows
        if (row["checked"] or "🔖" in row["badges"]) and "🧠" not in row["badges"]
    )


def render_board(
    *,
    repo: str,
    refreshed_at_local: str,
    rows_by_section: dict[str, list[dict]],
    learn_pending_count: int,
) -> str:
    """Whole board.md per work-board references/format-spec.md §1「Sections」; 🎯 and 👀 are each numbered from 1."""
    counts = {s: len(rows_by_section.get(s, [])) for s in SECTIONS}
    header = (
        f"> 最後刷新：{refreshed_at_local} ｜ 🎯 {counts['🎯']} ｜ 👀 {counts['👀']} ｜ "
        f"⏳ {counts['⏳']} ｜ ✅ {counts['✅']}"
    )
    if learn_pending_count > 0:
        header += f" ｜ 🧠 待學習盤點 {learn_pending_count}"
    out = [f"# Work Board — {repo}", "", header, ""]
    blocks: list[list[str]] = []
    for section in SECTIONS:
        rows = rows_by_section.get(section, [])
        block = [f"{SECTION_TITLES[section]}（{len(rows)}）"]
        if rows:
            block.append("")
            for index, row in enumerate(rows, start=1):
                block.append(
                    render_row(
                        row, index if section in ACTION_SECTIONS else None, section
                    )
                )
        blocks.append(block)
    for index, block in enumerate(blocks):
        if index:
            out.append("")
        out.extend(block)
    return "\n".join(out) + "\n"


def split_detail(text: str) -> tuple[str, str]:
    """Split at the first line that is exactly `## 判斷`; `preserved` is that line to EOF."""
    offset = 0
    for line in text.split("\n"):
        if line.rstrip("\r") == JUDGMENT_HEADING:
            facts = text[:offset]
            if any(ln.startswith("## ") for ln in facts.split("\n")):
                # generated facts never contain a `## ` heading: hand-written
                # content sits above `## 判斷` and would be overwritten
                raise ValueError(
                    f"`{JUDGMENT_HEADING}` 之前有 `## ` 段落（手寫內容會被覆蓋）；請把它移到 `## 筆記` 之後"
                )
            return facts, text[offset:]
        offset += len(line) + 1
    raise ValueError(f"細節檔缺少 `{JUDGMENT_HEADING}` 行")


def collapse_blank_runs(text: str) -> str:
    """Squeeze runs of blank lines outside code fences to one plain blank line.

    A formatter (MD012, MD009) rewrites consecutive blank lines and trailing whitespace,
    so a preserved area written by an older template would be re-edited on every save.
    Outside code fences a whitespace-only line becomes an empty line (a CRLF file keeps
    its `\\r`) and only the first of each run is kept; a run at the end of the text is
    dropped, leaving the single final newline. Fenced code and every other byte stay put.
    A run followed by a line indented 4+ spaces or a tab is left untouched (it may be an
    indented code block, which a formatter does not rewrite). A fence opens on any
    indentation and closes only on a same-character fence at least as long with nothing
    but whitespace after it, so an unclosed or odd fence errs towards
    leaving blank lines alone.
    """
    ends_with_newline = text.endswith("\n")
    lines = text.split("\n")
    if ends_with_newline:
        lines.pop()
    out: list[str] = []
    fence: str | None = None
    pending_blank = False
    i = 0
    while i < len(lines):
        line = lines[i]
        marker = _FENCE_LINE.match(line)
        if marker:
            if fence is None:
                fence = marker[1]
            elif (
                marker[1][0] == fence[0]
                and len(marker[1]) >= len(fence)
                and not marker[2].strip()
            ):
                fence = None
        if fence is None and not marker and not line.strip():
            j = i
            while j < len(lines) and not lines[j].strip():
                j += 1
            if j < len(lines) and lines[j].startswith(("    ", "\t")):
                out.extend(
                    lines[i:j]
                )  # may be an indented code block: leave the run alone
                pending_blank = False
            else:
                out.append("\r" if line.endswith("\r") else "")
                pending_blank = True
            i = j
            continue
        pending_blank = False
        out.append(line)
        i += 1
    if ends_with_newline:
        if pending_blank and len(out) > 1:
            out.pop()
        out.append("")
    return "\n".join(out)


# --- own-PR why / what (PR description and local run summary) -------------------------
#
# Every source is free-form multi-line markdown, but the fact section may not hold a
# line starting with `## ` and must stay a formatter fixed point. So source text is
# always flattened to one line and only ever placed inside `- <field>：` list items
# (or their two-space sub-items): no emitted line can start with `## `.

BODY_FIELD_MAX = 200
CLOSING_ISSUES_MAX = 5
_WHY_HEADINGS = frozenset({"why", "為什麼", "動機", "motivation", "背景"})
_WHAT_HEADINGS = frozenset({"what", "做了什麼", "changes", "summary", "變更"})
_HEADING_LINE = re.compile(r"^(#{1,6})\s+(.*?)\s*$")
_HTML_TAG_RE = re.compile(r"</?(?![A-Za-z][A-Za-z0-9+.-]*:)[A-Za-z][^>]*>")
_HTML_COMMENT_RE = re.compile(r"<!--.*?-->", re.DOTALL)
_LIST_MARKER_RE = re.compile(r"^(?:[-*+]|\d+[.)])\s+")


def _clean_body_lines(text: str) -> list[str]:
    """Drop fenced code, HTML comments, table rows, image lines, whole-line HTML and
    inline HTML tags from `text`; returns the remaining lines (headings kept)."""
    kept: list[str] = []
    fence: str | None = None
    for line in text.splitlines():
        marker = _FENCE_LINE.match(line)
        if marker:
            if fence is None:
                fence = marker[1]
            elif (
                marker[1][0] == fence[0]
                and len(marker[1]) >= len(fence)
                and not marker[2].strip()
            ):
                fence = None
            continue
        if fence is None:
            kept.append(line)
    decommented = _HTML_COMMENT_RE.sub("", "\n".join(kept))
    out: list[str] = []
    for line in decommented.splitlines():
        stripped = line.strip()
        if stripped.startswith(("|", "![", "<")):
            continue
        out.append(_HTML_TAG_RE.sub("", line))
    return out


def _encodable(text: str) -> str:
    """`text` with characters UTF-8 cannot encode (lone surrogates from a JSON `\\ud800`
    escape) replaced by `?`, so writing the detail file cannot raise."""
    return text.encode("utf-8", "replace").decode("utf-8")


def _one_line(text: str) -> str:
    """Collapse every whitespace run (newlines, `\\r`, tabs included) to one space; the
    single choke point every PR body / summary field passes through."""
    return _encodable(" ".join(text.split()))


def _clip(text: str | None) -> str | None:
    """One-line `text` capped at `BODY_FIELD_MAX` characters; empty becomes `None`."""
    if text is None:
        return None
    flat = _one_line(text)
    if not flat:
        return None
    if len(flat) > BODY_FIELD_MAX:
        return flat[: BODY_FIELD_MAX - 1] + "…"
    return flat


def _join_fragments(lines: Sequence[str]) -> str | None:
    """List items each start a fragment; other lines continue the current one;
    fragments are joined with `；`."""
    fragments: list[list[str]] = []
    for line in lines:
        stripped = line.strip()
        if not stripped:
            continue
        marker = _LIST_MARKER_RE.match(stripped)
        if marker:
            fragments.append([stripped[marker.end() :]])
        elif fragments:
            fragments[-1].append(stripped)
        else:
            fragments.append([stripped])
    flat = [_one_line("\n".join(f)) for f in fragments]
    joined = "；".join(f for f in flat if f)
    return joined or None


def _section_text(lines: Sequence[str], headings: frozenset[str]) -> str | None:
    """Body of the first heading whose lowercased title (trailing colon dropped) is in
    `headings`, up to the next heading of the same or a higher level; sub-heading lines
    are dropped, their content kept. `None` when absent or empty."""
    start: int | None = None
    level = 0
    for index, line in enumerate(lines):
        match = _HEADING_LINE.match(line.strip())
        if match and match[2].rstrip(":：").strip().lower() in headings:
            start, level = index + 1, len(match[1])
            break
    if start is None:
        return None
    body: list[str] = []
    for line in lines[start:]:
        match = _HEADING_LINE.match(line.strip())
        if match:
            if len(match[1]) <= level:
                break
            continue
        body.append(line)
    return _join_fragments(body)


def extract_why_what(
    body: str | None,
) -> tuple[str | None, str | None, str | None]:
    """`(why, what, summary)` from a PR description; `summary` (the first non-heading
    paragraph) is only set when neither a Why nor a What section exists."""
    if not body or not body.strip():
        return None, None, None
    lines = _clean_body_lines(body)
    why = _clip(_section_text(lines, _WHY_HEADINGS))
    what = _clip(_section_text(lines, _WHAT_HEADINGS))
    if why or what:
        return why, what, None
    paragraph: list[str] = []
    for line in lines:
        if _HEADING_LINE.match(line.strip()):
            continue
        if line.strip():
            paragraph.append(line)
        elif paragraph:
            break
    return None, None, _clip(_join_fragments(paragraph))


def format_closing_issues(refs: Sequence[dict] | None, url: str) -> str | None:
    """`#12` for an issue in the PR's repo, `owner/repo#7` for another; de-duplicated in
    order, at most `CLOSING_ISSUES_MAX` shown. `None` when there is nothing to show."""
    if not isinstance(refs, list):
        return None
    match = _URL_RE.match(url)
    own = (match["owner"].lower(), match["repo"].lower()) if match else None
    seen: set[tuple[str, str, int]] = set()
    shown: list[str] = []
    for ref in refs:
        number = ref.get("number") if isinstance(ref, dict) else None
        if not isinstance(number, int) or isinstance(number, bool):
            continue
        repository = ref.get("repository") or {}
        owner = (repository.get("owner") or {}).get("login")
        name = repository.get("name")
        if owner and name:
            key = (owner.lower(), name.lower())
        elif own:
            key = own
        else:
            continue
        if (*key, number) in seen:
            continue
        seen.add((*key, number))
        shown.append(
            f"#{number}" if key == own else _encodable(f"{owner}/{name}#{number}")
        )
    if not shown:
        return None
    text = "、".join(shown[:CLOSING_ISSUES_MAX])
    if len(shown) > CLOSING_ISSUES_MAX:
        text += f"…等 {len(shown)} 項"
    return text


@dataclass(frozen=True)
class SelfNotes:
    """The author's own why/what for a PR, from a local run summary or plan Goal.

    `rel` is the source path relative to `.maigo/` (e.g. `pr/40/summary-2.md`)."""

    rel: str
    kind: Literal["summary", "plan"]
    why: str | None
    what: str | None


def _read_text(path: Path) -> str | None:
    try:
        return path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None


def _pick_latest(directory: Path, stem: str) -> Path | None:
    """The newest `<stem>.md` / `<stem>-<n>.md` in `directory`: highest number wins
    (the unnumbered file counts as 1 and wins a tie), so `-10` beats `-2`."""
    pattern = re.compile(rf"^{re.escape(stem)}(?:-([1-9]\d*))?\.md$")
    best: tuple[tuple[int, bool], Path] | None = None
    try:
        for path in directory.iterdir():
            match = pattern.match(path.name)
            if not match or not is_listable_name(path.name) or not path.is_file():
                continue
            key = (int(match[1] or 1), match[1] is None)
            if best is None or key > best[0]:
                best = (key, path)
    except OSError:
        return None
    return best[1] if best else None


def find_self_notes(
    maigo_dir: Path, ident: str | None, head_ref: str | None
) -> SelfNotes | None:
    """Local why/what for a PR: `pr/<ident>/` first, then `topic/<slug>/` (slug from the
    head branch via `artifact_path.slugify`). A summary (`## 為什麼做`／`## 做了什麼`)
    anywhere beats any plan (`## Goal`, why only). Read-only; unreadable files count as
    absent."""
    directories: list[Path] = []
    if ident:
        directories.append(maigo_dir / "pr" / ident)
    slug = artifact_path.slugify(head_ref) if head_ref else None
    if slug:
        directories.append(maigo_dir / "topic" / slug)
    directories = [d for d in directories if is_listable_name(d.name)]
    kinds: tuple[Literal["summary", "plan"], ...] = ("summary", "plan")
    for kind in kinds:
        for directory in directories:
            path = _pick_latest(directory, kind)
            text = _read_text(path) if path else None
            if path is None or text is None:
                continue
            lines = _clean_body_lines(text)
            if kind == "summary":
                why = _clip(_section_text(lines, frozenset({"為什麼做"})))
                what = _clip(_section_text(lines, frozenset({"做了什麼"})))
            else:
                why = _clip(_section_text(lines, frozenset({"goal"})))
                what = None
            if why or what:
                return SelfNotes(
                    path.relative_to(maigo_dir).as_posix(), kind, why, what
                )
    return None


def render_detail_facts(
    *,
    type: str,  # noqa: A002
    status: str,
    title: str,
    url: str,
    additions: int | None,
    deletions: int | None,
    author: str | None,
    next_action: str | None,
    number: int | None,
    last_reviewed_at: str | None,
    review_time_source: str | None,
    acknowledged_at: str | None,
    load_command: str | None = None,
    result: str | None = None,
    related_files: Sequence[str] = (),
    review_threads: list[dict] | None = None,
    pr_body: str | None = None,
    closing_issues: Sequence[dict] | None = None,
    self_notes: SelfNotes | None = None,
    branch: BranchInfo | None = None,
) -> str:
    """The fact section (everything before `## 判斷`), work-board references/format-spec.md §1a; ends with a blank line.

    Only for `🔀` (own PR), between `- 連結：` and `- 規模：`: `pr_body` becomes the
    `- 對外（PR description）：` group (Why/What), `self_notes` the `- 自用（…）：` group,
    `closing_issues` the `- 關聯 issue：` line; each is left out when empty.

    `related_files` are paths relative to `.maigo/` in the order to print (see
    `sort_related_files`); each becomes a backticked, detail-file-relative sub-item of
    `- 相關檔案：`, and the field is left out when there are none.
    """
    lines = [f"# {type} {status} — {' '.join(title.split())}", "", f"- 連結：<{url}>"]
    if type == "🔀":
        why, what, summary = extract_why_what(pr_body)
        if why or what or summary:
            lines.append("- 對外（PR description）：")
            if summary:
                lines.append(f"  - 說明：{summary}")
            if why:
                lines.append(f"  - 為什麼：{why}")
            if what:
                lines.append(f"  - 做了什麼：{what}")
        if self_notes and (self_notes.why or self_notes.what):
            suffix = " 的 Goal" if self_notes.kind == "plan" else ""
            lines.append(f"- 自用（`../{self_notes.rel}`{suffix}）：")
            if self_notes.why:
                lines.append(f"  - 為什麼：{self_notes.why}")
            if self_notes.what:
                lines.append(f"  - 做了什麼：{self_notes.what}")
        closing = format_closing_issues(closing_issues, url)
        if closing:
            lines.append(f"- 關聯 issue：{closing}")
    is_pr = type != "🐛"
    if is_pr and additions is not None and deletions is not None:
        size = f"- 規模：Δ+{additions}/-{deletions}"
        lines.append(f"{size} ｜ 作者：{author}" if author else size)
    elif author:
        lines.append(f"- 作者：{author}")
    if branch:
        lines.extend(fact_lines(branch))
    if is_pr and review_threads is not None:
        unresolved = sum(not t["isResolved"] for t in review_threads)
        resolved = len(review_threads) - unresolved
        lines.append(f"- Review 討論：未解決 {unresolved} ｜ 已解決 {resolved}")
    if next_action:
        action = next_action.replace("<n>", str(number)) if number else next_action
        lines.append(f"- 下一步：`{action}`")
    if load_command:
        lines.append(f"- 載入：`{load_command}`")
    if type == "👀":
        if result:
            lines.append(f"- 本地 review 結果：{result}")
        if last_reviewed_at:
            suffix = "（舊檔時間推估）" if review_time_source == "mtime" else ""
            lines.append(f"- 最後 review：{last_reviewed_at}{suffix}")
        else:
            lines.append("- 最後 review：尚未 review")
    if acknowledged_at:
        lines.append(f"- 已看完：{acknowledged_at}")
    if related_files:
        lines.append("- 相關檔案：")
        lines.extend(f"  - `../{rel}`" for rel in related_files)
    return "\n".join(lines) + "\n\n"


# --- related artifact files ---------------------------------------------------------

RELATED_GROUPS = ("review", "pr", "issue")  # scan and print order; never `topic/`
_KNOWN_STEMS = artifact_path.known_stems()


def sort_related_files(rels: Sequence[str]) -> list[str]:
    """Order `<group>/<ident>/<file>` paths: group, then known kinds (by `_KNOWN_KINDS`
    order, the unnumbered file before `-1`, then attempts ascending), then every other
    file by path."""

    def key(rel: str) -> tuple:
        group, _, rest = rel.split("/", 2)
        for index, stem in enumerate(_KNOWN_STEMS):
            match = re.fullmatch(re.escape(stem) + r"(?:-(\d+))?\.md", rest)
            if match:
                attempt = int(match[1] or 1)
                return (
                    RELATED_GROUPS.index(group),
                    0,
                    index,
                    attempt,
                    match[1] is not None,
                    rel,
                )
        return (RELATED_GROUPS.index(group), 1, 0, 0, False, rel)

    return sorted(rels, key=key)


def is_listable_name(name: str) -> bool:
    """Whether a file or directory name can appear in the related-files list: not hidden,
    not an in-flight temp file (`*.tmp`, `*~`), no backtick or
    line break (cannot sit in a one-line code span), and valid UTF-8 (a surrogate-escaped
    name from a non-UTF-8 filesystem cannot be written out)."""
    if name.startswith(".") or name.endswith((".tmp", "~")):
        return False
    if any(c in name for c in "`\r\n"):
        return False
    try:
        name.encode("utf-8")
    except UnicodeEncodeError:
        return False
    return True


def scan_related_files(maigo_dir: Path, ident: str) -> list[str]:
    """Regular files under `<group>/<ident>/` for each of `RELATED_GROUPS`, as
    `<group>/<ident>/<path>`, sorted. A missing directory is just no files; names that
    `is_listable_name` rejects are left out, and an entry that cannot be inspected
    (OSError) is skipped without affecting the others."""
    found: list[str] = []
    for group in RELATED_GROUPS:
        top = maigo_dir / group / ident
        for dirpath, dirnames, filenames in os.walk(top):
            dirnames[:] = [d for d in dirnames if is_listable_name(d)]
            for name in filenames:
                if not is_listable_name(name):
                    continue
                full = os.path.join(dirpath, name)
                try:
                    if not os.path.isfile(full):
                        continue
                    rel = Path(full).relative_to(maigo_dir)
                except (OSError, ValueError):
                    continue
                found.append(rel.as_posix())
    return sort_related_files(found)


def format_local(now: datetime) -> str:
    return now.astimezone().strftime("%Y-%m-%d %H:%M")


def sanitize_error(message: str) -> str:
    """Last line, full-width parens → ASCII, one line, at most NOTE_MAX chars."""
    lines = [ln for ln in message.strip().splitlines() if ln.strip()]
    last = lines[-1] if lines else "unknown error"
    last = last.replace("（", "(").replace("）", ")")
    return " ".join(last.split())[:NOTE_MAX]
