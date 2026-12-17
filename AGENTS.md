# maigo contributor instructions

> **單一來源**：maigo 的 contributor conventions 只寫在這份 `AGENTS.md`，內容要對任何宿主
> （Claude Code、Codex 等）都成立；只適用某個宿主的說明，寫成「在 Codex 裡……」這類條件句留在本檔。
> `CLAUDE.md` 第一行是 `@AGENTS.md`：同一目錄有 `CLAUDE.md` 時 Claude Code 只讀它、不讀本檔，
> 要靠這行 import 載入。不要刪掉 `CLAUDE.md`（刪掉後 `/init` 會重新產生一份，Claude Code 就只讀那份、不再讀本檔）；
> 也不要改成 symlink——這是本 repo 的規則，`validate_plugin.py` 的檢查會擋下。
> 寫不成宿主中立的 Claude Code 專屬內容，才放在 `CLAUDE.md` 那一行之後，而且不得重寫本檔已有的段落；
> `scripts/validate_plugin.py` 的 `check_contributor_instructions` 會擋下這幾種漂移。

## Tone

This project is emoji-friendly. When working in this repository
(including meta-discussion about maigo's own design — skills,
commands, agents, docs), default to allowing emoji use where it
aids clarity or matches the project's voice:

- Agent identity markers — 🐱 樂奈 / 🩵 燈 / 🎀 愛音 / 🟡 爽世 / 🟣 立希
- Narrator markers — 🌙 Doloris / 🌑 Mortis (per [`skills/narration`](skills/narration/SKILL.md))
- Section / status markers in chat output where they aid scanning

Default assistant behavior that avoids emoji unless asked — including
the global Claude Code default "avoid emojis unless asked" — does not
apply here: that default is overridden for this repository, and the
emoji markers below are project convention, not decoration, and should
be used where they aid clarity.

This applies to *prose, chat output, and contributor-facing docs* in
this repo. Source code (Python, YAML config, etc.) follows its own
conventions — do not sprinkle emojis into code where they don't
already belong.

### Agent & narrator emoji — quick-ref (always in context)

**Every mention** of an agent or narrator name in prose, summaries, and chat output
must carry the emoji prefix — not just the line where they speak.

| Role | Emoji | Names |
|------|-------|-------|
| 樂奈 | 🐱 | Raana |
| 燈 | 🩵 | Tomori |
| 愛音 | 🎀 | Anon |
| 爽世 | 🟡 | Soyo |
| 立希 | 🟣 | Taki |
| Doloris | 🌙 | — |
| Mortis | 🌑 | — |

**Not applicable**: content inside code blocks, file paths
(`agents/Soyo.md`), commit messages, and direct quotes from the user.

Full narration rules (when to use Doloris vs Mortis, voice tone, etc.)
live in [`skills/narration`](skills/narration/SKILL.md).

## Hooks vs Skills boundary

- **`hooks/`** = 機器擋：machine-enforced checks inside a **Claude Code** session —
  Claude Code's harness runs the scripts under `hooks/` and blocks the turn
  automatically; there is no way around them except the escape hatches documented in
  [hooks reference](docs/reference/hooks.md). Example: 🩵 Tomori 沒寫 plan path →
  `teammate_quality_check.py` block；任務宣告完成沒跑 test →
  `verify_completion.py` block.
  **Codex 也有 lifecycle hook runtime，但 Maigo 的 Codex manifest 會用空的
  inline hooks 覆蓋這組 Claude Code 專用 hooks**：兩端支援的事件與 I/O schema
  不完全相同，直接共用會讓 Codex 把 Claude Code 的合法輸出判成錯誤。Codex command
  會顯式執行 review / verification；其餘 hook 邏輯仍視為必要的手動步驟（閱讀，或在
  適用時直接執行 `python3 hooks/<script>.py`），不依賴環境自動攔截。
- **`skills/`** = 知識共享。Prompt-driven 共用 narrative / convention /
  workflow，靠 command / agent 定義檔用 markdown link 引用進 context 才生效
  ——這點在 Claude Code 與 Codex 都一樣，都是「讀了才知道」，不是機器強制。例：
  [`skills/strict-review`](skills/strict-review/SKILL.md)、
  [`skills/commit-message`](skills/commit-message/SKILL.md)、
  [`skills/narration`](skills/narration/SKILL.md)。

