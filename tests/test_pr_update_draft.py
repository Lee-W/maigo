"""Tests for scripts/pr_update_draft.py: every doubt keeps the draft."""

from __future__ import annotations

from pathlib import Path

import pytest

from scripts import pr_update_draft

REF = ("acme", "widgets", 7)
TITLE = "Retry failed uploads"
_URL = "https://github.com/acme/widgets/pull/7"


def judge(text: str, body: object, title: object = TITLE, ref=REF):
    return pr_update_draft.judge(text, ref=ref, title=title, body=body)


def section(heading: str, text: str, fence: str = "````") -> str:
    return f"## {heading}\n\n{fence}text\n{text}\n{fence}\n\n"


def draft(
    *sections: str, title: str = "不變", url: str = _URL, extra: str = "", h1: str = ""
) -> str:
    head = h1 or f"# PR description update: {TITLE} (#7)"
    return (
        f"{head}\n\n"
        f"- **PR**: <{url}>\n"
        "- **Drafted at**: 2026-01-01T00:00:00Z · **Local HEAD**: `abc1234`\n"
        "- **前置條件**：先 push 再改 PR 描述。\n"
        f"- **Title**：{title}\n"
        "- **改哪裡**：`## What` 的句子。\n"
        f"{extra}\n" + "".join(sections)
    )


def pair(old: str, new: str, number: int | None = None, noun: str = "句") -> str:
    suffix = f"（{number}）" if number else ""
    return section(f"把這一{noun}{suffix}", old) + section(f"換成{suffix}", new)


# 舊新互不包含
_DISJOINT = draft(pair("It retries once.", "It retries three times."))
_DISJOINT_BEFORE = "## What\n\nIt retries once.\n"
_DISJOINT_AFTER = "## What\n\nIt retries three times.\n"
# 舊文字是新文字開頭
_PREFIX = draft(pair("It retries.", "It retries. It also logs."))
_PREFIX_BEFORE = "## What\n\nIt retries.\n"
_PREFIX_AFTER = "## What\n\nIt retries. It also logs.\n"
# 縮短句子：新文字是舊文字的一部分
_SHORTEN = draft(pair("It retries, and it sleeps.", "It retries"))
_SHORTEN_BEFORE = "## What\n\nIt retries, and it sleeps.\n"
_SHORTEN_AFTER = "## What\n\nIt retries\n"
# 刪掉一句
_DELETE = draft(pair("It uploads files. It also retries.", "It uploads files."))
_TWO = draft(pair("Alpha.", "Beta.", 1), pair("Gamma.", "Delta.", 2))
_FULL = draft(section("新描述", "## Why\n\nBecause.\n\n## What\n\nIt retries."))
_FULL_BODY = "## Why\n\nBecause.\n\n## What\n\nIt retries."
_NEW_TITLE = section("新標題", "Retry and log failed uploads")


@pytest.mark.parametrize(
    "text, body, title",
    [
        pytest.param(_DISJOINT, _DISJOINT_AFTER, TITLE, id="disjoint"),
        pytest.param(_PREFIX, _PREFIX_AFTER, TITLE, id="old-is-prefix-of-new"),
        pytest.param(
            _DISJOINT, _DISJOINT_AFTER.replace("\n", "\r\n"), TITLE, id="crlf-body"
        ),
        pytest.param(_TWO, "Beta.\n\nDelta.\n", TITLE, id="two-changes"),
        pytest.param(_FULL, _FULL_BODY + "\n\n", TITLE, id="full-body"),
        pytest.param(
            draft(pair("Alpha.", "Beta."), _NEW_TITLE, title="改"),
            "Beta.",
            "Retry and   log failed uploads ",
            id="title-and-body",
        ),
        pytest.param(
            draft(_NEW_TITLE, title="改"),
            "anything",
            "Retry and log failed uploads",
            id="title-only",
        ),
        pytest.param(
            draft(pair("Alpha.", "Beta.", noun="段")),
            "Beta.",
            TITLE,
            id="paragraph-heading",
        ),
    ],
)
def test_applied(text, body, title):
    assert judge(text, body, title).state == "applied"


