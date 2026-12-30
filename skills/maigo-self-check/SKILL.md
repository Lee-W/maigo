---
name: maigo-self-check
description: This skill should be used when a maigo diff touches agents/, commands/, skills/ (including SKILL.md and references/), mkdocs.yml, or docs/ — in those cases validate_plugin + mkdocs --strict are the verification standard, not just pytest.
---

<!-- mkdocs-include-start -->

# Maigo Self-Check

**Owner**: Taki (Verifier)
**Consumers**: `/maigo:go`, `/maigo:quick`, `/maigo:team`, `/maigo:crystallize`

## 觸發條件

diff 動到以下任一路徑時啟用本 skill：

- `agents/`
- `commands/`
- `skills/`（含 `SKILL.md` 與 `references/` 子目錄）
- `mkdocs.yml`
- `docs/`

純動 Python source（`hooks/`、`scripts/`、`tests/`）→ 只跑 pytest，不觸發本 skill。
兩者都動（如同時改 `scripts/` 與 `docs/`）→ pytest + 本 skill 兩條都跑。

## 驗證指令

```
uv run python scripts/validate_plugin.py
uv run --group docs mkdocs build --strict
```

**為什麼都用專案環境**：

- `uv run python scripts/validate_plugin.py` — validator 使用專案宣告的 Python
  版本；不受 host 上較舊的系統 `python3` 影響。
- `--group docs` — mkdocs 是 venv 工具（在 `pyproject.toml` 的
  docs dependency 裡）。

## 這兩條抓的是 pytest 抓不到的東西

| 問題類型 | 被哪條抓到 |
|---------|-----------|
| include shim 缺失（`docs/skills/<name>.md` 沒建） | `validate_plugin.py` |
| frontmatter `name` 對不上目錄名 | `validate_plugin.py` |
| skill catalog（`docs/reference/skills.md`）漏列 | `validate_plugin.py` |
| mermaid 相依圖缺 skill 節點 | `validate_plugin.py` |
| 相對 link 在 include-markdown rewrite 後炸 strict-mode | `mkdocs build --strict` |
| docs nav 指到不存在的 page | `mkdocs build --strict` |
| command 檔缺「掛名」角色台詞（引號旁邊沒有角色 emoji / 名字） | `validate_plugin.py` |
| `CLAUDE.md` 沒以 `@AGENTS.md` 開頭，或重寫了 `AGENTS.md` 已有的段落 | `validate_plugin.py` |

pytest 測的是 Python 行為；上述問題都在 plugin 結構層——pytest 對它們是盲的。

新增 / 改 `commands/*.md` 時，至少保留一段**掛名**角色台詞（MyGO!!!!! 濃度慣例）——單純
「有「」引號」不算數，旁邊要看得到角色 emoji / 名字（或是 `> 「...」` blockquote 標題引言），
不能只是 UI/error 訊息引號。機器兜底由 `validate_plugin.py` 的
`check_command_persona_quotes` 檢查，不必自己記著掃。

## 人設驅動的 plugin：角色要完整，不因暫時沒有工作就少一位

以人物群人設為核心的 plugin（MyGO!!!!! 的 maigo、Ave Mujica 的 mujica 這類），人設完整性與沉浸感本身就是賣點，少一位團員就破壞主題敘事。建立或調整這類 plugin 時：

- 人設群裡的**每個角色**都要有自己的 `agents/` 檔，即使目前這一版沒分配工作給她。
- 暫未啟用的角色，檔案仍要寫完整人設（背景、誓言、定位），並明確標註「目前版本未啟用」與可能的未來用途，不要留空殼。
- README 與設計文件的角色表要**列全員**，不只列已啟用的子集。

這條管的是自己世界觀內部不缺角；與「不讓別的世界觀混進來」的世界觀封閉原則互補。

## 改 `references/*.md` 時：跟 SKILL.md 摘要同步

幫某個 skill 的 `references/*.md` 加新內容時，兩件事一起做，缺一都算沒改完：

1. **改之前**先看該 reference 檔開頭宣告的範圍（例如「Read this file when ...」）是否覆蓋新主題。
   題材對不上就不要硬塞——擴大宣告範圍，或改放進更貼切的位置（往往是 SKILL.md 本體裡已經在談同主題的段落）。
2. **改之後**同步 SKILL.md 本體對這份 reference 檔案的摘要（列出的條數、bullet 清單）——SKILL.md
   是永遠會被載入的主體，reference 檔是 on-demand；摘要沒同步，新內容等於沒人看得到。

**為什麼**：`/maigo:crystallize` 一次批次畢業多筆記憶時踩過兩次——`references/*.md` 加了新內容，
但 SKILL.md 本體的條數摘要（如「Three cross-cutting patterns」）沒跟著改成新的數字。這條檢查
不限 crystallize；`/maigo:quick`、`/maigo:go` 只要動到 `skills/` 都算。

**新開獨立檔案前**先問「誰會單獨 Read 這個檔？」——答不出具體消費者就併成既有檔的一節；判準與例子見 `references/skill-graduation.md`「新開檔案前」。

## repo 內容不具名

寫進 maigo repo 的內容（skill、reference、command、agent、docs、測試 fixture、commit message、plan 的證據段）
**不以人名或 GitHub login 指稱特定 reviewer 或作者**，改用不具名描述（例如「同領域 maintainer 的 PR」）；
PR 編號可以留。

交辦 🎀 愛音、🩵 燈時，把「不具名」寫成硬約束；審查與驗證時另外掃一次新增的行（人名、login、`@` 開頭的帳號），
不只靠實作者自查。

## maigo repo 直接在本機 main 上做

在 maigo 自己的 repo 動工，預設直接在本機 `main` 上做，不另開 worktree。開工前若有未合入的 branch 或未 commit 的改動與任務重疊，先全部收進 main（未 commit 的 commit 掉，branch rebase 到 main 後快轉；平行 session 進行中的改動不在內，只收自己的，依 [`git-workflow`](https://github.com/Lee-W/maigo/blob/main/skills/git-workflow/SKILL.md) 的「Stage explicit files, never `git add -A`」），再從乾淨的 main 開工；不疊在 pending branch 上。規劃時遇到「改動或升版與 pending branch 重疊」的待決事項，預設值是「先收進 main」。

- 只限 maigo 這個 repo；要開 PR 的 repo 照舊走 worktree／branch。
- 「進 main」指本機 main，push 仍由使用者做。
- 收尾不產 PR 草稿：`/maigo:go`、`/maigo:team` 的 [`teammate-flow`](https://github.com/Lee-W/maigo/blob/main/skills/teammate-flow/SKILL.md)「Commit message draft + 落地」在尚無 PR 時會產 PR title 與 description 草稿，這個 repo 的變更不開 PR，整步略過，並在 run summary 的「沒處理的」寫一行原因。本次 diff 改變使用者看得見的輸出時，「可見變更的截圖」一步的前後對照只寫進 run summary 的驗證段，不另外準備貼進 PR 的版本。
- 例外（會寫狀態的 script 拆成多顆 commit 時，在 worktree 做完再快轉）見 repo 根目錄 [`AGENTS.md`](https://github.com/Lee-W/maigo/blob/main/AGENTS.md) 的 Verification quirks。

## 兩條都必須綠才算完成

任何一條紅 → 驗證未通過，不算 Taki PASS。回報實際錯誤，不跳過、不假裝綠。
