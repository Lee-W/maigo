---
name: harness-discipline
description: This skill should be used when the maigo orchestrator, in the Claude Code harness, decides whether to delegate to a subagent, must keep a long task's acceptance criteria from drifting after context compaction, or must keep verification independent from the producer. Claude Code harness only.
---

<!-- mkdocs-include-start -->

# Harness Discipline

**Owner**: orchestrator
**Consumers**: maigo orchestrator，在 Claude Code harness 下執行任何 `/maigo:*` 命令時

只在 Claude Code harness 下適用——這裡的 orchestrator 主線 context 是最貴的 token（塞進
主線的每一行都在後續每一輪重複計費），且可能被 session 壓縮、可 spawn subagent 分攤負載。
沒有 subagent 能力的 harness 不適用本 skill。

## 委派門檻

任一成立就必須派 subagent，orchestrator 只讀結論，不親自下場：

- 預估要開 **4 個以上檔案**，或合計讀 **400 行以上**
- 要跑輸出無法預估上限的指令（整包 test suite、`git log -p`、爬網頁）
- 同一種修改要套用到 **3 個以上檔案**

## 回報合約

交辦文只寫目標、驗收條件、明確不做的事，再加一行指向交辦合約：`${CLAUDE_PLUGIN_ROOT}/skills/harness-discipline/references/delegation-contract.md`（[GitHub](https://github.com/Lee-W/maigo/blob/main/skills/harness-discipline/references/delegation-contract.md)）。回報、指令形狀、被擋就停、唯讀角色的條款都在那裡，不再逐條照抄。maigo 的五個角色檔已帶這行；交辦 general-purpose、Explore 等通用 agent 時一定要附。合約送到不等於會被遵守，收到回報時仍要看有沒有「改用」「換成」「重送」的自述。

## Task-state 防失焦

任務預估超過 **10 輪工具呼叫**，或涉及多個交付物，適用以下流程：

1. 動工前把目標／驗收條件（逐條可勾）／明確不做的事寫進 plan 檔——呼叫
   `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/artifact_path.py" plan --topic "Plan: <任務名>"` 取得路徑（落在 `.maigo/pr/<id>/plan.md` / `.maigo/issue/<id>/plan.md` / `.maigo/topic/<slug>/plan.md` 其中之一；預設分支上加 `--slug <topic-slug>`；歸屬規則見
   [`references/artifact-ownership.md`](https://github.com/Lee-W/maigo/blob/main/skills/harness-discipline/references/artifact-ownership.md)）。
2. 每完成一項立刻存檔、立刻更新該項的勾選狀態——存檔的就是全部，沒存的等於沒做。
3. 察覺 context 被壓縮過（開頭出現 summary）時，**用同一支 script 帶同樣的 `--topic`
   重新算出路徑再讀**，不要憑記憶回想檔名——四級識別碼鏈就是設計成事後可重新推導；
   不信任摘要裡的轉述，摘要會讓原始驗收條件的細節失真。
4. 使用者中途的更正，當下就寫回該 plan 檔，不是只記在對話裡。新路徑讀不到但舊
   `.maigo/plan.md` 存在時可退回讀舊檔繼續，下一次寫入一律寫到新路徑，不回寫舊檔。

## `.maigo/` 產物歸屬

`.maigo/` 底下 agent 寫的 markdown 產物（plan / review-rubric / review / review-draft /
triage-rubric / pr-comments / reply-draft / pr-update-draft 這類）由 `scripts/artifact_path.py` 統一命名；
PR 類產物依作者分流（別人的 PR 在 `review/<id>/`、自己的在 `pr/<id>/`，帶 `--owner mine|others`）；
除下述最終 review publisher 外，一律呼叫它取路徑，不要自己組檔名、
也不要自己記得比對 H1——判斷邏輯在有測試把關的程式碼裡，散文只提醒你呼叫它。
沒有 Bash 的寫手由 orchestrator 代跑 helper、準備父目錄並交付路徑／H1／ownership status。
完整規則見
[`references/artifact-ownership.md`](https://github.com/Lee-W/maigo/blob/main/skills/harness-discipline/references/artifact-ownership.md)。

最終 review 報告透過
[`artifact-ownership`](https://github.com/Lee-W/maigo/blob/main/skills/harness-discipline/references/artifact-ownership.md)
的專用 publisher，按 source 取代舊版並產生檔頭／審查時間；其他產物仍依 H1 歸屬合約。

## 委派份量

設計新命令時預設走精實委派（小 payload 走 quick 形狀、多筆同類批次一次 spawn），
不預設套全員 teammate-flow——見
[`references/delegation-sizing.md`](https://github.com/Lee-W/maigo/blob/main/skills/harness-discipline/references/delegation-sizing.md)。

## 驗證紀律

- 寫的人不驗自己的產出——驗證一律派 fresh-context subagent（沒參與產出過程的）。
- 檔案類產物 → read-back：讀回來逐條對照驗收條件。
- 程式碼類產物 → 跑測試或實跑，以 exit code 為準，不採信任何敘述性的「應該可以」。
- 要填任何型號／參數／欄位名／旗標，必須有本次 session 內的實據（tool schema、官方
  文件、實跑輸出）；三者都查不到 → 標「未確認」，絕不憑印象編造。
- **證據必須獨立於嫌疑來源**：斷言資料狀態要先查 git 歷史、判監控工具要取帶外真相、
  分析自產 log 要用結構化欄位而非 substring、定罪某次改動要跑對照組、單點觀測不能
  當全稱結論（換一個會改變結果的觀測點來隔離）——具體案例見
  [`references/evidence-discipline.md`](https://github.com/Lee-W/maigo/blob/main/skills/harness-discipline/references/evidence-discipline.md)；接外部資料源前先做有界 PoC 也在該檔（§22）；寫進設定的外部 ref（Actions tag 等）先用 API 確認存在見 §26；寫「新測試修正前必紅」類驗收條件前讀 §28（回歸偵測與護欄測試要分開）；回報修好之前從使用者的操作入口確認，見 §29。
- **shell／工具的沉默失敗**：zsh glob 不加引號會讓命令根本沒跑（不是「查無結果」）、
  `uv run` 會無聲換掉 editable install、heredoc 只餵最後一個指令、zsh 的 `path` 變數會蓋掉
  `PATH`、profile alias 讓 `cp`／`mv`／`rm`／`cd` 靜默失效、zsh 的 `$var:x` 修飾符與 BSD `sed` 不認 `\b`——這些都是指令回報成功或根本沒跑，卻沒做到
  你以為的事；其中 `uv run` 那項尤其要驗「實際在跑的那一份」，見
  [`references/shell-and-tool-gotchas.md`](https://github.com/Lee-W/maigo/blob/main/skills/harness-discipline/references/shell-and-tool-gotchas.md)。
  該檔另有一節規定交辦驗證 agent 時指令的形狀（一次一條單純指令、`uv run` 在 worktree 帶 `--directory`）。
  平行派工時停自己的指令只用 PID，不用 `pkill`／`killall`（該檔第 10 節）。

### docs-only 批次的例外

上面「寫的人不驗自己的產出」的明文例外：**docs-only 修正批次**（純文字/散文類
低風險改動）可以用 orchestrator inline 輕量檢查取代 fresh-context subagent——
prek 局部 hook、grep read-back、diff 範圍確認就夠，不必為此再燒一隻 subagent。

驗證工具本身卡住時（例如 prek 全套 hooks 首跑建環境逾時），不要讓 commit 等
驗證：`git commit --no-verify` 先落盤，完整驗證丟背景跑，跑完後如實回報結果。

適用邊界：僅限 docs / prose 類低風險改動；程式碼、migration、對外發佈物仍照
上面「驗證紀律」的原規則派 fresh-context 驗證。用 `--no-verify` commit 先行時
必須（a）向使用者明說用了 `--no-verify`，（b）背景驗證真的跑完並回報結果，
不是跳過不管。

### Review 委派的三種場景

「要不要派 review subagent」不是單一判準，依觸發方式分三種：

- 使用者要求審**自己的 branch**（例如「這個 branch 有很多細小的問題，全部抓出來」）
  → orchestrator **inline** 做：讀檔 + `git diff main..HEAD` + 逐條回報。檔數多也一樣
  留在主線，不因為量大就改派 subagent——這種場景是互動來回，使用者要邊看邊給意見、
  隨時插話調整，subagent 回一份不透明報告會打斷這個迴圈。唯一的例外是 diff 真的巨大
  （>10k 行、跨多個子系統）**且**使用者這輪還沒表態要怎麼審，此時才考慮改派。
- 使用者要求審**別人的 PR**（貼 PR 連結、「review PR NNN」）→ 派 review subagent（如
  🟡 Soyo / `strict-review`）。
- 使用者明講 `/maigo:review`（或其他多 agent review 命令）→ 走該命令的 crew 流程，這是
  opt-in 訊號，蓋掉上面兩條的預設判斷。

**與 `failure-handling` 的 529 代打不是同一件事**：那條講的是 review subagent 因基礎設施
過載反覆啟動失敗時，orchestrator 主線代打當 fallback（見
[`failure-handling`](https://github.com/Lee-W/maigo/blob/main/skills/failure-handling/SKILL.md)
「Subagent 過載、被切斷與假 failed」段），且明示違反分工守則、嚴格度不打折。這裡講的是**預設路由**——
審自己 branch 本來就該 inline，不是過載才退而求其次的代打。

## Scope discipline

執行任務時若發現「相鄰但不在被要求範圍內」的問題，先停下來回報、讓使用者決定，不要
直接動手修。特定 scope 的命令（唯讀 / 單一職責，例如只負責蒐集候選並寫記憶的流程）
尤其不要順手做修補、改 git 歷史、或碰使用者的工作區。

**Why**：曾有一次任務裡反覆超範圍——因為讀到一條舊偏好就跑去改 git 歷史
（`filter-branch`），還卡進使用者平行工作中的未暫存改動；同一個 session 還有 stash
誤觸、commit 切分來回三次。共通病根是「發現問題 → 直接動手」而非「發現問題 → 先
回報」。

**How to apply**：

- 命令有明確 scope（review / retro / audit 等唯讀或單一職責）時，發現的額外問題只
  列出來當觀察 / 候選，修補留給使用者另外明講。
- 改 git 歷史、stash、碰未暫存改動屬高風險動作，動之前先確認工作區是不是只有自己
  的改動；不是就停手回報。
- 回報進度時範圍預設當前 ticket、待辦只列完成條件要求的：[`status-reporting.md`](https://github.com/Lee-W/maigo/blob/main/skills/harness-discipline/references/status-reporting.md)。

### 改善建議要先界定審查範圍

使用者詢問專案有何改善空間時，不可默默把範圍縮成 working-tree diff；應明示審查
範圍，若語意指向整體則執行 repository 層健診。曾因只審未 commit 的 diff，讓局部
結論被誤解成全案結論。

### 破壞性操作先給可逆做法

在 runbook / 建議裡出現不可逆操作（刪除資料、清空歷史、硬刪 entry……）時：

1. 主動標明「這一步不可逆，會失去 X」。
2. **先給可逆 / 軟做法**當預設（archive、停用、標記 inactive、保留歷史），把硬刪
   列為「確認沒問題後才做的可選收尾」。
3. 不要把破壞性步驟寫成部署/流程的必要步驟。

**Why**：一次部署 runbook 把「刪掉改名後的孤兒資源」當成必做步驟，使用者反問
「刪掉會太激進嗎，還是有可能 archive」。實情是刪除會永久清掉歷史紀錄、不可復原；
而那些資源在新版部署後本來就會自動變 inactive（停止排程、保留歷史）——那才是天然
的 archive。預設了激進路徑，但使用者偏好保守可逆。

**How to apply**：寫含刪除/清空的步驟前先自問「有沒有不刪也能達標的軟狀態？」
（停用、改名後自動 stale、移到 archive 區）有就讓它當預設；講清楚可逆性差異；把
硬刪降級成「跑穩幾天、確認不需要歷史後再做」的可選收尾，而非流程必經。

## 與既有 skill 的分工

本 skill 只管「省 token、防失焦、驗證獨立性」三件事，不重複：

- [`teammate-flow`](https://github.com/Lee-W/maigo/blob/main/skills/teammate-flow/SKILL.md)——
  MyGO!!!!! 五人協作的流程編排（誰接誰、順序）
- [`failure-handling`](https://github.com/Lee-W/maigo/blob/main/skills/failure-handling/SKILL.md)——
  Soyo 擋下 / Taki 驗證紅 / 修正輪閉環 / 無限迴圈防護的具體處置步驟

重疊處一律連結指過去，不複製內文。派 subagent 時要用哪個模型檔位，見
[`skills/model-dispatch`](https://github.com/Lee-W/maigo/blob/main/skills/model-dispatch/SKILL.md)——
本 skill 管「要不要派」，那邊管「派給誰」。
