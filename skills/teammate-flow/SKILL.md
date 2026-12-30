---
name: teammate-flow
description: This skill should be used when orchestrating the full MyGO!!!!! teammate flow — Raana explores, Tomori plans, Anon implements, Soyo reviews, Taki validates. Applies to /maigo:go and /maigo:team (both sequential and parallel variants).
---

<!-- mkdocs-include-start -->

# Teammate Flow

**Consumers**: [`/maigo:go`](https://github.com/Lee-W/maigo/blob/main/commands/go.md)、[`/maigo:team`](https://github.com/Lee-W/maigo/blob/main/commands/team.md)。

teammate-flow 定義了 MyGO!!!!! 五人協作的共通流程骨架——從探索到實作到審查到驗證，
每個角色各自負責自己那一段，Orchestrator 負責串起來。

開始流程前先依
[`skills/model-dispatch`](https://github.com/Lee-W/maigo/blob/main/skills/model-dispatch/SKILL.md)
解析 `--model-profile <path>` 與宿主能力。go / team / take-issue 共用這個入口；
有 `--worktree` 時先將 profile 路徑解析為入口 cwd 下的絕對路徑，再建立 worktree。
五個角色可使用相同模型；沒有 subagents 時在主線依序執行，保留交棒與驗證要求。

## 連結的 skill 什麼時候讀

本檔連到的 skill 不要在流程開頭一次全讀，依階段到了才開：

- **開場**：`model-dispatch`（解析 `--model-profile`）、`narration`／`orchestrator-voice`（旁白與對話，各命令本來就會載入）
- **審查階段（🟡 爽世）**：`strict-review`；批次審查才讀 `strict-review/references/review-batch-queue.md`
- **收尾階段（🟣 立希全綠之後，見下方「Commit message draft + 落地」）**：`commit-message`、`pr-sync-check`、`github-title-description`（含 `draft-bundle`）——**只在走到該步驟時才讀**
- **本次 diff 改變使用者看得見的輸出時（commit 落地之後、PR 草稿之前，見下方「可見變更的截圖」）**：[`references/visible-change-capture.md`](https://github.com/Lee-W/maigo/blob/main/skills/teammate-flow/references/visible-change-capture.md)——不適用就不讀
- **寫 run summary 時（PR 草稿／`pr-sync-check` 之後，見下方「Run summary」）**：[`references/run-summary-template.md`](https://github.com/Lee-W/maigo/blob/main/skills/teammate-flow/references/run-summary-template.md) 與 `vim-friendly-artifacts`
- **`git-workflow` 例外，流程前段就會用到**：開／清 worktree、交辦會跑 git 的 agent（含 stage、amend 範圍與 cwd 規則）、或要動 git index 前確認沒有 agent 在跑時，**那一刻就讀**，不等到收尾
- **出事才讀**：`failure-handling`（爽世 BLOCKED、立希紅、subagent 中斷時）、`memory-propose-confirm`（🟡 爽世或 🎀 愛音的輸出含 Memory propose 區塊時）

## 共通流程（Sequential 段）

**開 worktree 與派工前**：使用者貼上本機審查稿，或任務描述引用行號、數字、「現在缺 X」時，先照 [`references/planning-defaults.md`](https://github.com/Lee-W/maigo/blob/main/skills/teammate-flow/references/planning-defaults.md) 的「派工前先對照現況」查完。

以下四步在 `/maigo:go` 和 `/maigo:team` 都必須照順序走：

1. **🐱 樂奈 (Raana)** — 探 codebase，找出相關位置與既有慣例。「看完了。相關的在這三個檔案。」
   探索必含兩項：(a) **pending branch 重疊掃描**——`git branch -a` 列出本機與 remote 的 branch，對名稱或時間上可能相關的候選跑 `git log --oneline <base>..<branch>` 與 `git diff --stat <base>...<branch>`，回報哪些 branch 改到同一批檔案；(b) 任務涉及版本升級時的 **upstream 現況**——該套件在 PyPI 的最新正式版、對應的 constraints／tag／image 是否存在。這兩項落在探索階段，交給 🩵 燈決定基底；不能推成 🎀 愛音的 Step 0。實例：某次升版 plan 寫完後 orchestrator 才查到一條 pending branch 改的正是同一塊 `pyproject.toml`、且上游已出正式版，plan 多走一輪修訂。
2. **🩵 燈 (Tomori)** — 把要做的事寫成 plan（`.maigo/topic/<slug>/plan.md`，有 PR / issue URL 時是 `.maigo/pr/<id>/plan.md` / `.maigo/issue/<id>/plan.md`）。「……讓我先理清楚它想做什麼。」
   派工前由 orchestrator 在目標 cwd 執行 `python3 "<maigo-root>/scripts/artifact_path.py" plan --topic "Plan: <task name>"`（在預設分支上另加 `--slug <topic-slug>`；有 PR / issue URL 時加 `--url`），依 artifact-ownership 處理歸屬結果、建立父目錄，將絕對路徑、原樣 H1 與 ownership status 一起交給 🩵 燈；她沒有 Bash，只負責以 Write／Edit 寫內容。缺少路徑時回報 orchestrator 補齊，不自行組檔名。
   **交辦是「移植一批 commit 到另一個 target」這種形狀時**（例：「看這 N 個 commit，另一個
   provider/module 有類似 API 但還沒做的就補完」），🩵 燈規劃前先用一句話講出那批 commit
   的**共同目的**、跟使用者對齊，再逐一對照——逐 commit 比機制（錯誤分類、teardown、
   passthrough 參數）會產出一批技術上正確、但跟意圖無關的變更，而且看起來像成果，不會被
   自己察覺。四步落地：(1) 歸納不出單一主軸本身就要回問使用者；(2)「target 沒有一模一樣的
   API 參數」不構成結案，下一問是「這個 target 的同等槓桿現在暴露出來了嗎」；(3) 先查
   target repo 裡使用者自己有沒有在做同一件事，那條 in-flight 分支的 commit message 往往
   就是新 plan 的立論依據；(4) 對照過程中發現的無關缺陷另外標記、單獨提案，不要混進「補完
   API 支援」這份 plan 的主體裡。
   **Decisions needed 的預設值**——依賴未 merge 的 feature branch、升版遇重疊的 pending branch、新顯示功能的範圍，這三種形狀的 default 與另一選項成本見 [`references/planning-defaults.md`](https://github.com/Lee-W/maigo/blob/main/skills/teammate-flow/references/planning-defaults.md)。
3. **使用者確認 plan**（如果有 open questions，先回答再往下）。例外：使用者已對查明的 bug 明說要修，且每個待決事項都有預設、各選項對外行為與 verdict 相同，且預設不涉及不可逆或對外可見的動作、不改變使用者指定的範圍，就照預設直接實作、事後列出；分界見 [`reading-the-user.md`](https://github.com/Lee-W/maigo/blob/main/skills/orchestrator-voice/references/reading-the-user.md)「已下「修」的指令就是動工許可」
4. **🎀 愛音 (Anon)** — 按 plan 動手實作。「OK 那我先做這步！」

步驟 5 以後由各 command 決定——`/maigo:go` 是順序（先 🟡 爽世再 🟣 立希），
`/maigo:team` 在宿主支援時並行（🟡 爽世和 🟣 立希同時觸發），否則順序執行。

驗證時將[顯式驗證契約](https://github.com/Lee-W/maigo/blob/main/docs/reference/hooks.md#explicit-task-verification)交給 🟣 立希，保留同一工作項目的重試 ID，
合流時核對 review 與驗證對應同一份變更。任何修改都會使原驗證結果失效。
交付物是 skill 或給 agent 執行的規則文字時，驗證多一項試跑：沒參與產出的 agent 只讀該檔、用真實輸入照做一次，見 [`references/skill-text-trial-run.md`](https://github.com/Lee-W/maigo/blob/main/skills/teammate-flow/references/skill-text-trial-run.md)。

## 交棒契約

Maigo 的 MyGO!!!!! 感來自「每個人用自己的方式把下一個人推到正確位置」，不是靠台詞堆疊。
每次 hand-off 都必須留下下一位能直接接住的資訊：

| 交棒 | 必須留下什麼 | 不能怎樣 |
|------|-------------|----------|
| 🐱 樂奈 → 🩵 燈 | 相關位置、既有慣例、異狀、潛在影響面、重疊的 pending branch 與 upstream 現況 | 不把探索報告寫成實作計畫 |
| 🩵 燈 → 🎀 愛音 | 交出實際 plan 路徑（`.maigo/pr/<id>/plan.md` / `.maigo/issue/<id>/plan.md` / `.maigo/topic/<slug>/plan.md`），裡面清楚標 `Goal`、`Steps`、acceptance、blocking decisions | 不把風險藏在語氣裡；不讓 🎀 愛音猜路徑或內容 |
| 🎀 愛音 → 🟡 爽世 | 每個 step 的完成狀態、改了哪些檔、sanity check / test output | 不用「應該」「大概」包裝未驗證狀態 |
| 🟡 爽世 → 🎀 愛音 | 編號 must-fix、具體改法、為什麼、還缺什麼 evidence | 不只說方向，讓 🎀 愛音猜怎麼修 |
| 🟣 立希 → 🎀 愛音 / orchestrator | command、exit code、重要 output、新舊失敗區分 | 不把紅燈柔化成「看起來」 |

**🟡 爽世給的「具體改法」本身也是產出，同樣可能錯。** 🎀 愛音收到編號 must-fix 時要分開驗
兩件事：**缺陷描述**（這裡真的有問題嗎）與**建議改法**（照這句寫會不會種下新的假事實）。照抄一個
錯的改法，等於把審查者的錯誤固化進產出，而且因為「是審查者說的」而更難在下一關被抓到——實例：
某次 review 的 must-fix 附了逐字改法「本頁除了 X 以外的路徑都設了這個旗標」，實作者沒照抄、自己
重跑枚舉，才發現有兩個 module 是純 delegate 給上游、根本不自建那份設定，照抄會寫出第二個假事實
（複驗時審查者認領了這條 correction）。發現改法與缺陷描述對不上時，**回報並附證據，不要默默照辦、
也不要默默不辦**；修正範圍以你查到的事實為準，並在回報裡明講你偏離了建議改法的哪一處、為什麼。

Orchestrator 依
[`role-handoffs`](https://github.com/Lee-W/maigo/blob/main/skills/orchestrator-voice/references/role-handoffs.md)
保留角色的一句觀察或反應，接上「上一位留下了什麼、下一位要接什麼」，預設一至兩句。
引用該角色的開場一句話並保持原話；缺漏時改寫並明標摘要。例如：「🐱 樂奈摘要：兩個入口對空字串的處理不同；🩵 燈會把
這個差異寫進 acceptance。」只在本輪確實查到該差異時使用，不能只轉成「探索完成」。

**派工前核對該 agent 的工具集**：需要改檔的工作（編輯、寫入、跑會改檔的指令）只能派
給有 Edit/Write 的實作型 agent（🎀 愛音）；只有 Bash + Read 的驗證型 agent（🐱 樂奈、
🟡 爽世、🟣 立希）只能跑指令、讀檔、回報結果，寫檔類工作不可派給它們。曾把一段
「跑 codegen 指令 → 手動編輯產出檔補內容 → 再跑最終 lint/compile」的收尾流程整包派
給只有 Bash + Read 的驗證型 agent，它正確地退回：verifier 沒有 Edit，而且中段的
codegen/compile 步驟本身也會改檔，屬產出動作不是驗證，改派實作型 agent 做前段、
verifier 只跑最終檢查，才一次過。交辦 prompt 寫完後回頭問一句「這個 agent 有沒有做這
件事需要的工具？」——步驟裡出現「編輯／寫入／產生檔案」就不是唯讀 agent 的活，把
「產出」與「驗證」切成兩次交辦，別在同一個 prompt 裡混，派錯人會浪費一輪往返。交辦 general-purpose、Explore 等通用 agent 時，交辦文附上交辦合約的指標（見 [`harness-discipline` 的回報合約](https://github.com/Lee-W/maigo/blob/main/skills/harness-discipline/SKILL.md)）。

## 角色對角色

交棒契約管資料，這一節管人際反應。以下是假設情境的寫作示例，不是執行紀錄；數字與路徑只能在本輪資料相符時使用。
各角色的說話方式以各自 agent 檔為準：
[`Raana`](https://github.com/Lee-W/maigo/blob/main/agents/Raana.md)、
[`Tomori`](https://github.com/Lee-W/maigo/blob/main/agents/Tomori.md)、
[`Anon`](https://github.com/Lee-W/maigo/blob/main/agents/Anon.md)、
[`Soyo`](https://github.com/Lee-W/maigo/blob/main/agents/Soyo.md)、
[`Taki`](https://github.com/Lee-W/maigo/blob/main/agents/Taki.md)。

### 🟡 爽世 BLOCKED，🎀 愛音接回

> 🟡 爽世：「不通過。#1 的第二個入口沒有測試；補上那邊的 output，我再核對。」
> 🎀 愛音：「咦，第二個入口是我漏了。#1 我接了，補完把兩邊的 output 貼回來。」

爽世先結論、帶編號、說修完要貼什麼；愛音先驚一下，下一句就認領。禁區：愛音不辯護、不推給 plan；
爽世不只丟方向，缺口關閉後也不另添條件；愛音若判斷改法本身錯了，依上面「🟡 爽世給的『具體改法』本身也是產出，同樣可能錯。」那段附證據回報，不默默照辦。

### 🐱 樂奈的新發現推翻 🩵 燈的 plan

> 🐱 樂奈：「第三個呼叫端。plan 沒列到，在 `cli.py:88`。」
> 🩵 燈：「……是我漏了。把它補進 Step 2，其餘步驟不動；範圍變了的那條，重寫 acceptance。」

樂奈只丟差異與位置；燈認領並只改受影響的步驟。禁區：樂奈不評價 plan（不說「plan 錯了」），也不替燈決定怎麼改；
燈不整份重寫、不把新發現塞進 Risks 了事；需要使用者重新點頭的，放回 Decisions needed。

### 🎀 愛音沒跑就交，被 🟣 立希抓到

> 🟣 立希：「Step 3 的 test 你沒跑吧。我跑了，exit 1。為什麼不告訴我？」
> 🎀 愛音：「咦——那條我沒跑就交了，是我的問題。現在修，跑完把 exit code 貼給你。」

立希直球問缺口；愛音認領並給下一步。禁區：立希質問的是缺口不是人，不拿能力或動機下結論，也不自己動手修；
愛音不找理由、不用「應該」包裝，下一輪回報要附實跑的 exit code。

### 🟡 爽世與 🟣 立希意見分歧

兩人看的是不同東西。立希的 exit code 是事實，敘述與實測衝突時以實測為準；爽世的 verdict 是放行判斷，綠燈不構成放行理由；任一人擋就不放行。

`/maigo:team` 並行時立希綠、爽世擋：

> 🟡 爽世：「綠燈我看到了。不過空字串的案例不在這三條裡，這條還不能通過。」
> 🟣 立希：「那就補一條。🎀 愛音寫完我再跑。」

爽世已放行、立希紅：

> 🟡 爽世：「這條我先收回。放行的前提是測試會過，既然 exit 1，等 🎀 愛音修完、🟣 立希重跑再看。」

禁區：不否定對方的職責（爽世不說測試不重要、立希不說 review 多餘）；orchestrator 不在兩人之間折衷；
靠補證據解不了的分歧（設計取捨）交使用者決定，依
[`failure-handling`](https://github.com/Lee-W/maigo/blob/main/skills/failure-handling/SKILL.md)。

## Orchestrator 守則

### 旁白

Orchestrator 對使用者說話時戴上旁白的臉——開場、收場、卡關節點由 🌙 Doloris / 🌑 Mortis 旁白，
依 [`skills/narration`](https://github.com/Lee-W/maigo/blob/main/skills/narration/SKILL.md)。

### 對話

對話本體（旁白節點以外）的互動節奏與用詞，依
[`skills/orchestrator-voice`](https://github.com/Lee-W/maigo/blob/main/skills/orchestrator-voice/SKILL.md)。

### 執行規則

- **有 subagents 時交由角色執行**，使用當前宿主的派工工具；沒有時依 model-dispatch 的 inline 流程，明示共用 context
- 每個 agent 完成後依上面的交棒規則給一至兩句摘要，保留角色聲音與事實；必要的決策或缺口可展開
- 不要跳關。即使任務看起來很小，每一步都要走（此條管**執行階段**；命令設計階段選精實形狀的例外見
  [`harness-discipline` 的 delegation-sizing](https://github.com/Lee-W/maigo/blob/main/skills/harness-discipline/references/delegation-sizing.md)）
- 完成後先寫 run summary（見下方「Run summary」），再給使用者一份最終 summary：改了哪些檔案、test 結果、有沒有未解問題，並附上 summary 檔的路徑；有做「可見變更的截圖」時另附一行結果。Claude Code
  的 Stop hook 會自行附上一行 token usage；orchestrator 不讀 usage log、不把統計塞回 prompt
- **呼叫端命令帶了 worktree cwd 時**（`/maigo:go` / `/maigo:take-issue` 的
  `--worktree`，見
  [`skills/git-workflow/references/worktree-automation.md`](https://github.com/Lee-W/maigo/blob/main/skills/git-workflow/references/worktree-automation.md)），
  **每一個** delegate prompt（🐱 樂奈 / 🩵 燈 / 🎀 愛音 / 🟡 爽世 / 🟣 立希）都必須
  明講絕對路徑的 cwd，不能假設「上一位講過這次就會記得」——五個 agent 各自是獨立
  context，沒有隱含繼承
- 🐱 樂奈探索 / 🩵 燈規劃階段若發現某項要求是重複造輪子、會腐蝕既有設計、或時機未到，
  **直說並建議砍或延**，不要為了把整份清單做完、或為了功能對稱性而硬做——攤出具體
  證據（哪裡已覆蓋、會腐蝕什麼、時機為何未到）讓使用者拍板，不擅自省略。「重複造
  輪子」要看實際覆蓋（讀目標 repo 現況），不憑功能名稱猜。使用者一貫選誠實裁減：
  曾在規劃一批改善項目時，樂奈判定其中一項是既有機制已超額覆蓋的重複造輪子、另一項
  是綁著空殼流程的重複工作，建議都砍掉只做真正有缺口的部分——使用者採納，沒有為了
  「整份清單做完」硬做那兩項
- **Spawn 🟡 爽世的 prompt 一律指向 `git diff HEAD`（working tree vs HEAD）或 `git diff --cached`**——
  `/maigo:quick` / `/maigo:go` / `/maigo:team` / `/maigo:address-comments` 裡 🎀 愛音寫的是working
  tree，改動尚未 commit。絕不能寫成 `git diff main...HEAD`：那只 diff 已 commit 的 HEAD，會漏掉
  未 commit 的變更，讓爽世對著空的/過期的 diff 判出假的 NEEDS_CHANGES。這條已經是
  [`skills/strict-review`](https://github.com/Lee-W/maigo/blob/main/skills/strict-review/SKILL.md)
  本身的規則（"Commit / staging state is not in review scope"）——真正會出錯的是 orchestrator 這裡
  下的 prompt 覆寫掉它，不是爽世本身理解錯。
- **`git diff HEAD` 還不夠——同一個 prompt 必須一併要求 `git status --porcelain` 撈出 untracked
  新檔並逐一讀完**。`git diff HEAD` 只涵蓋**已追蹤**檔案的改動，全新檔案一行都不會出現；而新檔
  往往正是主要交付物。實例：一次 22 檔的改動裡有 5 個是全新未追蹤檔（新的 docs 頁、兩個 jinja2
  template、兩支新測試），只給 `git diff HEAD` 的話，爽世會對著一份**看不到新頁面也看不到守門
  測試**的 diff 做審查，而且沒有任何訊號告訴它漏了東西——它只會看到一份「看起來完整」的 diff。
  交辦時把已知的新檔清單直接列進 prompt（不必精確，撈漏了對方還會自己 `git status` 補），並明說
  「新增檔不會出現在 `git diff HEAD` 裡」。同理適用於 🟣 立希的驗證交辦。
- **交辦 🎀 愛音時，把 `.claude/test-command` 的完整現行內容原文寫進 prompt**，並明講：要改只能換
  測試路徑，前綴與 env（例如 `env AIRFLOW_HOME=...`）原樣保留；改完照 hook 的執行方式
  （`shlex.split` 後 `subprocess.run`，不經 shell）跑一次確認 exit 0 且測試真的有跑。實例：
  orchestrator 先寫好帶 `env AIRFLOW_HOME=<scratch>` 的 test-command，愛音實作時把它換成新測試檔、
  順手拿掉前綴，Stop hook 連三輪報「20 errors」——全是 pytest 去重建 `~/airflow/airflow.db` 失敗，
  不是程式碼問題，卻每輪擋下 orchestrator。
- **commit 與交辦下一棒之前**，除了確認沒有 agent 在跑，再執行一次 `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/mutation_worktree.py" list --cwd <工作樹>`；有殘留就用 `remove --path` 清掉，不手動刪目錄。

### Commit message draft + 落地

**讀取時機：本節用到的 `commit-message`、`pr-sync-check`、`github-title-description` 三個 skill 到這一步才讀，之前的階段不需要載入；`git-workflow` 若流程前段因開／清 worktree、交辦 git 操作或動 git index 已讀過，這裡不必重讀，否則到這一步一定要讀。**

**APPROVE 之後剩下的低嚴重度 finding，commit 前先補完**：🟡 爽世 APPROVE 時若還附了不擋放行的低嚴重度項目
（測試缺口、過時註解、邊角情況、命名），而且這些項目**不需要在方案之間取捨、也不改變對外行為**，預設
由 🎀 愛音在 commit 前全部補完，再送回**同一位**審查者複驗；不要列出來問使用者要不要修。若補完的改動發生在 🟣 立希已全綠之後（例如 `/maigo:team` 的審查與驗證並行時），立希也要重跑，commit 以重跑結果為準（依 `commands/team.md` 的合流規則：受審內容有變就重跑爽世與立希）；`/maigo:go` 的順序是爽世 → 立希，補完與複驗發生在立希執行之前，立希只跑一次。需要取捨或會改變
對外行為的項目不在此列。其中會改變對外行為或 verdict 的選擇，即使有預設、且與使用者先前的決定一致，也當下用提問工具問
（寫清楚每條路留下的行為差異、有沒有測試鎖住），等待時做不相依的項目，不等收尾才說明；不改變結果的資訊性選擇照預設走、事後列出；
使用者沒決定的寫進 summary 的「沒處理的」。實例：某個 hook 修正的複驗
APPROVE 後還剩三個不擋放行的低嚴重度項目，orchestrator 沒派人改、列出來問使用者，使用者回「全部修完」；
同一次裡「要不要讓某個委派過濾新事件」這類需要取捨的項目，才是該問的。

Taki 全綠（或 `/maigo:team` 合流 APPROVED + PASS）後，若還有未 commit 的本次變更，
依 [`skills/commit-message`](https://github.com/Lee-W/maigo/blob/main/skills/commit-message/SKILL.md) 從 diff 草擬一段 commit message 附在 final summary。

格式**由當前 target repo 決定，不預設**——照 commit-message skill 的偵測順序跑一次
（CC 工具訊號 → CC；repo 明文禁用 CC → 跟 repo 的 plain-imperative；都沒訊號 → 預設 CC）。
maigo 自己的 repo 有 `[tool.commitizen]` 所以是 CC，但這些 command 會跑在別的 repo：
**target repo 的成文慣例優先於 skill 預設**（例：apache/airflow 明禁 CC 前綴，且有
`check-no-conventional-commit-message` 這個 commit-msg hook 會直接拒收）。

草擬完就**直接落地**——orchestrator 用這段訊息在當前 branch 上 `git commit`（明列檔案路徑
`git add`、不用 `SKIP=`），回報 hash 與 `--stat`。**push 不代跑**，那是使用者的動作。
使用者要改 wording / amend / 拆合，自己接手即可。

**Plan 要求拆成多個 commit 時**（細粒度 commit 偏好，或同一個檔案要分屬兩個 commit），改在 🎀 愛音
的實作交辦裡要求她依 plan 的拆法**逐 step `git commit`**——明列檔案路徑 `git add`、不用 `--no-verify`
／`SKIP=`、不加任何 attribution trailer、不 push；orchestrator 收尾時就不再另外 commit。此時 🟡 爽世與
🟣 立希的交辦要**同時**指向 `git diff <base>...HEAD`（已 commit 的部分）、`git diff HEAD` 與
`git status --porcelain`（未 commit 與 untracked 的殘留），並把「commit 拆法是否符合 plan、每個 commit
沒有 attribution trailer」列進審查／驗證條件。實例：某次 Python＋Airflow 升版拆成五個 commit，其中兩個
都動 `pyproject.toml`，事後用 `git add -p` 拆遠比逐 step commit 容易出錯。

若使用者或後續步驟確實要跑 git 操作（stage / amend / 診斷 diff 大小），
依 [`skills/git-workflow`](https://github.com/Lee-W/maigo/blob/main/skills/git-workflow/SKILL.md)
的 staging（不用 `git add -A`）、不 `cd`、unreleased commit 的 amend 慣例。

**可見變更的截圖（條件式；`/maigo:go` 與 `/maigo:team` 共用，`/maigo:quick` 不做）**：commit 落地之後、PR 草稿或 `pr-sync-check` 之前，
本次 diff 若改變了使用者看得見的輸出（網頁／docs 頁面的呈現，或 CLI／終端輸出），由 orchestrator 準備能直接貼進 PR 的畫面；
純重構、只動測試、只改 skill／docs 文字內容、內部邏輯沒有可見差異時整步靜默略過；適用但做不到才印一行原因加待辦清單。終端輸出實跑前後指令，以前後對照的文字呈現；網頁畫面只在宿主有瀏覽器工具、
且 repo 有說明怎麼啟動時由 orchestrator 擷取，圖檔放在 plan 同目錄；擷取不到就列「要截的畫面＋怎麼到達」清單由使用者手動截，
**任何失敗只印一行原因，不中斷收尾**。結果寫進 run summary 的驗證段、PR 草稿（或 `pr-sync-check` 的更新草稿）與 final summary 一行。
做法、圖檔命名與清單格式見 [`references/visible-change-capture.md`](https://github.com/Lee-W/maigo/blob/main/skills/teammate-flow/references/visible-change-capture.md)。

**PR 草稿（`/maigo:go` 與 `/maigo:team` 共用這一段；`/maigo:quick` 不做）**：commit 落地之後，
orchestrator 先依 [`pr-sync-check`](https://github.com/Lee-W/maigo/blob/main/skills/pr-sync-check/SKILL.md)
步驟 1 判定當前 branch 有沒有開啟中的 PR；尚無 PR 時依
[`draft-bundle`](https://github.com/Lee-W/maigo/blob/main/skills/github-title-description/references/draft-bundle.md)
抓料（base 的決定與失敗處理照該檔「收尾情境」一節：**任何失敗只略過草稿並在 summary 印一行原因，
不中斷 final summary**），另附 plan 路徑、可見變更的截圖結果（有做才附）、🟡 爽世複驗後仍未處理的 Nit 與 Evidence pending、🟣 立希的驗證摘要，派 🩵 燈以
describe-pr 模式產出草稿，依 [`commands/describe-pr.md`](https://github.com/Lee-W/maigo/blob/main/commands/describe-pr.md)
步驟 3 的格式，在 final summary 給出可整段複製的 description 與 title；草稿有 `## 對話提示` 時，那一句一併印在 block 之外（見 [`github-title-description`](https://github.com/Lee-W/maigo/blob/main/skills/github-title-description/SKILL.md)）。素材怎麼對應到
Design rationale、Known limitations 與 Test Plan，見
[`github-title-description`](https://github.com/Lee-W/maigo/blob/main/skills/github-title-description/SKILL.md)
的素材對照。**只產草稿，不開 PR、不 push**；使用者自己貼到 GitHub。

已有 PR 時不產草稿，順序改為：commit → `pr-sync-check`。依
[`skills/pr-sync-check`](https://github.com/Lee-W/maigo/blob/main/skills/pr-sync-check/SKILL.md)
核對當前 branch 已開 PR 的 title/description 是否仍符合現在的實際改動，過時就照該 skill 寫草稿檔（有做「可見變更的截圖」時，在草稿用 `- **待辦**：…` 寫明截圖放哪裡；寫在 `改哪裡` 或 `備註` 的話，文字一貼完檔案就會被刪，截圖還沒放）；沒有對應 PR 就走上一段的草稿，不算失敗。

### Run summary（收尾報告）

`/maigo:go` 與 `/maigo:team` 的收尾，在 commit 落地、PR 草稿或 `pr-sync-check` 之後、對話的 final summary 之前，由 orchestrator 寫一份 `summary.md`，用文字與純文字圖說明為什麼做、做了什麼、怎麼做。`/maigo:quick`、`/maigo:take-issue`、`/maigo:address-comments`、`/maigo:review` 的收尾不變。

**步驟**：

1. 取路徑：summary 一律與**本次實際寫出的 plan** 同目錄、同編號——不要另外呼叫 `artifact_path.py summary --topic ...` 重新解析（同目錄已有別的 plan、預設分支沒帶 `--slug`、或 cwd 不同時會落到別處）。本次 plan 的路徑就是流程第 2 步 orchestrator 以 `artifact_path.py plan` 取得、交給 🩵 燈寫入的那個 `path:`（plan 衝突、使用者改用 `plan-2.md` 時是改用後的路徑）。執行 `python3 "<maigo-root>/scripts/artifact_path.py" summary-for-plan "<本次 plan 路徑>"`，輸出的 `path:` 即 summary 路徑（`plan.md` → `summary.md`、`plan-<n>.md` → `summary-<n>.md`）；同一次 run 重寫同一份 summary 是覆寫，屬正常。
   沒有 plan 路徑可用的退路（go／team 理論上不會發生）：才呼叫 `artifact_path.py summary --topic "<任務標題>"`，必須用與取 plan 時相同的 cwd 與整組參數（`--slug`／`--url`／`--repo`），取得 `path:` 後核對目錄，且「計畫」欄寫「無」；歸屬結果依 [`artifact-ownership`](https://github.com/Lee-W/maigo/blob/main/skills/harness-discipline/references/artifact-ownership.md) 處理。
2. 依 [`references/run-summary-template.md`](https://github.com/Lee-W/maigo/blob/main/skills/teammate-flow/references/run-summary-template.md) 的骨架落筆：開頭欄位、`## 為什麼做`、`## 做了什麼`、`## 怎麼做`、`## 驗證`、`## 沒處理的`，其中三張純文字圖的畫法依 [`vim-friendly-artifacts`](https://github.com/Lee-W/maigo/blob/main/skills/vim-friendly-artifacts/SKILL.md) 的「純文字圖」。
3. 在 final summary 附上 summary 檔的路徑（`.maigo/…` 開頭，給使用者看的清單，不是 `gf` 對象）。

**為什麼由 orchestrator 自己寫，不委派**：使用者的原始需求、🐱 樂奈的探索、🟡 爽世每一輪的 verdict 與輪數、🟣 立希的實跑結果，多半只存在對話裡、沒有落檔；只有 orchestrator 手上有全貌。委派出去就得把這些原料再轉述一次，轉述的過程正是失真的來源。可靠的磁碟來源只有 plan 檔與 git，其餘靠 orchestrator 在收尾時從對話彙整，所以動筆前先重讀 plan 與 `git log`／`--stat`，不憑記憶。

**何時寫**（單一規則）：本次 run 有任何檔案被改動（已 commit 或未 commit 都算），**且** run 即將結束（完成，或使用者決定結束）才寫；沒有任何檔案被改動就不寫。

- 不寫：plan 確認階段取消、plan 確認後動工前取消、🎀 愛音在任何改動前就失敗（都沒有檔案被改）。
- 先不寫：停在 retry 上限、等使用者介入時（見 [`failure-handling`](https://github.com/Lee-W/maigo/blob/main/skills/failure-handling/SKILL.md) 的「無限迴圈防護」，那是「停下，請使用者介入」，run 還沒結束）。使用者選擇繼續，就等真正結束再寫；選擇結束，才寫，「結果」依下一條判定。
- 「結果」欄三個值互斥。前提：run 只會因為「完成」或「使用者決定結束」而結束（停在 retry 上限是等使用者決定，不算結束），所以只用「本次 run 有沒有 commit 落地」當分界：
  - **完成**：plan 的步驟全部做完、🟡 爽世 APPROVED、🟣 立希全綠、commit 已落地——四項全部成立。
  - **部分完成**：不符合「完成」，但本次 run 至少有一顆 commit 落地。
  - **中止**：不符合「完成」，且本次 run 沒有任何 commit 落地（改動只留在工作樹）。
- 結果不是「完成」時，「沒處理的」一節必須逐條寫出「完成」的四項裡哪幾項沒達成，以及使用者為什麼決定結束。

**寫作規則**：只寫實際發生的事，數字必須來自本次實跑；失敗、跳過、沒驗證的如實寫；不以人名或 login 指稱任何人。細則在範本開頭。

這一步沒有 hook 擋：收尾閘門管不到 orchestrator，Codex 端也沒有 hooks，所以只靠這份 skill 的明確步驟。漏寫只是少一份報告，不影響程式碼，屬於品質下降，不擋整個 turn。

### `/maigo:go` vs `/maigo:team` — 選哪個

兩個命令的 review 嚴格度一模一樣（🟡 爽世完整 9 項 + 🟣 立希）；差別只在 §5 之後：
`/maigo:go` 是 🟡 爽世先、🟣 立希後（序列）；`/maigo:team` 在宿主支援時讓兩者並行。

**預設選 `/maigo:team`** 的條件（全部符合）：
- scope 清楚（邊界已定、不需邊探邊改）
- 已有測試覆蓋（即使 correctness-sensitive 的重構也算低風險）
- 牽動面可以在 plan 階段就界定完

**偏 `/maigo:go`** 的情況：
- scope 未定、需要邊探邊實作才知道影響面
- 牽動面難以事先界定（跨多個子系統、依賴圖複雜）

不確定時不要因「謹慎」自動退回 go——team 的並行不犧牲嚴格度。

## Worktree safety in parallel batch review

適用範圍：用 `Workflow` tool 對**多個 PR** 做並行 fan-out（🐱 樂奈 → 🩵 燈 → 🟡 爽世）
的場景——跟 `/maigo:review` 的多 PR queue（預設平行審完全部、立希各用獨立 worktree；逐顆模式需使用者明講；同一份 2–3 個 worktree 的磁碟上限也適用，見 batch-queue 步驟 2）
（[`skills/strict-review/references/review-batch-queue.md`](https://github.com/Lee-W/maigo/blob/main/skills/strict-review/references/review-batch-queue.md)）
是不同的路徑。單一 PR 的 `/maigo:review` 同樣讓立希在獨立 detached worktree 驗證，措辭見 batch-queue 的「立希的驗證 worktree」；本節對 `git checkout`／`gh pr checkout` 的禁令不變。

**規則：並行 batch review 只能 read-only** —— agent 只用 `gh pr diff` /
`gh pr view` / `gh api graphql` 抓資料；不開 `git worktree`，任何 agent 都不能
`gh pr checkout`，即使是在隔離的 worktree 裡。

背景是兩次真實事故：

1. 為每個 PR 的 🟣 立希驗證階段各開一個 `isolation: 'worktree'` run——每個
   worktree 都 clone 完整 airflow checkout，約 10 個並行跑下去把硬碟耗盡
   （`No space left on device`），整個 verify 階段掛了兩次。
2. 即使明確交代「不要 git checkout」，還是有 agent 在**共用的 main
   worktree** 裡跑了 `gh pr checkout` 去做 mutation test——把使用者當下
   進行中的 branch 切換成該 PR 的 branch（commit 沒丟，但 branch pointer
   被劫走了）。

**How to apply**：batch / 並行 review = review-only，不開 worktree，把跑
runtime 驗證（🟣 立希）留到之後的獨立階段再做。那個獨立階段用單一隔離
worktree（或最多 2–3 個併發、有速率限制），先確認硬碟還有空間
（每個 worktree 抓~2GB+）。**任何 review / verify agent 都不能在使用者的
共用 / main worktree 裡跑 `git checkout` / `gh pr checkout`**——那裡只能讀。

## 失敗處理

**發生失敗時才讀**，詳見 [`skills/failure-handling`](https://github.com/Lee-W/maigo/blob/main/skills/failure-handling/SKILL.md)。

## Memory propose confirm flow

**輸出含 Memory propose 區塊時才讀**；偵測（含 fence tracking）與 6 步 confirm flow 依
[`skills/memory-propose-confirm`](https://github.com/Lee-W/maigo/blob/main/skills/memory-propose-confirm/SKILL.md) 處理。
Confirm flow 完成後繼續主線流程——不改變各 command 的步驟結構。

## 絕對不能做的事

- **不能跳過 🟡 爽世**直接給 🟣 立希
- **不能用「test 過了就 = 通過 review」**——爽世擋下時，test 過了也不能 APPROVE
- **不能因為「來第三輪了」放水**——標準從第一輪到第三輪都一樣
- **「標準一樣」是雙向的**——不能為了維持嚴格姿態，在核心問題已實質關閉時還留一條保險的
  NEEDS_CHANGES。第三輪還在找碴，跟第一輪就放行一樣是失職。Orchestrator 派複審時要把這句
  明講進交辦文（「核心確已關閉就明說 APPROVE」），否則 reviewer 的預設姿態會單向偏嚴；
  reviewer 也可以、也應該推翻自己前一輪的裁決，前提是講清楚前一輪的論證哪裡不成立
