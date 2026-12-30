"""
Decide whether a PR description update draft has been applied. Pure: no file access, no `gh`.

The draft is deleted on `applied`, so anything doubtful is `pending` or `unreadable`: a
leftover file costs a second look, a wrongly removed one loses an update that was never
pasted. The format is defined in
`skills/pr-sync-check/references/pr-update-draft-format.md`.

Known limit: the comparison is textual. When the new text is already somewhere in the body
and the old one does not match it character for character (reworded, or copied wrong into
the draft), the change reads as applied.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from .reply_draft import _Line, _scan


_H1_RE = re.compile(r"# PR description update: .+ \(#(?P<number>\d+)\)\s*")
_FIELD_RE = re.compile(r"- \*\*(?P<label>[^*]+?)\*\*\s*[：:]\s*(?P<value>\S.*?)\s*")
_LABELS = frozenset(
    {"PR", "Drafted at", "前置條件", "Title", "改哪裡", "為什麼要改", "備註"}
)
_PR_VALUE_RE = re.compile(
    r"(?P<open><)?https://github\.com/(?P<owner>[^/\s<>]+)/(?P<repo>[^/\s<>]+)"
    r"/pull/(?P<number>\d+)/?(?(open)>)"
)
_PAIR_HEADING_RE = re.compile(r"## (?P<side>把這一[句段]|換成)(?:（(?P<number>\d+)）)?")
_TITLE_HEADING = "## 新標題"
_BODY_HEADING = "## 新描述"
_PLACEHOLDERS = ("<fill", "<待補")
# An unclosed comment hides everything after it.
_COMMENT_RE = re.compile(r"<!--.*?(?:-->|\Z)", re.DOTALL)


@dataclass(frozen=True)
class Verdict:
    state: str  # "applied" | "pending" | "unreadable"
    reason: str = ""


@dataclass(frozen=True)
class _Draft:
    pairs: list[tuple[str, str]]  # (old, new)
    title: str | None  # the new title, when it changes
    body: str | None  # the whole new body


class _Unreadable(Exception):
    pass


def judge(
    text: str, *, ref: tuple[str, str, int | str], title: object, body: object
) -> Verdict:
    """Whether every change *text* asks for is already in *title* and *body*."""
    if not isinstance(title, str) or not isinstance(body, str):
        return Verdict("unreadable", "沒有拿到 PR 的 title 或 body")
    text, body = _lf(text), _lf(body)
    if any(mark in text.lower() for mark in _PLACEHOLDERS):
        return Verdict("unreadable", "草稿裡還有佔位")
    try:
        draft = _parse(text, ref)
    except _Unreadable as exc:
        return Verdict("unreadable", str(exc))
    if draft.title is not None and _squash(draft.title) != _squash(title):
        return Verdict("pending", "標題還沒改")
    if draft.body is not None and draft.body != body.strip("\n"):
        return Verdict("pending", "描述與新描述不完全相同")
    comments = [m.span() for m in _COMMENT_RE.finditer(body)]
    for index, (old, new) in enumerate(draft.pairs, 1):
        visible = [
            (start, end)
            for start, end in _spans(body, new)
            if not any(low <= start and end <= high for low, high in comments)
        ]
        if not visible:
            return Verdict("pending", f"第 {index} 處：描述裡找不到新文字")
        # Compare positions in the body as it is: the old text may be part of the new
        # one, or overlap it.
        for start, end in _spans(body, old):
            if not any(low <= start and end <= high for low, high in visible):
                return Verdict("pending", f"第 {index} 處：描述裡還有舊文字")
    return Verdict("applied")


def _lf(text: str) -> str:
    return text.replace("\r\n", "\n").replace("\r", "\n")


def _squash(text: str) -> str:
    return " ".join(text.split())


def _spans(text: str, part: str) -> list[tuple[int, int]]:
    """Every position of *part* in *text*, overlapping ones included."""
    found = []
    start = text.find(part)
    while start != -1:
        found.append((start, start + len(part)))
        start = text.find(part, start + 1)
    return found


def _parse(text: str, ref: tuple[str, str, int | str]) -> _Draft:
    lines = _scan(text)
    if isinstance(lines, str):
        raise _Unreadable(lines)
    for number, line in enumerate(lines, 1):
        if line.kind == "text" and "<!--" in line.bare:
            raise _Unreadable(f"第 {number} 行有 HTML 註解")
    starts = [
        i
        for i, line in enumerate(lines)
        if line.kind == "text" and line.bare.startswith("## ")
    ]
    first = starts[0] if starts else len(lines)
    fields = _fields(lines[:first], ref)
    sections = [
        (lines[start].bare.rstrip(), _fenced(lines, start, end))
        for start, end in zip(starts, starts[1:] + [len(lines)])
    ]
    return _changes(fields["Title"], sections)


def _fields(preamble: list[_Line], ref: tuple[str, str, int | str]) -> dict[str, str]:
    owner, repo, number = ref
    filled = [(i, line) for i, line in enumerate(preamble, 1) if line.bare.strip()]
    heading = filled and _H1_RE.fullmatch(filled[0][1].bare)
    if not heading:
        raise _Unreadable("第一行不是 `# PR description update: <title> (#<n>)`")
    if heading["number"] != str(number):
        raise _Unreadable("H1 的編號與這顆 PR 不同")
    fields: dict[str, str] = {}
    for i, line in filled[1:]:
        match = line.kind == "text" and _FIELD_RE.fullmatch(line.bare)
        if not match:
            raise _Unreadable(f"第 {i} 行不是中繼資料欄位")
        label = match["label"].strip()
        if label not in _LABELS:
            raise _Unreadable(f"第 {i} 行的欄位「{label}」不在可用標籤內")
        if label in fields:
            raise _Unreadable(f"欄位「{label}」重複")
        fields[label] = match["value"]
    for label in ("PR", "Title"):
        if label not in fields:
            raise _Unreadable(f"缺少「{label}」欄")
    url = _PR_VALUE_RE.fullmatch(fields["PR"])
    wanted = (owner.lower(), repo.lower(), str(number))
    if not url or (url["owner"].lower(), url["repo"].lower(), url["number"]) != wanted:
        raise _Unreadable("「PR」欄不是這顆 PR 的完整 URL")
    return fields


def _fenced(lines: list[_Line], start: int, end: int) -> str:
    """The content of the one fence a section holds, without surrounding newlines."""
    heading = lines[start].bare.rstrip()
    filled = [line for line in lines[start + 1 : end] if line.bare.strip()]
    opens = [i for i, line in enumerate(lines[start:end], start) if line.kind == "open"]
    if (
        len(opens) != 1
        or not filled
        or filled[0].kind != "open"
        or filled[-1].kind != "close"
        or not all(line.bare.startswith(("`", "~")) for line in (filled[0], filled[-1]))
    ):
        raise _Unreadable(f"「{heading}」節不是恰好一個頂格的 code fence")
    inside = []
    for line in lines[opens[0] + 1 : end]:
        if line.kind == "close":
            break
        inside.append(line.raw)
    return "".join(inside).strip("\n")


def _changes(title_field: str, sections: list[tuple[str, str]]) -> _Draft:
    title: str | None = None
    body: str | None = None
    pairs: list[tuple[str, str]] = []
    numbers: list[str | None] = []
    old: tuple[str | None, str] | None = None
    for heading, content in sections:
        match = _PAIR_HEADING_RE.fullmatch(heading)
        if old is not None and not (match and match["side"] == "換成"):
            raise _Unreadable("「把這一句」後面沒有緊接著「換成」")
        if not content.strip():
            raise _Unreadable(f"「{heading}」節是空的")
        if heading == _TITLE_HEADING and title is None:
            if "\n" in content:
                raise _Unreadable("新標題不只一行")
            title = content
        elif heading == _BODY_HEADING and body is None:
            body = content
        elif match and match["side"] != "換成":
            old = (match["number"], content)
        elif match:
            if old is None or old[0] != match["number"]:
                raise _Unreadable(f"「{heading}」沒有編號相同的「把這一句」")
            if old[1] == content:
                raise _Unreadable(f"「{heading}」的舊文字與新文字相同")
            # Such a new text is already in the untouched body, so any slip in the
            # old one (wrapping, a quote style, a typo) would read as applied.
            if _squash(content) in _squash(old[1]):
                raise _Unreadable(
                    f"「{heading}」只刪字或縮短，無法自動確認，改用「新描述」"
                )
            numbers.append(old[0])
            pairs.append((old[1], content))
            old = None
        else:
            raise _Unreadable(f"不認得或重複的節「{heading}」")
    if old is not None:
        raise _Unreadable("「把這一句」後面沒有「換成」")
    if len(numbers) == 1 and numbers[0] is not None:
        raise _Unreadable("只有一處變更卻加了編號，可能少了另一處")
    if len(numbers) > 1 and (None in numbers or len(set(numbers)) != len(numbers)):
        raise _Unreadable("多處變更的編號缺漏或重複")
    if len({new for _, new in pairs}) != len(pairs):
        raise _Unreadable("兩處的新文字相同")
    if body is not None and pairs:
        raise _Unreadable("「新描述」不可與成對變更並存")
    if title_field.startswith("不變"):
        if title is not None:
            raise _Unreadable("Title 寫不變，檔內卻有「新標題」")
        if body is None and not pairs:
            raise _Unreadable("沒有任何變更節")
    elif title_field.startswith("改"):
        if title is None:
            raise _Unreadable("Title 寫改，卻沒有「新標題」節")
    else:
        raise _Unreadable("「Title」欄要以「不變」或「改」開頭")
    return _Draft(pairs, title, body)
