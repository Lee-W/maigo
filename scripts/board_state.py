#!/usr/bin/env python3
"""
Single source of truth for Work Board state (`.maigo/board.md`) classification.

Defines the detail-state enum (with rank / section / default next_action),
the pure `classify()` transition function, `ALLOWED_TRANSITIONS` — the
declarative transition graph a property test checks `classify()` against —
以及 `detail_path()`：把 issue/PR URL 算成 `.maigo/i/<slug>.md` 細節檔路徑的正典。
完整的 `next_action` 與規模 `Δ+A/-D` 不進 board 索引行，是細節檔（`.maigo/i/<slug>.md`）的資料來源；
自己的 🔀 已被 approve（`own_pr_approved()`）時 `badges` 帶 `👍`，section 是 🎯（結案與 `CI 等待` 除外）。
行動區（🎯／👀）的索引行只帶短版——`short_action`（≤6 顯示欄的動作字詞）與 `size`
（`+A/-D`，滿千縮成 `k`）；👀 區與「🔀 有新 comment」的列改以 `result`（本地 review verdict／
對方 review 決定，見 `result_label()`）取代 `→動作`。完整版放細節檔是因為索引行有 80 欄預算，一條指令放不下。
索引行格式見 `skills/work-board/SKILL.md`。

跑（薄 CLI）：

```
echo '[{"type": "🐛", "gh_meta": {"state": "OPEN"}, "prior_status": null, "url": null}]' \
    | python3 scripts/board_state.py --you octocat --repo owner/repo
```

stdin：JSON 陣列 `[{type, gh_meta, prior_status, url, local_verdict_at}]`
（`type` 是 🐛/🔀/👀；`prior_status` 是上次寫進 board.md 的狀態詞或 `null`；
未知/過期的狀態詞視為 `null`，向下相容自動正規化；`url` 是 optional 的 GitHub
issue/PR URL，用來算 `detail_path`；`local_verdict_at` 是 optional 的 ISO 8601
時間戳，只對 👀 型別有意義——本地產出這次 review verdict 的時間。顯式給了就
直接用；省略且帶了 `--maigo-root` 時，`main()` 自動用 `github_ref()` 算出的
`<id>` 找 `.maigo/review/<id>/review.md`（👀 項目＝別人的 PR，固定讀 `review/`，
不讀自己 PR 的 `pr/<id>/`）。新版優先取 metadata `reviewed_at`；
舊檔沒有 metadata 才取 UTC mtime（明確標為推估）。report 的 `head_sha` 用來偵測新 push，
`acknowledged_at` / `acknowledged_by` 記使用者本地已看完，不表示 GitHub 已送出。
檔案不存在時退回 GitHub reviews 與 prior_status。
optional `checked`（bool，現檔勾選）、`checkbox_change`（`checked`/`unchecked`/null，
來自 `board_sync.py plan`）、`prior_badges`（list）：（任一出現才輸出）多三個欄位——`checked`（最終勾選，
沒帶 `checked` 時為 `null`＝不要動 checkbox）、`learn_pending`（👀 剛被勾、且沒有 🧠）、
`acked_current`（report 已由你在目前 head 之後 ack）。規則見 `checkbox_after_refresh()`。
🔀 另可帶 `prior_checked`（上次 snapshot 的勾選）、`prior_others_activity_at`、
`snapshot_written_at`：三個條件同時成立（見 `should_reset_own_pr_checkbox()`）時輸出
`reset_checkbox: true` 並把 `checked` 清成 false；`others_activity_at` 是別人最新活動時間。
stdout：JSON 陣列；含 section/rank/status/next_action/short_action/result/shows_result/size/badges/detail_path、title/author、
last_reviewed_at/review_time_source/acknowledged_at、needs_review 與 index_entry。
`--reviews` 僅輸出待看 PR 並依 rank 排序；不可拿過濾後的結果覆寫整份 board。
（`rank` 是整數，數字越小優先序越高，呼叫端直接用它排序；`detail_path` 無 `url`
或無法解析時為 `null`）。

`--you <login>` 提供目前使用者的 GitHub login，用來比較「你 vs 別人最後活動」；
省略時視為空字串（時間戳比較一律不觸發，退回各狀態機的預設分支）。
`--stale-days`（預設 14）控制 `💤` badge 的門檻。
`--repo <owner/name>` 提供 board 綁定的 cwd repo，用來判斷 `detail_path` 是否算
「同 repo」；省略時視為空字串（一律當跨 repo 處理）。
`--maigo-root <dir>` 提供 `.maigo/` 所在的 repo root，用來自動算
`local_verdict_at`（見上）；省略時不自動算，行為與這個選項加入前完全一致。

stdlib-only；`classify()` 與 `compute_badges()` 皆為純函式——`classify()`
完全不碰時間；`compute_badges()` 需要 wall-clock 比較，因此把 `now` 當成
明確參數傳入，不在函式內部呼叫 `datetime.now()`。`detail_path()` 同樣是純函式，
只做字串解析，不打任何網路請求。

`待送出`（`UNPOSTED_VERDICT`）的 `next_action` 模板含佔位字
`_REVIEW_DRAFT_PLACEHOLDER`；`main()` 在 `url` 可解析出識別碼時，用
function-level import 把它換成 `artifact_path("review-draft", ref)` 算出的
真實路徑（👀 項目固定是別人的 PR，傳 `owner="others"`；見 `main()` 內註解說明為何不能在模組頂層 import `artifact_path`）；
`url` 缺失或無法解析時保留佔位字，不假造路徑。有給 `--maigo-root` 而該草稿檔不存在時，
`next_action` 改為「尚無草稿：先起草 …」提示，不給一條照跑會失敗的 `gh pr review` 指令。
這句提示是寫進細節檔（`.maigo/i/<id>.md`）的內容、不是 shell 指令，所以路徑寫成相對於細節檔的
`../review/<id>/draft.md`（`gf` 不依賴 cwd）；草稿存在時的 `gh pr review … --body-file .maigo/…` 是要
貼到 repo root 執行的指令字串，維持 repo-root 相對。

草稿存在時，旗標依 `review.md` 記錄的送出形式（metadata `send_form`，由
`review_report.py set-send-form` 寫入）決定：`approve`／`comment`／`request-changes` 對應同名的
`gh pr review` 旗標。gh 對 comment 與 request-changes 要求非空內文、approve 可以不帶，所以內文只有
空白時，`approve` 給不帶 `--body-file` 的 `gh pr review <n> --approve`，其餘兩種改給提示句而不是會失敗的指令。
沒有 `send_form`（舊報告、gate 還沒跑）時維持 `--comment --body-file`，與先前逐字相同；
沒給 `--maigo-root` 時讀不到內文，一律當作有內文。
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import unicodedata
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from enum import Enum, IntEnum
from pathlib import Path

STALE_DAYS_DEFAULT = 14


class Rank(IntEnum):
    """優先序階梯，10 級，數字越小越優先。永遠由 detail state 推導，不獨立儲存。"""

    P0 = 0
    P1 = 1
    P2 = 2
    P3 = 3
    P4 = 4
    P5 = 5
    P6 = 6
    P7 = 7
    P8 = 8
    P9 = 9


class Section(str, Enum):
    """board.md 的四個區塊。永遠由 rank、型別與是否已 approve 推導，不獨立儲存。"""

    NEXT = "🎯"
    REVIEW = "👀"
    WAITING = "⏳"
    DONE = "✅"


class ItemType(str, Enum):
    """對應 board.md 行文法的型別 emoji。"""

    ISSUE = "🐛"
    OWN_PR = "🔀"
    REVIEW_PR = "👀"


class BoardStatus(str, Enum):
    """Detail state——board.md 的 `**<狀態詞>**`。這是狀態機的唯一真相來源。"""

    # 跨型別終端狀態
    CLOSED = "closed"
    MERGED = "merged"
    DUP = "DUP"
    CLOSE = "CLOSE"
    ARCHIVED = "已放棄"

    # P0：orchestrator 指派，classify() 永遠不產出
    UNREACHABLE = "抓不到"

    # 🐛 issue
    PENDING_TRIAGE = "待 triage"
    READY = "READY"
    IN_PROGRESS = "IN_PROGRESS"
    NEW_REPLY = "有新回覆"
    NEEDS_INFO = "NEEDS_INFO"

    # 🔀 你的 PR
    WIP = "WIP"
    CONFLICT = "有衝突"
    CI_RED = "CI 紅"
    CHANGES_REQUESTED = "CHANGES_REQUESTED"
    NEW_COMMENT = "有新 comment"
    MERGEABLE = "可合併"
    CI_PENDING = "CI 等待"
    AWAITING_REVIEW = "等 review"
    TAKEN_OVER = "接棒"

    # 👀 在審的 PR
    OTHERS_DRAFT = "他人草稿"
    PENDING_REVIEW = "待 review"
    BALL_BACK = "↩︎ 回你的球"
    BLOCKED = "BLOCKED"
    NEEDS_CHANGES = "NEEDS_CHANGES"
    APPROVE_WITH_NITS = "APPROVE_WITH_NITS"
    APPROVE = "APPROVE"
    UNPOSTED_VERDICT = "待送出"
    REVIEWED = "已看完"


@dataclass(frozen=True)
class StatusMeta:
    rank: Rank
    next_action: str | None
    # 索引行用的短動作：無空白、顯示寬度 ≤6；None ＝ 這個狀態不需要使用者動手
    short_action: str | None = None


# 待送出的 next_action 模板佔位字：`main()` 在 url 可解析時，用
# function-level import 的 `artifact_path("review-draft", ref)` 換掉這段
# （見 `main()` 內的 circular-import 註解）；url 缺失時保留佔位字，不假造路徑。
_REVIEW_DRAFT_PLACEHOLDER = "<review-draft>"


def display_width(text: str) -> int:
    """
    近似終端顯示欄寬：East Asian Wide/Fullwidth（含 emoji）算 2、組合字元與變體選擇符
    （如 `↩︎` 的 VS15）算 0、其餘（含 Ambiguous 如 `→`、`Δ`）算 1。是近似值，不是 nvim 實際欄寬。
    """
    width = 0
    for char in text:
        if unicodedata.category(char) in ("Mn", "Me", "Cf"):
            continue
        width += 2 if unicodedata.east_asian_width(char) in ("W", "F") else 1
    return width


# `待送出` 草稿不存在時的短動作（與 `_missing_draft_action` 同一個判斷）
_MISSING_DRAFT_SHORT_ACTION = "起草"


# 結果欄詞彙：與 `review_report.VERDICTS` 同步（測試鎖相等）。
RESULT_VERDICTS = ("APPROVE", "APPROVE_WITH_NITS", "NEEDS_CHANGES", "BLOCKED")
RESULT_APPROVED = "已核准"
RESULT_CHANGES_REQUESTED = "要求修改"
RESULT_LAST_PREFIX = "上次 "
RESULT_WORDS = (*RESULT_VERDICTS, RESULT_APPROVED, RESULT_CHANGES_REQUESTED)

# 索引行的 badges：唯一來源。順序即寫出順序，`👍`（自己的 PR 已被 approve）排最前。
APPROVED_BADGE = "👍"
BADGE_ORDER = f"{APPROVED_BADGE}🧠🔖💤"

# 索引行的本機 branch／worktree 欄位；parser、renderer、fallback 共用這一份。
BRANCH_GLYPH = "🌿"
WORKTREE_GLYPH = "📂"
NO_WORKTREE = "無worktree"
NO_LOCAL_BRANCH = "本機無"


def displayable_branch(name: object) -> bool:
    """A branch name that fits one board token and a one-line code span."""
    return (
        isinstance(name, str)
        and bool(name)
        and name.isprintable()
        and "`" not in name
        and not any(c.isspace() for c in name)
    )


# `authorAssociation` 視為有寫入權限的值；只有這些人的 approve 算數
_WRITE_ASSOCIATIONS = frozenset({"MEMBER", "OWNER", "COLLABORATOR"})
# 會改變一位 reviewer 立場的 review 狀態；`COMMENTED`／`PENDING` 不參與
_STANCE_STATES = frozenset({"APPROVED", "CHANGES_REQUESTED", "DISMISSED"})


def format_size(additions: object, deletions: object) -> str | None:
    """`+A/-D`；任一數字 ≥1000 時縮成一位小數加 `k`（`+1.2k/-340`）。缺數字回 None。"""
    if not isinstance(additions, int) or not isinstance(deletions, int):
        return None

    def compact(n: int) -> str:
        return f"{(n + 50) // 100 / 10:.1f}k" if n >= 1000 else str(n)

    return f"+{compact(additions)}/-{compact(deletions)}"


def result_label(
    item_type: ItemType,
    status: BoardStatus,
    section: Section,
    gh_meta: dict,
    verdict: str | None,
) -> str | None:
    """
    索引行的「結果」欄：👀 區且本地報告有 verdict → verdict 原詞，回你的球時前綴 `上次 `；
    🔀 `有新 comment` 依 `reviewDecision` 顯示 `已核准`／`要求修改`；其餘 None。
    """
    if item_type is ItemType.REVIEW_PR and section is Section.REVIEW:
        if verdict not in RESULT_VERDICTS:
            return None
        prefix = RESULT_LAST_PREFIX if status is BoardStatus.BALL_BACK else ""
        return f"{prefix}{verdict}"
    if item_type is ItemType.OWN_PR and status is BoardStatus.NEW_COMMENT:
        return {
            "APPROVED": RESULT_APPROVED,
            "CHANGES_REQUESTED": RESULT_CHANGES_REQUESTED,
        }.get(gh_meta.get("reviewDecision") or "")
    return None


def shows_result(item_type: ItemType, status: BoardStatus, section: Section) -> bool:
    """該列的行尾位置是否改放結果欄（不論有沒有結果）：👀 區，或 🔀 有新 comment。"""
    return (item_type is ItemType.REVIEW_PR and section is Section.REVIEW) or (
        item_type is ItemType.OWN_PR and status is BoardStatus.NEW_COMMENT
    )


def _missing_draft_action(draft: str) -> str:
    """`待送出` hint when `--maigo-root` shows the draft was never written.

    `draft` is the repo-root-relative `.maigo/…` path; the hint lands in a detail file under
    `.maigo/i/`, so it is written relative to that file (`../review/<id>/draft.md`).
    """
    relative = f"../{draft.removeprefix('.maigo/')}"
    return f"尚無草稿：先起草 `{relative}`（`/maigo:review` §4.5 裁決 gate）"


_SEND_FORM_FLAGS = {
    "approve": "--approve",
    "comment": "--comment",
    "request-changes": "--request-changes",
}


def _unposted_verdict_action(
    send_form: object, draft_path: str, draft_text: str | None
) -> str:
    """`待送出` command that follows the send form recorded in `review.md`.

    No (or unknown) `send_form` keeps the old `--comment --body-file` string byte for byte.
    gh requires a non-empty body for comment and request-changes but not for approve, so an
    empty draft gives a bare `--approve`, and a hint (not a command that would fail) for the
    other two. `draft_text=None` means the content could not be read; assume it has a body.
    """
    flag = _SEND_FORM_FLAGS.get(send_form) if isinstance(send_form, str) else None
    if flag is None:
        return f"gh pr review <n> --comment --body-file {draft_path}"
    if draft_text is not None and not draft_text.strip():
        if send_form == "approve":
            return "gh pr review <n> --approve"
        relative = f"../{draft_path.removeprefix('.maigo/')}"
        return f"草稿內文是空的：{send_form} 需要內文，先補 `{relative}`"
    return f"gh pr review <n> {flag} --body-file {draft_path}"


_STATUS_META: dict[BoardStatus, StatusMeta] = {
    # P0：抓不到
    BoardStatus.UNREACHABLE: StatusMeta(Rank.P0, None),
    # P1：卡住的，以及報告已寫好只差送出的（待送出要快點送，排在回你的球之前）
    BoardStatus.CONFLICT: StatusMeta(Rank.P1, "/maigo:address-comments", "解衝突"),
    BoardStatus.CI_RED: StatusMeta(Rank.P1, "gh pr checks <n>", "修CI"),
    BoardStatus.CHANGES_REQUESTED: StatusMeta(
        Rank.P1, "/maigo:address-comments", "修改"
    ),
    BoardStatus.UNPOSTED_VERDICT: StatusMeta(
        Rank.P1,
        f"gh pr review <n> --comment --body-file {_REVIEW_DRAFT_PLACEHOLDER}",
        "送出",
    ),
    # P2：球被打回
    BoardStatus.BALL_BACK: StatusMeta(Rank.P2, "/maigo:review <n>", "重審"),
    BoardStatus.NEW_REPLY: StatusMeta(Rank.P2, "/maigo:triage-issue <n>", "重判"),
    BoardStatus.NEW_COMMENT: StatusMeta(Rank.P2, "/maigo:address-comments", "回覆"),
    # P3：一步就結束
    BoardStatus.MERGEABLE: StatusMeta(Rank.P3, "gh pr merge <n>", "merge"),
    # P4：等你審
    BoardStatus.PENDING_REVIEW: StatusMeta(Rank.P4, "/maigo:review <n>", "審"),
    # P5：手上正在做
    BoardStatus.IN_PROGRESS: StatusMeta(Rank.P5, None),
    BoardStatus.WIP: StatusMeta(Rank.P5, None),
    BoardStatus.TAKEN_OVER: StatusMeta(Rank.P5, None),
    # P6：沒判過
    BoardStatus.PENDING_TRIAGE: StatusMeta(
        Rank.P6, "/maigo:triage-issue <n>", "triage"
    ),
    # P7：可以開工
    BoardStatus.READY: StatusMeta(Rank.P7, "/maigo:take-issue <n>", "接手"),
    # P8：等別人
    BoardStatus.AWAITING_REVIEW: StatusMeta(Rank.P8, None),
    BoardStatus.CI_PENDING: StatusMeta(Rank.P8, None),
    BoardStatus.NEEDS_INFO: StatusMeta(Rank.P8, None),
    BoardStatus.OTHERS_DRAFT: StatusMeta(Rank.P8, None),
    BoardStatus.BLOCKED: StatusMeta(Rank.P8, None),
    BoardStatus.NEEDS_CHANGES: StatusMeta(Rank.P8, None),
    BoardStatus.APPROVE_WITH_NITS: StatusMeta(Rank.P8, None),
    BoardStatus.APPROVE: StatusMeta(Rank.P8, None),
    BoardStatus.REVIEWED: StatusMeta(Rank.P8, None),
    # P9：結案
    BoardStatus.CLOSED: StatusMeta(Rank.P9, None),
    BoardStatus.MERGED: StatusMeta(Rank.P9, None),
    BoardStatus.DUP: StatusMeta(Rank.P9, None),
    BoardStatus.CLOSE: StatusMeta(Rank.P9, None),
    BoardStatus.ARCHIVED: StatusMeta(Rank.P9, None),
}

assert set(_STATUS_META) == set(BoardStatus), "每個 BoardStatus 都必須有 rank"


def section_for(
    rank: Rank, item_type: ItemType, approved: bool = False, status: str | None = None
) -> Section:
    """
    (Rank, 型別) → section：P0–P7 中 👀 進 `REVIEW`、🔀／🐛 進 `NEXT`；
    P8 進 ⏳、P9 進 ✅（不分型別）。例外：`approved` 的 🔀 在 P0–P8 一律進 `NEXT`，
    但 `status` 是 `CI 等待` 時照 rank 走（還沒有你要做的事）。
    """
    if (
        approved
        and item_type is ItemType.OWN_PR
        and rank <= Rank.P8
        and status != BoardStatus.CI_PENDING
    ):
        return Section.NEXT
    if rank <= Rank.P7:
        return Section.REVIEW if item_type is ItemType.REVIEW_PR else Section.NEXT
    if rank == Rank.P8:
        return Section.WAITING
    return Section.DONE


_REVIEW_VERDICTS = frozenset(
    {
        BoardStatus.BLOCKED,
        BoardStatus.NEEDS_CHANGES,
        BoardStatus.APPROVE_WITH_NITS,
        BoardStatus.APPROVE,
    }
)
_REVIEW_ACTIVE_VERDICTS = _REVIEW_VERDICTS | {
    BoardStatus.BALL_BACK,
    BoardStatus.UNPOSTED_VERDICT,
    BoardStatus.REVIEWED,
}
# Fresh report/submission evidence may arrive independently of the prior board row.
_REVIEW_STATES = _REVIEW_ACTIVE_VERDICTS | {
    BoardStatus.PENDING_REVIEW,
    BoardStatus.OTHERS_DRAFT,
}
_REVIEW_TRANSITIONS = frozenset(
    _REVIEW_STATES | {BoardStatus.MERGED, BoardStatus.CLOSED}
)

_OWN_PR_STATES = frozenset(
    {
        BoardStatus.WIP,
        BoardStatus.CONFLICT,
        BoardStatus.CI_RED,
        BoardStatus.CHANGES_REQUESTED,
        BoardStatus.NEW_COMMENT,
        BoardStatus.MERGEABLE,
        BoardStatus.CI_PENDING,
        BoardStatus.AWAITING_REVIEW,
        BoardStatus.TAKEN_OVER,
    }
)
# 🔀 你的 PR 判定表完全不看 prior_status，每次刷新純由 gh_meta 重算——
# 所以這幾個狀態彼此互通，唯一的出邊限制是「一定含 MERGED/CLOSED」。
_OWN_PR_ALL_TRANSITIONS = frozenset(
    _OWN_PR_STATES | {BoardStatus.MERGED, BoardStatus.CLOSED}
)

ALLOWED_TRANSITIONS: dict[BoardStatus | None, frozenset[BoardStatus]] = {
    None: frozenset(
        {
            BoardStatus.CLOSED,
            BoardStatus.PENDING_TRIAGE,
            BoardStatus.MERGED,
            BoardStatus.OTHERS_DRAFT,
            BoardStatus.PENDING_REVIEW,
        }
        | _OWN_PR_STATES
    ),
    # 🐛 issue
    BoardStatus.PENDING_TRIAGE: frozenset(
        {BoardStatus.CLOSED, BoardStatus.PENDING_TRIAGE}
    ),
    BoardStatus.READY: frozenset({BoardStatus.CLOSED, BoardStatus.READY}),
    BoardStatus.IN_PROGRESS: frozenset({BoardStatus.CLOSED, BoardStatus.IN_PROGRESS}),
    BoardStatus.NEEDS_INFO: frozenset(
        {BoardStatus.CLOSED, BoardStatus.NEEDS_INFO, BoardStatus.NEW_REPLY}
    ),
    BoardStatus.NEW_REPLY: frozenset(
        {BoardStatus.CLOSED, BoardStatus.NEW_REPLY, BoardStatus.NEEDS_INFO}
    ),
    BoardStatus.DUP: frozenset({BoardStatus.DUP, BoardStatus.CLOSED}),
    BoardStatus.CLOSE: frozenset({BoardStatus.CLOSE, BoardStatus.CLOSED}),
    # 🔀 你的 PR —— 每個非終端狀態都能互通（見上方註解）
    BoardStatus.WIP: _OWN_PR_ALL_TRANSITIONS,
    BoardStatus.CONFLICT: _OWN_PR_ALL_TRANSITIONS,
    BoardStatus.CI_RED: _OWN_PR_ALL_TRANSITIONS,
    BoardStatus.CHANGES_REQUESTED: _OWN_PR_ALL_TRANSITIONS,
    BoardStatus.NEW_COMMENT: _OWN_PR_ALL_TRANSITIONS,
    BoardStatus.MERGEABLE: _OWN_PR_ALL_TRANSITIONS,
    BoardStatus.CI_PENDING: _OWN_PR_ALL_TRANSITIONS,
    BoardStatus.AWAITING_REVIEW: _OWN_PR_ALL_TRANSITIONS,
    BoardStatus.TAKEN_OVER: _OWN_PR_ALL_TRANSITIONS,
    # Review transitions are determined by current local/GitHub evidence.
    **{status: _REVIEW_TRANSITIONS for status in _REVIEW_STATES},
    # 終端狀態：無出邊（只能被 purge），自迴圈代表「刷新時原樣保留」
    BoardStatus.CLOSED: frozenset({BoardStatus.CLOSED}),
    BoardStatus.MERGED: frozenset({BoardStatus.MERGED}),
    BoardStatus.ARCHIVED: frozenset({BoardStatus.ARCHIVED}),
    # P0：orchestrator 指派；下次抓得到就正常重判，出邊涵蓋所有狀態
    BoardStatus.UNREACHABLE: frozenset(BoardStatus),
}

ALLOWED_TRANSITIONS[None] |= _REVIEW_TRANSITIONS

assert set(ALLOWED_TRANSITIONS) == set(BoardStatus) | {None}, (
    "ALLOWED_TRANSITIONS 必須涵蓋每個 BoardStatus 加上 None（剛加入、無 prior）"
)


@dataclass(frozen=True)
class ClassifyResult:
    section: Section
    rank: Rank
    status: BoardStatus
    next_action: str | None


def next_action_for_status(status: str) -> str | None:
    """給 UI 用：已知狀態詞回其 `next_action`；未知狀態詞或無預設下一步一律回 `None`。"""
    try:
        return _STATUS_META[BoardStatus(status)].next_action
    except ValueError:
        return None


_GITHUB_ISSUE_OR_PR_URL_RE = re.compile(
    r"^https://github\.com/(?P<owner>[^/]+)/(?P<repo>[^/]+)/(?:pull|issues)/(?P<number>\d+)/?$"
)


def github_ref(url: str, home_repo: str = "") -> str | None:
    """
    把 issue/PR URL 算成識別碼片段（不含路徑前綴／副檔名）。

    `home_repo`（cwd repo，`owner/name`）與 URL 所屬 repo 相同時回 `<n>`；
    跨 repo（含 `home_repo` 為空字串——省略時一律當跨 repo）回 `<repo>-<n>`。
    只認 `https://github.com/<owner>/<repo>/(pull|issues)/<n>` 形式，其餘（非
    GitHub 網域、非 issue/PR 路徑、格式壞掉）一律回 `None`。

    已知限制（刻意取捨，不要自作主張加 owner 前綴）：`<repo>` 只取 repo 名、
    不含 owner，不同 owner 的同名 repo 在跨 repo 情境會撞號——路徑短優先。

    供 `scripts/artifact_path.py` 的第 1 級識別碼來源重用，不重複實作。
    """
    if not url:
        return None
    match = _GITHUB_ISSUE_OR_PR_URL_RE.match(url.strip())
    if not match:
        return None
    owner = match.group("owner")
    repo = match.group("repo")
    number = match.group("number")
    if home_repo and f"{owner}/{repo}" == home_repo:
        return number
    return f"{repo}-{number}"


def detail_path(url: str, home_repo: str = "") -> str | None:
    """
    把 issue/PR URL 算成 board 索引行用的細節檔相對路徑（相對 `.maigo/`）。

    薄封裝：實際的 URL 解析在 `github_ref()`，這裡只加 `i/` 前綴與 `.md` 副檔名。
    """
    ref = github_ref(url, home_repo)
    if ref is None:
        return None
    return f"i/{ref}.md"


def _parse_ts(ts: str) -> datetime:
    parsed = datetime.fromisoformat(ts.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


def is_bot_activity(node: dict) -> bool:
    """GitHub 回報作者是機器人帳號；沒有型別資訊一律當真人。"""
    return (node.get("author") or {}).get("__typename") == "Bot"


def _activity_events(gh_meta: dict, you: str) -> list[tuple[str, str]]:
    """
    收集 (author_login, timestamp) 事件：開 issue/PR ＋ comments ＋ reviews。

    機器人的 comment／review 不是活動，不收。
    已解決 thread 只過濾別人的活動；`you` 的回覆仍要算進你最後一次活動。
    """
    events: list[tuple[str, str]] = []
    author = (gh_meta.get("author") or {}).get("login")
    created_at = gh_meta.get("createdAt")
    if author and created_at:
        events.append((author, created_at))
    for comment in gh_meta.get("comments") or []:
        login = (comment.get("author") or {}).get("login")
        ts = comment.get("createdAt")
        if login and ts and not is_bot_activity(comment):
            events.append((login, ts))
    threads = gh_meta.get("reviewThreads") or []
    review_threads: dict[str, list[dict]] = {}
    for thread in threads:
        for comment in thread.get("comments") or []:
            review_id = (comment.get("pullRequestReview") or {}).get("id")
            if review_id:
                review_threads.setdefault(review_id, []).append(thread)
            login = (comment.get("author") or {}).get("login")
            if not thread["isResolved"] or login == you:
                ts = comment.get("createdAt")
                if login and ts and not is_bot_activity(comment):
                    events.append((login, ts))
    for review in gh_meta.get("reviews") or []:
        linked = review_threads.get(review.get("id"))
        login = (review.get("author") or {}).get("login")
        if (
            login != you
            and linked
            and all(t["isResolved"] for t in linked)
            and review.get("state") == "COMMENTED"
            and not (review.get("body") or "").strip()
        ):
            continue
        ts = review.get("submittedAt") or review.get("createdAt")
        if login and ts and not is_bot_activity(review):
            events.append((login, ts))
    return events


def _last_timestamp_by(events: list[tuple[str, str]], login: str) -> datetime | None:
    if not login:
        return None
    timestamps = [_parse_ts(ts) for author, ts in events if author == login]
    return max(timestamps) if timestamps else None


def _has_activity_after(
    events: list[tuple[str, str]], login: str | None, since: datetime
) -> bool:
    if not login:
        return False
    return any(author == login and _parse_ts(ts) > since for author, ts in events)


def _posted_by_you_since(reviews: list[dict], you: str, since: datetime | None) -> bool:
    """
    `you` 有沒有貼過 review——`since` 給定時只算 `submittedAt`/`createdAt` ≥
    `since` 的那些（本地新產出的 verdict 之後才貼的才算數，同 session 裡的舊
    review 不算「已送出這次的判斷」）；`since` 為 `None`（`local_verdict_at`
    欄位缺席）時退回舊行為，任一貼過就算。
    """
    for review in reviews:
        if review.get("state") in {"PENDING", "DISMISSED"}:
            continue
        if (review.get("author") or {}).get("login") != you:
            continue
        if since is None:
            return True
        ts = review.get("submittedAt") or review.get("createdAt")
        if ts and _parse_ts(ts) >= since:
            return True
    return False


def _is_others_event(author: str, you: str) -> bool:
    return author != you


def _has_others_activity_after(
    events: list[tuple[str, str]], you: str, since: datetime
) -> bool:
    return any(
        _is_others_event(author, you) and _parse_ts(ts) > since for author, ts in events
    )


_DISCUSSION_ID_RE = re.compile(r"discussion_r(\d+)")


def _linked_from_your_comment(
    gh_meta: dict, you: str, comments: list[dict], last_comment: dict
) -> bool:
    """`you` 有沒有在 `last_comment` 之後，用 PR 的 top-level 留言貼該 thread 的連結回覆。"""
    ids = {
        found
        for comment in comments
        for found in _DISCUSSION_ID_RE.findall(comment.get("url") or "")
    }
    last_ts = last_comment.get("createdAt")
    if not ids or not last_ts:
        return False
    last = _parse_ts(last_ts)
    return any(
        (reply.get("author") or {}).get("login") == you
        and (ts := reply.get("createdAt"))
        and _parse_ts(ts) > last
        and not ids.isdisjoint(_DISCUSSION_ID_RE.findall(reply.get("body") or ""))
        for reply in gh_meta.get("comments") or []
    )


def _has_unanswered_thread(gh_meta: dict, you: str) -> bool:
    """
    有沒有未解決、`you` 還沒回的 review thread（留言依時間先後排列）。

    已回＝最後一則是 `you` 的，或之後有 `you` 貼了該 thread 連結的 top-level 留言。
    「最後一則」不算機器人的留言；只有機器人留言的 thread 不必回。
    """
    for thread in gh_meta.get("reviewThreads") or []:
        comments = thread.get("comments") or []
        human = [c for c in comments if not is_bot_activity(c)]
        if thread["isResolved"] or not human:
            continue
        if (human[-1].get("author") or {}).get("login") == you:
            continue
        if not _linked_from_your_comment(gh_meta, you, comments, human[-1]):
            return True
    return False


def _ci_status(rollup: list[dict]) -> str:
    """回 `"red"` / `"pending"` / `"green"`；沒有 check 一律視為綠燈（不卡人）。"""
    if not rollup:
        return "green"
    has_pending = False
    for check in rollup:
        state = check.get("state")
        if check.get("__typename") == "StatusContext" or (
            state is not None and not check.get("status")
        ):
            # StatusContext 只有 `state`，`conclusion` 永遠是 null——不能當 pending。
            if state in {"FAILURE", "ERROR"}:
                return "red"
            if state in {"PENDING", "EXPECTED"}:
                has_pending = True
            continue
        conclusion = check.get("conclusion")
        status = check.get("status")
        if conclusion in {"FAILURE", "TIMED_OUT", "ERROR"} or status in {
            "FAILURE",
            "ERROR",
        }:
            return "red"
        if conclusion is None or status in {
            "IN_PROGRESS",
            "QUEUED",
            "PENDING",
            "WAITING",
        }:
            has_pending = True
    return "pending" if has_pending else "green"


def _is_conflicting(gh_meta: dict) -> bool:
    # `mergeable` 也可能是 `MERGEABLE` 或 `UNKNOWN`（GitHub 尚在計算）——
    # 只有明確 `CONFLICTING` 才判定衝突，`UNKNOWN` fallthrough 到其他規則。
    return gh_meta.get("mergeable") == "CONFLICTING"


def _classify_issue(
    gh_meta: dict, prior_status: BoardStatus | None, you: str
) -> BoardStatus:
    if gh_meta.get("state") == "CLOSED":
        return BoardStatus.CLOSED
    if prior_status in (BoardStatus.DUP, BoardStatus.CLOSE):
        return prior_status
    if prior_status in (None, BoardStatus.PENDING_TRIAGE):
        return BoardStatus.PENDING_TRIAGE
    assignees = {
        a.get("login") for a in gh_meta.get("assignees") or [] if a.get("login")
    }
    if prior_status is BoardStatus.READY and (not assignees or you in assignees):
        return BoardStatus.READY
    if prior_status is BoardStatus.IN_PROGRESS:
        return BoardStatus.IN_PROGRESS
    events = _activity_events(gh_meta, you)
    your_last = _last_timestamp_by(events, you)
    if your_last is not None and _has_others_activity_after(events, you, your_last):
        return BoardStatus.NEW_REPLY
    if prior_status is BoardStatus.NEEDS_INFO or your_last is not None:
        return BoardStatus.NEEDS_INFO
    return prior_status or BoardStatus.PENDING_TRIAGE


# 作者不是你的 🔀 ＝接棒清單裡的 PR，型別由 board_refresh.apply_takeover 維護
def _classify_own_pr(gh_meta: dict, you: str) -> BoardStatus:
    author = (gh_meta.get("author") or {}).get("login") or ""
    taken_over = bool(author and you and author.lower() != you.lower())
    if gh_meta.get("state") == "MERGED" or gh_meta.get("mergedAt"):
        return BoardStatus.MERGED
    if gh_meta.get("state") == "CLOSED":
        return BoardStatus.CLOSED
    if gh_meta.get("isDraft"):
        return BoardStatus.WIP
    if _is_conflicting(gh_meta):
        return BoardStatus.CONFLICT
    ci = _ci_status(gh_meta.get("statusCheckRollup") or [])
    if ci == "red":
        return BoardStatus.CI_RED
    if gh_meta.get("reviewDecision") == "CHANGES_REQUESTED":
        return BoardStatus.CHANGES_REQUESTED
    events = _activity_events(gh_meta, you)
    your_last = _last_timestamp_by(events, you)
    # 別處較晚的回覆不代表回過每個 thread，所以未回的 thread 不看時間先後。
    if your_last is not None and (
        _has_unanswered_thread(gh_meta, you)
        or _has_others_activity_after(events, you, your_last)
    ):
        return BoardStatus.NEW_COMMENT
    if gh_meta.get("reviewDecision") == "APPROVED" and ci == "green":
        return BoardStatus.MERGEABLE
    if taken_over:
        return BoardStatus.TAKEN_OVER
    if ci == "pending":
        return BoardStatus.CI_PENDING
    return BoardStatus.AWAITING_REVIEW


def own_pr_approved(item_type: ItemType, status: BoardStatus, gh_meta: dict) -> bool:
    """
    自己的 🔀 是否已被有寫入權限的人 approve（不分 head 新舊）。

    `reviewDecision` 有明確結論（`APPROVED`／`CHANGES_REQUESTED`）就照它；否則看個別
    review：每位寫入者取最新一筆立場，任一人要求修改即不算，其餘有人 approve 就算。
    """
    if item_type is not ItemType.OWN_PR:
        return False
    if status in (BoardStatus.MERGED, BoardStatus.CLOSED):
        return False
    decision = gh_meta.get("reviewDecision")
    if decision in ("APPROVED", "CHANGES_REQUESTED"):
        return decision == "APPROVED"
    latest: dict[str, tuple[datetime, str]] = {}
    for review in gh_meta.get("reviews") or []:
        login = (review.get("author") or {}).get("login")
        stamp = review.get("submittedAt") or review.get("createdAt")
        state = review.get("state")
        if (
            not login
            or not stamp
            or state not in _STANCE_STATES
            or review.get("authorAssociation") not in _WRITE_ASSOCIATIONS
        ):
            continue
        when = _parse_ts(stamp)
        if login not in latest or when >= latest[login][0]:
            latest[login] = (when, state)
    states = {state for _, state in latest.values()}
    return "APPROVED" in states and "CHANGES_REQUESTED" not in states


def _classify_review_pr(
    gh_meta: dict,
    prior_status: BoardStatus | None,
    you: str,
    local_verdict_at: str | None = None,
    review: dict | None = None,
) -> BoardStatus:
    if gh_meta.get("state") == "MERGED" or gh_meta.get("mergedAt"):
        return BoardStatus.MERGED
    if gh_meta.get("state") == "CLOSED":
        return BoardStatus.CLOSED
    if gh_meta.get("isDraft"):
        return BoardStatus.OTHERS_DRAFT
    review = review or {}
    local_verdict_at = local_verdict_at or review.get("reviewed_at")
    reviews = gh_meta.get("reviews") or []
    since = _parse_ts(local_verdict_at) if local_verdict_at else None
    posted_by_you = _posted_by_you_since(reviews, you, since)
    acknowledged = (
        review.get("acknowledged_at")
        if review.get("acknowledged_by") == you and you
        else None
    )
    events = _activity_events(gh_meta, you)
    posted_times = [
        _parse_ts(r.get("submittedAt") or r["createdAt"])
        for r in reviews
        if (r.get("author") or {}).get("login") == you
        and r.get("state") not in {"PENDING", "DISMISSED"}
        and (r.get("submittedAt") or r.get("createdAt"))
    ]
    seen_times = [
        t for t in (since, _parse_ts(acknowledged) if acknowledged else None) if t
    ]
    seen_times.extend(posted_times)
    seen_at = max(seen_times) if seen_times else None
    old_head = review.get("head_sha")
    new_head = gh_meta.get("headRefOid")
    if old_head and new_head and old_head != new_head:
        return BoardStatus.BALL_BACK
    if seen_at:
        author = (gh_meta.get("author") or {}).get("login")
        commits = gh_meta.get("commits") or []
        if _has_activity_after(events, author, seen_at) or any(
            c.get("committedDate") and _parse_ts(c["committedDate"]) > seen_at
            for c in commits
        ):
            return BoardStatus.BALL_BACK
    if acknowledged and (since is None or _parse_ts(acknowledged) >= since):
        return BoardStatus.REVIEWED
    has_local = bool(local_verdict_at) or prior_status in _REVIEW_ACTIVE_VERDICTS
    if has_local and not posted_by_you:
        return BoardStatus.UNPOSTED_VERDICT
    if posted_by_you:
        verdict = _parse_prior_status(review.get("verdict"))
        if verdict in _REVIEW_VERDICTS:
            return verdict
        if prior_status in _REVIEW_VERDICTS:
            return prior_status
        return BoardStatus.REVIEWED
    return BoardStatus.PENDING_REVIEW


def classify(
    item_type: ItemType,
    gh_meta: dict,
    prior_status: BoardStatus | None,
    you: str = "",
    local_verdict_at: str | None = None,
    review: dict | None = None,
) -> ClassifyResult:
    """
    純函式：`(item_type, gh_meta, prior_status, you, local_verdict_at, review) ->
    section/status/rank/next_action`。

    不做任何 I/O；從 report 的明確時間/head 與 `gh_meta` 的 comments/reviews/commits
    比較新活動，不呼叫 `datetime.now()`（那是 `compute_badges()` 的事）。
    `local_verdict_at` 只有 `item_type is ItemType.REVIEW_PR` 時有效，其餘型別忽略。
    """
    if item_type is ItemType.ISSUE:
        status = _classify_issue(gh_meta, prior_status, you)
    elif item_type is ItemType.OWN_PR:
        status = _classify_own_pr(gh_meta, you)
    elif item_type is ItemType.REVIEW_PR:
        status = _classify_review_pr(
            gh_meta, prior_status, you, local_verdict_at, review
        )
    else:  # pragma: no cover - ItemType 是總函式，理論上不會落到這裡
        raise ValueError(f"unknown item_type: {item_type!r}")
    meta = _STATUS_META[status]
    return ClassifyResult(
        section=section_for(
            meta.rank, item_type, own_pr_approved(item_type, status, gh_meta), status
        ),
        rank=meta.rank,
        status=status,
        next_action=meta.next_action,
    )


def compute_badges(
    gh_meta: dict, now: datetime, stale_days: int = STALE_DAYS_DEFAULT
) -> list[str]:
    """純函式，但需要 wall-clock——`now` 一律由呼叫端明確傳入。"""
    badges: list[str] = []
    updated_at = gh_meta.get("updatedAt")
    if updated_at:
        try:
            updated = _parse_ts(updated_at)
        except ValueError:
            updated = None
        if updated is not None and (now - updated) > timedelta(days=stale_days):
            badges.append("💤")
    return badges


def _parse_prior_status(raw: object) -> BoardStatus | None:
    """未知/過期狀態詞視為 `None`（向下相容：新 vocab 是舊的超集，自動正規化）。"""
    if not raw:
        return None
    try:
        return BoardStatus(raw)
    except ValueError:
        return None


def _import_artifact_path():
    """
    Function-level import: `artifact_path.py` imports `github_ref` from this
    module at module scope, so this module importing `artifact_path` back at
    module scope would fail (circular import, `artifact_path` not yet
    defined). Deferring to call time breaks the cycle; `classify()` stays a
    pure function untouched. Shared by both call sites in `main()` that need
    `artifact_path()`.
    """
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from artifact_path import artifact_path

    return artifact_path


def _auto_local_verdict_at(url: str, home_repo: str, maigo_root: str) -> str | None:
    """
    自動算 `local_verdict_at`：`url` 解析不出 `<id>`，或
    `<maigo_root>/.maigo/review/<id>/review.md` 不存在（含 `maigo_root` 為空
    字串——`--maigo-root` 省略時），一律回 `None`，呼叫端據此退回舊行為。
    只服務 👀 項目（別人的 PR），固定讀 `review/`，不做 `pr/` 兩處都找。

    新報告優先使用不受 touch/複製/acknowledge 影響的 `reviewed_at`。
    舊報告 mtime 用 `tz=timezone.utc` 明確轉換——這是 POSIX 時間戳轉 aware datetime，
    天生不會有時區偏移，不需要（也不能）用 naive `fromtimestamp()` 再手動猜
    系統時區。
    """
    if not maigo_root:
        return None
    ref = github_ref(url, home_repo)
    if ref is None:
        return None
    artifact_path = _import_artifact_path()
    review_path = Path(maigo_root) / artifact_path("review", ref, owner="others")
    record = _load_review(url, home_repo, maigo_root)
    if record.get("reviewed_at"):
        return record["reviewed_at"]
    try:
        mtime = review_path.stat().st_mtime
    except OSError:
        return None
    return datetime.fromtimestamp(mtime, tz=timezone.utc).isoformat()


def _load_review(url: str, home_repo: str, maigo_root: str) -> dict:
    if not maigo_root or not github_ref(url, home_repo):
        return {}
    artifact_path = _import_artifact_path()
    from review_report import metadata

    path = Path(maigo_root) / artifact_path(
        "review", github_ref(url, home_repo), owner="others"
    )
    try:
        record = metadata(path.read_text())
    except FileNotFoundError:
        return {}
    if record and record.get("source") != url.rstrip("/"):
        raise ValueError(f"Review ownership conflict: {path}")
    return record


def acked_current(review: dict, you: str, head: str | None) -> bool:
    """You acknowledged this report at the current head, after it was written."""
    acknowledged = review.get("acknowledged_at")
    reviewed = review.get("reviewed_at")
    return bool(
        you
        and acknowledged
        and review.get("acknowledged_by") == you
        and head
        and review.get("head_sha") == head
        and (not reviewed or _parse_ts(acknowledged) >= _parse_ts(reviewed))
    )


def latest_others_activity(events: list[tuple[str, str]], you: str) -> datetime | None:
    """別人（非 `you`）最新一次活動的時間；沒有別人的活動回 None。"""
    timestamps = [
        _parse_ts(ts) for author, ts in events if _is_others_event(author, you)
    ]
    return max(timestamps) if timestamps else None


def resolve_checkbox_baseline(
    prior_others_at: str | None, snapshot_written_at: str | None
) -> datetime | None:
    """
    🔀 勾選重置的比較基準：上次存的 `others_activity_at`，沒有（或解析不了）就退回
    snapshot 的 `written_at`；兩者都用不了（第一次刷新）回 None。
    """
    for raw in (prior_others_at, snapshot_written_at):
        if not raw:
            continue
        try:
            return _parse_ts(raw)
        except (ValueError, TypeError, AttributeError):
            continue
    return None


def should_reset_own_pr_checkbox(
    status: BoardStatus,
    prior_checked: bool,
    others_latest: datetime | None,
    baseline: datetime | None,
) -> bool:
    """
    自己的 🔀 行是否要把舊的 `[x]` 重置：上次 snapshot 就已勾、現在是 `有新 comment`、
    且別人最新活動晚於基準（見 `resolve_checkbox_baseline()`）。沒有基準一律不重置。
    """
    if not (prior_checked and status is BoardStatus.NEW_COMMENT and others_latest):
        return False
    return baseline is not None and others_latest > baseline


def checkbox_after_refresh(
    item_type: ItemType,
    checked_now: bool,
    acked_current: bool,
    needs_review: bool,
    reset_on_new_comment: bool = False,
) -> bool:
    """
    刷新後的最終 checkbox。👀：`(acked_current or checked_now) and not needs_review`
    （回你的球／待 review 自動取消勾，`--reviewed` 之後一定是勾）；🔀 原樣保留，只有
    `reset_on_new_comment`（見 `should_reset_own_pr_checkbox()`）時清勾；🐛 純學習訊號，
    原樣保留。
    """
    if item_type is ItemType.REVIEW_PR:
        return (acked_current or checked_now) and not needs_review
    if item_type is ItemType.OWN_PR and reset_on_new_comment:
        return False
    return checked_now


def index_entry(
    item_type: ItemType,
    status: BoardStatus,
    detail: str | None,
    title: str,
    author: str,
    short_action: str | None = None,
    size: str | None = None,
    result: str | None = None,
    branch: str | None = None,
) -> str:
    """One-line display text `… — [<title> ]<detail>` (detail last, like a board line);
    checkbox, badges and numbering belong to the caller.

    `short_action` / `size` 只該在行動區（🎯／👀）傳入，呼叫端決定。
    `result` 佔 `→動作` 的位置（呼叫端有結果欄時不傳 `short_action`）。
    `branch` 只輸出 `🌿<branch>`、不帶 checkout 標記：這裡沒有查本機。
    """
    contributor = f" @{author}" if author else ""
    action = f" →{short_action}" if short_action else ""
    action += f" {result}" if result else ""
    delta = f" {size}" if size else ""
    delta += f" {BRANCH_GLYPH}{branch}" if branch else ""
    clean_title = " ".join(title.split())
    tail = " ".join(part for part in (clean_title, detail) if part)
    return (
        f"{item_type.value} {status.value}{contributor}{action}{delta} — {tail}".strip()
    )


def evaluate_items(
    items: list[dict],
    *,
    you: str,
    repo: str,
    maigo_root: str,
    now: datetime,
    stale_days: int = STALE_DAYS_DEFAULT,
    reviews_only: bool = False,
    review_overrides: dict[str, dict] | None = None,
) -> list[dict]:
    """
    `main()` 的逐項分類迴圈。項目錯誤一律 raise `ValueError`（訊息即 stderr 內容）。

    `review_overrides[url]` 有值時取代 `_load_review` 的結果——給 refresh 預覽
    模擬 ack 用（不寫 review.md 也能讓 `acked_current` 反映 ack 後的狀態）。
    `reviews_only` 時略過非 `needs_review` 的項目；排序留給呼叫端。
    """
    overrides = review_overrides or {}
    results: list[dict] = []
    for index, item in enumerate(items):
        try:
            item_type = ItemType(item["type"])
        except (KeyError, ValueError, TypeError) as error:
            raise ValueError(f"第 {index} 項 `type` 無效：{error}") from error
        gh_meta = item.get("gh_meta") or {}
        prior_status = _parse_prior_status(item.get("prior_status"))
        review = item.get("review") or {}
        item_url = item.get("url") or ""
        try:
            if item_type is ItemType.REVIEW_PR and item_url in overrides:
                review = overrides[item_url]
            elif item_type is ItemType.REVIEW_PR and maigo_root:
                review = _load_review(item_url, repo, maigo_root)
        except OSError as error:
            raise ValueError(str(error)) from error
        local_verdict_at = item.get("local_verdict_at")
        review_time_source = "explicit" if local_verdict_at else None
        if local_verdict_at is None and review.get("reviewed_at"):
            local_verdict_at = review["reviewed_at"]
            review_time_source = "report"
        if local_verdict_at is None and item_type is ItemType.REVIEW_PR and maigo_root:
            local_verdict_at = _auto_local_verdict_at(item_url, repo, maigo_root)
            if local_verdict_at:
                review_time_source = "report" if review.get("reviewed_at") else "mtime"
        result = classify(
            item_type, gh_meta, prior_status, you, local_verdict_at, review
        )
        badges = compute_badges(gh_meta, now, stale_days)
        if own_pr_approved(item_type, result.status, gh_meta):
            badges.insert(0, APPROVED_BADGE)

        next_action = result.next_action
        short_action = _STATUS_META[result.status].short_action
        if result.status is BoardStatus.UNPOSTED_VERDICT and next_action is not None:
            ref = github_ref(item_url, repo)
            send_form = review.get("send_form")
            if ref is not None:
                artifact_path = _import_artifact_path()
                draft = artifact_path("review-draft", ref, owner="others")
                if maigo_root and not (Path(maigo_root) / draft).is_file():
                    next_action = _missing_draft_action(draft)
                    short_action = _MISSING_DRAFT_SHORT_ACTION
                elif send_form:
                    draft_text = None
                    if maigo_root:
                        try:
                            draft_text = (Path(maigo_root) / draft).read_text(
                                encoding="utf-8", errors="replace"
                            )
                        except OSError:
                            draft_text = None
                    next_action = _unposted_verdict_action(send_form, draft, draft_text)
                else:
                    next_action = next_action.replace(_REVIEW_DRAFT_PLACEHOLDER, draft)
            elif send_form:
                next_action = _unposted_verdict_action(
                    send_form, _REVIEW_DRAFT_PLACEHOLDER, None
                )

        needs_review = item_type is ItemType.REVIEW_PR and result.status in {
            BoardStatus.PENDING_REVIEW,
            BoardStatus.BALL_BACK,
            BoardStatus.UNPOSTED_VERDICT,
        }
        if reviews_only and not needs_review:
            continue
        current_ack = item_type is ItemType.REVIEW_PR and acked_current(
            review, you, gh_meta.get("headRefOid")
        )
        others_latest = (
            latest_others_activity(_activity_events(gh_meta, you), you)
            if item_type is ItemType.OWN_PR
            else None
        )
        baseline = resolve_checkbox_baseline(
            item.get("prior_others_activity_at"), item.get("snapshot_written_at")
        )
        reset_checkbox = (
            item_type is ItemType.OWN_PR
            and bool(item.get("checked"))
            and should_reset_own_pr_checkbox(
                result.status, bool(item.get("prior_checked")), others_latest, baseline
            )
        )
        # 被別的狀態遮住（CI 紅、衝突…）而沒重置的新活動，不能推進基準，
        # 否則之後狀態轉回 `有新 comment` 時舊的勾會永遠留著。
        hold_baseline = (
            item_type is ItemType.OWN_PR
            and bool(item.get("checked"))
            and bool(item.get("prior_checked"))
            and not reset_checkbox
            and others_latest is not None
            and baseline is not None
            and others_latest > baseline
        )
        stored_others_at = baseline if hold_baseline else others_latest
        checked = (
            checkbox_after_refresh(
                item_type,
                bool(item["checked"]),
                current_ack,
                needs_review,
                reset_checkbox,
            )
            if "checked" in item
            else None
        )
        learn_pending = (
            item_type is ItemType.REVIEW_PR
            and item.get("checkbox_change") == "checked"
            and "🧠" not in (item.get("prior_badges") or [])
        )
        title = gh_meta.get("title") or item.get("title") or ""
        author = (gh_meta.get("author") or {}).get("login") or item.get("author") or ""
        detail = detail_path(item_url, repo)
        size = (
            format_size(gh_meta.get("additions"), gh_meta.get("deletions"))
            if item_type is not ItemType.ISSUE
            else None
        )
        in_action_section = result.section in (Section.NEXT, Section.REVIEW)
        row_shows_result = in_action_section and shows_result(
            item_type, result.status, result.section
        )
        result_text = (
            result_label(
                item_type, result.status, result.section, gh_meta, review.get("verdict")
            )
            if row_shows_result
            else None
        )
        head_ref = gh_meta.get("headRefName")
        branch = (
            head_ref
            if item_type is ItemType.OWN_PR
            and result.section is not Section.DONE
            and displayable_branch(head_ref)
            else None
        )
        extra: dict = {}
        if {"checked", "checkbox_change", "prior_badges"} & item.keys():
            extra = {
                "checked": checked,
                "learn_pending": learn_pending,
                "acked_current": current_ack,
                "reset_checkbox": reset_checkbox,
                "others_activity_at": stored_others_at.isoformat()
                if stored_others_at
                else None,
            }
        results.append(
            {
                **extra,
                "section": result.section.value,
                "rank": int(result.rank),
                "status": result.status.value,
                "next_action": next_action,
                "short_action": short_action,
                "result": result_text,
                "shows_result": row_shows_result,
                "size": size,
                "badges": badges,
                "detail_path": detail,
                "title": title,
                "author": author,
                "last_reviewed_at": local_verdict_at,
                "review_time_source": review_time_source,
                "acknowledged_at": review.get("acknowledged_at"),
                "needs_review": needs_review,
                "index_entry": index_entry(
                    item_type,
                    result.status,
                    detail,
                    title,
                    author,
                    short_action
                    if in_action_section and not row_shows_result
                    else None,
                    size if in_action_section else None,
                    result_text,
                    branch,
                ),
            }
        )
    return results


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--you", default="", help="目前使用者的 GitHub login")
    parser.add_argument(
        "--stale-days", type=int, default=STALE_DAYS_DEFAULT, help="💤 badge 門檻天數"
    )
    parser.add_argument(
        "--repo",
        default="",
        help="board 綁定的 cwd repo（owner/name），判定 detail_path 同 repo/跨 repo",
    )
    parser.add_argument(
        "--maigo-root",
        default="",
        help="`.maigo/` 所在的 repo root；提供時自動算未顯式給值的 local_verdict_at",
    )
    parser.add_argument("--reviews", action="store_true", help="只列現在需要你看的 PR")
    args = parser.parse_args(argv)

    raw = sys.stdin.read()
    try:
        items = json.loads(raw) if raw.strip() else []
    except json.JSONDecodeError as error:
        sys.stderr.write(f"board_state: stdin 不是合法 JSON：{error}\n")
        return 1
    if not isinstance(items, list):
        sys.stderr.write("board_state: stdin JSON 必須是陣列\n")
        return 1

    try:
        results = evaluate_items(
            items,
            you=args.you,
            repo=args.repo,
            maigo_root=args.maigo_root,
            now=datetime.now(timezone.utc),
            stale_days=args.stale_days,
            reviews_only=args.reviews,
        )
    except ValueError as error:
        sys.stderr.write(f"board_state: {error}\n")
        return 1

    if args.reviews:
        results.sort(key=lambda row: row["rank"])
    json.dump(results, sys.stdout, ensure_ascii=False, indent=2)
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
