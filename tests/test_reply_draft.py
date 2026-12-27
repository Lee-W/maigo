"""Tests for scripts.reply_draft — removing resolved threads from a reply draft."""

from __future__ import annotations

import itertools
import re
from pathlib import Path

import pytest

from scripts import reply_draft

PR = "https://github.com/acme/widgets/pull/7"
ME = "Me-Login"


def link(comment_id: int, pr: str = PR) -> str:
    return f"{pr}#discussion_r{comment_id}"


def thread(
    *comment_ids: int, resolved: bool = True, author: str | None = ME, **extra
) -> dict:
    """A thread whose last comment is by *author*; `None` is a deleted account."""
    writers = ["reviewer"] * (len(comment_ids) - 1) + [author]
    return {
        "isResolved": resolved,
        "comments": [
            {
                "url": link(comment_id),
                "author": {"login": writer} if writer else None,
                "createdAt": f"2026-01-01T00:00:{n:02d}Z",
            }
            for n, (comment_id, writer) in enumerate(zip(comment_ids, writers))
        ],
        **extra,
    }


def conversation(*writers: str) -> dict:
    """One resolved thread, first linked as comment 1, written by *writers* in order."""
    result = thread(*range(1, len(writers) + 1))
    for comment, writer in zip(result["comments"], writers):
        comment["author"] = {"login": writer}
    return result


def swallowed(rest: str) -> str:
    """C1 whose reply is never closed, so *rest* sits in its fence up to a stray one."""
    return section("C1", 1, reply="````text\nremoved\n\n") + rest + "\n````\n"


def fence(body: str = "removed") -> str:
    return f"````text\n{body}\n````\n"


def section(
    label: str,
    comment_id: int,
    *,
    heading: str | None = None,
    link_line: str | None = None,
    extra: str = "",
    reply: str | None = None,
    tail: str = "\n",
) -> str:
    heading = heading or f"## {label} — inline · `src/a.py:{comment_id}` · @someone"
    if link_line is None:
        link_line = f"- **連結**：<{link(comment_id)}>（thread 第一則 comment）\n"
    reply = fence() if reply is None else reply
    return f"{heading}\n\n{link_line}{extra}\n{reply}{tail}"


def prune(
    text: str, threads: list[dict], you: str | None = ME.lower()
) -> reply_draft.PruneResult:
    result = reply_draft.prune(text, "acme", "widgets", "7", threads, you)
    # Whatever the input, the output is input lines in their original order.
    remaining = iter(text.splitlines(keepends=True))
    assert all(line in remaining for line in result.text.splitlines(keepends=True))
    return result


def labels(sections) -> list[str]:
    return [s.label for s in sections]


# --- the main shape ---------------------------------------------------------------

PREAMBLE = "# Reply drafts: Invented title (#7)\n\n- **PR**: <" + PR + ">\n\n"
NOTES = "## 備註\n\n- 改動沒有實跑。\n\n"
BASIS = "## 依據\n\n| 敘述 | 依據 |\n|---|---|\n| removed | `src/a.py` |\n"
TABLE_HEAD = "| # | 動作 | 連結 |\n|---|------|------|\n"
MAIN_LABELS = [f"C{i}" for i in range(1, 7)] + [f"A{i}" for i in range(1, 6)]


def table(labelled: list[tuple[str, int]]) -> str:
    rows = "".join(f"| {name} | 貼 | <{link(i)}> |\n" for name, i in labelled)
    return TABLE_HEAD + rows + "\n"


def main_draft(names: list[str]) -> str:
    ids = {name: 100 + i for i, name in enumerate(MAIN_LABELS)}
    return (
        PREAMBLE
        + table([(name, ids[name]) for name in names])
        + "".join(section(name, ids[name]) for name in names)
        + NOTES
        + BASIS
    )


MAIN_THREADS = [
    thread(100 + i, resolved=name.startswith("C")) for i, name in enumerate(MAIN_LABELS)
]