@pytest.mark.parametrize(
    "text, body",
    [
        pytest.param(_DISJOINT, _DISJOINT_BEFORE, id="disjoint-unchanged"),
        pytest.param(_PREFIX, _PREFIX_BEFORE, id="prefix-unchanged"),
        pytest.param(_TWO, "Beta.\n\nGamma.\n", id="only-one-of-two"),
        pytest.param(
            _DISJOINT,
            "It retries three times.\n\nIt retries once.\n",
            id="old-left-elsewhere",
        ),
        pytest.param(
            _DISJOINT,
            "<!-- It retries three times. -->\n",
            id="new-only-in-html-comment",
        ),
        pytest.param(
            draft(pair("Alpha.", "Beta."), _NEW_TITLE, title="改"),
            "Beta.",
            id="title-not-changed",
        ),
        pytest.param(_FULL, _FULL_BODY.replace("retries", "retried"), id="full-body"),
        pytest.param(_DISJOINT, "", id="empty-body"),
        pytest.param(draft(pair("aa", "xaa")), "xaaa", id="overlapping-old"),
    ],
)
def test_pending(text, body):
    assert judge(text, body).state == "pending"


_WHAT_ONLY = (
    f"# PR description update: {TITLE} (#7)\n\n"
    f"- **PR**: <{_URL}>\n- **Title**：不變（`{TITLE}`）。\n\n"
    + section("新的 What 段", "## What\n\nIt retries three times.")
)
_OLD_H1 = (
    f"# PR update draft: #7\n\n- **PR**: <{_URL}>\n\n"
    + section("新標題", TITLE)
    + section("新描述", _DISJOINT_AFTER)
    + "## 與現行描述的差異\n\n- 重寫。\n"
)


@pytest.mark.parametrize(
    "text, body",
    [
        pytest.param(_SHORTEN, _SHORTEN_AFTER, id="shortened"),
        pytest.param(_SHORTEN, _SHORTEN_BEFORE, id="shortened-unchanged"),
        pytest.param(
            _DELETE,
            "It uploads files.\nIt also retries.\n",
            id="delete-unchanged-hard-wrapped",
        ),
        pytest.param(
            draft(pair("- keep\n- drop", "- keep")),
            "- keep \r\n- drop\r\n",
            id="delete-unchanged-trailing-space",
        ),
        pytest.param(
            draft(pair("It uploads files. It retries.", "It uploads files.")),
            "It uploads files. It also retries.\n",
            id="delete-unchanged-old-miscopied",
        ),
        pytest.param(_WHAT_ONLY, "## What\n\nIt retries three times.", id="what-only"),
        pytest.param(_OLD_H1, _DISJOINT_AFTER, id="old-h1"),
        pytest.param(
            draft(section("新描述", "It retries <待補 number> times.")),
            "It retries <待補 number> times.",
            id="placeholder-also-in-body",
        ),
        pytest.param(
            draft(pair("Alpha.", "Beta <fill>.")),
            "Beta <fill>.",
            id="placeholder-lowercase",
        ),
        pytest.param(
            _DISJOINT + "## 合併前要處理\n\n- 補 changelog。\n",
            _DISJOINT_AFTER,
            id="extra-section",
        ),
        pytest.param(
            draft(
                pair("It retries once.", "It retries three times."),
                extra="- **待辦**：補 changelog。\n",
            ),
            _DISJOINT_AFTER,
            id="todo-field",
        ),
        pytest.param(
            draft(
                pair("It retries once.", "It retries three times."),
                url="https://github.com/acme/widgets/pull/8",
            ),
            _DISJOINT_AFTER,
            id="other-pr",
        ),
        pytest.param(
            _DISJOINT.replace("- **Title**：不變\n", ""),
            _DISJOINT_AFTER,
            id="no-title-field",
        ),
        pytest.param(_DISJOINT.rstrip("`\n"), _DISJOINT_AFTER, id="unclosed-fence"),
        pytest.param(
            _DISJOINT + "````text\nextra\n````\n", _DISJOINT_AFTER, id="two-fences"
        ),
        pytest.param(
            draft(section("把這一句", "Alpha.")), "Beta.", id="only-old-section"
        ),
        pytest.param(
            draft(section("把這一句（1）", "Alpha."), section("換成（2）", "Beta.")),
            "Beta.",
            id="number-mismatch",
        ),
        pytest.param(
            draft(pair("Alpha.", "Beta.", 1), pair("Gamma.", "Beta.", 2)),
            "Beta.",
            id="same-new-text-twice",
        ),
        pytest.param(draft(pair("Alpha.", "Alpha.")), "Alpha.", id="old-equals-new"),
        pytest.param(draft(pair("Alpha.", "")), "Beta.", id="empty-new"),
        pytest.param(draft(section("新描述", "")), "", id="empty-full-body"),
        pytest.param(
            draft(pair("Alpha.", "Beta."), section("新描述", "Beta.")),
            "Beta.",
            id="full-body-with-pair",
        ),
        pytest.param(draft(), "anything", id="no-changes"),
        pytest.param(draft(_NEW_TITLE), "anything", id="new-title-but-unchanged"),
        pytest.param(draft(title="改"), "anything", id="changed-without-new-title"),
        pytest.param(
            draft(pair("Alpha.", "Beta.")) + "貼完記得回覆。\n", "Beta.", id="prose"
        ),
        pytest.param(
            draft(pair("Alpha.", "Beta.")) + "<!-- 先別貼 -->\n",
            "Beta.",
            id="html-comment",
        ),
        pytest.param("", "", id="empty-file"),
    ],
)
def test_unreadable(text, body):
    verdict = judge(text, body)

    assert verdict.state == "unreadable"
    assert verdict.reason


