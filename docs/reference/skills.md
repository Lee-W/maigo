# Skills Reference

Skill 是跨 agent / command 引用的共用流程模組。內容寫一次、多處引用，
比塞進每個 agent 的長 prompt 更不容易被「自動省略」。

每個 skill 一個目錄：`skills/<name>/SKILL.md`。
Source-of-truth 是 `skills/*/SKILL.md` 本身；本頁只是 catalog。

## 為什麼用 skill 而不是直接寫進 agent

不用 skill 的寫法：

```
agents/Soyo.md (200 行：包含 checklist + 評審原則 + 輸出格式 + ...)
agents/Soyo 被呼叫 → 整份 prompt 送進 context → 細節容易被 LLM 自動「跳過」
```

用 skill 的寫法：

```
agents/Soyo.md：人設 + 引用 skills/strict-review（保持短，只放角色）
skills/strict-review/SKILL.md：完整 checklist + 原則 + 格式
agent 收到指引時，skill 內容會 on-demand 被拉進來，訊號明確（標題「Strict Review」引導注意力）
```

額外好處：
- 一處更新（改 checklist 不用同步多個 agent prompt）
- 多個 consumer 共用（`/maigo:go` 和 `/maigo:review` 都用 Soyo + strict-review）
- 跟 agent 個性解耦（換個 reviewer 角色也能套同個 skill）

## Skill catalog

