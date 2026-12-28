# Strict Review — `/maigo:review` Multi-PR Batch & Queue Reference

Loaded on demand by [`commands/review.md`](https://github.com/Lee-W/maigo/blob/main/commands/review.md) —
full mechanics for the multi-PR batch path: how Raana sorts and prints the queue, the
per-PR status pre-processing table (merged / closed / draft), the default
run-them-all-in-parallel flow, and the opt-in one-at-a-time gate. Read this file for a multi-target review, review-coverage reuse, or verification-checkout setup.

---

`/maigo:review` 接受**多個** PR 用空白或逗號分隔。orchestrator 自動排序後**預設一次平行審完全部**，不在 PR 與 PR 之間等 go-ahead；使用者明講要逐顆才改成一次一個、每顆等 go-ahead（見「逐顆模式」）。

## 樂奈先抓 metadata 排隊

第一輪 🐱 樂奈先以輸入的完整 URL 取得 canonical PR URL，從該 URL 保留每顆的
`<target-repo>`（`owner/repo`）與 `<N>`；之後所有 `gh` 查詢用 canonical URL，或同時帶
`<N> --repo <target-repo>`，不可只留下編號。home repo 只決定 board 與產物位置。
以 parallel 方式抓**每個 PR** 的 lightweight metadata（不抓 diff）：

```bash
gh pr view <canonical-PR-url> --json number,title,additions,deletions,state,isDraft,mergedAt,reviewDecision
```

排序規則：

按 `additions + deletions` **升序**——最少改動先看，一路由小到大。`reviewDecision` 不影響順序。

**只有幾行的小 PR 永遠排最前面。** 使用者可以很快看完，所以這種 PR 的流程先開跑、先拿到驗證名額
（立希 worktree 的 2–3 個上限見下方「預設」第 2 點），結果在狀態更新、裁決 gate 與 roll-up 裡也先列。
這條優先於任何領域或主題的排序偏好（例如「某個區塊的 PR 先看」）：即使別顆屬於偏好區塊，小 PR 仍排在前面。
「小」沒有精確門檻，「幾十行、一兩個檔」是參考，不是切線；後來才加進批次的小 PR 同樣插到前面。
這條是下方「排序只決定 roll-up 的呈現順序」那句的例外：小 PR 優先還會影響開跑與驗證名額的先後。
它只管批次內的開跑與呈現順序，不改 board 的加權檔規則（board 順序仍以加權檔為準，見「預設」第 4 點）。

排好後印一張 queue 表給使用者：

```markdown
## 排序後 review queue（共 N 個）

| 順序 | PR | Title | Lines | State |
|---|---|---|---|---|
| 1 | #X | … | +A/-B | ✅ APPROVED |
| 2 | #Y | … | +A/-B | REVIEW_REQUIRED |
| 3 | #Z | … | +A/-B | ⚠️ CHANGES_REQUESTED |
| — | #W | … | — | ⏭️ skipped (merged) |

共 N 顆，平行開跑（排序只決定 roll-up 的呈現順序；board 順序以加權檔為準）。
```

使用者送多 PR 進來就已經授權整批啟動——**不需要**任何 go-ahead，PR 與 PR 之間也不停。

## 狀態前置處理（每 PR 進 §1 前）

| PR 狀態 | 處理 |
|---|---|
| `state == "MERGED"` 或 `mergedAt` 已設 | 不進流程，queue 上標 `⏭️ skipped (merged)`，**自動推進**到下一個 |
| `state == "CLOSED"` 未 merge | 同上，標 `⏭️ skipped (closed)` |
| `isDraft == true` | 預設 `skip`，不逐顆問（見下方「大批次的預設選擇」）；使用者明講要看才走 |
| 審查**途中**才 merged（發佈報告前重查 `state` 發現） | 不送 review：已發佈的報告照留，註明 merged 時間；對 main 逐項重新驗證 must-fix 是否還在，仍在的起草 follow-up issue（`.maigo/review/<id>/follow-up-issue.md`，附最小重現），已不在的不提；board 行進 ✅ 最近結案 |
| 其他 | 正常進入 §1 樂奈 stage |

merged / closed 的 PR **不需要** review report——只在 queue 表標 skipped 一行帶過。

## 大批次的預設選擇（不必逐次再問）

本檔適用的批次模式下，下列選擇直接套用，使用者另有指示才改（單顆審查的流程在 `strict-review` 本體，不受影響）：

- **draft PR 預設跳過**，不逐顆問。
- **已有舊報告的 PR：同 head 且 coverage 足夠才跳過。** 先查 state（merged／closed 直接 skipped），再取 `gh pr view <canonical-PR-url> --json headRefOid`。執行下方 coverage CLI；只有 `reusable: true` 才在批次總表帶一行並略過。舊報告沒有 coverage、先前只做 design-preview／compliance-only、checklist 不足或必要驗證未 `passed`，都不因 head 相同而跳過；沿用已完成部分，只補缺少的項目或驗證（草稿還沒送出時，先走下方「同 head 重送：先對帳，不整顆重審」）。head 有變時審增量——即使看起來只是 rebase，也用 patch-id 確認 PR 自己的 commit 有沒有動。
- **模型調度用相對降檔**（對齊 [`skills/model-dispatch`](https://github.com/Lee-W/maigo/blob/main/skills/model-dispatch/SKILL.md) 的精神）：探索、規劃、審查三個角色在批次時可比單顆審查降一檔（基準＝單顆審查的調度）；驗證角色可再降一檔，因為它只做機械性的實跑與 read-back。單顆 PR 或高風險 PR 不適用。

Why：數十顆規模下，每顆都問一次或都用最高檔位，成本遠大於收益；使用者在一次 46 顆的批次前如此選擇。head 沒變就跳過則是使用者明確推翻「全部重審」的舊預設（「沒有改動就不用重審」）；以此為準。

coverage 判斷由共同 publisher 讀取結構 metadata，必要 checklist 來自 `hooks/review_modes.json`：

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/review_report.py" check-coverage \
  --cwd <home-repo-root> --repo <home-owner/name> --source <canonical-PR-url> \
  --owner <mine-or-others> --head <current-full-head-sha> --mode <requested-mode>
```

CLI exit 0 表示成功判斷，**不是可以跳過**；必須讀 `reusable`。exit 非零時視為不能復用，先處理錯誤。
`reason` 與 `missing_checklist_items` 說明還缺什麼；不從正文的「APPROVE」反推曾查過全部項目。

## 同 head 重送：先對帳，不整顆重審

批次開跑前，對每顆 PR 比對 `headRefOid` 與既有 `review.md` 的 `head_sha`；相同且草稿未送出就走下面的對帳。

適用：PR 的 head 與上次本地審查相同，但 `check-coverage` 回 `reusable: false`（例如舊報告沒有 coverage metadata 的
`coverage_unknown`），且 `draft.md`／`inline-comments.md` 還沒送出。上面「已有舊報告的 PR」只說「沿用已完成部分，只補缺少的項目或驗證」，沒說草稿放了幾天之後該查什麼；這時不整顆重跑五位角色，先做一輪對帳（一隻唯讀 agent 可做完整批）：

1. **舊報告完整性**：9 項 checklist 有沒有逐項結果、mode 是否標明、Verification 段實際跑了什麼、有沒有沿用更早 head 的重現。
2. **現況**：state、`headRefOid` 是否仍等於報告的 Reviewed commit、CI 紅綠、是否已送過 review。
3. **草稿每則 finding 對照 PR 上所有 review、conversation comment 與 inline thread**（不限報告之後），逐則判「無人提過／已有人提過／作者已回覆或承諾處理」；依留言語意判斷，不靠關鍵字。
4. **報告之後才出現的 thread**：內容是否與草稿結論牴觸（草稿是 approve 時尤其要看）。

分流：

- 無牴觸且無重複 → 照送。
- 與別人的 thread 相近 → 改寫成接話。
- 有牴觸，或舊報告沒涵蓋的主張 → 只對那個主張做窄範圍補審（🟡 爽世讀碼；結論要當 must-fix 送出時再請 🟣 立希實跑重現）。
- 舊報告的缺口（checklist 沒逐項列、驗證沒跑全）列給使用者決定要不要補，不自行重審。

對帳後修改過的草稿一樣要送獨立查核。不因 `coverage_unknown` 直接整顆重審，也不因 head 相同直接說「可照送」。

**分支：head 沒變，但上次審完後有其他 reviewer 的新 review 或留言。** 即使 coverage 可沿用也不跳過，同樣不整顆重審：派審查角色逐點查證對方的事實主張（讀碼找證據），列出與我方草稿的對照——重複、只有我方提、只有對方提；重複的改成接話或刪掉，對方抓到而我方漏的補進報告並重新判 verdict；報告寫明程式碼未重審、沿用上輪驗證。

**分支：head 有變，但 PR 自己的 commit 逐一相同、只有合進 target 的 merge 有手動解衝突。** 不算 rebase-only 也不整顆重審，做法見 [`review-modes.md`](https://github.com/Lee-W/maigo/blob/main/skills/strict-review/references/review-modes.md) 的「Rebase whose merge hand-resolved conflicts」。

Why：一批 6 顆 PR 裡有 4 顆是同 head 重送；對帳抓到一份草稿寫 approve，但兩天前另一位 reviewer 的 thread 指出一個 fallback 會重跑已完成的工具，實跑重現成立，草稿改成請求修改並在該 thread 接話；另一則 inline 與已 resolved 的舊 thread 相近，改成接續舊 thread 的 nit。四顆全部重審要多十幾隻 agent，而且不會自動去比對新 thread。另有三顆「head 沒變、有他人新意見」的 PR，對帳抓到兩個我方漏掉的點，也移除多則會變成重述的草稿。

## 預設：平行審完全部、統一 publish、board 排序以加權檔為準

多 PR 參數的預設流程（不必使用者另外交代）：

1. **先排隊、按 target repo 各自 fetch**：樂奈 metadata 排好 queue、前置處理表過完後，orchestrator
   在各 target checkout **一次**把該 repo 要審的 PR head fetch 成具名本機 ref（`+pull/<N>/head:refs/review/<owner>/<repo>/pr-<N>-latest`，
   不用 `FETCH_HEAD`，fetch 後對 `headRefOid`——細節見下方「大批平行 spawn」一節的 fetch 規則）。
   各 agent 不各自 fetch，避免搶 fetch 與讀到別顆的 head。
2. **平行審**：🟡 爽世唯讀，並行度不受下面這條上限；🟣 立希每顆各自一個**獨立 worktree**（Airflow
   另要各自 fresh `AIRFLOW_HOME`，見下方一節），但**同時存在的 worktree 最多 2–3 個**（與
   [`teammate-flow` 的「Worktree safety in parallel batch review」](https://github.com/Lee-W/maigo/blob/main/skills/teammate-flow/SKILL.md)
   同一個數字——曾經約 10 個並行 worktree 耗盡硬碟、整個 verify 階段掛掉兩次），開之前先查剩餘磁碟
   （每個約 2GB 以上），超過上限的 PR 排隊等前面的立希收工、worktree 移除後再開。並行度另照下方
   「節流」縮波次，每波一完成就落地。
   平行的立希**scratchpad 產物也要每顆 PR 各用一個子目錄**（例如 `<scratchpad>/t<PR號>/`），並在
   交辦文寫明該子目錄的絕對路徑；共用同一個 scratchpad 路徑時，檔名相同的 log／PoC 會互相覆蓋，
   讀回來的是別顆 PR 的結果（曾在 8 顆平行審查中發生，事後得發訊息要在跑的立希改路徑）。
3. **全部跑完才統一收尾**：每顆審完只產出並發佈 report（本地 report；貼上 GitHub 仍是使用者的動作，
   「交付時效」那節不變：裁決集中問一次，但每份 report 一產出本地就可讀、可先貼，使用者不必等整批
   問完；見「交付時效」）；must-fix 放不放、nit 怎麼送，**全部審完後集中問一次**（收尾用
   AskUserQuestion，每次最多 4 題、分輪問完；每題推薦項放第一個，選項寫清楚 must-fix 與 nit 各自
   怎麼處理）；草稿與 board 回寫等裁決之後一次做。例外：某顆有「使用者必須先決定才不會白做」的
   前提（例如範圍需要改審）才提前問。draft PR 預設跳過，不問。
4. **board 單一寫手**：Work Board 由**單一** agent 以 `Edit` 回寫（不要每顆各寫一次、也不整份
   覆寫；規則見 `skills/work-board`）。**排序以加權檔（`.maigo/board-weights.txt`）為準**：批次收尾不把
   這批 PR 置頂、不手動搬行、也不為了置頂去改加權檔（手動搬的行會在下次刷新被重排）。
5. 最後走 roll-up（見 `skills/strict-review/references/review-templates.md` 的「多 PR batch 最終 roll-up」）。

Why：一次五顆 PR 照舊預設審完第一顆就停下等 go-ahead，使用者要求一次看完、結果都寫進 board
——逐顆停頓只是把等待成本丟給使用者，而且 report 版型一樣、沒有節省判斷。board 的先後則由加權檔決定，不因為這批剛審完而前移。

## 逐顆模式（使用者明講才用）

只有使用者明確要求逐顆（「一顆一顆來」、`one at a time`、「先看第一顆」之類）才走這個模式；
同一 session 內以使用者**最新**的指示為準。

每個 PR 走完 §1-§4 出完一份 review report 後，orchestrator 在 report 結尾加一行：

```
Queue 還剩 **#Y**, **#Z** — 說 next（「好」/繼續/ok 都行）我再看下一個。
```

然後**停下來等使用者明確 go-ahead**。任何短肯定（`好` / `ok` / `next` / `下一個` / `繼續` / `go` / `yep`）都算。

- 使用者若給 substantive feedback（追問、要 re-read、pivot），先處理那個再推進
- 使用者中途說「全部一起看」/ `batch them` / `do them all` → 回到上面的預設流程，放掉這個 gate
  直到 batch 結束（裁決同樣集中到最後問一次）
- 最後一個 PR 跑完 → queue 行改成最終 roll-up（見 `skills/strict-review/references/review-templates.md` 的「多 PR batch 最終 roll-up」）

## 交付時效

review 報告寫得多完整都不算交付——**貼上 GitHub 才算**。apache/airflow 的 merge 速度
常快過一輪「深審 → 覆核 → 依新意見改草稿」的循環，窗口關掉的成本不是「晚一點貼」，是
**歸零**（帶著缺陷 merged 之後只剩開 issue 這條較弱的路，且要重新查證缺陷仍在 main 上）。

- **一顆審完就貼**，不要累積成批等「一起送」。
- **先貼粗版再補**：must-fix ＋ 一句證據就夠，nit 可後續補留言。完美措辭的邊際價值遠低於
  時效。
- **審之前先查 PR state**：`gh pr view <canonical-PR-url> --json state,mergedAt,headRefOid`。避免審
  已 merged 的 PR，也避免審過期的 head。
- 若同一 PR 上已有其他人提出同樣的點，**改成接話而非重述**，否則就是 reviewer noise。
- **收尾提醒：已驗證、仍「待送出」的 finding，主動提醒先以 comment 送出已成立的部分。** `/maigo:review`
  收尾與 `/maigo:board` 輸出時，對有驗證證據、卻還沒送出的 finding 說一句可以先送；重審發現上一輪草稿
  仍未送出，在結論開頭明說。送出本身仍由使用者決定，agent 不代送。例外：只有使用者明說刻意不送的草稿
  不提醒。

  案例：#75751 在 2026-11 的本地重審就找到兩個測試缺口，草稿歷經三輪都沒送；之後另一位 reviewer
  貼出同樣兩點，作者補測試後合併，這位使用者在該 PR 上沒有送出任何 review。#76917 的本地草稿有兩個
  blocking（對 `caplog.text` 做字串斷言、一個用 `or` 的斷言沒驗證結果），沒送出就合併，那兩點在合併後的
  main 上還在不在沒有查。刷新 board 時 👀 區的「待送出」占比兩次分別是 42 件中 34 件、39 件中 32 件。
  「找到就先送」這個措辭是 Claude 的詮釋，使用者確認存入。

實證：一次 session 產出 28 份草稿、一份都沒送出，其間有 PR 帶著未送出的 must-fix
merged（例如 CLI 每次呼叫都分頁抓完整歷史、reject 路徑零測試），也有一份三輪修訂磨到
很完整，貼之前重查 head 才發現三個發現全部被別人先提且作者已修，整份作廢。**把案例精簡
成 2–3 個代表性 PR 講清楚後果就夠，不必逐條記過。**

送 review 是掛使用者帳號對外發言，agent 不代送——這條的可執行部分是 agent 側的：主動
催、先給可直接複製的版本、不主動累積庫存，而非替使用者按下送出。

## 大批平行 spawn：節流與進度落地

大批平行 spawn subagent 的任務（例如一次 batch review 幾十個 PR）會反覆撞 session
limit——單一 session 內可能撞多次不同重置點，每次都有整批在飛的 agent 被砍、需重跑。
平行度開太大時，額度在少數幾波內就燒完；被砍的 agent 若結果沒落地，重跑等於白做。

**How to apply**：

- 縮小每波並行度（撞過就再縮，5-6 個仍可能撞）。
- **每波一完成就把結果落地到持久檔**（如 `.maigo/board.md` 或 project memory），不要
  等整批跑完才寫——撞限額時已完成的部分不丟。
- spawn 前先想好「這波若中途死，重跑的入口在哪」，把待辦與已完成狀態都寫進持久檔。
- 平行派出的 agent 若會跑目標 repo 的測試套件，每隻要各自隔離可寫的共享狀態，不要共用
  同一份——Airflow 是每隻各自一個 fresh `AIRFLOW_HOME`，且要寫進交辦 prompt，不能只交給
  agent 自行判斷；**在同一個 Bash 呼叫裡**把測試指令整段接在
  `env AIRFLOW_HOME=<fresh-dir> uv run ...` 後面，不要拆成 `export` 一行 ＋ 跑測試另一行
  （Bash tool 不跨呼叫保留 shell state，`export` 會在下一次呼叫消失，退回共用的
  `~/airflow`）；根因與其他症狀見
  [`airflow-aware` 的「Every worktree shares one sqlite test DB」一節](https://github.com/Lee-W/maigo/blob/main/skills/airflow-aware/references/verification-tooling.md)。

- 立希的驗證 worktree **一律用獨立後綴路徑**（`.worktrees/review-<owner>-<repo>-<N>-verify`），交辦文寫明該路徑，
  不沿用也不移除既有的 `.worktrees/review-<N>`——重審時它常是舊輪次留下、停在舊 head 的 worktree，
  不是這次建的。`git worktree add` 回 `already exists`，或既有 worktree 的 HEAD 與 `headRefOid` 不符，
  立希應停手回報而非自行刪除；收尾只 `git worktree remove` 自己建的那個。
  （實例：5 顆重審批次中，一隻立希在 `review-76575` 撞到停在上一輪 head 的舊 worktree，
  整輪驗證停擺，換成 `-verify` 路徑重派才跑通。）

- 平行派出的 agent 若對同一個 repo 跑 `git fetch`，**一律 fetch 到含 target repo 的具名 ref**（例如
  `git -C <target-root> fetch --no-prune --no-tags <matching-remote> +pull/<N>/head:refs/review/<owner>/<repo>/pr-<N>-latest`），或直接用裸 SHA，交辦 prompt 裡要寫明
  「不要用 `FETCH_HEAD`」。**指令要帶 `--no-prune`**：使用者的 git 若設了 `fetch.prune=true`，fetch 會把目的命名空間
  （`refs/review/...`）下這次沒抓到的 ref 當成遠端已刪除而清掉，先前或別隻 agent 抓好的 PR ref 就不見了。一次要抓多顆時，
  把所有 refspec 放在同一個 `git fetch` 指令裡；fetch 後除了比對 SHA，也確認其他顆的 ref 還在（`git for-each-ref refs/review/`）。
  （實例：2026-11-24，批次抓 30 顆 PR 的 head 時，先抓好的 ref 被後面的 fetch 清掉，加上 `--no-prune` 重抓才齊。）
  **refspec 開頭要有 `+`**：重審時早先 session 留下的同名 ref 已存在，
  沒有 `+` 會被 `! [rejected] (non-fast-forward)` 拒絕、ref 靜默留在舊 head，後面的 worktree 與
  所有派工就對著舊 head 審（實例：重審時 `review-pr-<N>` 仍指著舊 head，PR 實際 head 早已前進）。fetch 後一律拿 `git rev-parse <ref>` 與
  `gh pr view <canonical-PR-url> --json headRefOid` 比對，不一致就停下重抓。`FETCH_HEAD` 是整個 repo 共用的單一檔案，後跑的 fetch 會覆寫先跑的，
  讀到的可能是別隻 agent 的 PR。實例（2026-10-01）：一隻探索 agent 拿 `git diff main FETCH_HEAD`
  看到另一顆 PR 的 snowflake 改動，就誤判成「main 在 session 中途被 fast-forward」；查 `git reflog`
  才確認 main 根本沒動。

- **`.maigo` 指向專案目錄之外時，派出的 agent 不直接寫 `.maigo`**。集中 state root 的設定下，
  `.maigo` 是指到專案外的 symlink（`/bin/ls -la <repo-root>/.maigo` 會顯示 `->` 與目標路徑）；背景 agent 對那裡的
  `Edit`／`Write` 會停在權限確認上，而 orchestrator 看不到那個提示。徵兆是 agent 跑很久、目標檔的 mtime
  沒動、送訊息也不回。這時交辦改成：
  - agent 把產出寫到 scratchpad 的獨立檔（rubric 的增補寫成 `rubric-delta.md`，草稿寫到
    `<scratchpad>/t<PR號>/out/`），既有的 `rubric.md`、`draft.md`、`inline-comments.md` 只讀不改；
  - 全部回報後由 orchestrator 一次落地到 `.maigo`，落地前先把原檔備份到 scratchpad；草稿要通過查核才落地；
  - 先派一隻確認這條路走得通，再整批派；已經卡住的 agent 直接停掉重派，不要等。

  命令文件裡「燈寫 rubric」「重審時用 `Edit` 改既有草稿」在這個設定下由 orchestrator 落地時完成，
  底稿仍是既有檔。agent 用 Bash 執行的 script 寫同一個目錄不受影響（publisher、`board_sync.py`）。
  （實例：2026-11-24，8 隻燈被交辦 `Edit` 既有 rubric，全部停了十幾分鐘沒有產出；改寫增補檔後重派才完成。）

## 立希的驗證 worktree（單 PR 與批次共用）

立希跑 test / lint / type check 一律在獨立的 detached worktree 裡，**不切換使用者目前的 branch**——
PR 入口與 branch 入口都一樣，不用 `gh pr checkout`、不用 `git checkout`。
PR URL 的 target repo 決定讀碼與驗證 checkout，入口的 home repo 決定產物與 board；兩者不能混用。
下列指令由 orchestrator 執行，立希只拿到建好的絕對路徑。

1. **確認 target checkout 與前置檢查**：先記下入口 `home-root`；從 canonical URL 取得 `<owner>/<repo>`，
   查 `git remote -v`，核對 remote URL 的 repo 身分（HTTPS／SSH 形式都以 owner/repo 比對）。
   有對應 target 的 remote 才能用這個 checkout，不能因為 remote 叫 `upstream` 就當作目標。
   沒有相符 remote 時，使用已確認的 target repo checkout；尚無 checkout 就 clone
   `https://github.com/<owner>/<repo>.git` 到 `<scratchpad>/review-checkouts/<owner>/<repo>`。
   **不把其他 repo 的 PR objects fetch 進 home repo**。clone 失敗要回報驗證 unavailable，不退回 home remote。
   `root` 取 target checkout 執行 `git worktree list --porcelain` 的第一筆 `worktree` 路徑；
   `git -C "$root" check-ignore -q .worktrees/probe` 必須通過，不通過就停下請使用者處理
   （見 [`worktree-automation`](https://github.com/Lee-W/maigo/blob/main/skills/git-workflow/references/worktree-automation.md)
   的 1a 節）；只有本輪新 clone 的 scratch checkout，可直接把 `.worktrees/` 加到它自己的
   `.git/info/exclude` 後重查，不改既有 checkout 的排除規則。並先查剩餘磁碟
   （每個約 2GB+，Airflow 這類大 repo 尤其要看）。branch／range 入口的 target 就是入口 checkout。
2. **取得目標 commit**：
   - PR 入口：orchestrator 自己 `git -C <target-root> fetch <matching-remote> +pull/<N>/head:refs/review/<owner>/<repo>/pr-<N>-latest`，
     `<matching-remote>` 必須是上一步已核對 target identity 的 remote。
     再讓 `git -C <target-root> rev-parse refs/review/<owner>/<repo>/pr-<N>-latest`
     與 `gh pr view <canonical-PR-url> --json headRefOid` 比對，
     不一致就停下重抓。
   - branch／range 入口：`git -C <target-root> rev-parse <reviewed-tip>` 取 SHA，確認它是使用者要審的那個 tip。
3. **算路徑**：`python3 "${CLAUDE_PLUGIN_ROOT}/scripts/worktree_path.py" --topic "review-<owner>-<repo>-<N>-verify" --cwd "$root"`，
   取輸出的 `path:`；輸出的 `branch:` 忽略（detached 不用 branch）。branch 入口把 `<N>` 換成 branch 名。
   本地無 GitHub repo identity 時以 `local-<checkout-name>` 取代 `<owner>-<repo>`。
4. **建立**：`git -C <target-root> worktree add --detach <path> <ref 或 SHA>`。回 `already exists`，或建好後
   `git -C <path> rev-parse HEAD` 與目標不符，就停手回報——不刪、不沿用既有的 `review-<N>`。
5. **交辦立希**：只對立希寫該 worktree 的絕對路徑為 cwd；🐱 樂奈、🟡 爽世讀 target checkout，
   用 `git -C <target-root> show <sha>:<file>` 或 diff，不讀 home 工作樹。
6. **產物**：新 worktree 沒有 `.maigo`（symlink 由 SessionStart 的 `ensure_link` 建，
   `git worktree add` 不會產生它）。review 產物（rubric、review、草稿、board）一律由 orchestrator
   從 `home-root` 的 `.maigo` 寫；立希的 log 與 PoC 放 scratchpad 的絕對路徑；
   不得在驗證 worktree 內建立實體 `.maigo/`。
7. **收尾**：只處理本次自己建的那一個路徑，逐條列出指令後再執行，不鏈一大串；`refs/review/*` 不刪。
   - `git -C <target-root> worktree remove <本次自己建的絕對路徑>`。
   - 立希跑完測試後 worktree 常有 untracked 或 modified 檔，git 會回
     `fatal: '<path>' contains modified or untracked files, use --force to delete it`。
     這時先 `git -C <path> status --short` 確認內容只是驗證產物（測試快取、build 輸出、log），
     再對**同一個路徑**執行 `git -C <target-root> worktree remove --force <path>`；內容不像驗證產物就不要強制，照下一條回報。
   - 仍移除失敗，或流程中途中斷（session 結束、立希失敗、停手）：不刪其他任何東西，
     在最終報告列出 target checkout、殘留 worktree 路徑與 `refs/review/<owner>/<repo>/pr-<N>-latest`，讓使用者決定。

### 不在 PR 範圍的失敗：在 base 上跑一次對照

立希回報的失敗落在 PR 沒有改到的檔案時，報告不能只寫「未歸因」就發佈。批次裡只要有一顆出現這種失敗，
orchestrator 在 publish 之前另建一個 base 的 detached worktree（`.worktrees/review-<owner>-<repo>-main-baseline`，
HEAD 是當下的 `<remote>/main`），派一隻立希用**同樣的指令與環境設定**重跑那幾組，結果寫到 scratchpad 的
`tbaseline/`，各顆報告共用。

- 每組的結論只有三種：base 上同樣失敗（訊息相同）、base 上通過、base 上失敗但訊息不同。比對要有依據
  （錯誤行逐行比對，或失敗的 test ID 集合相同），不是只比數量。
- base 上同樣失敗的，報告寫「在 `<base 短 SHA>` 上以同樣的指令重現、訊息相同，不是這顆 PR 造成的」；
  不推論成因，也不延伸成 CI 上的結果。base 上通過的，回頭查是哪顆 PR 造成的，那是 finding。
- 同一個 worktree 先後跑不同 project 的測試時，後者用 `uv run --exact`：殘留的套件會讓缺依賴的失敗消失，
  對照就不成立。
- 對照做一次就夠；同一批裡多顆 PR 出現同一組失敗時，不要每顆各跑一次。

（實例：2026-11-24，24 份報告裡有多份把本機的型別檢查錯誤與 provider 測試失敗標成未歸因；事後在 main 上
跑五組對照約四分鐘，全部重現，並因此重發了四份報告。先跑對照就不必重發。）

### 在驗證 worktree 試合併另一顆 PR：關掉 rerere

要驗證「這顆疊上另一顆 PR 之後的行為」而在驗證 worktree 做 trial merge 時，merge 指令加
`-c rerere.enabled=false`：

```bash
git -C <驗證 worktree 絕對路徑> -c rerere.enabled=false merge --no-commit --no-ff <另一顆 PR 的 ref>
```

`rr-cache` 在共用 repo 的 `.git` 底下，所有 worktree 共用。使用者開了 `rerere.enabled` 時，衝突的
preimage 會被記進去，`git merge --abort` 與移除 worktree 都不會清掉它。

- 交辦立希做 trial merge 時把這個旗標寫進指令；`cherry-pick`、`rebase` 這類會產生衝突的指令同樣要加。
- 已經留下紀錄（忘了加旗標）：不自行清 `rr-cache`，在最終回覆告訴使用者是哪個檔案的衝突被記錄。

（實例：2026-12-28，一顆 PR 的驗證把另一顆 PR 試合併進來，衝突後 abort；worktree 還原乾淨，但共用
repo 多了一筆 preimage。在臨時 repo 實測：開著 rerere 時衝突的 merge 留下 1 筆紀錄，加上旗標後 0 筆。）

## 持久 Work Board（跨 session 追蹤）

上面的 queue 是 **per-run、跑完即棄**。跨 session 追蹤已併入單一
[`skills/work-board`](https://github.com/Lee-W/maigo/blob/main/skills/work-board/SKILL.md)：
`.maigo/board.md` 同時收 issue、你的 PR、在審的 PR，依單一優先序排名分進 🎯 我的下一件 / 👀 待我 review /
⏳ 等別人 / ✅ 最近結案四個 section。

review 特有 verdict 詞彙仍沿用本 skill：`BLOCKED` / `NEEDS_CHANGES` /
`APPROVE_WITH_NITS` / `APPROVE`，首次未審標 `待 review`；本地 verdict 尚未送 GitHub 標
`待送出`。在 Work Board 裡（判定邏輯正典見
[`scripts/board_state.py`](https://github.com/Lee-W/maigo/blob/main/scripts/board_state.py)）：
`待 review`（從未 review）、`待送出`（verdict 未送出）與 `↩︎ 回你的球`（你 review 後
author 有新活動）對應 👀 待我 review；verdict 已下且無新 author 活動（`BLOCKED` /
`NEEDS_CHANGES` / `APPROVE_WITH_NITS` / `APPROVE` 原樣保留）與 `他人草稿` 對應 ⏳ 等別人；
merged / closed 對應 ✅ 最近結案。

舊 `.maigo/review-board.md` 的遷移規則、行文法、upsert 合約與 `--learn` checkbox
學習閘門全部見 `work-board` skill。刷新 / 查看 board 一律用 `/maigo:board`；
`/maigo:review` 不提供 board-only alias。

Work Board 的 `--reviews` 檢視只列當下待看 PR；使用者讀完最新 report 後可用
`/maigo:board --reviewed <n>` 或在 board 勾 `[x]` 標記本地已看完，不等同送出 GitHub。
每顆 report 都由共同 publisher 產生檔頭與最後 review 時間；batch roll-up 不覆蓋單顆報告。
