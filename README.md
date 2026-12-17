# Maigo（迷子）

[![CI](https://github.com/Lee-W/maigo/actions/workflows/ci.yml/badge.svg)](https://github.com/Lee-W/maigo/actions/workflows/ci.yml)

Docs: https://lee-w.github.io/maigo/

> 「迷子になっても」——即使成為迷子也沒關係。
>
> ——『BanG Dream! It's MyGO!!!!!』

Maigo 是一套以 **MyGO!!!!!** 五位團員為人設的多 agent 通用開發工作流（Claude Code / Codex plugin）。

工程師日常都是迷子——debug 卡關、refactor 找不到入口、PR 不知道該怎麼拆。
Maigo 把五位團員的性格特質映射到開發角色，讓你即使迷失也能被帶回正軌。

## 角色映射

| 團員 | 性格 | 開發角色 | 主要負責 |
|------|------|---------|---------|
| **要 樂奈** Raana | 神祕、看似放空但觀察力極強 | Explorer | 探索 codebase、找線索 |
| **高松 燈** Tomori | 詩人、把混亂結構化成 narrative | Planner | 設計策略、寫實作計畫 |
| **千早 愛音** Anon | 活潑推動者、不放棄 | Implementer | 寫 code、實作 feature |
| **長崎 爽世** Soyo | 完美主義、執念細節 | Reviewer | Code review、稽核 |
| **椎名 立希** Taki | 毒舌、直接、行動派 | Verifier | 跑 test、驗證結果 |

串起這五人、在開場與收場框住整場的 orchestrator，由兩位**旁白**擔任 —— 🌙 **Doloris** 與 🌑 **Mortis**。他們是 MyGO!!!!! 續作《Ave Mujica》的角色，以旁白身份站在故事外講述這場演出，本身不下場做事。

## 設計哲學

- **實用 > 玩梗**：角色化是為了好用、好記、好溝通；不為了梗犧牲效果
- **通用化**：不綁特定技術領域、不綁特定語言
- **Reviewer 真的會擋**：Maigo 的核心特點是 Soyo 預設 BLOCKED、要 evidence 才放行；多層防禦（agent prompt + skill + hook validator）避免被偷雞跳過

## Prerequisites

| 需要 | 版本 | 用途 |
|------|------|------|
| Claude Code CLI 或 Codex CLI | latest | Plugin host |
| Python 3 | 3.13+ | hooks + 驗證 script |
| `git` | any | review 本地 branch |
| `gh` CLI | 任意 | 選用——review GitHub PR URL 時 |
| `pre-commit` | 任意 | 選用——只在貢獻 Maigo 本身時需要 |

Maigo 直接呼叫宿主 PATH 上的 `python3`。啟動宿主前，請用 `python3 --version` 確認版本至少為 3.13。
若 macOS 選到舊版系統 Python，請將新版 Python 的執行檔目錄移到 PATH 前面，再重新啟動宿主。

## 安裝

```bash
cd /path/to/your/project
claude --plugin-dir /path/to/maigo
```

進 Claude Code 後輸入 `/` 應該能看到 `/maigo:go`、`/maigo:team`、`/maigo:review`、`/maigo:board`。

### 持久化載入

快速試完想長期用，可透過 marketplace 持久化載入：

在 Claude Code 內：

```
/plugin marketplace add Lee-W/maigo
/plugin install maigo@maigo
```

之後啟動 `claude` 就會自動載入，不必再帶 `--plugin-dir`。

更新、停用、移除：

```
/plugin marketplace update maigo
/plugin disable maigo@maigo
/plugin uninstall maigo@maigo
```

### Codex

```bash
codex plugin marketplace add Lee-W/maigo
codex plugin add maigo@maigo
```

Codex 目前不會把 Claude Code 的 `commands/` 轉成原生 slash command。安裝後請使用
`maigo:go <task>`、`maigo:review <source>`、`maigo:retro` 這類不以 `/` 開頭的 pseudo-command；
Maigo 的 `command-router` skill 會載入對應 `commands/*.md` 作為唯一行為來源。

Codex session 有提供多 agent 工具時，Maigo 會依 command 進行分工；若當前 surface 沒有提供，
則由主 agent 依相同角色順序執行並明說 fallback。重新開啟 session 後才會載入新安裝的 skills。

更新 Maigo 後也要重新開啟既有 Codex session，讓 skills 與 hook path 重新載入。若 Stop hook
錯誤仍指向已移除的舊版 cache 路徑（例如 `.../maigo/<old-version>/hooks/...`），代表該 session
仍持有更新前的 plugin root；關閉該 session 後重新開啟，不要把舊版 cache symlink 當成正式修法。

## 命令快覽

日常 90% 用這三個：

```bash
/maigo:go <task>          # 5 人順序：探索 → 計畫 → 實作 → review → 驗證
/maigo:team <task>        # 宿主可並行時同時 review + test；否則順序執行
/maigo:review <pr|branch> # Anon 不上場；review 既有變更
/maigo:board              # 跨 session 看現在球在誰手上
```

完整 16 個命令（含 `/maigo:quick`、`/maigo:board`、`/maigo:remember`、`/maigo:memory`、`/maigo:retro`、`/maigo:crystallize`、`/maigo:describe-pr`、`/maigo:address-comments`、`/maigo:triage-issue`、`/maigo:take-issue`、`/maigo:doctor`、`/maigo:repo-audit`、`/maigo:tidy`）詳見 [Commands reference](https://github.com/Lee-W/maigo/blob/main/docs/reference/commands.md)。

## Hook 自動行為（Claude Code）

只要 plugin 載入就生效，使用者不用設定：

- **PostToolUse** — 本機記錄 foreground subagent 回傳的 token usage metadata；不估算、不額外呼叫模型
- **SubagentStop** — agent 輸出不符規格（如 🟡 Soyo 沒下 verdict、🟣 Taki 沒貼 exit code）就 block
- **Stop** — 任務宣告完成前自動偵測專案類型跑 test，並在成功訊息附上本 session 的一行 token 摘要

→ 完整擋下條件、設定檔（`.claude/skip-test-verification` 等）：[docs/reference/hooks.md](docs/reference/hooks.md)

Codex manifest 不會安裝這些 Claude Code lifecycle hooks；`command-router` 會要求明確跑完
command 裡的 review 與 verification 步驟，但不宣稱 SubagentStop / Stop hook 已強制擋下。

## 產出檔案

計畫與 rubric 寫在 repo root 的 `.maigo/`，它預設是指向本機集中 root 的 symlink，實體在
`~/.local/share/maigo/state/<owner>/<repo>/`，同一 repo 的所有 worktree 共用，跨 session 留存。
Artefact 在本機保留直到手動清除。SessionStart hook（`repo_detect`）會在
偵測到 git repo 時，把 `.maigo`（不帶斜線，因為 symlink 不被 `.maigo/` 規則匹配）寫進該 repo 的
`.git/info/exclude`（不是被追蹤的 `.gitignore`），所以不會污染 host repo、也不會被
commit 進去；若你已用 global excludesfile 或 repo `.gitignore` 忽略 `.maigo`，則 hook
視為已忽略、不再重複寫入。
詳見 [`.maigo/` 集中儲存](docs/reference/state-storage.md)；跨機器同步見 [跨機器同步](docs/reference/state-sync.md)。

## 文件

- [Getting Started](docs/guides/getting-started.md) — 第一次裝 Maigo 的 5 分鐘入門
- [Commands reference](docs/reference/commands.md) — 每個命令的完整流程、合流邏輯、場景對照
- [Memory reference](docs/reference/memory.md) — 跨專案記憶層的 storage / schema / 讀寫
- [Hooks reference](docs/reference/hooks.md) — SessionStart / SubagentStop / Stop hook 完整行為與設定
- [State storage](docs/reference/state-storage.md) — `.maigo/` 集中儲存、repo identity、遷移既有目錄
- [State sync](docs/reference/state-sync.md) — 跨機器同步
- [Artifacts reference](docs/reference/artifacts.md) — `.maigo/` 內各類產物的型錄與生命週期
- [Skills reference](docs/reference/skills.md) — skill 機制與完整 catalog（`strict-review`、`teammate-flow`、`commit-message`、`doc-link-convention`、`copyable-deliverable`、`failure-handling` 等）
- [Agents reference](docs/reference/agents.md) — 角色模型 profile、單一模型用法與 Claude Code 隨附預設
- [Contributing](docs/guides/contributing.md) — 修 Maigo 本身的設定、原則、validator
- [Model Evaluation](docs/guides/model-evaluation.md) — 隔離案例、實際工具證據與模型工作流評測
- [CHANGELOG](CHANGELOG.md) — 版本歷史

## Acknowledgments

Maigo 的整體結構**大幅受到 [agent-flow](https://github.com/josix/agent-flow) 啟發**——
multi-agent 分工、Claude Code plugin packaging、TeammateIdle / Stop hook 模式、
agent / command / skill / hook 四層分離，這些概念都來自 agent-flow。

Maigo 在這個基礎上做了三件事：
- 把 agent 換成 MyGO!!!!! 五位團員的人設
- 把焦點窄化到「reviewer 真的會擋」的 `strict-review` 流程
- 簡化掉暫時用不到的元件（Graphify、personal-kb、`/analyze`、`/explain` 等）

如果你需要更完整的工程級 multi-agent orchestration（含知識圖譜整合），
直接用 agent-flow 會更合適。

## License

MIT