def test_main_sample_keeps_only_unresolved_sections_and_rows():
    result = prune(main_draft(MAIN_LABELS), MAIN_THREADS)

    assert result.text == main_draft(MAIN_LABELS[6:])
    assert labels(result.removed) == MAIN_LABELS[:6]
    assert result.removed[0].comment_ids == ("100",)
    assert result.removed_rows == 6
    assert result.kept == [] and result.skipped is None


# --- shapes that must not be removed ---------------------------------------------


@pytest.mark.parametrize(
    "draft",
    [
        pytest.param(
            section("C1", 1, reply=fence("one") + fence("two")), id="two-fences"
        ),
        pytest.param(
            section("C1", 1, extra=f"- **備註**：見 <{PR}#pullrequestreview-5>\n"),
            id="review-summary-link",
        ),
        pytest.param(
            section("C1", 1, extra=f"- **備註**：見 <{PR}#issuecomment-5>\n"),
            id="conversation-link",
        ),
        pytest.param(section("C1", 1, extra="\n### 另一則\n"), id="subsection"),
        pytest.param(
            section("C1", 1, extra=f"- **已回覆**：<{link(2)}>\n"),
            id="other-open-thread-outside-fence",
        ),
        pytest.param(
            section("C1", 1, extra=f"- **備註**：<{PR}/files#r2>\n"),
            id="files-changed-link",
        ),
        pytest.param(section("C1", 1, extra="\n| a |\n|---|\n"), id="table-inside"),
        pytest.param(
            section("C1", 1, reply=fence(), tail="\n要回給別人的一段。\n"),
            id="prose-after-fence",
        ),
        pytest.param(
            section("C1", 1, reply="", tail="\n---\n\n未列標題的附註。\n"),
            id="fenceless-with-trailing-note",
        ),
        pytest.param(
            # the reply's closing fence is missing and a later bare fence closes it
            section("C1", 1, reply="````text\nremoved\n\n")
            + section("C2", 2, reply="")
            + "````\n",
            id="unclosed-reply-swallows-next-section",
        ),
        *(
            pytest.param(
                swallowed(
                    section("C2", 2, link_line=f"{field}<{link(2)}>\n", reply="")
                ),
                id=f"swallowed-section-{name}",
            )
            for name, field in (
                ("full-colon-in-bold", "- **連結：**"),
                ("half-colon-in-bold", "- **連結:**"),
                ("other-label", "- **Link**："),
            )
        ),
        pytest.param(swallowed("## Second — inline · x"), id="swallowed-inline-mark"),
        pytest.param(swallowed("## Second – inline"), id="swallowed-en-dash-mark"),
        pytest.param(swallowed("## Second - review x"), id="swallowed-review-mark"),
        pytest.param(swallowed("## x — PR conversation"), id="swallowed-conversation"),
        pytest.param(swallowed("## C2"), id="swallowed-numbered-label"),
        pytest.param(swallowed("  ### R5-C2 · x"), id="swallowed-indented-subheading"),
        pytest.param(swallowed("## Reply to someone"), id="swallowed-reply-to"),
        pytest.param(swallowed("## 還沒貼的\n\nnot posted"), id="swallowed-notes"),
        pytest.param(
            swallowed("## Notes\n\nnot posted"), id="swallowed-plain-english-heading"
        ),
        pytest.param(swallowed("##\n\nnot posted"), id="swallowed-empty-heading"),
        pytest.param(
            swallowed("Not posted\n ==== \n\nx"), id="swallowed-setext-heading"
        ),
        # The next section without its heading.
        pytest.param(
            swallowed(f"| C2 | <{link(2)}> |"), id="swallowed-row-with-open-thread"
        ),
        pytest.param(
            swallowed(f"- C2 <{link(2)}> unsent"),
            id="swallowed-list-item-with-open-thread",
        ),
        pytest.param(
            swallowed(f"* **連結**：<{link(2)}>"),
            id="swallowed-star-field-with-open-thread",
        ),
        pytest.param(swallowed(f"C2 <{link(99)}>"), id="swallowed-unknown-thread"),
        pytest.param(
            section("C1", 1, reply=fence(f"same as {link(2)}")),
            id="reply-linking-to-open-thread",
        ),
        pytest.param(
            swallowed(f"- **Link**: <{link(1)}>"),
            id="swallowed-field-with-resolved-thread-link",
        ),
        pytest.param(
            swallowed(f"- **Link**: <{PR}#issuecomment-5>"),
            id="swallowed-field-with-conversation-link",
        ),
        pytest.param(swallowed("- **連結：**見上"), id="swallowed-link-field-only"),
        # Closed properly, but it reads the same as a swallowed section.
        pytest.param(
            section("C1", 1, reply=fence("## Why\n\nx\n\n## Notes\n\ny")),
            id="reply-with-plain-headings",
        ),
        pytest.param(
            section("C1", 1, reply="", tail="\n下面這段還沒貼：\n\n@r 尚未送出\n"),
            id="fenceless-with-prose",
        ),
        pytest.param(
            section("C1", 1, extra="\n另外貼到 conversation：\n"),
            id="prose-before-fence",
        ),
        pytest.param(
            section("C1", 1, reply="", tail="\n ## 備註\n\n手寫\n"),
            id="indented-heading",
        ),
        pytest.param(
            section("C1", 1, reply="", tail="\n備註\n====\n\n手寫\n"),
            id="setext-heading",
        ),
        pytest.param(section("C1", 1, reply="", tail="\n-->\n"), id="comment-closer"),
        pytest.param(
            section("C1", 1, extra="- **備註**：舊稿到這裡 -->\n"),
            id="comment-closer-in-field",
        ),
        pytest.param(
            section("C1", 1, extra="- **備註**：<!-- 以下停用\n"),
            id="comment-opener-in-field",
        ),
        pytest.param(
            section("C1", 1, extra="- **回覆**：不必回覆：無需處理\n"),
            id="no-reply-needed-with-fence",
        ),
        pytest.param(
            section("C1", 1, reply="", tail="\n- 還沒貼的：@r 尚未送出\n"),
            id="hand-written-list-item",
        ),
        pytest.param(
            section("C1", 1, reply="", tail="\n- **還沒貼** 給 @r：尚未送出\n"),
            id="bold-without-colon-after-label",
        ),
        pytest.param(
            section("C1", 1, heading="## C1（含 S1） — inline · `a.py`"),
            id="second-id-in-parentheses",
        ),
        pytest.param(
            section("C1", 1, heading="## C1, C2 — inline · `a.py`"),
            id="two-ids-comma",
        ),
        pytest.param(
            section("C1", 1, heading="## C1（R2、含 S1）— inline · `a.py`"),
            id="round-note-with-second-id",
        ),
        pytest.param(
            section("C1", 1, tail="\n- **備註**：貼完再補一句\n"),
            id="field-after-fence",
        ),
        pytest.param(
            section("C1", 1, extra="- **備註**：x\n ## 備註\n"),
            id="indented-heading-under-field",
        ),
        pytest.param(
            section("C1", 1, extra="- **備註**：x\n  | a |\n"),
            id="indented-table-under-field",
        ),
        pytest.param(
            section("C1", 1, extra="- **備註**：x\n\n  隔了空行的段落\n"),
            id="indented-prose-after-blank",
        ),
        pytest.param(
            section("C1", 1, extra="- **備註**：x\n沒縮排的手寫\n"),
            id="unindented-prose-under-field",
        ),
        pytest.param(
            section("C1", 1, reply="", tail="\n---\n\n- **備註**：分隔線之後\n"),
            id="field-after-rule",
        ),
        pytest.param(
            section("C1", 1, extra=f"- **備註**：<{PR}/commits/abc123#r2>\n"),
            id="commits-link",
        ),
        pytest.param(
            section("C1", 1, heading="## C1、C2 — inline · `a.py`"),
            id="two-ids-in-heading",
        ),
        pytest.param(
            section("C1", 1, extra=f"- **備註**：<{link(1)}> <{link(99)}>\n"),
            id="note-with-unknown-id",
        ),
        pytest.param(
            section("C1", 1, extra=f"- **備註**：<{link(1)}> <{link(1, PR + '8')}>\n"),
            id="note-with-other-pr",
        ),
    ],
)
def test_resolved_link_is_not_enough(draft):
    result = prune(draft, [thread(1), thread(2, resolved=False)])

    assert result.text == draft
    assert result.removed == []
    assert len(result.kept) == 1 and result.kept[0].label.startswith("C1")
    assert result.kept[0].reason