| Skill | Owner agent | Consumers | 摘要 |
|-------|-------------|-----------|------|
| [`command-router`](../skills/command-router.md) | orchestrator | Codex sessions | 把 `maigo:*` pseudo-command dispatch 到 `commands/*.md`，並映射 Codex 的互動、分工與驗證能力；不複製 command 行為 |
| [`strict-review`](../skills/strict-review.md) | Soyo | `/maigo:go` step 5、`/maigo:review` step 3 | 預設 BLOCKED + 9 項 checklist + evidence-driven |
| [`airflow-aware`](../skills/airflow-aware.md) | — (知識層) | 任何 skill（在 apache-airflow contributor checkout 時由 repo-detect hook 自動載入） | Airflow contributor 慣例：Dag 命名規則、Breeze/uv 環境、Ruff/Mypy 風格、coding rules、pytest patterns、PR hygiene（英文） |
| [`commitizen-aware`](../skills/commitizen-aware.md) | — (知識層) | 任何 skill（在 commitizen-tools/commitizen contributor checkout 時由 repo-detect hook 自動載入） | commitizen contributor 慣例：uv + poe 任務、Conventional Commits 自舉、ruff/mypy lint、pytest、PR guidelines（英文） |
| [`python-aware`](../skills/python-aware.md) | — (知識層) | airflow-aware / commitizen-aware 組合載入；strict-review 審 Python diff 時條件式載入；任何 Python 工作中也可由 description 自行觸發 | Python 語言層慣例：uv/ruff 工具鏈習慣、coding rules（assert／monotonic／import）、pytest 與 mock 慣例（英文） |
| [`commit-message`](../skills/commit-message.md) | — (orchestrator 直跑) | `/maigo:go` step 7、`/maigo:quick` step 4、`/maigo:team` step 7 | 從 diff 草擬 user-impact subject + 短 body 的 commit message，避免把 PR motivation 倒進 commit log |
| [`failure-handling`](../skills/failure-handling.md) | — (流程層) | `/maigo:go` 失敗處理段、`/maigo:quick` 同段、`/maigo:team` 同段、`/maigo:address-comments` step 5 | 爽世擋下 / 立希驗證紅 / 2 次同條停下找使用者的共用流程 |
| [`github-title-description`](../skills/github-title-description.md) | Tomori | `/maigo:describe-pr` step 2 | 從 branch commits / diff 產 user-impact PR title + Why / What / Test Plan |
| [`pr-context-cache`](../skills/pr-context-cache.md) | 🐱 Raana | `/maigo:review` step 1 | 保存 context 到 `review/<id>/rubric.md`（自己的 PR 是 `pr/<id>/`），完整 diff 另存同目錄 `.cached-diff.patch`；PR 每次刷新 metadata／CI／討論，本地 branch／range 才重用未變的 diff 快取 |
| [`memory-loading`](../skills/memory-loading.md) | Raana / Tomori / Soyo | 全部 agent 啟動時 | 跨專案記憶載入 5 步流程、schema 自檢、fallback 規則、10 筆上限 |
| [`memory-propose-confirm`](../skills/memory-propose-confirm.md) | orchestrator | `/maigo:go`、`/maigo:quick`、`/maigo:team`、`/maigo:review` | Memory propose 的 confirm flow、存 / 跳過 / 未決三態（no-answer ≠ 跳過）、fence-tracking 規則、並行模式追加 |
| [`narration`](../skills/narration.md) | orchestrator | 全部 `/maigo:*` 命令 | maigo orchestrator 的旁白——🌙 Doloris / 🌑 Mortis 在開場 / 收場 / 卡關節點框住整場演出 |
| [`teammate-flow`](../skills/teammate-flow.md) | orchestrator | `/maigo:go`、`/maigo:team` | MyGO!!!!! 五人協作的共通流程骨架——sequential 段（🐱 樂奈 → 🩵 燈 → 🎀 愛音）、Orchestrator 守則、commit message draft 規則、可見變更的截圖（條件式）、收尾 run summary（`summary.md`）、失敗處理與 memory confirm flow 引用 |
| [`doc-link-convention`](../skills/doc-link-convention.md) | Soyo | review 觸及 `agents/` / `commands/` / `skills/` 的 PR 時 | Maigo source 檔的跨檔 link 強制用絕對 GitHub URL，避免 `mkdocs build --strict` 因 include-markdown rewrite 抓不到 page 而 abort |
| [`maigo-self-check`](../skills/maigo-self-check.md) | Taki | `/maigo:go`、`/maigo:quick`、`/maigo:team`、`/maigo:crystallize` | diff 動到 agents/commands/skills/docs/mkdocs.yml 時，以 validate_plugin + mkdocs --strict 取代純 pytest 作為驗證標準 |
| [`strict-triage`](../skills/strict-triage.md) | Soyo | `/maigo:triage-issue` step 3 | 預設 NEEDS_INFO + 9 項 issue triage checklist + 4 verdict（READY / NEEDS_INFO / DUP / CLOSE）+ 草擬 gh 指令 |
| [`copyable-deliverable`](../skills/copyable-deliverable.md) | orchestrator | `/maigo:review`、`/maigo:triage-issue`、`/maigo:describe-pr` 的 deliverable 輸出 + `github-title-description` / `commit-message` skill | deliverable（PR comment / reply draft / commit message / gh 指令草稿）放單一 fenced code block，給 raw markdown 可一鍵複製 |
| [`vim-friendly-artifacts`](../skills/vim-friendly-artifacts.md) | orchestrator | 🩵 Tomori（plan、triage rubric）、`teammate-flow`（summary）、`/maigo:review`、`strict-review` 模板、`github-reply-draft` 模板、`work-board` | 寫入任何 `.maigo/` 人讀產物時的版面規範：一段一行、不用表格、純文字圖（`text` fence、ASCII 結構線、80 顯示寬度）、HTML 只留 parser marker 白名單、標題與清單前後留空行、`.maigo/` 產物互連用檔案相對路徑、外部 URL 寫成 `<URL>`；每條附 nvim 實測理由 |
| [`orchestrator-voice`](../skills/orchestrator-voice.md) | orchestrator、五位 agent（交棒 reference） | 全部 `/maigo:*` 命令（與 `narration` 並用） | 對話互動、華語口語選詞、保留角色聲音的交棒摘要；附四情境盲評規則 |
| [`github-reply-draft`](../skills/github-reply-draft.md) | — (orchestrator/agent 草稿時引用) | `/maigo:address-comments`（逐 thread 回覆）、`/maigo:review` | 草擬 GitHub PR review thread 回覆：寫法基準（一句話、不用稱讚開場、驗證聲明不進回覆內文）加 6 條慣例（預設簡短、不引 SHA、只提最終 diff 裡的 symbol、一 thread 一則、不過度宣稱已解決、預設不加 attribution footer） |
| [`git-workflow`](../skills/git-workflow.md) | — (orchestrator 直跑) | `/maigo:go`、`/maigo:quick`、`/maigo:team`、`/maigo:address-comments`（commit-assembly 步驟）、`/maigo:repo-audit`（branch-inventory reference） | 使用者 branch 與 PR 的盤點；Git commit 組裝慣例：明確 stage 檔案（不用 `-A`）、不 `cd`（用絕對路徑 / `git -C`）、unreleased commit 的 polish 用 amend（含 tangled-hunk 例外）、CI 分支上修 CI 失敗、對正確 baseline（merge target）量 diff 大小 |
| [`work-board`](../skills/work-board.md) | orchestrator | `/maigo:board`、`/maigo:review`、`/maigo:triage-issue`、`/maigo:take-issue`、`/maigo:address-comments`、`/maigo:describe-pr` | `.maigo/board.md` 行文法、球權判定、upsert 回寫合約、舊 review-board 遷移、checkbox → `--learn` 學習閘門 |
| [`model-dispatch`](../skills/model-dispatch.md) | orchestrator | Maigo command 執行角色前，所有宿主 | 明確選取的角色模型 profile、宿主能力判斷、單一模型 fallback 與兩輪重試預算 |
| [`harness-discipline`](../skills/harness-discipline.md) | orchestrator | orchestrator 在 **Claude Code harness** 下執行任何 `/maigo:*` 命令時 | 委派門檻（≥4 檔/≥400 行/≥3 檔同修）、回報合約、task-state 防失焦、驗證獨立性（fresh-context 驗證） |
| [`change-site-enumeration`](../skills/change-site-enumeration.md) | Tomori / Anon / Soyo | Tomori 規劃期、Anon 實作期（不沿用 plan 清單）、Soyo review 期、orchestrator 對使用者宣告 scope 前 | 「有幾處要改」的宣告要由解析權威來源得出，不能由清單轉述 / reviewer 點名位置 / grep 符號名得出；依改動形狀（使用者可見行為 / 平行程式碼收表 / 常數改 arity / 下游對稱性）查表選枚舉方法 |
| [`pr-sync-check`](../skills/pr-sync-check.md) | — (orchestrator 直跑) | `/maigo:quick` 收尾、`teammate-flow`（`/maigo:go` / `/maigo:team` 收尾）、`/maigo:address-comments` 步驟 6 Finale | 改動收尾時核對當前 branch 已開 PR 的 title/description 是否仍符合實際 diff，脫鉤就套 `github-title-description` 邏輯草擬更新、寫進 `pr-update-draft.md` 交給使用者自己貼（`/maigo:board` 在照做完後移除），絕不代跑 `gh pr edit` |
| [`post-rebase-recheck`](../skills/post-rebase-recheck.md) | — (orchestrator 直跑) | 自己的 branch／PR rebase 到新 base 後、push 或宣告完成前（repo 專屬指令在 repo-aware skill，如 `airflow-aware`） | rebase 後 patch 沒變（`range-diff` 全是 `=`）也要重跑完整檢查：新 base 可能新增檢查或呼叫端；新增必填參數／prop 要在新 base 找所有呼叫端 |

