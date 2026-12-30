# Work Board — 型別偵測與球權判定（§2）

Loaded on demand by [`skills/work-board/SKILL.md`](https://github.com/Lee-W/maigo/blob/main/skills/work-board/SKILL.md) §2 — 型別偵測、刷新抓的欄位、三張球權判定表。
本檔內文原樣自 SKILL.md 搬出，章節編號（§1a、§3a 等）沿用原編號，SKILL.md 內仍以這些編號互相引用。

### 型別偵測（加 item 時跑一次）

1. URL → 直接解析 owner/repo + 型別 + 編號
2. 裸編號 → `gh api repos/<owner>/<repo>/issues/<n>`，有 `pull_request` key ＝ PR
3. PR 再看 `author.login` 是否等於 `gh api user --jq .login` → 🔀 vs 👀；接棒清單裡的 PR 一律當 🔀，見 [format-spec](https://github.com/Lee-W/maigo/blob/main/skills/work-board/references/format-spec.md)
4. `gh` 抓不到 → 狀態詞 `抓不到`（P0，orchestrator 指派），併進 🎯（🐛／🔀）或 👀（別人的 PR）最上面，附錯誤末行

### 刷新時抓的欄位

```bash
# issue
gh issue view <n> --repo <r> --json title,state,stateReason,assignees,author,comments,createdAt,updatedAt,labels,closedByPullRequestsReferences
# PR（自己的與在審的同一組）
gh pr view <n> --repo <r> --json title,state,isDraft,mergedAt,mergeable,reviewDecision,createdAt,updatedAt,headRefOid,headRefName,baseRefName,commits,reviews,comments,author,statusCheckRollup,additions,deletions
```

「你」＝ `gh api user --jq .login`（沿用 review board 既有做法）。
「你最後活動 vs 他人最後活動」的比對邏輯：把 comments + reviews 的 author + 時間戳整理成
`gh_meta`，交給 [`scripts/board_state.py`](https://github.com/Lee-W/maigo/blob/main/scripts/board_state.py)
的 `classify()` 純函式比較——這是這次重構後的**判定邏輯正典**，本節三張表只是它的人類可讀
鏡像，兩者不一致以程式為準（`tests/test_board_state.py` 逐條守）。

呼叫方式（薄 CLI，stdin 餵 JSON 陣列 `[{type, gh_meta, prior_status}]`）：

```bash
echo '[{"type": "🐛", "gh_meta": {"state": "OPEN"}, "prior_status": null}]' \
  | python3 "${CLAUDE_PLUGIN_ROOT}/scripts/board_state.py" --you <login>
```

`mergeable` 欄位可能回 `CONFLICTING` / `MERGEABLE` / `UNKNOWN`（GitHub 尚在計算）；
`classify()` 只在明確 `CONFLICTING` 時判定衝突，`UNKNOWN` fallthrough 到其他規則，不誤判。

### 球權判定表（merged / closed 一律優先 → ✅；由上往下第一個命中）

**🐛 issue**：

| 條件 | 狀態 | section | rank |
|---|---|---|---|
| `state == CLOSED` | `closed`（stateReason / linked PR 併入旁註） | ✅ | P9 |
| prior 為 `DUP` / `CLOSE` | 保留該 verdict | ✅ | P9 |
| board 無 verdict（剛加入、從未 triage） | `待 triage` → `/maigo:triage-issue <n>` | 🎯 | P6 |
| prior `READY` 且無 assignee（或 assignee 是你） | `READY` → `/maigo:take-issue <n>` | 🎯 | P7 |
| 已 take（prior `IN_PROGRESS`） | `IN_PROGRESS`（旁註 branch 名） | 🎯 | P5 |
| 你最後活動後有別人新 comment | `有新回覆` → `/maigo:triage-issue <n>`（重判） | 🎯 | P2 |
| prior `NEEDS_INFO` 或你留言後無新活動 | `NEEDS_INFO` | ⏳ | P8 |

機器人帳號的留言不算別人的活動。機器人身分只看 GitHub 回報的作者型別（GraphQL `__typename == "Bot"`），不看 login 名稱；
型別由 `scripts/board_fetch.py` 抓料時補上，沒有型別資訊（手動流程直接用 `gh ... view`、型別查詢失敗）一律當真人。

**🔀 你的 PR（含接棒）**（每次刷新純由 gh metadata 重算，不看 prior_status）：

| 條件 | 狀態 | section | rank |
|---|---|---|---|
| merged / closed | `merged` / `closed` | ✅ | P9 |
| `isDraft == true` | `WIP`（自己 draft＝還在寫） | 🎯 | P5 |
| `mergeable == CONFLICTING` | `有衝突` → `/maigo:address-comments` | 🎯 | P1 |
| `statusCheckRollup` 有 FAILURE | `CI 紅` → `gh pr checks <n>` | 🎯 | P1 |
| `reviewDecision == CHANGES_REQUESTED` | `CHANGES_REQUESTED` → `/maigo:address-comments` | 🎯 | P1 |
| 你最後 push/comment 後有別人 review/comment，或有未解決且你還沒回的 thread | `有新 comment` → `/maigo:address-comments` | 🎯 | P2 |
| `reviewDecision == APPROVED` 且 CI 綠 | `可合併` → `gh pr merge <n>` | 🎯 | P3 |
| `statusCheckRollup` 有 PENDING（其餘正常） | `CI 等待` | ⏳ | P8 |
| 其他（最後活動是你） | `等 review` | ⏳ | P8 |
| 作者不是你（接棒）且落在上面最後兩列 | `接棒` | 🎯 | P5 |

`有新 comment` 這一列裡，機器人帳號（定義見上方 issue 表下）的 comment 與 review 不算別人的活動；判斷 thread 有沒有回時，
先忽略機器人的留言再看最後一則是不是你的，只有機器人留言的 thread 不算未回。取消 `[x]` 用同一套「別人的活動」，機器人留言不會清掉勾選。

**已 approve（`👍`）**：另外判定，不改狀態詞與 rank，只改分區與排序（`own_pr_approved()`）。由上往下第一個命中：

1. 不是 🔀，或狀態是 `merged`／`closed`：否。
2. `reviewDecision == CHANGES_REQUESTED`：否；`reviewDecision == APPROVED`：是。
3. 其餘（含 `REVIEW_REQUIRED` 與空字串）看 `reviews`：只取 `authorAssociation` 為 `MEMBER`／`OWNER`／`COLLABORATOR`
   的 `APPROVED`／`CHANGES_REQUESTED`／`DISMISSED`，每人取最新一筆。任一人最新是 `CHANGES_REQUESTED` 則否，
   否則任一人最新是 `APPROVED` 就是；approve 落在舊 head 也算。

是的話，P0–P8 一律進 🎯 並排最前；唯一例外是 `CI 等待`，它留在 ⏳（帶 `👍`，排在 ⏳ 自己的項目最前面）。approve 本身也是「別人的 review」，所以你的 PR 被 approve 之後你沒回過話時，狀態詞會是 `有新 comment`。

**👀 在審的 PR**：

| 條件 | 狀態 | section | rank |
|---|---|---|---|
| merged / closed | `merged` / `closed` | ✅ | P9 |
| `isDraft == true` | `他人草稿` | ⏳ | P8 |
| report 的 head 與目前 head 不同，或最後 review／已看完／送出後有新 commit、作者留言 | `↩︎ 回你的球` → `/maigo:review <n>` | 👀 | P2 |
| 使用者明確 `--reviewed` 本版 report，之後無新活動 | `已看完`；本地確認，不代表送出 GitHub | ⏳ | P8 |
| 有本地 report / verdict，尚未確認且沒有這輪送出的 GitHub review | `待送出`；先看 report，再決定送出或 `--reviewed` | 👀 | P1 |
| GitHub 已送出這輪 review，且無新活動 | 本地 verdict（若有）；否則 `已看完` | ⏳ | P8 |
| 沒有本地 report 或已送出 review | `待 review` → `/maigo:review <n>` | 👀 | P4 |

👀 只看 PR 作者的活動，其他帳號（含機器人）的留言本來就不觸發；機器人開的 PR 照常收。

`board_state.py --maigo-root <repo-root>` 讀 report 的明確時間與 head；舊報告才退回 mtime。
`待送出` 的下一步：`.maigo/review/<id>/draft.md` 存在才給 `gh pr review` 指令，旗標依 `review.md` 記錄的送出形式
（`approve`／`comment`／`request-changes`，沒記錄就維持 `--comment --body-file`）；gh 對 comment 與 request-changes
要求非空內文，所以草稿內文只有空白時，`approve` 給不帶 `--body-file` 的 `--approve`，其餘兩種給提示句。不存在時
改為「尚無草稿：先起草 …（§4.5 裁決 gate）」——否則使用者照 board 跑指令會因檔案不存在而失敗
（2026-10 batch 有 5 顆 `待送出` 指向沒起草的 draft.md）。沒給 `--maigo-root` 時無從判斷，維持給指令。
「這輪已送出」以你的 GitHub review 的 `commit_id` 等於 report 的 `head_sha`、或 `submitted_at` 晚於 report 的 `reviewed_at` 為準；
只看「這顆 PR 上有沒有你的 review」會把前一輪的 review 誤判成本地草稿已送——手動盤點（例如批次整理草稿前挑出未送清單）同樣適用
（2026-11-12 實例：#73748、#76221、#75499 的已送 review 都是 11-02 舊 commit 的前一輪，本地 follow-up 草稿其實未送，卻被當成已送而跳過）。
`PENDING` / `DISMISSED` 的 GitHub review 不算已送出。`--reviews` 檢視只列 `needs_review`
為 true 的項目：待 review、回你的球、待送出，依 rank 排序；**這個過濾結果不得拿去重寫
完整 board**。索引顯示標題與貢獻者；最後 review／已看完時間在細節與對話待看清單中顯示。

review verdict 詞彙沿用 [`strict-review`](https://github.com/Lee-W/maigo/blob/main/skills/strict-review/SKILL.md)；
per-PR queue 排序 / 前置處理（merged / closed / draft 自動 skip 或問使用者）另見
[`review-batch-queue.md`](https://github.com/Lee-W/maigo/blob/main/skills/strict-review/references/review-batch-queue.md)，
那份文件管的是 **per-run 排隊**，跟本表管的**跨 session 落點**是兩件事。

### 回答「還沒 review 的有哪些」之前先對本地審查狀態

使用者問「還沒 review 的有哪些／還剩哪些」這類未審清單時，不能只靠 GitHub 搜尋（例如 `-reviewed-by:@me`）回答。搜尋只看得到已經送上 GitHub 的 review；本地審完、草稿還沒送出的 PR 會被當成沒審過（曾把某位 maintainer 幾顆已在本地審完的 PR 列成未審，還說要開始審）。

先對帳，再回答：

1. 對每顆候選 PR 看 `.maigo/review/<id>/review.md` 是否存在，並比對檔頭 metadata 的 `head_sha` 與 PR 現在的 head。
2. 對 board 的狀態詞（`待送出`、`↩︎ 回你的球`），與上面「👀 在審的 PR」判定表一致。
3. 回答時把清單分成三類，每顆 PR 明講屬於哪一類：
   - **沒審過**：沒有本地 `review.md`，也沒有已送出的 review。
   - **本地審完、待送出**：`review.md` 的 `head_sha` 等於現在的 head，只差送出。
   - **本地審過但 head 已變**：`head_sha` 與現在的 head 不同，要重審。

已送出或 `已看完`、且 head 沒變的 PR，不在未審清單內。

### 被問某個項目的 verdict 時，先讀本地 report

被問 board 項目還是不是 need changes、能不能改成 approved 時，先讀細節檔「相關檔案」裡的本地 report（`review/<id>/review.md`，自己的 PR 是 `pr/<id>/review.md`）：回報它的 verdict、它記的 head，以及與現在的 PR head 是否相同；再講 GitHub 上的 review 狀態，兩者分開說。只查 GitHub 就回答，會漏掉使用者指的本地 verdict（曾發生：本地 report 是對舊 head 寫的 `NEEDS_CHANGES`，只查 GitHub 就回了「不算」）。

### Review thread 解決狀態

完整刷新（含 `--all`）另外用 GitHub GraphQL 分頁抓完 `reviewThreads` 與 comments，以 `isResolved` 判定是否已解決；不把 outdated 當成 resolved。細節檔事實區顯示「Review 討論：未解決 N ｜ 已解決 M」。未解決 thread 的留言納入球權判定，已解決的留言不再觸發待處理；空白內文的 `COMMENTED` review 若對應的 threads 全部已解決，也不再觸發「有新 comment」。以上只過濾別人的活動；你自己的回覆不論 thread 是否已解決，都算你最後一次活動。機器人帳號的留言不算別人的活動，下面「最後一則」也不算機器人的留言（回覆草稿的移除條件例外，仍看實際的最後一則）。自己的 🔀 另有一條不看時間先後的規則：只要有未解決、且你還沒回的 thread，就是「有新 comment」（接棒的 PR 要你有過活動才適用）。已回＝thread 最後一則留言是你的，或之後你在 PR 的 top-level 留言貼了該 thread 任一留言的 `#discussion_r<id>` 連結；沒貼連結的一般留言不算。有內文的 review、正式 `CHANGES_REQUESTED`、一般 PR 留言與新 commit 仍依原規則判定。抓取失敗或不完整不當成零筆，保留舊資料並回報錯誤；刷新不修改本地 review 報告、`pr-comments.md`、`inline-comments.md`、`## 判斷` 或 `## 筆記`。例外有兩個，都只在自己的 PR（🔀）。第一個是 `pr/<id>/reply-draft.md`：草稿節在回覆區塊以外連到的 inline thread 在 GitHub 上都已 resolved、且每個 thread 的最後一則留言都是你的，該節才會直接移除（在 top-level 留言貼連結不算）；回覆區塊裡連到這顆 PR 未 resolved 或對不上的 thread 時，該節不移除；表格列只動對照表（第一個 `## ` 之前或 `## 對照表` 節）裡指向這些節的列。移除前先備份，並在輸出列出移除了哪幾則；節裡有粗體標籤欄位與回覆區塊以外的內容、對不上或不確定的一律保留。第二個是 `pr/<id>/pr-update-draft.md`：GitHub 上的 title／description 已照草稿列出的每一處改完，整份檔才刪除，刪前永久備份到 `draft-backup/`；沒改完或讀不懂的一律保留（格式與判定見 [`pr-update-draft-format.md`](https://github.com/Lee-W/maigo/blob/main/skills/pr-sync-check/references/pr-update-draft-format.md)，想保留一份可改完的草稿，加一條 `- **待辦**：…`）。