@pytest.mark.parametrize(
    "title, body", [(None, _DISJOINT_AFTER), (TITLE, None)], ids=["title", "body"]
)
def test_missing_pr_data_is_unreadable(title, body):
    assert judge(_DISJOINT, body, title).state == "unreadable"


def test_pr_reference_ignores_case_of_owner_and_repo():
    assert judge(_DISJOINT, _DISJOINT_AFTER, ref=("Acme", "Widgets", "7")).state == (
        "applied"
    )


def test_pending_reason_names_the_change():
    assert "第 2 處" in judge(_TWO, "Beta.\n\nGamma.\n").reason


_FORMAT = (
    Path(__file__).resolve().parent.parent
    / "skills"
    / "pr-sync-check"
    / "references"
    / "pr-update-draft-format.md"
)


def _templates() -> list[str]:
    text = _FORMAT.read_text(encoding="utf-8")
    found = [
        chunk.split("\n`````", 1)[0] + "\n"
        for chunk in text.split("`````markdown\n")[1:]
    ]
    return [
        template.replace("OWNER", "acme")
        .replace("REPO", "widgets")
        .replace("NUMBER", "7")
        .replace("PR_TITLE", TITLE)
        for template in found
    ]


@pytest.mark.parametrize(
    "index, before, after",
    [
        (
            0,
            (TITLE, "The operator retries once.\n\nErrors are logged.\n"),
            (
                TITLE,
                "The operator retries three times.\n\nErrors are logged and re-raised.\n",
            ),
        ),
        (
            1,
            (TITLE, "## What\n\nThe operator retries once.\n"),
            (
                "Retry and re-raise operator errors",
                "## Why\n\nErrors were swallowed.\n\n## What\n\n"
                "The operator retries three times, then re-raises.",
            ),
        ),
    ],
    ids=["paired", "full-body"],
)
def test_templates_in_the_skill_are_readable(index, before, after):
    """Guards the format reference against drifting away from the parser."""
    templates = _templates()
    assert len(templates) == 2

    assert judge(templates[index], before[1], before[0]).state == "pending"
    assert judge(templates[index], after[1], after[0]).state == "applied"