## Skill 相依圖

手繪維護的相依總覽——command / agent 引用哪些 skill、skill 之間誰引用誰、
progressive-disclosure 的 references 檔掛在哪個 skill 下。新增 skill 或改相依時
**同步更新本圖**（`validate_plugin.py` 的 `check_skills_graph` 會擋漏掉的 skill 節點）。

```mermaid
graph LR
    subgraph Commands
        go["/maigo:go"]
        team["/maigo:team"]
        quick["/maigo:quick"]
        board["/maigo:board"]
        review["/maigo:review"]
        describe["/maigo:describe-pr"]
        triage["/maigo:triage-issue"]
        take_issue["/maigo:take-issue"]
        address["/maigo:address-comments"]
        crystallize["/maigo:crystallize"]
    end

    subgraph Agents
        raana["🐱 Raana"]
        tomori["🩵 Tomori"]
        anon["🎀 Anon"]
        soyo["🟡 Soyo"]
        taki["🟣 Taki"]
    end

    repo_detect["hooks/repo_detect.py<br/>(SessionStart)"]

    subgraph Skills
        command_router["command-router"]
        teammate_flow["teammate-flow"]
        narration_s["narration"]
        orchestrator_voice["orchestrator-voice"]
        strict_review["strict-review"]
        strict_triage["strict-triage"]
        failure_handling["failure-handling"]
        memory_loading["memory-loading"]
        memory_propose["memory-propose-confirm"]
        commit_message["commit-message"]
        gtd["github-title-description"]
        copyable["copyable-deliverable"]
        vim_friendly["vim-friendly-artifacts"]
        pr_cache["pr-context-cache"]
        doc_link["doc-link-convention"]
        airflow_aware["airflow-aware"]
        commitizen_aware["commitizen-aware"]
        python_aware["python-aware"]
        maigo_self_check["maigo-self-check"]
        github_reply_draft["github-reply-draft"]
        git_workflow["git-workflow"]
        work_board["work-board"]
        model_dispatch["model-dispatch"]
        harness_discipline["harness-discipline"]
        change_site_enum["change-site-enumeration"]
        pr_sync_check["pr-sync-check"]
        post_rebase_recheck["post-rebase-recheck"]
    end

    airflow_refs["airflow-aware/references/<br/>review-checks.md"]
    role_handoffs["orchestrator-voice/references/<br/>role-handoffs.md"]
    pr_cache_script["scripts/pr_context_cache.py"]

    Commands --> narration_s
    command_router --> narration_s
    narration_s --> orchestrator_voice
    orchestrator_voice --> role_handoffs
    teammate_flow --> role_handoffs
    raana --> role_handoffs
    tomori --> role_handoffs
    anon --> role_handoffs
    soyo --> role_handoffs
    taki --> role_handoffs
    Commands --> harness_discipline
    harness_discipline --> model_dispatch
    harness_discipline --> teammate_flow
    harness_discipline --> failure_handling

    go --> teammate_flow
    team --> teammate_flow
    teammate_flow --> commit_message
    teammate_flow --> failure_handling
    teammate_flow --> memory_propose
    teammate_flow --> git_workflow
    quick --> git_workflow
    address --> git_workflow
    git_workflow --> commit_message

    quick --> pr_sync_check
    teammate_flow --> pr_sync_check
    address --> pr_sync_check
    pr_sync_check --> gtd
    pr_sync_check --> copyable

    go --> strict_review
    team --> strict_review
    quick --> strict_review
    review --> strict_review
    quick --> failure_handling
    quick --> memory_propose
    quick --> commit_message

    review --> pr_cache
    review --> copyable
    review --> vim_friendly
    board --> work_board
    review --> work_board
    describe --> gtd
    describe --> copyable
    describe --> work_board
    triage --> strict_triage
    triage --> copyable
    triage --> work_board
    take_issue --> work_board
    address --> failure_handling
    address --> github_reply_draft
    address --> work_board
    review --> github_reply_draft
    crystallize --> memory_loading
    crystallize --> failure_handling
    crystallize --> doc_link
    go --> maigo_self_check
    team --> maigo_self_check
    quick --> maigo_self_check
    crystallize --> maigo_self_check
    taki --> maigo_self_check

    raana --> memory_loading
    tomori --> memory_loading
    soyo --> memory_loading
    raana --> pr_cache
    tomori --> gtd
    tomori --> vim_friendly
    soyo --> strict_review
    soyo --> strict_triage
    soyo --> doc_link
    tomori --> change_site_enum
    anon --> change_site_enum
    soyo --> change_site_enum
    anon -.->|"## Memory propose 輸出"| memory_propose
    soyo -.->|"## Memory propose 輸出"| memory_propose
    teammate_flow -.->|"流程末端：驗證"| taki
    review -.->|"step 4：驗證"| taki
    failure_handling -.->|"驗證紅 → 重跑"| taki

    repo_detect --> airflow_aware
    repo_detect --> commitizen_aware
    airflow_aware --> strict_review
    commitizen_aware --> strict_review
    airflow_aware --> python_aware
    commitizen_aware --> python_aware
    strict_review -.-> python_aware
    airflow_aware --> airflow_refs
    airflow_aware --> post_rebase_recheck
    strict_review -.->|case studies| airflow_refs

    commit_message --> copyable
    work_board --> vim_friendly
    strict_review --> vim_friendly
    github_reply_draft --> vim_friendly
    vim_friendly --> copyable
    gtd --> commit_message
    gtd --> copyable
    pr_cache --> pr_cache_script
```