@pytest.mark.parametrize(
    "draft,threads",
    [
        pytest.param(
            section("C1", 1, link_line=f"- **連結**：<{link(1, PR[:-1] + '8')}>\n"),
            [thread(1)],
            id="same-id-on-another-pr",
        ),
        pytest.param(
            section("C1", 1),
            [thread(1, resolved=False, isOutdated=True)],
            id="outdated",
        ),
        pytest.param(
            section("C2", 2, link_line=f"- **連結：**<{link(2)}>\n"),
            [thread(2, resolved=False)],
            id="open-thread-with-colon-inside-bold-link-label",
        ),
        pytest.param(section("C1", 1), [thread(2)], id="unknown-id"),
        pytest.param(
            section("C1", 1, link_line=f"- **連結**：<{link(1)}> <{link(99)}>\n"),
            [thread(1)],
            id="link-line-with-unknown-id",
        ),
        pytest.param(
            section(
                "C1", 1, link_line=f"- **連結**：<{link(1)}> <{link(1, PR + '8')}>\n"
            ),
            [thread(1)],
            id="link-line-with-other-pr",
        ),
        pytest.param(
            section("C1", 1, heading="## C1 — conversation · @someone"),
            [thread(1)],
            id="conversation-section",
        ),
        pytest.param(section("C1", 1, link_line=""), [thread(1)], id="no-link-line"),
        pytest.param(
            section("C1", 1, link_line="", reply=fence(f"see {link(1)}")),
            [thread(1)],
            id="link-only-in-reply",
        ),
        pytest.param(
            section("C1", 2, reply=fence(f"same as {link(1)}")),
            [thread(1), thread(2, resolved=False)],
            id="open-section-quoting-resolved-thread",
        ),
    ],
)
def test_section_without_a_resolved_link_is_left_alone(draft, threads):
    result = prune(draft, threads)

    assert result.text == draft
    assert result.removed == [] and result.kept == []


