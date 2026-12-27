# GitHub Reply Draft — Comment Fetch & Triage Reference

Loaded on demand by [`commands/address-comments.md`](https://github.com/Lee-W/maigo/blob/main/commands/address-comments.md)
steps 2 and 4, and shared by [`commands/review.md`](https://github.com/Lee-W/maigo/blob/main/commands/review.md)
step 5 (learning wrap-up reuses the same fetch queries) — the verbatim `gh` / GraphQL queries
for pulling the three PR comment sources, and the triage-file template + routing table used
to turn selected comments into work items. Read this file when actually fetching comments
or writing the triage file.

---

## 抓取：三種意見來源的查詢指令

把三種意見來源都抓齊（orchestrator 直接跑 `gh`）：

- **Inline review threads**（diff 行上的留言，含已解決狀態）——用 GraphQL 才拿得到 `isResolved`：

  ```bash
  gh api graphql -f query='
  query($owner:String!,$repo:String!,$number:Int!){
    repository(owner:$owner,name:$repo){
      pullRequest(number:$number){
        reviewThreads(first:100){ nodes{
          isResolved isOutdated
          comments(first:50){ nodes{ author{login} body path line originalLine url } }
        }}
      }
    }
  }' -F owner=<owner> -F repo=<repo> -F number=<number>
  ```

  `<owner>` / `<repo>`：`gh repo view --json owner,name -q '.owner.login+" "+.name'`。

  `line` 在 outdated thread 上是 `null`（diff 已變動、舊錨點不在了），`originalLine` 仍保有留言當時的行號
  （實測 apache/airflow#74026：outdated 25 條裡 `line` 為 null 22 條、`originalLine` 為 null 0 條）。
  寫位置欄時見下方「回覆草稿檔模板」的 outdated 規則，**不要把 `null` 印成 `:None`**。

- **Review 摘要**（APPROVE / REQUEST_CHANGES / COMMENT + 整體留言）：
  `gh pr view --json reviews`

  > **注意**：`--json reviews` 的 review 物件**不含 `url`**——補一道 GraphQL 抓：
  >
  > ```bash
  > gh api graphql -f query='
  > query($owner:String!,$repo:String!,$number:Int!){
  >   repository(owner:$owner,name:$repo){
  >     pullRequest(number:$number){
  >       reviews(first:100){ nodes{ id state body url author{login} submittedAt } }
  >     }
  >   }
  > }' -F owner=<owner> -F repo=<repo> -F number=<number>
  > ```
  >
  > 回傳 `url` 格式 `<PR-url>#pullrequestreview-<id>`，供步驟 4 triage 檔與步驟 6 Finale 使用。

- **Conversation comments**（PR 對話串、非 diff 行上的留言）：
  `gh pr view --json comments`

  > `gh pr view --json comments` 回傳的 comment 物件**含 `url`**（格式 `<PR-url>#issuecomment-<id>`），
  > 可直接記下供後續使用。

### 使用者以連結指定單一討論串時：起草前先查現況

入口不是整批處理自己的 PR，而是使用者貼了單一連結（`#discussion_r…` 或 `#issuecomment…`）要你回那一串。
起草之前先用唯讀查詢（上面的 `reviewThreads` GraphQL 查詢，找出含該連結的那串；conversation 留言用 `gh api repos/<owner>/<repo>/issues/comments/<id>`）
列出並在回報裡寫明：

- 根留言是誰寫的、有哪些回覆、最後一則是誰回的；
- 該串是否已 resolve、由誰 resolve（只有 review thread 有 resolve 狀態，一般 conversation 留言沒有）。

判斷：

- 未 resolve，或根留言是使用者本人的 → 現況正常，直接起草。
- 已 resolve，而且根留言不是使用者的 → **先回報現況並問還要不要回**，再決定起草與否。
  不問就起草，起草與查核的成本會花在一則可能不會貼的文字上，貼出去還會通知串裡的人。

仍要寫時：不重述串裡其他 reviewer 已講過的點；新加的 nit 標明非必要。
整批處理自己 PR 時的 thread 狀態重抓見 `references/draft-shape.md`，不在此重複。

### review 的裁決選項要包含「回覆某一串」時：列選項前先查現況

`/maigo:review` 重審一顆使用者留過言的 PR 時，既有草稿裡可能有一則給作者的回覆。
把「回覆這一串」寫進裁決選項**之前**，先用上面的 `reviewThreads` 查詢確認該串的現況，
查詢結果與選項一起給使用者：

- 未 resolve → 照常列進選項。
- 已 resolve（不論根留言是誰的）→ 選項文字寫明「該串已 resolve」，預設不回；
  使用者仍要回才起草。

理由與上一節相同，再加一點：使用者是在選項上做決定的，選完才查到已 resolve，
等於讓他依過期的現況選了一次。（2026-12-17 實例：apache/airflow#77918 的回覆選項被選定後，
起草時才查到該 PR 的四串全部已 resolve。）

---

## Triage 檔模板（自己的 PR 是 `.maigo/pr/<id>/pr-comments.md`，別人的是 `.maigo/review/<id>/pr-comments.md`，路徑由 [`scripts/artifact_path.py`](https://github.com/Lee-W/maigo/blob/main/scripts/artifact_path.py) 算出，見 [`artifact-ownership`](https://github.com/Lee-W/maigo/blob/main/skills/harness-discipline/references/artifact-ownership.md)）

版面規範見 [`vim-friendly-artifacts`](https://github.com/Lee-W/maigo/blob/main/skills/vim-friendly-artifacts/SKILL.md)（版面、HTML 與路徑規則）。

```markdown
# PR comments: <PR title> (#<number>)

- **PR**: <https://github.com/OWNER/REPO/pull/NUMBER>
- **Branch**: <head> → <base>
- **Fetched at**: <ISO8601 UTC，用 `date -u +%Y-%m-%dT%H:%M:%SZ`>

## 選中的意見

- **C1** — inline src/auth.py:42 @reviewer — 「<截斷的 body>」 — <https://github.com/OWNER/REPO/pull/NUMBER#discussion_rID>
- **C2** — review REQUEST_CHANGES @reviewer — 「<截斷的 body>」 — <https://github.com/OWNER/REPO/pull/NUMBER#pullrequestreview-ID>
- **C3** — conversation @reviewer — 「<截斷的 body>」 — <https://github.com/OWNER/REPO/pull/NUMBER#issuecomment-ID>

## Work items

### W1 — 補 src/auth.py 的 None 檢查

- **Comments**: C1
- **Route**: /maigo:quick  ← rationale: 單檔、局部、機械性
- **Status**: pending

### W2 — error path 補測試

- **Comments**: C2
- **Route**: /maigo:go  ← rationale: 跨檔、要先看既有 test 結構
- **Status**: pending
```

範本裡的外部 URL 一律包成 `<URL>`（`OWNER`、`REPO`、`NUMBER`、`ID` 是占位符）；標題與清單前後留空行。這些版面只是範本約束，沒有 script 或 hook 擋。

## 回覆草稿檔模板

[`commands/address-comments.md`](https://github.com/Lee-W/maigo/blob/main/commands/address-comments.md)
步驟 6 把每條已處理 comment 的回覆草稿**寫成檔案**（檔案是正本；對話只印路徑與「在哪裡回」對照表）。
路徑 `.maigo/pr/<id>/reply-draft.md`（別人的 PR 是 `.maigo/review/<id>/reply-draft.md`），
由 `scripts/artifact_path.py reply-draft --owner mine|others` 算出。`status: same_topic`（PR 改了標題時是 `status: same_source`，H1 維持 `existing_topic:`）時以既有檔為底稿：先讀、用 `Edit` 局部更新，不整份 `Write`；仍成立的條目逐字保留，只更新事實，
新的 comment 附加在後，要移除的先在對話列出再移除（見 `commands/address-comments.md` 步驟 6）；例外是 `/maigo:board` 刷新，它直接移除自己 PR 草稿（`pr/<id>/`）裡 thread 已 resolved 且最後一則留言是你的那些節，事後列出。
刷新靠標題的 `— inline ·` 與 `- **連結**：` 行（冒號寫在粗體內也認）認出 inline 節，只移除由欄位行（粗體標籤加冒號的 `- ` 項目，標籤不限）、欄位的縮排續行、一個回覆 block 與結尾 `---` 組成的節；回覆 block 裡只要有任何標題行（`#` 到 `######`，或 `=` 底線）、連到這顆 PR 未 resolved 或對不上的 thread，或有連結欄位、帶留言連結的欄位行，就無法確定這一節到哪裡結束，整節保留；改標題或欄位行的形狀要同步改 [`scripts/reply_draft.py`](https://github.com/Lee-W/maigo/blob/main/scripts/reply_draft.py)。

版面規範見 [`vim-friendly-artifacts`](https://github.com/Lee-W/maigo/blob/main/skills/vim-friendly-artifacts/SKILL.md)；回覆內文放在 `text` fenced block 裡（外層 4 個反引號，回覆內含 `suggestion` 區塊時才不會被截斷），一段一行（不手動斷行）。
需要不只一句時，block 內的形狀是「結論一行、空一行、細節一行」（見 `SKILL.md` 的 Voice baseline）：「一段一行」管的是單一段落不折行，不是整則回覆只能有一段，兩者不衝突。
reviewer 的每個 inline thread 都給一個可貼的 `text` block；照改的意見回覆極短（一個詞或一句，例如 `removed`），不省略。只有純稱讚、單純同意這類沒有任何要處理或回答的 comment，或作者已在該 thread 回覆過的（備註「已回覆」），才列一節、標題尾端加 `· 不必回覆`，「回覆」欄寫 `不必回覆：無需處理`、不放 fenced block；判準見 `references/draft-shape.md`。改動沒有實跑時，每一節（含不必回覆的）都要有 `備註`。
要給使用者看、不貼給 reviewer 的話（例如「這則的改動沒有實跑 X」）寫在 block **外面**的 `備註` 欄。預設不加 attribution footer（見 `SKILL.md` Convention 6）。

`````markdown
# Reply drafts: <PR title> (#<number>)

- **PR**: <https://github.com/OWNER/REPO/pull/NUMBER>
- **Drafted at**: <ISO8601 UTC> · **Local HEAD**: <sha> · **Pushed head**: <headRefOid>

## C1 — inline · `src/auth.py:42` · @reviewer

- **在哪裡回**：inline thread——開下方連結，在該 thread 底下的回覆框貼上（不要開新的 review comment）
- **連結**：<https://github.com/OWNER/REPO/pull/NUMBER#discussion_rID>（thread 第一則 comment）
- **位置**：`src/auth.py:42`
- **前置條件**：先 push 再貼（修正只在本機）／無
- **Thread 狀態**：unresolved（產稿時重抓）
- **備註**：（可省略）給使用者看的話，例如這則的改動沒有實跑 X；不貼給 reviewer

````text
<回覆內文>
````

## C2 — review 摘要 · REQUEST_CHANGES · @reviewer

- **在哪裡回**：PR conversation 底部——review 摘要沒有獨立的回覆串，開頭寫 `@reviewer`，並引用要回應的那段
- **連結**：<https://github.com/OWNER/REPO/pull/NUMBER#pullrequestreview-ID>（該 review）
- **位置**：（整體 review，無行號）
- **前置條件**：無
- **Thread 狀態**：n/a

````text
@reviewer 關於「error path 缺測試」——…
````

## C3 — conversation · @reviewer

- **在哪裡回**：PR conversation 底部，可用該留言的 Quote reply
- **連結**：<https://github.com/OWNER/REPO/pull/NUMBER#issuecomment-ID>（該 conversation comment）
- **位置**：（對話串，無行號）
- **前置條件**：無
- **Thread 狀態**：n/a

````text
<回覆內文>
````

## C4 — inline · `src/auth.py:77` · @reviewer

- **在哪裡回**：回在該 inline thread（開連結，在 thread 底下的回覆框貼）
- **連結**：<https://github.com/OWNER/REPO/pull/NUMBER#discussion_rID>（thread 第一則 comment）
- **位置**：`src/auth.py:77`
- **前置條件**：無
- **Thread 狀態**：unresolved（產稿時重抓）
- **備註**：（可省略）改動沒有實跑 X 時寫在這裡

````text
removed
````

## C5 — inline · `src/auth.py:90` · @reviewer · 不必回覆

- **連結**：<https://github.com/OWNER/REPO/pull/NUMBER#discussion_rID>（thread 第一則 comment）
- **位置**：`src/auth.py:90`
- **回覆**：不必回覆：無需處理（純稱讚）
- **Thread 狀態**：unresolved（產稿時重抓）
`````

「在哪裡回」依來源寫死，不換說法：

| 來源 | 在哪裡回 |
|------|----------|
| inline | 回在該 inline thread（開連結，在 thread 底下的回覆框貼） |
| review 摘要 | GitHub 的 review 摘要沒有獨立的回覆串，回在 PR conversation 底部，開頭 `@reviewer`，並引用要回應的那段 |
| conversation | 回在 PR conversation 底部，可用 Quote reply |

**位置欄的規則**：先看 `isOutdated`。`isOutdated=false` 且 `line` 為 `null`（檔案層級 thread，
`line` 與 `originalLine` 皆 null）→ **位置**寫成 `<path>（整份檔案層級 comment，無行號）`，**不可**標成 outdated。

每節標題（`## C1 — inline · <path:line>`）裡的 `path:line` 與**位置**欄用同一個值（outdated 用 `originalLine`，檔案層級只寫 `<path>`）。

thread `isOutdated=true` 且 `line` 為 `null` 時，**位置**寫成
`<path>:<originalLine>（outdated，原本的行號）`；`originalLine` 也拿不到才寫
`<path>`（outdated，行號不可得）。**在哪裡回**補一句「該 thread 收在 Files changed 的 outdated 摺疊下，
直接開連結最快」。不准把 `null` 寫成 `:None`。範例：

```markdown
## C4 — inline · `providers/common/ai/docs/frameworks/index.rst:82` · @reviewer
- **在哪裡回**：inline thread——開下方連結，在該 thread 底下的回覆框貼上（不要開新的 review comment）；該 thread 收在 Files changed 的 outdated 摺疊下，直接開連結最快
- **位置**：`providers/common/ai/docs/frameworks/index.rst:82`（outdated，原本的行號）
- **Thread 狀態**：unresolved（產稿時重抓）
```

## 路由判斷

每個 work item 標一條 route + 一句 rationale：

| 訊號 | 建議 route |
|------|-----------|
| 單檔、局部、機械性（typo / rename / 補 type hint / 改字串 / 補一個 None 檢查） | `/maigo:quick` |
| 跨檔、動到行為、需要先探索或設計 | `/maigo:go` |
| 同 `/maigo:go` 但 work item 大且低風險、想省牆鐘 | `/maigo:team` |

**預設盡量走 `/maigo:quick`**——多數 review 意見是局部修正。
不確定 quick 還是 go → 偏 `/maigo:go`（多一輪探索 + 完整 9 項 review，往上靠較安全）。

### pushback 打的是提案還是類比

提案者常舉先例說服人（「這是 X 已經在用的 pattern」）。後續 reviewer 反對時，反對的對象
可能是**那個先例**，而不是提案本身——先例把它自己的包袱一起帶進了討論。

分辨方法：把提案**實際借走了什麼**列出來，逐項對照 reviewer 點名的顧慮：

- 顧慮落在借走的那些項目上 → 打的是提案實質，重新考慮設計
- 顧慮落在先例自己的其他性質上（用途、persona、約束來源）→ 打的是類比

實例：提案者建議把某欄位放寬並加進 `template_fields`，理由是「這是另一種 operator 已經在用
的 pattern」；另一位審查者回覆擔心兩種概念被混在一起（該類比的限制來源通常是系統參數，
與這裡的欄位是不同 persona）。查證發現實作只借了「接受可模板化的值、在 execute 時建出型別
物件」這個**形狀**，欄位仍是自己的，沒有任何被擔心的東西混進來——那次 pushback 打的是類比。

打類比時的正確回應是**澄清，不是改 code**：先說明現況（訴求已落地在哪幾個位置），再逐項
回應對方點名的顧慮為何不適用（借的是哪個形狀、沒借的是哪些）。不要因為有人說了「不」就
默認要動實作。

反過來的教訓：自己舉先例說服人時，先例愈大愈知名，愈容易被連帶質疑——舉最小的那個。

## 套用前的驗證紀律

**批次處理同一輪 review comment 時，事實會用兩種方式過期。** comment 裡的行號、次數、
對行為的敘述都是對 reviewer 當時看到的版本寫的，動手前一律重新實測，不要照抄：

1. **時間漂移**——branch 動過（rebase、或同批前面幾條的修法），行號與計數就不準；
2. **同批 comment 互相作廢**——收第 N 條時做的改動，可能讓第 M 條的敘述變成不實，而
   兩條是同一輪要收的。

第二種比單純行號錯更糟：照著已被作廢的句子去改，等於把一個新的不實敘述寫進去，而且
它看起來有 reviewer 背書，測試與 docs build 都不會抓到。**每收完一條，回頭掃一次同批
還沒收的**——這條的修法有沒有讓別條的前提不成立？特別是改了行為判準（誰會被轉發、
什麼時候 raise）的那種。發現某條被作廢，**不要照抄它的句子**，以現況重新推導，並在
回覆裡明說哪一句因為什麼修法而不再準確——reviewer 會想知道。reviewer 舉的例子本身也
可能是錯的（不只是過期），前提是他的宣稱，一樣要一手查證。

**Reviewer 建議的修法也要實跑驗證再套用。** 對方的診斷正確不代表順手給的建議修法沒有副作用
——reviewer 通常是在 diff 片段裡讀，沒有實際跑過修法對全量資料的效果。套用任何建議修法前，
先自己跑一次全量前後對照，不只驗 reviewer 舉的那個例子。若建議版本有副作用，改用安全的變體，
並在回覆裡明講具體反例（哪個輸入、變成什麼、為何誤判）——不要默默改成別的寫法讓對方以為你照做
了字面建議。回覆本身仍維持 Convention 1 的簡短：反例是對方需要的內容，驗證過程敘述不是，不要
把「我重跑過一次、結果一致」這類驗證敘述寫進 thread。

**Reviewer 要求在真實服務上驗證時，先把環境弄起來實跑，不要回「沒辦法試」。** reviewer 寫
「請在真實 server 上試一次再寫進文件」時，不要用官方文件的推論代替，也不要在回覆草稿寫
「I couldn't try it on a real server」。自己正要寫「文件沒說，所以請假設…」時同樣先停下。依序：

1. 查本機有沒有該服務；沒有就查能不能裝（套件管理工具、容器、headless CLI）。
2. 安裝動到使用者的機器，問過使用者一次再裝。
3. 實跑後，文件與回覆直接陳述觀察到的行為，不寫測試狀態（見 airflow-aware 的 docs-conventions）。

只有真的拿不到環境（要付費帳號、要特定硬體）才回「沒辦法試」，並寫明試過什麼、卡在哪。
實跑常多抓到讀文件抓不到的行為（錯誤欄位的實際型別、重複操作的副作用），所以不要把「沒環境」
當成可以寫進回覆的理由——它是要先解決的障礙。與上一段「建議修法也要實跑」互補：那段管 reviewer
給的修法，這段管 reviewer 要的驗證。

**「統一 / 清理」型 sweep 前先查 review threads。** 動到自己（或本輪 agent 鏈）沒寫過的行之前，
先用 `git log -L` 或查 PR review threads 追它為什麼長這樣——working tree 上「看起來不一致」的
地方可能是 reviewer 在 inline thread 指定、使用者已用 `fixup!` 落地的刻意改動。PR 進行中時，
review threads 是「現狀真相」的一部分；用「一致性」理由把它蓋回去，等於默默回退了 reviewer 的
要求。

## 禁用填充句的由來

`SKILL.md` 的 word-level conventions 禁用 `Acceptance pending your review.` 與
`You're right.` 這類開場——實例：一輪 address-comments 產出五則 thread 回覆草稿，每則都以
`Acceptance pending your review.` 收尾；接不接受本來就是 reviewer 的事，這句話零資訊量，
當場被要求禁用。