讀圖說明：

- **實線** = 引用 / 載入（command、agent 或 skill 的文件指向某 skill）
- **虛線** = 觸發關係（🎀 Anon / 🟡 Soyo 的 `## Memory propose` 輸出觸發 orchestrator
  的 confirm flow；`strict-review` 在 Airflow review 時去讀案例檔；流程末端觸發
  🟣 Taki 驗證）
- **🟣 Taki** 由 teammate-flow / `/maigo:review` / failure-handling 觸發驗證，
  依情境載入 maigo-self-check，並與其餘四位共用 role-handoffs reference。
  角色本體與驗證輸出格式仍在 [`agents/Taki.md`](https://github.com/Lee-W/maigo/blob/main/agents/Taki.md)。

## skill 檔案規格

```yaml
---
name: <skill-name>           # 必填，需與目錄名一致
description: This skill should be used when ...    # 必填
---

# <Title>

## Overview / 為什麼這個 skill 存在
...

## 主要內容
...
```

`description` 欄位很重要——Claude 在判斷該不該拉某個 skill 進來時讀的就是這欄。
寫成 `This skill should be used when ...` 模式比較容易被正確匹配。

## Language layer

語言層 skill 命名為 `<lang>-aware`。repo-aware skill（`airflow-aware`、`commitizen-aware`）只放**該 repo 專屬**的規則；
換到另一個同語言 repo 仍然成立的慣例，屬於**語言層** skill。目前只有
[`python-aware`](../skills/python-aware.md)。

- **命名**：`<lang>-aware`（例：`python-aware`）。與 repo-aware 同為知識層，不是 review checklist。
- **優先序**：repo 自己的 `AGENTS.md` / `CLAUDE.md` > repo-aware skill > 語言層。
  repo-aware 若要推翻語言層的預設，必須寫成明示的 override（例：`Airflow override: …`），
  沉默代表語言層預設成立。
- **依賴方向**：單向——repo-aware → 語言層；`strict-review` 在 diff 含該語言時條件式讀取語言層
  （見 `strict-review/SKILL.md` 的 Language layer composition 段）。語言層不得反過來引用 repo-aware。
- **載入方式**：不改 hook。repo-aware skill 在開頭用組合宣告寫明「先讀 `<lang>-aware`」；
  語言層自己的 `description` 也允許 model 在該語言的任何工作中自行觸發。
- **何時才建新的語言層**：已經有一批實際素材（來自 crystallize 的畢業條目或從 repo-aware 搬出的通用規則）。
  不建沒有素材的空殼——其他語言目前沒有語言層，這一節就是擴充點。
- **新增 repo-aware skill 時**：若該 repo 的語言已有語言層，開頭要宣告組合並寫明優先序，
  內文只列 repo 專屬規則；畢業新慣例時的落點判斷見
  [`skill-graduation.md`](https://github.com/Lee-W/maigo/blob/main/skills/maigo-self-check/references/skill-graduation.md)。

## Memory-triggered skill 載入

skill 也可以被 memory entry 觸發載入——不需要在 agent prompt 裡直接引用。

機制：`type: project` 的 entry 可在 frontmatter 加 `triggers: [<skill-name>]` 欄位。
Soyo 在跨專案記憶 v1.1 之後支援此機制：載入 project entry 時，
對每個 triggered skill name 嘗試讀 `skills/<name>/SKILL.md`，
存在就附加為 base 9 項 checklist 之後的 item 10+；
不存在 → log「triggered skill `<name>` 找不到，忽略」，不 crash。

**注意**：只有 `type: project` 的 entry 適用 `triggers`——
`user` / `feedback` / `reference` type 的 triggers 欄位會被無聲忽略。

詳見 [`memory.md` frontmatter schema](memory.md#entry-frontmatter-schema) 與
[`strict-review/SKILL.md` Domain skill composition 段](../skills/strict-review.md#domain-skill-composition)。

## Progressive disclosure：`references/` 子目錄

skill 是**目錄**不是單檔。SKILL.md 本體在 skill 觸發時整份進 context；
目錄下的其他檔案（慣例：`references/<topic>.md`）**只在被 Read 時才付 token**。

- 展開內容多、又非每次觸發都需要（review-only checks、案例敘事、罕見情境診斷）
  → 放 `references/`，SKILL.md 本體留摘要 + 「何時去讀」的指示
- SKILL.md 本體超過 ~150 行 → 預設考慮拆 references/
- references 檔不進 docs nav、不需要 shim（agent-facing，不是 docs page）；
  SKILL.md 指向它時用 inline code 路徑（如 `references/review-checks.md`），
  **不要用 markdown link**——include-markdown 的 rewrite 會把它指到不存在的 docs 路徑，
  炸 `mkdocs build --strict`
- 範例：[`skills/airflow-aware/references/review-checks.md`](https://github.com/Lee-W/maigo/blob/main/skills/airflow-aware/references/review-checks.md)

## Add New Skill Checklist

1. `mkdir skills/<new-name>/` + 寫 `skills/<new-name>/SKILL.md`
   （frontmatter `name` 必須等於目錄名，內文要有 `<!-- mkdocs-include-start -->` 標記；
   展開內容多的部分依上節拆 `references/`）
2. `docs/skills/<new-name>.md` — 寫 include-markdown shim（單行 include 指令，
   `start="<!-- mkdocs-include-start -->"`）。直接複製
   [`docs/skills/strict-review.md`](https://github.com/Lee-W/maigo/blob/main/docs/skills/strict-review.md)
   換掉路徑即可
3. `mkdocs.yml` 的 `Skills (source):` 段加一條 `- <new-name>: skills/<new-name>.md`
4. 這份 catalog 表加一列（Owner / Consumers / 摘要）
5. 在 owner agent 的 prompt 加引用：「process 依 `skills/<new-name>/SKILL.md`」
6. 執行 [Maigo self-check](../skills/maigo-self-check.md) 的兩條驗證指令。

第 1–4 步漏掉任何一條 → `check_skills_docs_alignment` 會擋下。

另外：上方「Skill 相依圖」的 mermaid 要同步加節點與相依邊——
漏掉 skill 節點時 `check_skills_graph` 會擋下。