def test_heading_inside_a_fence_keeps_the_section_and_does_not_split_it():
    reply = fence("## Why\n\n## What")
    draft = section("C1", 1, reply=reply) + section("C2", 2, reply=reply)

    result = prune(draft, [thread(1), thread(2, resolved=False)])

    assert result.text == draft and result.removed == []
    assert labels(result.kept) == ["C1"]
    assert "回覆區塊裡有標題" in result.kept[0].reason
    assert "包括程式碼註解" in result.kept[0].reason


def test_h1_ends_a_section():
    appendix = "# 附錄\n\n手寫內容\n"

    result = prune(section("C1", 1) + appendix, [thread(1)])

    assert result.text == appendix


def test_row_stays_when_it_also_points_elsewhere_or_has_no_section():
    rows = (
        f"| C1 | <{link(1)}> <{link(2)}> |\n"
        f"| C1 | <{link(1)}> <{PR}#issuecomment-5> |\n"
        f"| C3 | <{link(3)}> |\n"
    )
    open_section = section("C2", 2)
    threads = [thread(1), thread(2, resolved=False), thread(3)]

    result = prune(rows + section("C1", 1) + open_section, threads)

    assert result.text == rows + open_section
    assert result.removed_rows == 0


def test_row_stays_when_a_kept_section_shares_its_thread():
    rows = f"| C1 | <{link(1)}> |\n"
    held = section("C2", 1, extra="\n### 子節\n")

    result = prune(rows + section("C1", 1) + held, [thread(1)])

    assert result.text == rows + held
    assert labels(result.removed) == ["C1"]


