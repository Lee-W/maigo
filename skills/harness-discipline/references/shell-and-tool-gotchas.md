# Harness Discipline — Shell and Tool Gotchas

Loaded on demand by [`skills/harness-discipline/SKILL.md`](https://github.com/Lee-W/maigo/blob/main/skills/harness-discipline/SKILL.md) —
五組「工具的失敗不長得像失敗」的坑：指令根本沒跑卻像「查無結果」、驗到的根本不是實際在跑
的那一份、heredoc 餵錯指令而掛住、zsh 的 `path` 變數蓋掉 `PATH`、profile alias 讓檔案
操作與量測靜默失效。Read this file when 你要動態組指令參數、要拿 shell 輸出當「沒有」
的證據、要驗證一個依賴本地開發中套件的專案、要在 shell 裡寫迴圈、heredoc、檔案替換，
或要平行派多隻會跑指令的 agent（第 10 節）。

---

## 1. 含 glob 字元的參數一律加引號（zsh 的 `nomatch`）

**規則**：傳給指令的參數只要含 `*` `?` `[` `]`，一律加引號。

**理由**：zsh 預設在 glob 匹配不到時**報錯並中止整條命令**（`nomatch`），不是像 bash
那樣原樣傳下去。錯誤訊息長這樣：

```text
(eval):1: no matches found: --include=*.ext
```

這行的意思**不是**「grep 沒找到東西」，而是「grep 根本沒被執行」。把它讀成「查無結果」
是最貴的失誤。

| 寫法 | 問題 | 改法 |
|------|------|------|
| `grep -r --include=*.ext pat dir` | `*.ext` 被 shell 先展開 | `--include='*.ext'` |
| `gh api repos/x/y/git/trees/HEAD?recursive=1` | `?` 是單字元 glob | 整個 URL 加引號 |
| `ls dir/prefix* 2>/dev/null` | 展開失敗發生在 shell 階段，`2>/dev/null` 擋不住 | `ls 'dir/prefix*'`，或改用 `find` |

**怎麼套用**：

1. 動態組出來的參數（副檔名 pattern、URL query string）預設就加引號。
2. 看到 `no matches found:` 先認出「這條命令沒跑」，不要當成「沒有結果」。
3. 用 `&&` 串接的命令鏈，前面一條這樣掛掉會讓後面全部不執行——別讓「後面沒跑」被誤讀成
   「後面沒事」。

### 要展開的 glob：清理指令遇空目錄也會中止

上面的「加引號」適用於**不該展開**的參數。清理用的 `rm -rf dist/*` 本來就要展開，遇到空目錄時 zsh 同樣報 `no matches found` 並讓整行中止。清整個目錄就直接 `rm -rf dist`（或 `dist/*(N)`，但不能寫在 eval 包起來的指令裡）。收尾用 `/bin/ls -d <path>` 證明路徑已不存在：被 git 忽略的產物 `git status` 看不到，清理根本沒跑也顯示 0 行，不能當證據。

### 同源：zsh 不對未加引號的變數做 word splitting

bash 會依 `IFS` 把未加引號的變數拆成多個字，**zsh 預設不會**。所以 bash 慣用的
`set -- $pair` 之類寫法在 zsh 會靜靜地壞掉：整個變數成為單一參數，下游收到黏成一串的值，
症狀看起來像下游服務出錯（例如 HTTP 400）。

**怎麼套用**：多欄位資料改用陣列，或直接改用 Python 處理，省下引號地獄；驗證 shell 腳本
時印出拆分後的每個欄位，確認真的被拆開。

**hook runner 版本（`pre-commit`／`prek`）**：`prek run --files $FILES`（檔名先存進變數）在 zsh
下會把整串以空白相連的字串當成**單一檔名**；prek 靜默略過不存在的檔名，於是每個 hook 都印
`(no files to check) Skipped`、整體 exit code 仍是 **0**。只看 exit code 會漏掉，要看**每個
hook 的 Passed／Skipped 分佈**。正確寫法是用命令替換（zsh 對 `$(...)` 的結果會切字），或逐一
列出、各自加引號：

```zsh
prek run --stage pre-commit --files $(git diff --cached --name-only | tr '\n' ' ')
```

同族的兩個陷阱：

- `--from-ref` 與 `--files` **不能合用**（prek 0.4.6 直接報錯，不會擇一），一次只用一個旗標。
- **手動列檔漏掉一個也是無訊號的假綠**：輸出全是 `Passed`、exit 0，沒有任何跡象顯示少了檔
  （曾有一次漏列 changelog 檔，它專屬的格式／重複條目 hook 整個被跳過，事後重數才發現）。檔案
  清單從 `git diff --name-only <base> <head>` 產生並計數，回報「列了 N 個檔／commit 內有 N 個
  檔」，讓落差看得見。

hook runner 本身的其他假綠形狀見
[`git-workflow` 的 `hook-runner-verification.md`](https://github.com/Lee-W/maigo/blob/main/skills/git-workflow/references/hook-runner-verification.md)。

## 2. 驗證的是不是實際在跑的那一份

**規則**：宣稱「修好了／驗過了」之前，先確認你驗的是使用者實際會執行的那一份——PATH 上的
executable、實際載入的套件位置、長駐程式的目前 process——而不是工作樹裡的那一份。

**怎麼套用**：

- 修改本機 CLI 後，核對 PATH 上實際執行的 executable 與安裝來源；若是長駐 TUI／daemon，
  重啟後再驗。只測工作樹，不能說「使用者目前跑的版本已生效」。
- 依賴本地 editable 套件的專案，開工第一件事確認載到哪一份：

  ```bash
  uv run --no-sync python -c "import pkg; print(pkg.__file__)"
  ```

  印出的路徑要是開發目錄（`<local-pkg-path>`），不是 `.venv/`。

### harness 呼叫的測試指令是 argv，不經 shell

被設定成固定測試入口的指令（例如 `.claude/test-command`、hook 呼叫的 script）通常是直接
`exec`（`shlex.split` ＋ `subprocess.run`，沒有 shell）：`ENV=val cmd` 前綴會報
`command not found`（錯誤訊息裡出現沒展開的 `$HOME` 就是診斷線索），也沒有 `&&`、`$(...)`、
`~` 展開。需要的前置設定寫進一支旁邊的 shell script，讓設定的指令只是一行去呼叫它
（`/bin/sh /abs/path/to/run-tests.sh`），或用絕對路徑的 `/usr/bin/env VAR=val cmd` 帶環境變數。

**驗證要照 harness 實際的執行方式測**（`shlex.split` ＋ `subprocess.run`，環境裡若有
`COLUMNS=0` 一併帶上），不要用互動式 shell 或 `bash -c`——shell 裡 eval 通過，對 argv 執行的
呼叫端毫無保證。

### `uv run` 會無聲換掉 editable install

**現象**：uv 專案模式下，不帶 `--no-sync` 的 `uv run` 會先依 `uv.lock` re-sync 環境，把
editable install 換回 lock 裡的發布版，沒有任何警告。

**為什麼貴**：症狀不會指向真正的原因。乾淨的 HEAD 上 build 突然炸掉，錯誤訊息看起來像
schema／資料問題，實際上是本地套件被換成缺少新功能的發布版。最陰險的觸發點是 pre-commit
hook 的 `entry: uv run ...`——每 commit 一次就洗掉一次環境，`git diff` 卻什麼都看不出來。

**兩條防法**：

1. 所有指令一律加 `--no-sync`，包含 pre-commit 的 `entry:`。CI 若在跑 hook 前已 `uv sync`，
   略過 sync 沒有代價——先確認 CI 順序。
2. `uv pip install -e <local-pkg-path>` 裝完立刻 `git checkout -- pyproject.toml uv.lock`。
   它會把本機絕對路徑回寫進 `[tool.uv.sources]` 並改 lock；路徑進 repo 會讓 CI 拉不到；
   repo 若有 guard，通常也只在該檔被 stage 時才擋，忘了還原就等著被下次 `git add` 帶走。

## 3. heredoc 只餵給複合指令裡的最後一個指令

**規則**：要餵 stdin 的指令（`git commit -F -`、`psql -f -`、`kubectl apply -f -`）獨占
一次 Bash 呼叫，heredoc 緊接在**它自己**後面。

**理由**：複合指令（`a && b; c`）尾端的 `<<'EOF'` 只會餵給**最後一個**指令。寫成
`git add X && git commit -F - > log 2>&1; git status <<'EOF' ... EOF`，commit 讀不到
stdin，無聲掛住直到 timeout，被移進背景後還得手動停掉。掛住期間若沒留下半成品，那是運氣，
不是設計。

**怎麼套用**：

1. 讀 stdin 的指令一次一個呼叫，驗證輸出的指令另開一次。
2. 呼叫掛住時先停掉它，再用唯讀指令（`git log -1`、`git status`）確認有沒有留下半成品，
   不要直接重跑同一條。

## 4. zsh 的 `path` 變數綁定 `PATH`

**規則**：zsh 的迴圈變數與賦值別用 `path`（也避開 `cdpath`、`fpath`、`manpath`、
`module_path`），改用 `dir`、`file`、`wt` 之類的名稱。

**理由**：`path` 是與 `PATH` 綁定的特殊陣列。`while read -r path x; do ...` 或
`for path in ...` 會把 `PATH` 蓋成單一路徑，之後同一段腳本的 `wc`、`tr`、`git` 全部
`command not found`。危險處在於其他欄位會「看起來正常地」變成空值或預設字串（例如每個
branch 都顯示「沒有對應 PR」），把假結果當成事實回報。

**怎麼套用**：腳本輸出出現任何 `command not found` 或 `(eval):` 開頭的錯誤，整輪結果作廢
重跑，不得只挑能用的欄位。

## 5. profile alias 讓檔案操作與量測靜默失效

**規則**：Bash 工具的 shell 會載入使用者 profile，其中的 alias 會改變指令行為。任何
「會改檔」或「結果會當證據」的指令，用 `/bin/<cmd>` 呼叫，並在下一步前確認效果真的發生。

**理由**：每種 alias 的失敗方式都不同，沒有單一症狀可以盯：

- **`cp`／`mv` 被換成互動式**（`-i`）：`cp` 印出 `not overwritten` 卻 **exit 0**，什麼
  都沒複製；`mv` 在沒有 tty 時卡在確認提示，整個呼叫 timeout。`cp -f` 擋不住，alias 的
  `-i` 會贏。後果是還原式實驗（改壞 → 測試 → 還原）的「還原」其實沒發生，前後兩次量的是
  同一份檔案，得到一模一樣的假綠；或卡死時檔案停在被改壞的狀態。
- **`rm` 被換成互動式**（`rm -i`）：印出 `remove …?` 後卡住，或讓 `&&` 鏈中斷。實例：
  `sed -i.bak … && rm $f.bak` 在 rebase 解衝突途中被提示擋下，`.bak` 檔留在原地。刪檔用
  `/bin/rm -f <path>`；能避免就避免產生需要清理的檔，例如用 `sed -i ''` 而不是 `-i.bak`。
- **`cd` 被換成別的導航工具**：目標不在它的資料庫時印出「沒有匹配」，但**不換目錄**。
  `cd X && cmd` 安全（`&&` 短路），單獨一行的 `cd X` 之後接的指令會在原本的目錄執行，輸出
  看起來完全正常——可能對錯的工作樹做 checkout，或量到錯的環境。
- **`df`／`cat` 被換成參數不相容的替代品**：`df -h /` 印出替代品的用法說明、`cat -v` 回
  「unexpected argument」。不是掛住也不是錯誤結論，只是沒回答問題，容易誤以為底層查詢本身
  壞了。

**怎麼套用**：

1. 覆寫／移動／刪除檔案用 `/bin/cp -f`、`/bin/mv -f`、`/bin/rm -f`；看原始位元組用 `/bin/cat -v`；查磁碟用
   `/bin/df -h`。
2. 不要用 `cd` 指向工作樹：git 用 `git -C <absolute>`，其他指令用絕對路徑；結論取決於「在
   哪個樹跑」時，前後各印一次 `git rev-parse --short HEAD`。
3. 替換或還原檔案後，用 checksum、`git status --porcelain` 或 `git diff --stat` 確認效果
   真的發生，不採信「指令沒報錯」。
4. 呼叫掛住時先讀 harness 給的 interim output 看卡在哪，再判斷；不要重試同一條指令。

相關：與本檔第 1 節同族——指令回報成功、或回報了*某個東西*，卻沒有做到或沒有回答你問的事。

## 6. 大型 CI job 日誌：用 `gh api`，別用 `gh run view --log-failed`

**現象**：`gh run view <run> --job <id> --log-failed` 抓大型 job 日誌（上萬行）會先卡到被
harness 丟背景，最後曾觀察到回 `failed to get run log: stream error: CANCEL`（視情況而異）——exit 0、檔案只有那一行
錯誤，容易被誤當成日誌。

**做法**：

1. `gh pr checks <PR>` 取 job URL，尾段即 job id。
2. `gh api --allow-escape-sequences repos/<owner>/<repo>/actions/jobs/<job_id>/logs 2>&1 | sed 's/\x1b\[[0-9;]*m//g' > <scratchpad>/<id>.log`
   （不加旗標會因含終端跳脫字元被拒，exit 1、檔案為空）。
3. 先 `wc -l` 確認不是單行錯誤，再 grep 失敗行（如 `Z FAILED `、`Failed$|hook id`）並依測試名定位
   traceback。遇到 CANCEL 就換路，不要重試同一條指令。

## 7. zsh 的變數修飾符：`$var:` 後面接字母要用 `${var}` 包住

**規則**：Bash 工具底下是 zsh。凡是 `$var` 後面緊接冒號與字母的寫法——`git show $ref:path`、
`$host:$port`、`scp f $h:/dst`——一律寫成 `"${var}:..."`。

**理由**：zsh 把 `$var:x` 當成修飾符，不是「變數＋冒號＋字面字串」。實例：
`git show $ref:uv.lock` 噴 `ambiguous argument 'HEADv.lock'`——`:u`（轉大寫）吃掉了冒號，得到
一個不存在的路徑。會被吃掉的修飾符有 `:u` `:l` `:h` `:t` `:r` `:e` `:q` `:Q` `:a` `:A` `:P`
`:s` `:gs` `:&`；後面接數字或其他符號通常沒事，但不要賭，統一加大括號。

相關：第 1 節（glob 字元要加引號）與其「同源」小節（未加引號的變數不做 word splitting）。

同源：以 `=` 開頭的字詞（例如分隔線 `echo ====`）會被 zsh 當 `=cmd` 展開成命令路徑而報錯，這類字串用單引號包住。

## 8. macOS 的 BSD `sed` 不認 `\b` `\s`：要 word boundary 用 `perl`，替換後要對帳

**規則**：（主對話自己改檔時；被交辦的 agent 照第 9 節用 Edit）這台 macOS 的 `sed` 是 BSD 版，`-E` 下不支援 `\b`、`\s` 這類 GNU/PCRE 擴充。需要
word boundary 或 lookaround 的批次替換，用 `perl -pi -e 's/(?<!\w)old_name\b/new_name/g'`。

**理由**：不命中的替換 **exit 0 且檔案不變**，看起來像成功。實例：一次函式改名，第一輪 `sed`
完全沒生效；改用 perl 後，排除 `_` 的 lookbehind 又連 `test_` 前綴的方法名一起跳過，漏了 7
個，要另外處理。

**怎麼套用**：替換前後各算一次 `shasum`，或看 `git diff --stat`，證明檔案真的變了；批次改名後
再用獨立的 `grep` 掃舊名殘留，不採信 exit code。

## 9. 交辦會跑指令的 agent：先在交辦文規定指令的形狀

**規則**：交辦會跑指令的 agent 時，交辦文附上[交辦合約](https://github.com/Lee-W/maigo/blob/main/skills/harness-discipline/references/delegation-contract.md)的指標；指令形狀與被擋就停的五條條文在合約第 2、3 節。

**理由**：複合指令會被 harness 內建的安全檢查擋下——檢查器無法確定自己讀對了整條指令，就不能排除危險的刪除，即使那條指令本身沒有任何刪除動作。實例：agent 把整個 provider 的單元測試、`ruff check`、`ruff format --check` 與結尾的 `git status` 串成一條，被擋下；它依規定停手，三項驗收條件沒有結果，多耗一輪來回，拆成每次一條單純指令後全部順利跑完。同一輪另有一次漏了 `--directory`：`uv run` 在主 checkout 執行並在那裡安裝了套件（事後確認工作區乾淨）。

**改檔不走 Bash**：有 Edit 的角色改檔只用 Edit／Write，不在 Bash 裡用 heredoc、sed、perl 或腳本改檔。理由：auto mode 下這種改寫出現過被判成破壞性動作而擋下，那一輪等於白跑；交辦文明寫改用 Edit 工具、一次一處之後重派，一次通過。

### 下載並執行套件的指令

auto mode 下，交辦文要求 subagent 跑 `npx -y <pkg>` 這類下載並執行套件的指令時，整個 Agent 呼叫會在 spawn 前被擋下，且沒有說明原因。驗證 mermaid 之類產物時，交辦只要求讀檔做語法檢查（引號、括號配對、class 指到的節點 id 存在）；真的要 render，請使用者自己跑（`! npx -y @mermaid-js/mermaid-cli -i <file> -o <file>.svg`）或貼到 GitHub 預覽。不繞過。

相關：第 3 節（heredoc 與複合指令）、第 2 節的「harness 呼叫的測試指令是 argv」講的是別的事，與本節不重疊。

## 10. 平行派工時，停自己的指令只用 PID

**規則**：同一台機器上有多隻 agent 平行跑指令時，要停掉自己啟動的指令，只能用啟動時記下的那個行程 PID（或 harness 給的 task id）；不得用 `pkill`／`killall` 這類按名稱比對的方式。交辦文或交辦合約要寫到這一條。

**理由**：按名稱比對會殺到別人的同名行程。案例：兩隻 agent 各在自己的 worktree 跑工作，一隻誤跑了 pytest 後用 `pkill` 停掉，另一隻同一時間在別的 worktree 跑的整包 pytest 被殺（exit 144）。兩件事時間對得上，推定是被波及，沒有直接證據。下手的那隻回報寫「只針對我自己啟動的 pytest」——它無從知道別的 worktree 也有 pytest 在跑。

**怎麼套用**：

- 收到「測試中途被殺／exit 144／原因不明」的回報時，先查同時段其他 agent 的回報有沒有殺過行程，再判斷是不是環境或記憶體問題；確認是波及就只需重跑，不必當成 flaky 登記。
- 被波及的那次結果不可用，以完整跑完的那次為準。
