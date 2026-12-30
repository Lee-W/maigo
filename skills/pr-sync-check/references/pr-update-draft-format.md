# PR Sync Check — PR 描述更新草稿的格式

`.maigo/pr/<id>/pr-update-draft.md` 是 PR title／description 更新草稿的正本。`/maigo:board` 刷新用
[`scripts/pr_update_draft.py`](https://github.com/Lee-W/maigo/blob/main/scripts/pr_update_draft.py)
判斷它是否已照著改完；改完才移除，**任何讀不懂的地方都讓整份檔保留**。寫檔前讀完本檔，直接套下面的模板。

## 規則

- 恰一個 H1，是檔案第一個非空行：`# PR description update: <PR title> (#<n>)`。
- H1 之後是條列中繼資料，一行一條 `- **標籤**：內容`，全形或半形冒號都收。可用標籤：`PR`、`Drafted at`（同行可帶 `Local HEAD`）、`前置條件`、`Title`、`改哪裡`、`為什麼要改`、`備註`。同一標籤只能出現一次。
- `Drafted at` 選填，script 只要求有寫就不可空，格式不限。`Local HEAD` 同樣選填，只能寫在 `Drafted at` 那一行；單獨成一行會讓整份檔讀不懂。
- `前置條件` 只放「貼這份草稿之前要先做的事」（例如先 push），script 不檢查它的內容。貼完之後還要做的事一律寫 `待辦`。`改哪裡`、`為什麼要改`、`備註` 同理，都只是說明；寫在這幾欄裡的待辦會跟著檔案一起被刪。
- `PR` 必填，值是完整 PR URL。
- `Title` 必填。值以「不變」開頭：檔內不可有 `## 新標題`。值以「改」開頭：檔內必須有一節 `## 新標題`，fence 內恰一行非空文字。
- 變更用成對的 `## 把這一句` 與 `## 換成`，緊鄰且順序固定；「這一句」也可寫「這一段」。多處變更在兩個標題後都加相同編號，例如 `## 把這一句（2）`、`## 換成（2）`；只有一處時不編號。
- 整份重寫改用恰一節 `## 新描述`，內容是完整的新 body。它不可與成對變更並存。
- `## 新描述` 怎樣算改完：兩邊的換行統一成 LF、去掉頭尾的換行後，要與目前的 body 逐字相同（行尾空白與 HTML 註解也算）。新描述要從現行描述整份複製後再改，不要重打沒改的段落。
- 只改標題時，可以只有 `## 新標題`。`Title` 是「不變」就至少要有一節變更。
- 每節恰一個頂格 fence，前後只能有空行。內文含 fence 時，外層用更多反引號。
- 舊文字逐字取自 GitHub 上目前的 body。
- 寫完草稿後，逐段確認每段舊文字在目前的 PR 描述裡逐字找得到（直接從 `gh pr view` 拿到的 body 複製，不要重打）；找不到就改到找得到為止，改不了就用 `## 新描述`。舊文字抄錯時，script 分不出「已經改掉」和「本來就不一樣」，新文字又剛好已在描述裡的話，草稿會被當成改完而刪除。
- 只新增文字時，把相鄰的既有句子當舊文字，新文字寫「原句＋新增句」。新文字不可為空。
- 刪除與縮短一律用 `## 新描述`。成對變更的新文字只要包含在舊文字裡（不計空白差異），整份檔就讀不懂、會保留。
- 多處變更時，兩處的新文字不可相同。
- 描述以外還有事要做，加一條 `- **待辦**：…`。`待辦` 刻意不在可用標籤內：有這一行的草稿會判成讀不懂而保留；事情做完後由處理的人拿掉這一行，下次刷新才依描述是否改完決定去留。
- 節外不寫散文、其他標題或 HTML 註解。草稿任何地方都不可留佔位（`<FILL`、`<待補`），否則整份保留。

## 模板：成對變更

`````markdown
# PR description update: PR_TITLE (#NUMBER)

- **PR**：<https://github.com/OWNER/REPO/pull/NUMBER>
- **Drafted at**：2026-01-01T00:00:00Z · **Local HEAD**：`0000000`
- **Title**：不變
- **改哪裡**：`## What` 的兩句。

## 把這一句（1）

````text
The operator retries once.
````

## 換成（1）

````text
The operator retries three times.
````

## 把這一句（2）

````text
Errors are logged.
````

## 換成（2）

````text
Errors are logged and re-raised.
````
`````

## 模板：整份新描述＋改標題

`````markdown
# PR description update: PR_TITLE (#NUMBER)

- **PR**：<https://github.com/OWNER/REPO/pull/NUMBER>
- **Drafted at**：2026-01-01T00:00:00Z
- **Title**：改
- **為什麼要改**：實作範圍比第一版大。

## 新標題

````text
Retry and re-raise operator errors
````

## 新描述

````text
## Why

Errors were swallowed.

## What

The operator retries three times, then re-raises.
````
`````