@pytest.mark.parametrize(
    "open_section",
    [
        pytest.param(
            section("C2", 2, extra=f"\n| 同因 <{link(1)}> | 手寫結論 |\n"),
            id="open-inline-section",
        ),
        pytest.param(
            f"## C3 — conversation · @r\n\n| 同因 <{link(1)}> | 手寫結論 |\n",
            id="conversation-section",
        ),
        pytest.param(f"## 備註\n\n| 同因 <{link(1)}> | 手寫結論 |\n", id="notes"),
        pytest.param(
            f"## 對照表外的整理\n\n| C1 | <{link(1)}> |\n", id="similar-heading"
        ),
        pytest.param(
            f"## 對照表\n\n# 附錄\n\n| C1 | <{link(1)}> |\n", id="h1-after-index"
        ),
    ],
)
def test_table_rows_outside_the_index_table_are_left_alone(open_section):
    result = prune(
        section("C1", 1) + open_section, [thread(1), thread(2, resolved=False)]
    )

    assert result.text == open_section
    assert labels(result.removed) == ["C1"]
    assert result.removed_rows == 0


def test_rows_of_the_index_table_section_are_removed():
    index = "## 對照表\n\n" + TABLE_HEAD

    result = prune(
        f"{index}| C1 | 貼 | <{link(1)}> |\n\n" + section("C1", 1), [thread(1)]
    )

    assert result.text == f"{index}\n"
    assert result.removed_rows == 1


@pytest.mark.parametrize(
    "author,you",
    [
        pytest.param("some-bot", ME, id="only-someone-else-wrote"),
        pytest.param(None, ME, id="author-deleted"),
        pytest.param(ME, None, id="login-unknown"),
        pytest.param(None, "", id="login-empty-and-author-deleted"),
    ],
)
def test_thread_whose_last_comment_is_not_known_to_be_yours_is_kept(author, you):
    draft = section("C1", 1)

    result = prune(draft, [thread(1, author=author)], you=you)

    assert result.text == draft
    assert labels(result.kept) == ["C1"]
    assert "最後一則不是你的留言" in result.kept[0].reason


@pytest.mark.parametrize(
    "writers,removed",
    [
        pytest.param(["reviewer", ME.upper()], True, id="you-last"),
        pytest.param(["reviewer", ME, "reviewer"], False, id="follow-up-question"),
        pytest.param([ME, "reviewer"], False, id="thanks-from-reviewer"),
    ],
)
def test_only_a_thread_you_had_the_last_word_in_is_removed(writers, removed):
    draft = section("C1", 1)

    result = prune(draft, [conversation(*writers)])

    assert result.text == ("" if removed else draft)
    assert labels(result.kept) == ([] if removed else ["C1"])


@pytest.mark.parametrize(
    "times",
    [
        pytest.param(["2026-01-02T00:00:00Z", "2026-01-01T00:00:00Z"], id="unordered"),
        pytest.param(["2026-01-01T00:00:00Z"] * 2, id="same-second"),
        pytest.param([None, "2026-01-01T00:00:00Z"], id="time-missing"),
        pytest.param(
            ["2026-01-01T00:00:00-08:00", "2026-01-01T01:00:00Z"], id="time-with-offset"
        ),
        pytest.param(
            ["2026-01-01T00:00:00.500Z", "2026-01-01T00:00:01Z"],
            id="time-with-fraction",
        ),
    ],
)
def test_last_comment_is_decided_by_time_not_by_position(times):
    draft = section("C1", 1)
    exchange = conversation("reviewer", ME)
    for comment, created_at in zip(exchange["comments"], times):
        comment["createdAt"] = created_at

    result = prune(draft, [exchange])

    assert result.text == draft and labels(result.kept) == ["C1"]


