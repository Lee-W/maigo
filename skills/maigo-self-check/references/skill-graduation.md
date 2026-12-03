# Maigo Self-Check — `/maigo:crystallize` Graduation Mechanics Reference

Loaded on demand by [`commands/crystallize.md`](https://github.com/Lee-W/maigo/blob/main/commands/crystallize.md) —
crystallize is the command that actually writes into `skills/`, so this reference extends
maigo-self-check's "touches skills/" domain with the detail specific to crystallize's own
steps: graduation-candidate criteria, the enforcement-ladder screen that runs before
the destination decision table, the destination decision table, the publicity
(sanitization) check, Anon's implementation checklist, and the interrupt/rollback matrix.
Read this file when executing the corresponding crystallize step.

---

## Step 2 — 挑畢業候選：criteria 細節

對每筆 entry 套以下準則，**全中才是候選**：

- **形狀是 convention / workflow / 規則**，不是一次性事實
  （✅「批次 PR review 純按行數升序」「回覆草稿給連結＋可複製內文」
  ❌「我叫 Wei Lee」「AppleScript date 屬性會 timeout」這類 atomic fact）
- **有明確 consumer**——某個 command / agent 載入它時會真的用到
  （能講出「這條畢業後該掛在哪個 command / agent 的哪一步」）
- **反覆性 signal**——描述含「以後都 / 每次 / 慣例 / 一律」，
  或多筆記憶指向同一主題、可合併成一個 skill 段落；
  帶 `seen_in` 的條目另以次數計：**`seen_in` 有兩個以上不同 PR 視為強反覆性訊號**
  （欄位定義見 [`docs/reference/memory.md`](https://github.com/Lee-W/maigo/blob/main/docs/reference/memory.md)）

**額外強訊號**：entry 自己標註了畢業意圖（如 `**How to apply**` 寫了
「未來可寫進 `<script>` / 降級此記憶」）——這類直接列為高優先候選。

**強制候選條目依落地狀態分流**：description 以 `強制候選 →` 開頭的條目（retro 或上一次
crystallize 標記的），不套上面三條準則；依 description 前綴與 body「**強制候選**」段的
「落地狀態」分三種：

- `強制候選 → 待篩選：`（沒有落地狀態欄）→ 列入候選池，走下一節的強制層級篩選
- 落地狀態「待實作」→ **不列入候選池**，只在 summary 提醒還沒做
- 落地狀態已寫明檔案 → 列入候選池，走下一節的「落地確認」，不重跑層級篩選

處理方式見下一節。

**排除**：`type: user`（身份事實）、`type: reference`（外部指針）、
以及任何一次性踩雷 fact。不確定形狀 → 不列為候選（寧缺勿濫）。

## Step 4 前置 — 強制層級篩選（每筆候選必答）

挑落點之前先問：這筆教訓能不能用比 skill 散文更高的層級消除？散文只有被讀到才生效，
跳過它不會有任何東西失敗。同一類錯誤一再被登記成多一段文字，就是這一步沒被問過。

| 層級 | 做法 | maigo 的例子 | 適用 |
|---|---|---|---|
| L1 結構 | 讓錯誤做不出來：由 script 交出唯一答案、清單只留一個來源、刪掉會被照抄的舊做法 | `scripts/artifact_path.py` 交出產物路徑；`hooks/legacy_artifact_path_check.py` 從 `_KNOWN_KINDS` import kind 清單，不重抄一份 | 錯誤來自「有兩種做法」或「兩份要手動同步的清單」 |
| L2 機器擋 | 錯誤一發生就擋下，訊息點名正確做法（該用哪個 script、哪個檔） | agent 在 session 裡的動作 → `hooks/`（如 `commit_trailer_check.py`）；maigo repo 的內容 → `scripts/validate_plugin.py` 的 check 或 pre-commit（如 `check_contributor_mirror`） | 判準寫得成程式，而且誤擋的代價可控 |
| L3 測試 | pytest 鎖住 `hooks/`、`scripts/` 的行為 | `tests/test_delegation_criteria_check.py` | 錯誤是程式行為退化 |
| L4 skill 散文 | 寫進 skill 本體或 `references/`（本檔下一節的各落點） | — | 需要判斷、寫不成程式判準的事 |

L2 裡 hook 與 skill 的分界沿用 repo 根目錄 `CLAUDE.md`／`AGENTS.md` 的「Hooks vs Skills
boundary」：失敗該擋下整個 turn 才用 hook；兩者都要時，skill 留一段說明為什麼、hook 做最小判準。
Codex manifest 不載入 Claude Code hooks，建議 hook 時要同時寫明 Codex 端由哪個 command 顯式執行。

**什麼算一個 class**：同類錯誤出現兩次以上才算——`seen_in` 有兩個以上不同 PR、retro `--pr`
經使用者確認的「規則存在卻漏擋」、或來源記憶 body 記了兩個不同日期的事件。只出現一次的教訓，
篩選結論可以直接寫「L4，未達 class 門檻（只出現一次）」。

**規則已存在卻再犯，本身就算重複**：候選要併進的 skill 已經寫了同一條規則，或來源記憶本來就是
`已畢業成 skill` 的降級指針、又因同一件事被重新記下——代表散文已經試過、沒有擋住。這種候選不論
出現幾次都視為 class，不得再走 L4 多加一段文字，除非寫明 L1–L3 為什麼都不可行。

**選低層級要寫理由**：propose 摘要的「強制層級」一行寫成
`L<n> <名稱>——<為什麼更高的層級不可行>`（L1 不必寫理由）。理由要指出具體障礙，例如「判準要讀懂
PR 討論的語意，regex 會誤擋」；「先寫散文看看」不算理由。

**結論是 L1–L3：記成強制候選，不在 crystallize 實作**。crystallize 的批次只跑
`validate_plugin.py` 與 `mkdocs build --strict`；改 hook、script、測試需要 pytest 與獨立審查，
所以這筆不進 🎀 愛音的 manifest，改由 orchestrator 在步驟 6 標記來源記憶，交給另一次 `/maigo:go`：

- description 開頭加 `強制候選 → L<n> <hook|check|test|結構>：`，後接原本的 description；
  MEMORY.md 該行同步改。原 description 已帶 `強制候選 → 待篩選：`（retro 標的）時，以新前綴
  取代它，不疊加；retro 寫在 body 的既有規則位置與事件日期保留，併入「真實樣本」
- body 末尾加一段（欄位都要填，沒有就寫「無」）：

  ```markdown
  **強制候選**

  - 要擋什麼：<一句話描述錯誤的形狀>
  - 真實樣本：<日期>，<出處：PR 號、commit 或文件段落>（至少兩筆；「規則已存在卻再犯」可寫一筆事件加既有規則的位置）
  - 建議層級：L<n> <機制>（例：L2 hook，PreToolUse／Bash）
  - 為什麼不更高：<理由；L1 寫「無」>
  - 交辦：`/maigo:go <一句任務描述>`
  - 落地狀態：待實作
  ```

- 真實樣本之後會成為公開 repo 裡的測試樣本：出處寫 PR 號、commit 或公開文件段落，不寫私人
  repo 名、本機路徑或個資；事件細節不宜公開時依下方「公開性檢查」泛化改寫
- 來源記憶**不退役**。之後的 crystallize 讀到這筆，先看「落地狀態」：仍是「待實作」就只在
  summary 再列一次，不 propose；寫了已落地的檔案時，進「落地確認」：
  - 在 maigo 的 checkout 內對 `origin/main` 跑 `git grep <該檔案或測試名> origin/main`；
    目前所在的 repo 不是 maigo 時，先確認使用者有沒有 maigo 的本機 checkout，
    **找不到就問使用者，不自行判定已落地**
  - 命中才 propose 退役或降級指針；降級指針寫 `— 已由 <檔案> 強制，詳見該檔`（不寫「已畢業成
    skill」）。這類處置在 manifest 裡沒有 skill 目的地，不交給 🎀 愛音，也不等 skill side 轉綠，
    由 orchestrator 在步驟 6 直接處理

**機制落地後的散文**：L1–L3 落地之後，原本的 skill 段落保留一兩句「為什麼」加一個指向強制
機制的連結；機制已經代勞的手工清單、逐項列舉要刪掉，否則兩邊會各自漂移。規則對應強制機制的
總表在 [`docs/reference/hooks.md`](https://github.com/Lee-W/maigo/blob/main/docs/reference/hooks.md)
的「規則與強制機制對照」；新檢查的測試要求見
[`docs/guides/contributing.md`](https://github.com/Lee-W/maigo/blob/main/docs/guides/contributing.md)
的「新增 hook 或檢查：先在真實錯誤上變紅」。

## Step 4 — 目的地決策表

- **目的地**（強制層級為 L4 時，先過落點決策表）：

  | 條目形狀 | 落點 |
  |---|---|
  | 一行講完的通用規則 | 併進既有 skill 本體的對應段 |
  | 帶案例敘事的 pattern | 既有 skill 本體加一行摘要；案例展開寫進該 skill 的 `references/<topic>.md` |
  | 語言通用慣例（不綁特定 repo，例如 pytest／mock／import 規則） | 對應語言層 skill（目前：`python-aware`）的本體或 `references/`；沒有對應語言層 → 留在記憶層，不要塞進 repo-aware skill |
  | 專案限定知識（如 Airflow 案例）；判斷句：規則換到另一個同語言 repo 仍然成立 → 不是專案限定，改走上一列 | 對應 repo-aware skill（如 `airflow-aware`）的本體或其 `references/`，**不進通用 skill** |
  | 自成一群的新慣例 | 先評估能否掛進相近既有 skill 的 `references/`；真的無處可掛才 `新建 skill <name>`（給建議 name + 一句 description + 預定 owner / consumer） |

  **帶 `category` 的條目**：預設目的地是
  [reviewer-comment-taxonomy](https://github.com/Lee-W/maigo/blob/main/skills/strict-review/references/reviewer-comment-taxonomy.md)
  中該類「對應規則」所在的檔，再依上表的落點判斷細化：語言通用 → `python-aware`；repo 限定 →
  該 repo-aware skill 的 `references/`；跨語言 → strict-review 的 `references/`（例：
  `pre-pr-sweeps.md`）。對應規則為「無」時，提議在 strict-review 的 `references/` 新增段落（`domain-knowledge` 例外，見下）。
  隱私檢查與公開性檢查照常執行；PR 號屬公開資訊，私人細節仍依閘門處理；reviewer 與作者的
  人名與 GitHub login 不寫進記憶、skill 或 reference 的內容，只留 PR 號與類別。

  **`category: domain-knowledge` 的條目**：畢業時只能進對應 repo 的 aware skill（或其
  `references/`），不進通用的 `skills/strict-review`、`skills/python-aware`；沒有對應 aware skill 就
  留在記憶層。上面的隱私檢查與公開性檢查不因此放寬。

  **併進優先**：落點預設先試「併進既有 skill / references」，新建 standalone skill 是
  last resort——避免 skill 增殖、控 context 成本。連「自成一群的新慣例」也先問能否掛進
  相近的既有 skill，而不是一律新建。

  **尺寸預算**：目的地 SKILL.md 本體超過 ~150 行時，預設改走 `references/`——
  本體留摘要與觸發條件，展開內容放 references 檔（progressive disclosure：
  SKILL.md 觸發就付 token，references 檔被 Read 才付）。

  **落點必須真的在 maigo plugin repo 裡**：propose「併進既有 skill」前，先確認
  目標 skill 的檔案路徑落在 maigo plugin repo 自己的 `skills/` 目錄下（`ls` 該
  路徑 + 確認它在 maigo repo 樹內），不能只看 `Skill` 工具列出的名字或
  `git remote -v` 的 URL——使用者機器上可能還有其他掛了 skill 的地方（例如
  `~/.claude/skills/` 底下的個人 skill、或某個未初始化、`origin` 剛好也指到
  maigo GitHub URL 的無關 scratch repo），光看名字或 remote URL 容易誤判成
  「maigo 自己的另一份 checkout」。crystallize 的 validate_plugin.py /
  mkdocs build --strict 只驗證得到 maigo repo 自己的 `skills/` 樹，畢業進其他
  地方的 skill 完全不會被這兩道驗證覆蓋到，等於整個 skill-side 驗證形同虛設。
  確認落點不在 maigo repo 裡 → 該候選跳過（留在記憶層），不要硬套用這份
  checklist 的機制。

  **內容引用的符號與機制必須已經在 target repo 的 upstream**：畢業前，對來源
  記憶裡點名的每個符號、函式、旗標，在 target repo 跑
  `git grep <symbol> origin/<default-branch>`。只存在於本機未 push 或未合併
  commit 的符號，不能寫進 skill——skill 會被別的 repo 與別的 session 讀到，引用
  一個還不存在的機制等於寫下假事實。該筆（或該筆裡引用那個符號的部分）留在
  記憶層，等合併後再提。實例：一筆 provider 的程式碼慣例引用了一個只在未 push
  commit 裡的 helper，`origin/main` 查無命中，只畢業同一組候選裡不依賴它的
  另一半。

## Step 4 — 公開性檢查

**公開性檢查**（propose 前先跑，每筆候選都做）：

掃來源記憶 body，對照下列四類敏感內容：

- 私有專案名（不宜公開的內部 / 客戶專案代號）
- 個資（姓名以外的個人識別資訊、聯絡方式等）
- `~/...` 或其他本機絕對路徑
- 不宜公開的事件細節

命中任一類 → **預設把該段泛化改寫**（去識別化 / 抽象成通則），並在 propose 摘要加一行：

> 公開性檢查：命中 `<類別>`，已泛化改寫如下——[改寫後內容]

使用者確認的是**消毒後版本**，不是原始私密文字。使用者仍可在「修改方案」裡進一步調整改寫。

沒命中任何類別 → 在摘要加一行：`公開性檢查：通過` 帶過。

## Step 5 — 🎀 愛音實作 checklist

對 manifest 每一筆，走 repo 既有的
[**Add New Skill Checklist**](https://github.com/Lee-W/maigo/blob/main/docs/reference/skills.md#add-new-skill-checklist)
（不在此複製 spec，指向它就好）：

1. `skills/<name>/SKILL.md`（frontmatter `name` == 目錄名、內文含 `<!-- mkdocs-include-start -->`）
2. `docs/skills/<name>.md` include shim
3. `mkdocs.yml` 的 `Skills (source):` 段加一條
4. `docs/reference/skills.md` catalog 加一列（Owner / Consumers / 摘要）
5. 在 owner agent / command 的 prompt 加引用（若 manifest 指定了 consumer）

「併進既有 skill」的那幾筆只 Edit 目標 `SKILL.md` 加一段（落點是 `references/` 的，
本體加一行摘要 + 新增 / Edit 該 references 檔），跳過 1–4 的新建。
跨檔 link **一律用絕對 GitHub URL**，遵守
[`skills/doc-link-convention`](https://github.com/Lee-W/maigo/blob/main/skills/doc-link-convention/SKILL.md)——
dual-context 檔的相對 link 會炸 `mkdocs build --strict`。

**窄範圍檢查項目要 scope-gate 或降級成 case study**：畢業進常駐 checklist 檔案
（例如 `airflow-aware/references/review-checks.md` 的 §10.x）的新項目，若只適用於
特定功能區塊或特定檔案（不是每次 review 都相關），要嘛比照該檔案裡已有 scope gate
的項目（例：「若 diff 觸及 `<特定檔案清單>`才觸發」）加一個明確的觸發條件，要嘛
直接寫成該檔案裡的 case study 段落（需要時才讀，不是每次都列出來的編號項目）。
沒有 scope gate 的窄範圍規則會在每次 review 都出現，稀釋 checklist 的訊噪比——
實例：crystallize 畢業一筆 partition/backfill tz-boundary 測試慣例時，一開始寫成
沒有 scope gate 的 §10.7，被使用者指出「太 specific 了」後改列為 case study。

## 新開檔案前：誰會單獨載入它？（併進既有檔 vs 新建）

新增獨立檔案（新的 `references/*.md`、新 skill、獨立 docs 頁）的唯一理由是**有人要單獨載入它**——程式 import、skill 指定讀取、docs 站獨立成頁，或讀者會單獨去找。只為了讓原檔短一點或結構整齊，就併成既有檔的一節（用 `##` 分節）。

判準一句話：**「誰會單獨 Read 這個檔？」**答不出具體的消費者，就不拆。沒有消費者的獨立檔只是多一條要維護的連結、多一筆要進 docs 清單的項目。已存在且有明確用途的檔搬位置沒問題，但不要因為搬動順手再拆。

## 中斷 / rollback 處理矩陣（atomic：skill side 綠才動 memory）

- **使用者在 propose / confirm 階段打斷 / 取消**：尚未委派愛音 → 不寫任何檔；
  回報「未畢業，已取消」。manifest 作廢；已確認要記成強制候選的筆數**也一併作廢**（標記是
  步驟 6 才寫，取消就不寫），摘要提醒使用者這些筆下次 crystallize 仍會被篩選。
- **skill side 驗證紅（validator 或 mkdocs strict）或爽世擋下**：愛音依
  failure-handling 重修；**在 skill side 轉綠前，orchestrator 不退役任何靠 skill 承接知識的來源記憶**（強制機制已落地的退役不在此限）——
  記憶是知識的最後一份拷貝，skill 沒寫成就退役會讓知識消失。
- **批次中部分成功**：愛音回報哪幾筆綠、哪幾筆卡住。orchestrator **只退役綠的那幾筆**
  對應的來源記憶，卡住的 entry 維持原狀。
- **skill 已綠但退役記憶失敗**：skill 保留（已驗證綠），回報記憶層退役失敗，
  該 entry 維持原狀；不留半成品。
- **同名 skill 已存在但使用者選了「新建」**：propose 階段就額外 AskUserQuestion——
  `改成併進該既有 skill` / `換個 skill name` / `取消這筆`，再寫進 manifest。
- **標記強制候選失敗**（Edit 來源記憶或 MEMORY.md 失敗）：該筆維持原狀、回報失敗；
  不影響同批其他筆的 skill 寫入與退役。
