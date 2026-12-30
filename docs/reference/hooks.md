# Hooks Reference

Maigo 的 Claude Code plugin 在 `hooks/hooks.json` 註冊 7 支 hook script（`token_usage.py` 同時掛在 PostToolUse 與 SubagentStop，共 8 個掛載點）。
只要 Claude Code plugin 載入就自動生效，使用者不用設定。

Codex manifest 會用空的 inline hooks 覆蓋這組 Claude Code lifecycle hooks；
Codex command 仍會顯式執行 review / verification，不共用兩端不同的 hook I/O schema。

## 規則與強制機制對照

每條由機器強制的規則，在這裡對應到負責強制它的 hook、檢查或 script。寫在 skill 裡的散文
只有被讀到才生效；列在這張表上的規則，違反時會被擋下，或根本做不出來。層級的定義
（L1 結構、L2 機器擋、L3 測試、L4 skill 散文）見
[crystallize 的強制層級篩選](https://github.com/Lee-W/maigo/blob/main/skills/maigo-self-check/references/skill-graduation.md)。

| 規則 | 強制機制 | 層級 | 何時生效 |
|------|---------|------|---------|
| 進入已知 repo 時載入對應的 repo-aware skill；`.maigo` 接到集中儲存並被 git 忽略 | `hooks/repo_detect.py` | L1 結構（自動載入與設定，不擋） | SessionStart |
| 交辦 prompt 的驗收條件不得把字面 grep 的命中數當成性質證明 | `hooks/delegation_criteria_check.py` | L2 hook | PreToolUse（Agent） |
| commit 不加 `Co-Authored-By:` trailer（散文出處：[commit-message](https://github.com/Lee-W/maigo/blob/main/skills/commit-message/SKILL.md) 的 Trailers 段） | `hooks/commit_trailer_check.py` | L2 hook | PreToolUse（Bash） |
| `.maigo/` 產物不寫舊固定檔名，也不寫分目錄之前的扁平檔名 | `hooks/legacy_artifact_path_check.py` | L2 hook | PreToolUse（Write／Edit） |
| `.maigo/` 產物路徑由 script 決定，agent 不自己組 | `scripts/artifact_path.py` | L1 結構 | 各 command 寫產物前呼叫 |
| 變異驗證不在共用工作樹做 | `scripts/mutation_worktree.py` | L1 結構 | 🎀 愛音做 mutation 前呼叫 |
| 五位角色的輸出符合最低規格（見下方「各角色擋的條件」）；🩵 Tomori 的 plan 驗收條件與 `delegation_criteria_check.py` 同一判準 | `hooks/teammate_quality_check.py` | L2 hook | SubagentStop |
| 宣告完成前，測試沒有新的失敗 | `hooks/verify_completion.py` | L2 hook | Stop |
| （不強制規則）記錄 subagent 的 token 用量，供 Stop 摘要與 `scripts/token_usage_summary.py` 使用 | `hooks/token_usage.py` | 觀測 | PostToolUse（Agent）、SubagentStop |
| agent／command／skill 的 frontmatter 欄位齊全，name 對應檔名或目錄名 | `scripts/validate_frontmatter.py` | L2 檢查 | pre-commit |
| 共同的 contributor 規則只寫在 `AGENTS.md`；`CLAUDE.md` 第一個非空行是 `@AGENTS.md`，不重寫 `AGENTS.md` 已有的段落 | `scripts/validate_plugin.py` 的 `check_contributor_instructions` | L2 檢查 | 手動／CI |
| agents／commands／skills 之間的連結用絕對 GitHub URL | `scripts/validate_plugin.py` 的 `check_doc_link_convention` | L2 檢查 | 手動／CI |
| 新 skill 同步 docs shim、`mkdocs.yml`、catalog 與相依圖 | `scripts/validate_plugin.py` 的 `check_skills_docs_alignment`、`check_skills_graph` | L2 檢查 | 手動／CI |
| hooks.json 註冊的每支 script 都在本表，開頭的數量一致 | `scripts/validate_plugin.py` 的 `check_hooks_reference_coverage` | L2 檢查 | 手動／CI |

新增 hook 時在這張表加一列，`check_hooks_reference_coverage` 會擋下漏列的 hook script 與不一致的數量（非 hook 的列靠人工維護）；只做觀測或載入、不強制規則的 hook 也要列，層級寫「觀測」或
「L1 結構」。新 hook 或檢查的測試要求見
[Contributing](../guides/contributing.md) 的「新增 hook 或檢查：先在真實錯誤上變紅」。

## SessionStart — `hooks/repo_detect.py`

session 開啟時觸發。偵測目前 repo 是否命中已知 project，若命中就 emit
systemMessage 要求 agent 載入對應的 project-aware skill；未命中則 silent
approve。讓 contributor 進到熟悉的 codebase 時，自動拿到該 repo 的慣例知識
（命名、測試模式、PR 規範等），不用使用者手動引用。

### 偵測流程

1. 讀 stdin JSON 取 `cwd`（缺欄位 → fallback `os.getcwd()`）
2. **把 `.maigo` 接到集中儲存**（`ensure_maigo_linked`，見下）
3. **確保 `.maigo` 被 git 忽略**（`ensure_maigo_ignored`，見下）
4. **記下目前 HEAD**（`_session_head.record`，見下）
5. 對 `REPO_RULES` 內每個 rule，依序跑其 `detectors`
6. **任一** detector 命中即視為 rule 命中（OR 邏輯）
7. 命中 → emit `approve` + systemMessage（要求載入 `skills/<skill>/SKILL.md`）
8. 全部未命中 → emit `approve` + 空 systemMessage（silent）

### 目前 registry

| Project | Skill | Detector 條件 |
|---------|-------|--------------|
| `apache-airflow` | `airflow-aware` | git remote 含 `apache/airflow`，**或** `airflow/__init__.py` 存在且 `airflow/models/dag.py` / `airflow/dag.py` 至少有一個 |
| `commitizen-tools-commitizen` | `commitizen-aware` | git remote 含 `commitizen-tools/commitizen`，**或** `commitizen/__init__.py` 存在且 `commitizen/cli.py` / `commitizen/commands/__init__.py` / `commitizen/bump.py` 至少有一個 |

### `ensure_maigo_linked`

不分 project，每次 SessionStart 都跑（在 `ensure_maigo_ignored` 之前）。呼叫
`scripts/maigo_state.py` 的 `ensure_link`：`<repo root>/.maigo` 不存在時，建成指向
本機集中 root（`$MAIGO_STATE_HOME`，預設 `~/.local/share/maigo/state/<owner>/<repo>/`）
的 symlink，同一個 repo 的所有 worktree 因此共用一份 `.maigo/`。細節（identity 規則、
遷移既有目錄）見 [`.maigo/` 集中儲存](state-storage.md)。

特性：

- **不碰既有資料**：`.maigo` 已是真目錄、指向別處的 symlink 或一般檔案 → 原樣保留，
  要把真目錄併進去用 `scripts/maigo_state.py migrate`（預設 dry-run）。
- **冪等**：已是正確 symlink → 不動。
- **fail-open**：非 git repo、無法 import `maigo_state`、或任何例外 → 靜默略過。

### `ensure_maigo_ignored`

不分 project，每次 SessionStart 都跑（在 rule 偵測之前）。maigo 的所有 command
（go / quick / team / review / address-comments）都把 plan（`pr/<id>/plan.md` /
`issue/<id>/plan.md` / `topic/<slug>/plan.md`）、review rubric、review 報告（`review/<id>/review.md` 或 `pr/<id>/review.md`）、
pr-comments、retry log 等 artefact 寫進 repo root 的 `.maigo/`（該路徑是指向集中 root 的 symlink，見上節
`ensure_maigo_linked`），這些絕不該被 commit。

為了不動到 host repo 被追蹤的 `.gitignore`（例如 apache/airflow 的 `.gitignore`
是上游檔案），hook 改寫該 repo 的 `info/exclude`——路徑用
`git rev-parse --git-path info/exclude` 解析，所以在 linked worktree 下也會落到
共用 git dir、一次涵蓋所有 worktree。

特性：

- **規則是不帶斜線的 `.maigo`**：`.maigo` 是 symlink，git 把 symlink 當檔案，帶斜線的
  `.maigo/` 只匹配目錄、匹配不到它；不帶斜線的規則同時涵蓋真目錄與 symlink。
- **冪等**：`.maigo` 已被任何機制忽略（global excludesfile、被追蹤的
  `.gitignore`、或前次寫入的 exclude）→ 不重複寫；entry 已在 exclude 裡 → 跳過。
- **fail-open**：非 git repo、git 不存在、timeout 或任何 OS error → 靜默略過，
  不影響 session 啟動。

### Session-start HEAD 記錄

把「session 開始時的 HEAD SHA」寫進 `<repo root>/.maigo/_internal/log/session-head.json`（`{session_id: sha}`），
供 Stop hook 判斷這個 session 有沒有 commit 過東西。**必須在 rule loop 之前執行**——
命中 rule 會 emit 並結束 process。

- **為什麼需要**：Stop hook 原本只看 working tree 髒不髒。session 把工作 commit 掉之後
  tree 是乾淨的，於是驗證被跳過——而那正是最該驗的時刻（東西進了歷史卻沒跑過測試）
- **不會弄髒 tree**：檔案落在 `.maigo/`，已被上面的 `ensure_maigo_ignored` 排除
- **上限**：保留最近 200 個 session，超過丟最舊的（dict 插入序）
- **Fail-quiet**：非 git repo、repo 尚無任何 commit、缺 `session_id`、寫檔失敗 → 不記錄。
  Stop hook 查不到記錄時視為「不知道」，**不會**因此強制跑 test（見下）

### `claude_config_seeds`

Rule dict 的可選欄位。偵測命中時，hook 在 user project 的 `.claude/` 目錄 **write-once** 寫入指定檔案——若檔案已存在（使用者手動編輯過、或前次 session 已寫入）則跳過，永遠不覆寫。

```python
"claude_config_seeds": {
    "skip-test-verification": "...",   # key = 檔案名；value = 初始內容
}
```

目前只有 `apache-airflow` rule 使用此機制：偵測命中時自動寫 `.claude/skip-test-verification`，讓 Stop hook 跳過 `uv run pytest`。原因是 Airflow 的 test suite 必須跑在 Breeze container 或透過 `uv run --project <PROJECT> pytest <PATH>`；在 host 端直接跑會因 `jpype1` / cmake FindJava 失敗，且 hook 的 90s timeout 也不夠任何 Airflow subproject 的 test suite 跑完。詳見 [`skills/airflow-aware/SKILL.md`](https://github.com/Lee-W/maigo/blob/main/skills/airflow-aware/SKILL.md)。

如需停用自動跳過，**刪除** `.claude/skip-test-verification`，再視需要加 `.claude/test-command` 指向一個可在 host 跑的子集。注意優先序：Stop hook 與 `verify_task.py` 先讀 `skip-test-verification`，有非空原因就整個跳過——只加 `test-command` 而不刪 skip 檔，驗證仍然是 `skipped`（2026-10-29 apache/airflow 某 worktree 的實例：review-only 時期留下的 skip 檔讓後來的 address-comments 落地差點在未驗證狀態下 commit）。這個標記是 per-worktree、無期限的，worktree 從「只做 review」轉成「要落地 code」時要主動清掉。

### Detector 類型

| `type` | 參數 | 命中條件 |
|--------|------|---------|
| `git_remote` | `pattern: <substring>` | `git config --get remote.origin.url` 輸出含 `pattern` |
| `file_structure` | `all_of: [paths]` / `any_of: [paths]` | `all_of` 全部存在 **且**（若有 `any_of`）至少一個存在 |

### Fail-open 情況

- stdin JSON 解析失敗 → 視為空 dict，仍 fallback `os.getcwd()` 繼續跑
- 個別 detector 拋例外（`subprocess.TimeoutExpired` / `FileNotFoundError` / `OSError`）→ skip 該 detector，繼續下一個
- 個別 rule `match_rule` 拋例外 → skip 該 rule，繼續下一個
- 頂層 unhandled exception → stderr 印一行，emit 空 approve

### Timeout

5 秒上限（`hooks/hooks.json` 設定），單個 git subprocess 內部另設 3 秒上限
（`GIT_TIMEOUT_SEC`）。偵測都是本機檔案或 git config 讀取，毫秒級完成；5 秒
為保護性上限。

### Add New Project Entry

擴充偵測範圍走兩步：

1. **加 registry entry** — 編輯 `hooks/repo_detect.py` 的 `REPO_RULES` list，
   append 一個 dict：
   ```python
   {
       "name": "<project-name>",
       "skill": "<skill-name>",  # 對應 skills/<skill-name>/SKILL.md
       "detectors": [
           {"type": "git_remote", "pattern": "<org>/<repo>"},
           # 可選：加 file_structure detector 當備援
           {"type": "file_structure",
            "all_of": ["<sentinel-file>"],
            "any_of": ["<alt-file-1>", "<alt-file-2>"]},
       ],
   }
   ```
2. **建對應 skill** — 依 [skills.md 加新 skill 的 checklist](skills.md#add-new-skill-checklist) 建 `skills/<skill-name>/SKILL.md`。
   skill 內容定位為「knowledge layer」（contributor 慣例），參考 `skills/airflow-aware/SKILL.md` 結構：
   開頭寫 `**Loaded by**: repo-detect hook (SessionStart) when <project> is detected`，
   後接 When to apply / 命名 / 環境 / 測試 / PR 等子段。
   若該 repo 的語言已有語言層 skill（目前：`python-aware`），開頭要加組合宣告
   （先讀語言層；優先序 repo `AGENTS.md` > repo-aware > 語言層），內文只列 repo 專屬規則。
   分層慣例見 [skills.md 的 Language layer 段](skills.md#language-layer)。

完成後跑 `uv run python scripts/validate_plugin.py` 確認 skill cross-ref 通過
（validator 會抓 `repo_detect.py` 引用的 `skills/<name>/` 是否存在）。

## PreToolUse — `hooks/delegation_criteria_check.py`

只匹配 `Agent` 工具。交辦 subagent 之前掃 `tool_input.prompt`，
擋下把「字面 grep 的命中數」當成抽象性質證明的驗收條件。

擋的判準（同一行同時成立才算）：

| 條件 | 說明 |
|------|------|
| 是條列項或含驗收標記 | `- ` / `* ` / `1. ` / `- [ ]` 開頭，或該行出現「驗收」／`Acceptance:`／`Acceptance criteria`／`Verification:` |
| 出現 `grep` / `rg` / `ripgrep` | 掃描工具 |
| 出現歸零／計數斷言 | 為零 / 為 0 / 回 0 / = 0 / 應為 0 / 等於 0 / 必須等於 0 / 等於零 / `must be 0` / `equals 0` / 零命中 / 只准剩 / `no matches`；否定形式（不為、不得為、不應為、不會回、不回、不等號）不算歸零斷言 |
| **沒有**明確限縮到新增行 | 只有明確限縮才豁免：新增行 / `added lines` / 本次新增 / 加號開頭的行（`plus-prefixed`、`^+`）；裸 `git diff` 不豁免，因為 diff 輸出的減號行與加號行會混計 |
| **不是**在引用規則本身 | 含 不要 / 不得用 / 別用 / 禁止 / 避免 / 反例 的行不擋 |

出處是登記在案的教訓家族「字面 grep 當判準」（2026-07-25／07-31／08-11，累計 3 次）：
pattern 會命中正當內容（註解、對照表、fixture、詞彙表）或無關的共現字串，
判準回非預期值時錯的往往是判準而不是產物，而照字面「修好它」比原狀更糟。

同一組偵測邏輯（`hooks/_grep_criteria.py`）也被 SubagentStop 的
燈 (Tomori) 檢查重用，掃她剛寫進 `.maigo/pr/<id>/plan.md`（或 `issue/` / `topic/` 底下同名檔）的驗收條件。

### 放行為什麼不輸出 decision

PreToolUse 的 `approve` 等於跳過權限系統。這個 hook 沒有資格代替使用者做那個決定，
所以只在命中時 `block`，放行一律靜默 `exit 0`，不碰權限流程。

### Fail-open 情況

- input 不是有效 JSON、`tool_input` 不是 object、`prompt` 不是非空字串 → 靜默放行

### Timeout

5 秒上限。純 regex，毫秒級完成。

## PreToolUse — `hooks/legacy_artifact_path_check.py`

匹配 `Write` / `Edit` 兩種工具。擋下寫入 `.maigo/` 底下兩種舊形狀的產物：

1. **舊固定檔名**（`plan.md` / `summary.md` / `review-rubric.md` / `review.md` / `review-draft.md` /
   `triage-rubric.md` / `pr-comments.md` / `reply-draft.md` / `inline-comments.md` /
   `pr-update-draft.md`；
   即 `_KNOWN_KINDS` 每個 kind 的 `<kind>.md`）
2. **巢狀 kind 的分目錄前扁平檔**（`review-rubric-42.md` 這類，`kind` 是
   `nested_locations(kind)` 非空的 kind，**頂層 `plan-<id>[-<n>].md` 也在內**——
   plan 已改收進 `pr/` / `issue/` / `topic/`；`review-batch-state.md` /
   `review-board.md` 這兩個字面上像但不是的檔名先排除，不會被誤擋）

——跨 13 個實際安裝 maigo 的 repo 實測，散文說「一律呼叫
`scripts/artifact_path.py`」的採用率是 0%，這支 hook 改用程式碼擋。

反向判準：`kind` 清單動態組自 `from artifact_path import _KNOWN_KINDS`
（不重複列一份 kind 清單字面值），regex 錨定 `.maigo/` 目錄下——第一種
regex 要求 `<kind>.md`（stem 整個等於某個 kind）；第二種要求 `<kind>-<id>.md`
且 `kind` 屬於巢狀 kind（含 plan）——`.maigo/review/42/rubric.md`、
`.maigo/pr/42/reply-draft.md`、`.maigo/topic/x/plan.md` 這類巢狀路徑、`board.md`、
`local-model-dispatch-plan.md`、`.maigo/i/9201.md` 都天然不命中，不必特別寫排除規則。
擋下頂層 `plan-<id>.md` 時，訊息改列 `pr/` / `issue/` / `topic/` 三種新形狀，並提示
`migrate_legacy_artifacts.py` 可把既有的頂層 plan 搬進 `topic/<id>/`。

命中時 block，訊息附上正確的 `artifact_path.py` 呼叫指令範例，分目錄前扁平
檔另提 `scripts/migrate_legacy_artifacts.py` 可搬既有檔，以及
[artifact-ownership](https://github.com/Lee-W/maigo/blob/main/skills/harness-discipline/references/artifact-ownership.md)
規則 4 的提醒。

### 放行為什麼不輸出 decision

同 `delegation_criteria_check.py`：PreToolUse 的 `approve` 等於跳過權限系統，
這個 hook 沒有資格代替使用者做那個決定，所以只在命中時 `block`，放行一律靜默
`exit 0`。

### Fail-open 情況

- input 不是有效 JSON、`tool_name` 不是 `Write`/`Edit`、`tool_input` 不是
  object、`file_path` 不是非空字串 → 靜默放行

### Timeout

5 秒上限。純 regex，毫秒級完成。

## PreToolUse — `hooks/commit_trailer_check.py`

匹配 `Bash` 工具。擋下帶 `Co-Authored-By:` trailer 的 `git commit`——這條規則原本只寫在
[commit-message](https://github.com/Lee-W/maigo/blob/main/skills/commit-message/SKILL.md)
的 Trailers 段（prompt 層），已被違反多次，所以改用程式碼兜底。

判準刻意保守（寧可少擋、不可誤擋，誤擋會讓所有載入此 plugin 的 session 無法 commit）：

- 把指令切成 segment（`;` `&&` `||` `|` `&`、換行；引號內不切），只看
  `git [全域選項] commit ...` 的 segment，含 `git -C <dir> commit`、`--amend`、
  串在其他指令之後的情況。
- 訊息來源只取指令字面上看得到的：`-m` / `--message` / `--trailer` 的值，以及掛在
  該 segment 上的 heredoc 內文（含 `-m "$(cat <<'EOF' ... EOF)"`）。
- `$'...'`（ANSI-C 引號）內的 `\n` 視為換行；一般單、雙引號裡的字面 `\n` 不當換行
  （git 也不解讀）。segment 開頭的 `(`、`{`、`then`、`do` 等群組／流程關鍵字會先略過
  再找 `git`。`-S` 只接受黏著的 keyid（`-Skeyid`），獨立的 `-S` 不吃下一個參數。
- 「某一行以 `Co-Authored-By:` 開頭」（不分大小寫）才算 trailer；散文裡提到這個字樣
  不擋。
- `-F <file>`（訊息不在指令字面上）不讀檔，放行；`git log --grep Co-Authored-By`、
  `grep`、`echo` 等非 `git commit` 指令放行。

命中時 block，訊息說明本 plugin 的 commit 慣例不加 AI 共同作者 trailer、請移除後重下。
放行一律靜默 `exit 0`，理由同上面兩支 PreToolUse hook。

### 逃生口

在 hook payload 的 `cwd` 底下建 `.claude/skip-commit-trailer-check`，第一行非空非註解
視為原因；檔案存在且有原因就整個跳過檢查。形狀與 `.claude/skip-test-verification` 相同。

### Fail-open 情況

- input 不是有效 JSON、`tool_name` 不是 `Bash`、`tool_input.command` 不是非空字串 → 靜默放行
- segment 的引號不平衡等 shell 解析失敗 → 該 segment 放行

### 已知不擋的情況

以下都是刻意 fail-open：要支援就得真的執行或完整解析 shell，換來的是誤擋風險，
而誤擋會讓所有 session 無法 commit。

- 訊息來自變數（`-m "$MSG"`）或命令替換（`-m "$(printf ...)"`），內容不在指令字面上。
  例外是 `$(cat <<'EOF' ... EOF)` 這種 heredoc 內文寫在指令裡的形狀，會擋。
- `-F <檔案>`、`-F <(...)`（process substitution），以及先把訊息 heredoc 寫進檔案、再 `-F` 讀回。
- `sh -c '...'`、`bash -c "..."` 內層的 `git commit`：外層指令不是 `git`，不會往字串內遞迴。
- 其他沒列入略過清單的 shell 結構（例如 `case` 分支、函式本體、`$(git commit ...)` 開頭的命令替換）。

### Timeout

5 秒上限。純字串解析，毫秒級完成。

## PostToolUse／SubagentStop — `hooks/token_usage.py`

兩條路徑都寫入目前 repo 根目錄的 `.maigo/_internal/log/token-usage.jsonl`，不重新送內容給模型、不跑 tokenizer，也不自行估算：

- **PostToolUse**（matcher `Agent`）：foreground subagent 完成時，直接讀 Claude Code
  `tool_response.usage` 提供的 metadata。
- **SubagentStop**（另一個不帶 matcher 的 group，記錄**所有** agent 類型，不限 Maigo 角色）：
  讀 payload 的 `agent_transcript_path`，把 assistant 行的 `message.usage` 四個 token 欄加總，
  同一個 `message.id` 只算一次（transcript 會把同一則訊息拆成多行重複記錄）。
  這條路徑讓 background agent 也有紀錄，因為它們的 PostToolUse 拿不到 usage。
  `model` 取 transcript 的 `requestedModel`，可能是別名（例如 `sonnet`），與 PostToolUse 的
  `resolvedModel` 完整 ID 並存時，`breakdown` 的 model 分組會出現兩種命名。
  payload 缺 `agent_transcript_path` 時直接略過，不推導路徑。
  transcript 格式 Claude Code 並未文件化，讀取器全程 fail-open：壞行、缺欄位、檔案不存在都靜默略過；
  讀不到可用資料時最多再試 2 次、間隔 150ms。

每行一筆 JSON：

```json
{"ts":"2026-07-16T12:00:00Z","session_id":"...","agent_id":"...","agent_type":"maigo:Soyo","model":"claude-sonnet","input_tokens":8320,"output_tokens":1230,"cache_creation_input_tokens":400,"cache_read_input_tokens":2500}
```

兩條路徑共用同一份 log，以 `session_id + agent_id` 去重，所以 foreground agent 只會記一筆。寫入前的去重同時看新舊兩個位置：舊位置已記過的組合不會在新位置再寫一筆。下列情況靜默略過：

- PostToolUse：`status` 不是 `completed`（包含 background agent 的 `async_launched`）
- PostToolUse：harness 沒提供 `usage`；SubagentStop：transcript 不存在、不可讀或四欄全為 0
- malformed input、無法建立 `.maigo/` 或寫檔失敗
- Codex plugin（Codex manifest 不安裝 Claude Code lifecycle hook）

Stop hook 成功放行時會依 `session_id` 彙整並附上一行摘要；資料不完整時只報
「已追蹤 N agents」，不宣稱是完整總量。完整本機彙整可執行：

```bash
python3 scripts/token_usage_summary.py              # 最近 7 天，含角色／model 分組
python3 scripts/token_usage_summary.py --days 30    # 自訂觀察期間
```

## SubagentStop — `hooks/teammate_quality_check.py`

由 Agent 工具啟動的 Maigo subagent 回覆完成時觸發。Matcher 限定 Maigo 的五位角色，
以 `agent_type`（例如 `maigo:Soyo`）辨識角色，優先從 `last_assistant_message` 取得輸出；
缺少或為空時（以 `SubagentHandback` 結尾的 agent 不會帶這個欄位），改讀 `agent_transcript_path`
指向的 transcript，取最後一次 `SubagentHandback` 的 `input.message`，再沒有就取最後一則 text。
兩者都拿不到才回報「缺少 last_assistant_message」。並以事件提供的 `cwd` 檢查 artifact、寫入 retry log。

不符合最低規格就輸出 `{"decision":"block","reason":"..."}`，exit 0；通過時省略
`decision`。這是 [SubagentStop 的官方契約](https://code.claude.com/docs/en/hooks#subagentstop)。
原先使用的 TeammateIdle 屬於 agent team 的閒置事件，沒有直接提供角色輸出，已移除該註冊。

**限制**：agent 以 `SubagentHandback` 結尾時，`block` 不一定能讓它重新跑起來（agent 已經交棒結束），
實際效果可能只剩 `systemMessage` 的告知。這點目前只是從 transcript 尾端推論，尚無 runtime 驗證；
`block` 語意不因輸入來源（payload 或 transcript）而分流。transcript 格式未文件化，讀取採 fail-open。

### 各角色擋的條件

| Agent | 必須包含 | 違反時的 block message |
|-------|---------|----------------------|
| **Raana** | `## Loaded memory entries` 段（即使無相關 entry 也要明寫「（無相關 entry）」）| 「缺 memory 載入回報」 |
| **Tomori** | `## Loaded memory entries` 段 | 「缺 memory 載入回報」 |
| **Tomori** | 提到 `.maigo/pr/<id>/plan.md`、`.maigo/issue/<id>/plan.md`、`.maigo/topic/<slug>/plan.md`、`.maigo/review/<id>/rubric.md`、`.maigo/pr/<id>/rubric.md` 或 `.maigo/issue/<id>/rubric.md` 路徑 | 「沒提到計畫檔路徑」 |
| **Tomori** | 結構段落：`## Goal` / `## Steps` / `## Rubric` / `## Acceptance` / `## Category` / `## 目標` / `## 步驟` / `## 期待` / `## 對照` / `## 分類` 之一 | 「缺計畫結構」 |
| **Tomori** | plan（`pr/<id>/plan.md` / `issue/<id>/plan.md` / `topic/<slug>/plan.md`）的驗收條件**不得**把字面 grep 命中數當性質證明（判準同 PreToolUse；讀不到檔案就 fail-open）| 「把字面 grep 的命中數當成抽象性質的證明」 |
| **Soyo** | `## Loaded memory entries` 段 | 「缺 memory 載入回報」 |
| **🟡 Soyo** | `## Verdict` 內的 review verdict：`APPROVED` / `NEEDS_CHANGES` / `BLOCKED`；triage：`READY` / `NEEDS_INFO` / `DUP` / `CLOSE` | 「沒下 verdict」 |
| **🟡 Soyo** | `## Checklist (mode=<name>)` 段依序保留至少 9 項；依 [共用模式資料](https://github.com/Lee-W/maigo/blob/main/hooks/review_modes.json) 核對 full／quick／design-preview／compliance-only／test-only；code-review 的每個略過項附一致的 `skipped by mode=<name>`，triage 非 bug 情境可略過 2–4 | 「checklist 不完整、mode 矛盾或略過必要項目」 |
| **🟡 Soyo** | `READY` 時不可有 `[ ]`；`APPROVED` 有 `[ ]` 時必須有非空的 `## Should-fix`（每個 `[ ]` 對應 must-fix 或 should-fix，見 [Verdict 判定與詞彙對照](https://github.com/Lee-W/maigo/blob/main/skills/strict-review/references/output-format.md)） | 「尚有未通過項目」 |
| **🟡 Soyo** | review 的 `NEEDS_CHANGES` / `BLOCKED` 至少一條可解析的 must-fix；只有 should-fix 或 Evidence pending 不能撐起阻擋（沒有 `## Must-fix` 標題時退回比對含 must-fix 字樣的行，但 `## Should-fix` 段內的不算） | 「擋下卻沒列 must-fix」 |
| **Soyo** | 同 must-fix key 連續 ≥ 2 次 | block reason 前綴 `⚠️ RETRY LIMIT REACHED (Soyo):` |
| **Taki** | `exit <number>` 模式 | 「沒貼 exit code」 |
| **🟣 Taki** | `## Verdict` 內只有一個 `PASS` 或 `FAIL` | 「沒給最終 verdict」 |
| **🟣 Taki** | `## Commands` 每列為 ``- `command` — exit <code>``；PASS 時每個不同 command 的最新 exit 都必須是 0；歷史結果另列 `## Previous attempts` | 「PASS 與 exit code 矛盾或缺少檢查結果」 |
| **🟣 Taki** | PASS 時，`## Commands` 某列帶 `no files to check`／`no tests ran`／`collected 0 items`，同一列必須有 `Passed` 或「N passed」；略過標記本身不擋，輸出為空不擋；舊格式報告不檢查 | 「這列沒有檢查到任何東西」 |
| **🟣 Taki** | （警告，不擋）PASS 時 `## Commands` 每列要能在 transcript 的 Bash 呼叫裡找到（容忍省略 cd、路徑縮寫、多出的旗標）；找不到的列出現在 systemMessage，並記到 `.maigo/_internal/log/taki-command-audit.jsonl` | 「找不到對應的 Bash 呼叫」（警告） |
| **Taki** | **不能包含** `should work` / `looks good` / `應該可以` / `看起來沒問題` 等 hedge 語 | 「verifier 只能拿 exit code 講話」 |
| **Anon** | 至少一個 file path reference（regex 抓 `*.py` / `*.md` / `*.yml` / `*.yaml` / `*.json` / `*.toml` / `*.txt` / `*.sh` / `*.cfg`）| 「沒看到檔案路徑 reference」 |

舊報告沒有 `## Verdict` 時仍接受唯一一行獨立 verdict，敘述中提到的詞不算。
🟡 爽世的 `## Dropped candidates` 段不計入 must-fix 抽取，也不算列了 must-fix 或 evidence。
沒有 `## Commands` 的舊驗證報告只接受單一 exit code，避免匿名結果互相抵銷。

🟣 Taki 的零工作量檢查有幾種形狀不處理：只有 `skipped`／`deselected` 的 pytest 摘要、`xfailed`、
其他 runner 的措辭（例如 ruff 的 `No Python files found`、jest 的 `No tests found`），以及用中文寫
「全部略過」卻沒有英文略過標記的摘要。離線重播：2026-12-03 以本機最近 200 份真實驗證報告重播，
零工作量條件命中 0 份（沒有發現誤擋，也沒有真實命中）。

🟣 Taki 的「零工作量」判準來自兩個方向相反的真實事件。2026-08-13：pre-commit 收到未展開的
檔名清單，每個 hook 都印 `(no files to check)Skipped`、exit 0，被當成通過，所以擋下。
2026-10-23：把教訓寫成「整份輸出不得出現略過標記」，卻誤擋了正確的多 hook 執行（不適用的 hook
本來就會印標記，適用的印 `Passed`），所以不擋標記本身，只擋「同一列有標記、卻沒有 `Passed` 或
「N passed」」。輸出為空（例如 `git status --short`）是正確結果，不算零工作量。確實沒有適用檢查的
檔型，把該列移到報告的 `## Not checked` 段並寫原因；那一段不計入 `## Commands`，也不是通過的證據。
只收 pre-commit／prek 與 pytest 的三個標記；其他 runner 的零工作量措辭尚未處理。

#### 🟣 Taki 的指令對照：樣本來源與限制

SubagentStop 的 payload 帶 `agent_transcript_path` 時，hook 取出 transcript 裡所有 Bash 呼叫的指令。
兩邊的指令都先依 shell 分隔符（`;`、`&&`、`||`、`|`、`&`、括號）切成段，`## Commands` 的每一段要是
某條實際指令中某一段的「有序子序列」（容忍省略開頭的 `cd <dir> &&`、多出的 `--frozen`／`--directory <path>`／
`git -C <path>` 這類旗標、開頭 `./` 的有無、路徑縮寫（含開頭的 `.../` 或 `…/` 表示前面省略，只比後面的部分）、引號差異、重導向，以及佔位符：`<path>`，
或角括號內含空白的 `<changed test files>`，整段視為一個佔位符；沒有角括號的描述性文字不算佔位符）。
對不上的列放進 systemMessage 警告，每次比對都 append 一行到 `taki-command-audit.jsonl`
（`ts`、`session_id`、`agent_id`、`reported`、`ran`、`unmatched`）。

- 沒有真實的立希事件：本 repo 沒有「立希列了沒跑過的指令」的紀錄，測試樣本依最接近的真實類別
  （回報宣稱的動作，紀錄不支持）改寫，所以只警告、不擋下。
- transcript 格式未文件化：讀不到檔、沒有任何 `tool_use`、格式不認得、寫 log 失敗都一律放行，不比對、不警告。
- 比對的是「指令字樣是否出現在某次 Bash 呼叫裡」，不是「這個指令被執行並得到那個結果」：把指令當成別的指令的
  參數（`echo uv run pytest`、`grep` 的搜尋字串、heredoc 內文）也算對上；transcript 的結果列沒有結構化的
  exit code，所以不驗 exit code。
- 成本上限：讀取只發生在 PASS、有可解析的指令列、其餘檢查都放行之後；FAIL 或被擋下的報告不讀 transcript。
  transcript 超過 5 MB、任一條指令超過 20 000 字元、或回報的指令列超過 50 列時不比對、不警告（量測：60 MB 的 transcript 要 14.7 秒、
  單一 1 MB 的指令要 9.5 秒，hook 時限 30 秒）。
- 已知會誤報的形狀：回報把陣列或 shell 變數展開寫成逐一檔名（實際指令用 `$VAR`）、回報改寫旗標
  （`-s` 對 `--short`）、指令寫在腳本檔或背景子 shell 裡（Bash 指令列表看不到內容）、實際指令帶環境變數前綴
  而回報省略。
- 離線重播：2026-12-03 以本機最近 200 份真實驗證報告重播，指令比對在分段與佔位符修正之前，過半有可解析
  指令列的通過報告出現警告，沒有一條能確認指令真的沒跑；上面的已知誤報形狀來自那次重播。
- 升級成擋下的條件：由 orchestrator 確認 audit log 累積到至少兩次真實的「列了沒跑的指令」事件，
  而且最近 30 次 PASS 比對的誤報為零。

### 🟡 Soyo must-fix 計次

🟡 Soyo verdict 為 `NEEDS_CHANGES` / `BLOCKED` 時，hook 從輸出抽 must-fix 條目，以
backtick 內的 file path（去掉 `:line`）當 key；沒有檔案引用時用 normalized 文字。
這是格式層的近似 key；是否為同一個語意問題仍由 orchestrator 依 failure-handling 判斷。

`.maigo/_internal/log/soyo-must-fix.jsonl` 每行記錄 `ts`、`scope` 與 `must_fix_keys`。
SubagentStop 用真實事件的 `session_id` / `agent_id` 作為 run / task 範圍：
同一 agent 的相鄰結果都含同一 key、達 `SOYO_RETRY_LIMIT`（預設 2）時，
block reason 加上 `⚠️ RETRY LIMIT REACHED (Soyo):`。APPROVED 寫入空 keys，清除該範圍的連續計數。
換 session 或 agent 就重新計數；換新 agent 做 re-review 時，orchestrator 仍須自行延續同一邏輯任務的預算。

缺少任一識別碼或舊紀錄沒有 scope 時，只留歷史證據，不累計跨呼叫的 retry limit。
各範圍可以交錯寫入；同一範圍的重試須依序執行。

### 不檢查的角色

- 不在已知名單的角色 → 預設通過

### Fail-open 情況

- 沒有有效 `agent_type`、非 Maigo 角色，或 input 不是有效 JSON object → 略過，不輸出 decision
- 已辨識的 Maigo 角色缺少 `last_assistant_message`、或 `cwd` 無效 → block

這是輸出格式檢查，不能證明 checklist 判斷正確。🟣 立希的 command 會與 transcript 的 Bash 呼叫比對，但比對的只是指令字樣是否出現在某次 Bash 呼叫裡（把指令當成別的指令的參數也算對上），不能證明 exit code；對不上時只警告。實際測試證據由
下節的顯式驗證 CLI 取得。Review 的 NEEDS_CHANGES／BLOCKED 格式完整時可交回 orchestrator，
不代表變更已獲 APPROVED。

### Timeout

30 秒上限。hook 只做 regex match，理論上毫秒級完成；30 秒為保護性上限，不應在正常情況被觸發。

### 加新規格

編輯 `hooks/teammate_quality_check.py`，在 `ROLE_HANDLERS` 字典加一個新 mapping，
並寫對應的 `check_<role>` 函式。每個 handler 都要呼叫 `emit("block", ...)` 或 `emit("approve", ...)`。

## Explicit task verification

`quick` 由 orchestrator 在 review 通過後執行，`go` 由 🟣 立希在 review 通過後執行，
`team` 依宿主能力與 review 並行或依序執行。無 subagent 時由 orchestrator 接手。
以下路徑分別取自本次載入的 plugin root 和目標 worktree。所有宿主都明確執行以下 CLI；不需要 lifecycle hooks、subagents 或特定模型。
`--cwd` 必須指向本次工作目錄，即使該 repo 乾淨、工作已 commit，也會執行驗證。

```bash
python3 /path/to/maigo/scripts/verify_task.py --cwd /path/to/project
python3 /path/to/maigo/scripts/verify_task.py --cwd /path/to/project --command 'uv run pytest tests/test_example.py'
```

CLI 與 Stop hook 共用 `run_verification()`。stdout 為單一 JSON object，包含
`schema_version`、`cwd`、開始／結束時間、`status`、`reason`、實際執行的 `command`、
子程序 `exit_code` 和 `output`。未執行或無法取得完成狀態時，`exit_code` 為 `null`。
可用 shell redirect 保存本次結果；改動後必須重跑。

首次呼叫會回傳新 `run_id` 與 `task_id`。同一任務重試時，沿用該次 JSON 的兩個 ID：

```bash
python3 /path/to/maigo/scripts/verify_task.py --cwd /path/to/project \
  --run-id <previous-run-id> --task-id <previous-task-id>
```

兩個旗標須一起給；新任務省略兩者以取得新範圍，或明確指定新的 task ID。
重試計數還會按實際 argv 分開，避免 lint 通過清掉另一個 test command 的失敗。
同範圍同 command 的相鄰可判定結果才累計：本次未出現的失敗 key 不延續；通過或只剩已知失敗時寫入空 keys 重設。
無法執行、逾時、skip 等沒有有效測試結果的情況，不作為成功重設。
舊的無 scope 紀錄保留供 doctor 歷史統計，不用來觸發當前任務的 retry limit。


| status | CLI exit | 處理方式 |
|---|---|---|
| `passed` | 0 | 仍須 review 通過，另跑必要的 lint、型別、文件及其他檢查 |
| `failed` | 1 | 將實際失敗 output 交給 🎀 愛音；修復後重跑 review 和驗證 |
| `unavailable` | 2 | 回報缺少 runner、設定、逾時或環境問題，排除後重跑 |
| `skipped` | 3 | 附跳過原因，標示未驗證。先讀 `.claude/skip-test-verification`，若為過期的 review-only 標記且本次要落地程式碼，告知使用者後移開標記並重跑 |
| `known_failures` | 4 | 列出已知失敗和實際非零 exit code，不能宣稱全綠 |

後兩者僅能按使用者已授權的例外政策收尾。保留實際 command、cwd、exit code 和 output。

`--command` 優先於 `.claude/test-command`，以 argv 解析，沒有 shell expansion。
既有 skip 設定仍生效。未指定 command 時沿用以下 Stop hook 的 runner 偵測與設定。
CLI 的 status 不代表 review 已通過，也不涵蓋未執行的其他檢查。

沒有 hook 的宿主仍靠 command 顯式呼叫，不能宣稱有機器強制的 completion gate。
Stop hook 保留既有 skip／known-failure 放行政策；CLI 用獨立狀態和非零 exit code 表示這些例外，
讓呼叫端依已授權的政策決定後續動作，不能把它們當成測試全綠。

## Stop — `hooks/verify_completion.py`

任務宣告完成前觸發。即使 orchestrator 想跳過 Taki 也擋下。成功 approve 時，若 input
帶有 `session_id`，會附上該 session 的 token usage 一行摘要；不會把完整 JSONL 放進訊息。

Stop 事件沒有可靠的 task ID，因此這條入口不累計跨呼叫的重試次數；失敗仍照常 block。
需要任務級計次時用上述顯式 CLI，orchestrator 仍遵守 failure-handling 的重試預算。

### 執行中的 subagent

訊號來源是 Stop payload 的 `background_tasks`（官方文件載明：仍在執行的背景工作陣列，
`type` 可為 shell／subagent／monitor 等）。陣列中只要有 `type` 為 `subagent` 的項目，
hook 就放行並略過 test 驗證，避免在 subagent 編輯到一半時跑出假紅燈；訊息會寫
「N 個 subagent 仍在執行中」，它們結束後的下一次 Stop 照常驗證。

- 只有 `subagent` 型會放行，不看 `status`；`shell`、`monitor` 等其他型不算。
- 欄位缺席、不是 list、或項目形狀不符，一律當未知，照常跑測試。
- `scripts/verify_task.py` 的顯式驗證不受影響，一律照跑。
- 本機 runtime 的 Stop payload 是否真的帶此欄位尚未實測；沒帶時行為與以前相同。

### 偵測順序

| 偵測到 | 跑什麼指令 |
|--------|----------|
| `uv.lock` | `uv run pytest -x` |
| `pyproject.toml` 或 `setup.py` + `tests/` 或 `test/` 目錄 | `pytest -x` |
| `package.json` 內 `scripts.test` 存在 | `npm test --silent` |
| `Cargo.toml` | `cargo test --quiet` |
| `go.mod` | `go test -failfast ./...` |
| 都沒有 | 跳過（no-op approve） |

`-x` / `-failfast` 是讓單一失敗就停的旗標，省下 90s timeout 餘額給 parsing & emit。
若 `known-test-failures` 有有效項目，自動偵測會移除這兩個旗標，避免已知失敗遮住後面的新失敗。
自訂指令保留原參數，請自行確認是否需要跑完整套測試。
`cargo test` 本身對編譯錯誤即 abort，`npm test` 的 script 是 user-defined，這兩個不強加旗標。

### 設定檔（放在 user 專案的 `.claude/` 下）

| 檔案 | 行為 |
|------|------|
| `skip-test-verification` | 第一行非空非註解視為原因，整個檢查跳過 |
| `test-command` | 完全覆寫 test 指令（用 `shlex.split` 解析，支援引號；以 argv 執行，無 shell expansion） |
| `known-test-failures` | 已知失敗名單（一行一個），不擋這些；只擋「新的」失敗。要寫 pytest 印出的**完整** ID（例如 `tests/x.py::test_y[a b]`，含參數化方括號），比對方式是整行字串相等 |

`test-command` 是 argv，不是 shell command line——`shlex.split` 之後直接 `subprocess.run`，所以 `&&`、`||`、`|`、`;`、重導向、glob、變數展開全部不生效，它們會變成前一個指令的**參數**。要跑多個 target 就用單一指令帶多路徑（`pytest <path1> <path2>`）；真的需要串接，包成 script 再讓 `test-command` 指向它。

實例（2026-09-17，apache/airflow worktree）：`test-command` 寫成 `uv run --project A pytest <path1> && uv run --project B pytest <path2>`，hook 回報 `unrecognized arguments`、suite 根本沒跑——`&&` 之後整串都成了第一個 pytest 的參數。改用 `uv run --project A pytest <path1> <path2>`（該 monorepo 的兩個 target 共用同一個 workspace venv）後通過。注意 `bash -c "$(< .claude/test-command)"` 這類自我驗證**不會**重現這個失敗，因為那條路徑有 shell；要複現 hook 的行為，得照它的方式 `shlex.split` 再 `subprocess.run`。

這三個檔的查找位置是 **`cwd/.claude/`**，其中 `cwd` 來自 stdin JSON——而該值會跟著 session 的 shell 工作目錄移動，不是固定在 repo 根。在 monorepo 的子目錄工作時（例：`cd airflow-core/src/airflow/ui`），`claude_dir` 變成 `<子目錄>/.claude`；repo 根那三個檔全部靜默失效，`detect_test_command` 也改用子目錄的標記重新偵測。

實例（2026-08-19，apache/airflow）：session 在 `airflow-core/src/airflow/ui` 下操作後，hook 跑的是 `npm test --silent`（該目錄有 `package.json`），而非 repo 根該偵測到的 `uv run pytest -x`（根有 `uv.lock` 且 `uv` 在 PATH）；同時根目錄既有的 `known-test-failures`（已列 4 個已知失敗檔）與 `skip-test-verification` 都沒生效，那 4 檔被重新報成「新失敗」。

判斷方法：hook 訊息裡的指令名就是線索——跑的指令若不是 repo 根該偵測到的那個，`claude_dir` 就不在根目錄。要讓設定生效，把 `.claude/` 放在 hook 實際解析到的那層目錄。

### Fatal markers

偵測到 `\bImportError:` / `\bModuleNotFoundError:` / `\bSyntaxError:`（必須有冒號，
避免誤判 test 名稱裡的字串）→ 視為 collection 錯，比 test 失敗更優先擋下，
message 強調「這不是 test fail，是 import 錯」。

### 抓 failure 名稱的 regex

| 框架 | 模式 |
|------|------|
| pytest | `FAILED <name>` 或 `<file>::<test> FAILED`；`<name>` 是完整 node ID，含參數化方括號內的空白與巢狀 `[]` |
| jest | `FAIL <file>.test.[jt]sx?` |
| cargo test | `test <name> ... FAILED` |
| go test | `--- FAIL: <name>` |

抓不出名稱但 exit 非 0 → 仍 block，附最後 500 chars 原始 output。

### Timeout

預設 90 秒（hook 自身 timeout 120 秒，留 30 秒 buffer）。
編輯 `TEST_TIMEOUT_SEC` 常數可調。逾時會終止測試指令的整個行程群組，不留孫行程。

### 偵測到專案類型但無可跑的測試（**不** fail-open）

專案有 `uv.lock` / `pyproject.toml`（或其他類型標記）但實際沒有測試套件、或測試框架沒裝時，hook 仍會跑偵測到的指令並擋下。例：Python repo 沒有 `pytest`，`uv run pytest` 回 `error: Failed to spawn: pytest / No such file or directory (os error 2)`（exit 2）；這不在 `BUILD_ENV_ERROR_RE` 也不是 fatal marker，所以會 block，並在每次收尾重複觸發成 loop。

緩解（任一）：

- 在專案放 `.claude/skip-test-verification`（第一行寫原因）讓整個檢查跳過
- 或補上最小測試套件 + 對應依賴，讓指令真的 exit 0

### rebase／merge 進行中（**不** fail-open，已知缺口）

hook 不檢查 git 是否處於 rebase／merge／cherry-pick 中途（`<git-dir>/rebase-merge`、`rebase-apply`、`MERGE_HEAD`、`CHERRY_PICK_HEAD`），照常跑測試。中途的 tree 必然不可測：衝突標記讓 collection 回 `SyntaxError:`（fatal marker），或 `test-command` 指到的檔案要等後面的 commit 才存在（`file or directory not found`）。每次收尾都會被擋，形成 loop。

實例（2026-11-13，apache/airflow worktree）：orchestrator 把「解衝突並完成 4 個 commit 的 rebase」交給背景 subagent，自己收尾等通知；Stop hook 先因衝突標記報 `SyntaxError`、再因第 3 個 commit 才新增的 `test_sql_search.py` 報 not found，連續擋了 6 輪以上，每輪都是假紅。

緩解（hook 修好之前）：

- orchestrator 在背景 agent 做 rebase 期間，不要直接結束回合；改跑一個**有上限的 foreground 等待**，條件是 rebase 結束（`until [ ! -d "$(git rev-parse --git-dir)/rebase-merge" ]`，例如上限 9 分鐘），讓回合在 tree 可測之後才結束。2026-11-13 照此做之後 loop 立即停止。
- 或在 rebase 期間暫放 `.claude/skip-test-verification`，結束後**一定要刪掉**（見上方 `claude_config_seeds` 段：這個標記是 per-worktree、無期限的）。
- 把這類紅燈標成噪音：不寫進 `known-test-failures`，也不派人修。

根本修法（未實作）：在 `verify_completion.py` 偵測到上述任一 git 中途狀態時 approve 並附註原因。這和「有 running subagent 時 skip」是同一家族的缺口。

### Fail-open 情況

- 偵測不到任何專案類型（沒有 `uv.lock` / `pyproject.toml` / `package.json` / `Cargo.toml` / `go.mod`）→ approve（no-op）
- `.claude/skip-test-verification` 存在 → approve 並記錄原因
- **本次 session 無檔案修改**（read-only session）→ approve，跳過 test 驗證。**兩個條件都成立**才跳過：
    1. working tree 乾淨——`git status --porcelain` 回傳 exit 0 且 stdout 為空；`returncode != 0`（非 git repo 等）→ fail-open，照常跑 test
    2. HEAD 未離開 SessionStart 記下的 SHA（`_session_head.head_moved`）——所以 commit 過的 session 照樣會被驗
  查不到本 session 的 HEAD 記錄時視為「不知道」→ 只看條件 1，維持舊行為。這是刻意的：
  部分 harness 不跑 SessionStart hook，若在那裡把「不知道」當成「有改動」，每個唯讀
  session 都會被拖去跑整套測試
- stdin JSON 解析失敗或無 `cwd` 欄位 → fallback 到 `os.getcwd()`，照常嘗試偵測；如果偵測不到還是會 no-op approve

## 觀察 hook 行為

要看 hook 真的有跑、回傳什麼：

```bash
# 模擬 SubagentStop 觸發
python3 -c "import json; print(json.dumps({'hook_event_name':'SubagentStop','agent_type':'maigo:Soyo','last_assistant_message':'## Verdict\nBLOCKED\n## Checklist\n- [ ] foo'}))" \
  | python3 hooks/teammate_quality_check.py

# 模擬 SubagentStop 的 transcript fallback / token usage（先準備 fixture JSONL，
# 每行一筆 {"type":"assistant","message":{"id":"m1","usage":{...},"content":[...]}}）
python3 -c "import json; print(json.dumps({'hook_event_name':'SubagentStop','session_id':'demo','agent_id':'agent-1','agent_type':'general-purpose','cwd':'/path/to/project','agent_transcript_path':'/path/to/agent.jsonl'}))" \
  | python3 hooks/token_usage.py

# 模擬 Stop 觸發
python3 -c "import json,sys; print(json.dumps({'cwd':'/path/to/project'}))" \
  | python3 hooks/verify_completion.py

# 模擬 Write 到舊固定檔名（應該 block）
python3 -c "import json; print(json.dumps({'tool_name':'Write','tool_input':{'file_path':'.maigo/plan.md'}}))" \
  | python3 hooks/legacy_artifact_path_check.py

# 模擬帶 trailer 的 git commit（應該 block）
python3 -c "import json; print(json.dumps({'tool_name':'Bash','tool_input':{'command':'git commit -m \"x\\n\\nCo-Authored-By: Bot <b@x.io>\"'}}))" \
  | python3 hooks/commit_trailer_check.py

# 模擬 foreground Agent usage metadata
python3 -c "import json; print(json.dumps({'hook_event_name':'PostToolUse','tool_name':'Agent','session_id':'demo','cwd':'/path/to/project','tool_input':{'subagent_type':'maigo:Soyo'},'tool_response':{'status':'completed','agentId':'agent-1','resolvedModel':'claude-sonnet','usage':{'input_tokens':100,'output_tokens':20}}}))" \
  | python3 hooks/token_usage.py
```