def test_a_thread_without_comments_does_not_get_in_the_way():
    assert prune(section("C1", 1), [thread(), thread(1)]).text == ""


def test_every_thread_linked_in_the_section_needs_your_last_word():
    # C2 lost its heading, so its fields look like more fields of C1.
    draft = section("C1", 1, extra=f"- **Link**：<{link(2)}>\n")

    result = prune(draft, [thread(1), thread(2, author="reviewer")])

    assert result.text == draft and labels(result.kept) == ["C1"]


# --- the whole file is left alone -------------------------------------------------


@pytest.mark.parametrize(
    "draft",
    [
        pytest.param(
            section("C1", 1) + section("C2", 2, reply="````text\nhalf\n"),
            id="unclosed-fence",
        ),
        pytest.param(
            section("C1", 1) + "``` not `a` fence\n", id="ambiguous-fence-line"
        ),
        pytest.param(
            section("C1", 1)
            + section("C2", 3, link_line=f"- **連結**：<{link(3)}> <{link(2)}>\n"),
            id="one-section-on-resolved-and-open-threads",
        ),
        pytest.param(
            section("C1", 1, reply="````text\nok\n\n")
            + "## 備註\n\n手寫\n\n"
            + fence("not posted"),
            id="missing-close-swallows-notes",
        ),
        pytest.param(
            section("C1", 1, reply="````text\nremoved\n\n") + section("C2", 2),
            id="missing-close-swallows-next-section",
        ),
        pytest.param(
            section("C1", 1, reply="````text\nhalf\n     ````\n## 不是標題\n````\n")
            + "## 備註\n\n````\n",
            id="deeply-indented-closer",
        ),
    ],
)
def test_untrustworthy_file_is_skipped(draft):
    result = prune(draft, [thread(1), thread(2, resolved=False), thread(3)])

    assert result.text == draft
    assert result.removed == [] and result.skipped


# --- shapes that must still be removed --------------------------------------------


@pytest.mark.parametrize(
    "draft,label",
    [
        pytest.param(
            section("T1", 1, heading="## T1（R2）— inline · `a.py`"),
            "T1（R2）",
            id="title-without-space",
        ),
        pytest.param(
            section("T1", 1, heading="## T1 (R12) — inline · `a.py`"),
            "T1 (R12)",
            id="round-note-half-width",
        ),
        pytest.param(
            section("C1", 1, reply="", tail="\n- **還沒貼**：@r 尚未送出\n"),
            "C1",
            id="hand-labelled-field",
        ),
        pytest.param(
            section("C1", 1, extra="- **備註：**改法不同\n"),
            "C1",
            id="colon-inside-bold",
        ),
        pytest.param(
            section("C1", 1, extra="- **備註（要不要主動說由你決定）**: x\n"),
            "C1",
            id="parenthesised-label-half-width-colon",
        ),
        pytest.param(
            section("C6", 1, heading="## C6（補充） — inline · `a.py`"),
            "C6（補充）",
            id="title-with-note",
        ),
        pytest.param(
            section("C1", 1, extra="- **備註**：第一行\n  第二行\n  - 子項\n"),
            "C1",
            id="indented-field-continuation",
        ),
        pytest.param(
            section("C1", 1, reply="````text\n```suggestion\nx = 1\n```\n````\n"),
            "C1",
            id="suggestion-inside-four-backticks",
        ),
        pytest.param(
            section("C1", 1, reply="~~~text\nremoved\n~~~\n"), "C1", id="tilde-fence"
        ),
        pytest.param(
            section("C1", 1, reply=fence(f"same as {link(9)}")),
            "C1",
            id="reply-linking-to-resolved-thread",
        ),
        pytest.param(
            section("C1", 1, reply=fence(f"as in {link(2, PR + '8')}")),
            "C1",
            id="reply-linking-to-another-pr",
        ),
        pytest.param(
            section("C1", 1, reply=fence("a\n---\nb\n\n---\n\n====\nc")),
            "C1",
            id="reply-with-rules",
        ),
        pytest.param(
            section("C1", 1, link_line=f"- **連結**：{link(1)}\n"), "C1", id="bare-url"
        ),
        pytest.param(
            section("C1", 1, link_line=f"- **連結：**<{link(1)}>\n"),
            "C1",
            id="link-label-full-colon-in-bold",
        ),
        pytest.param(
            section("C1", 1, link_line=f"- **連結:** <{link(1)}>\n"),
            "C1",
            id="link-label-half-colon-in-bold",
        ),
        pytest.param(
            section("C1", 1, reply=fence("- **Unit**: added")),
            "C1",
            id="reply-with-bold-list",
        ),
        pytest.param(
            section("C1", 1, reply=fence("#123\n#!/bin/sh\n#include <x.h>")),
            "C1",
            id="reply-with-hash-lines-that-are-not-headings",
        ),
        pytest.param(
            section("C1", 1, link_line=f"- **連結**：<{link(9)}>\n"),
            "C1",
            id="second-comment-of-thread",
        ),
        pytest.param(
            section(
                "C1",
                1,
                extra="- **回覆**：不必回覆：無需處理\n",
                reply="",
                tail="\n---\n\n",
            ),
            "C1",
            id="no-reply-needed-without-fence",
        ),
        pytest.param(
            section("C1", 1, extra=f"- **已回覆**：<{link(9)}>\n", tail="\n---\n"),
            "C1",
            id="extra-link-to-same-thread",
        ),
        pytest.param(
            section("C1", 1).replace("acme/widgets", "Acme/Widgets"),
            "C1",
            id="owner-case",
        ),
    ],
)
def test_resolved_section_variants_are_removed(draft, label):
    result = prune(draft, [thread(1, 9), thread(2, resolved=False)])

    assert result.text == ""
    assert labels(result.removed) == [label]