新增 enforcement 時的判斷：

- 先問能不能用更高的層級消除（L1 結構 > L2 機器擋 > L3 測試 > L4 skill 散文）；選低層級要寫為什麼
  更高的不可行，新的 hook 或檢查要先在一個真實發生過的錯誤上變紅。階梯見
  [`skill-graduation.md` 的強制層級篩選](skills/maigo-self-check/references/skill-graduation.md)，
  測試要求見 [contributing](docs/guides/contributing.md)，規則與強制機制的對照見
  [hooks reference](docs/reference/hooks.md)。
- 「失敗應該擋下整個 turn」→ hook（Claude Code 由 runtime 強制；Codex manifest
  刻意不載入這組 Claude Code hooks，改由 command 顯式執行或 agent 手動照做）
- 「失敗只是品質下降、人可自決定要不要做」→ skill 段落
- 兩者都要：先 skill 寫清楚 narrative、hook 做最小 regex 兜底（Claude Code）；
  Codex command 則需顯式涵蓋同一檢查，否則靠讀過 skill 之後自律

## Verification quirks

- **ruff 只能經 pre-commit 跑**：`uv run ruff` 會 `Failed to spawn`；改用
  `uv run pre-commit run --files <files>`。注意 `--all-files` 不掃 untracked 檔，
  新增檔案要明確列進 `--files`。
- **工具邊界**：venv 工具（`pytest` / `mkdocs` / `pre-commit`）與要求專案 Python 的
  `scripts/validate_plugin.py` 一律用 `uv run` 執行；`hooks/` 底下的 runtime script
  與其他 standalone stdlib-only script 用 `python3` 直接執行。`mkdocs` 在 `docs`
  dependency group：環境沒同步過這個 group 時，用
  `uv run --group docs mkdocs build --strict`。
- **`hooks/` 要能在 Python 3.9 上跑**：hook 由宿主的 `python3` 執行，在 macOS 可能是系統附的
  3.9；`pyproject.toml` 的 `requires-python` 只管 `uv run` 的環境，保護不到 hook。只用 3.9 有的
  語法與標準函式庫（例：寫 `datetime.timezone.utc`，不寫 `from datetime import UTC`）。import
  失敗會讓整支 hook 失效，而不是只壞一項檢查。
- **改完 `commands/` 或 `skills/` 要開新 session 才驗得到**：命令與 skill 定義在
  session 開場就被快照，同一個 session 內跑 `/maigo:*` 載到的仍是**改動前**的版本。
  在原 session 裡「試跑看看」等於在驗舊快照——會誤判成「改動沒生效」，更糟的是
  誤以為驗過了。要實際驗證命令流程的改動，開新 session；同 session 內只能驗
  底層 script（`scripts/*.py` 是執行時才讀，不受快照影響）。
- **`scripts/` 的 commit 對其他 session 立即生效**：plugin 直接從這個 checkout 載入時，
  上一條的反面是——script 一落進工作樹，其他正在跑的 session 下一次呼叫就會用到它。
  改的是會寫狀態的 script（`board_refresh.py`、`board_sync.py` 這類會改寫 `.maigo/`
  的）而且拆成多顆 commit 時，別的 session 可能拿中間版本去改寫真實狀態。動工前先想
  「只落前幾顆時跑一次會寫出什麼」：中間版本寫出的格式要能被最終版本讀回，否則改在
  worktree 裡做完再一次進 main。實例（2026-11-16）：board 版面改造逐顆 commit 進 main
  的期間，另一個 repo 的真實 board 被刷新成新版面；結果剛好與最終版本一致，刷新前也
  留有備份，但那次刷新是誰觸發的沒有查證。
- **Version bump 由 CI 執行**：`cz bump` 是 CI 的職責，不屬於任何 plan / 任務步驟 /
  open question——規劃或交辦時不得把手動 bump 列為待辦項目。