# --- other ------------------------------------------------------------------------


@pytest.mark.parametrize(
    "draft",
    [
        pytest.param("", id="empty"),
        pytest.param(PREAMBLE + NOTES, id="no-inline-section"),
    ],
)
def test_nothing_to_remove(draft):
    result = prune(draft, [thread(1)])

    assert result == reply_draft.PruneResult(draft)


def test_every_section_removed_leaves_the_rest():
    draft = PREAMBLE + section("C1", 1) + section("C2", 2)

    assert prune(draft, [thread(1), thread(2)]).text == PREAMBLE


def test_crlf_lines_are_kept_byte_for_byte():
    draft = main_draft(MAIN_LABELS).replace("\n", "\r\n")

    result = prune(draft, MAIN_THREADS)

    assert result.text == main_draft(MAIN_LABELS[6:]).replace("\n", "\r\n")


def test_second_run_changes_nothing():
    once = prune(main_draft(MAIN_LABELS), MAIN_THREADS).text

    again = prune(once, MAIN_THREADS)

    assert again.text == once and again.removed == [] and again.removed_rows == 0


def test_template_in_the_skill_is_recognised():
    """Guards the heading and link-line format the pruner depends on."""
    reference = (
        Path(__file__).resolve().parent.parent
        / "skills"
        / "github-reply-draft"
        / "references"
        / "comment-fetch-and-triage.md"
    ).read_text(encoding="utf-8")
    template = reference.split("`````markdown\n", 1)[1].split("\n`````", 1)[0] + "\n"
    for placeholder, value in (("OWNER", "acme"), ("REPO", "widgets")):
        template = template.replace(placeholder, value)
    template = template.replace("NUMBER", "7")
    ids = itertools.count(1)
    template = re.sub("discussion_rID", lambda _: f"discussion_r{next(ids)}", template)

    result = prune(template, [thread(1), thread(2), thread(3)])

    assert labels(result.removed) == ["C1", "C4", "C5"]
    assert result.kept == []
    assert "## C2 — review 摘要" in result.text
    assert "## C3 — conversation" in result.text
