---
name: pr-sync-check
description: This skill should be used at the wrap-up of /maigo:quick, go, team or address-comments, when the current branch may already have an open GitHub PR, to check whether its title/description still matches the actual diff and draft an update if drifted. It never runs `gh pr edit`.
---

<!-- mkdocs-include-start -->

# PR Sync Check

**Owner Agent**: — (orchestrator 直跑)
**Consumers**: [`/maigo:quick`](https://github.com/Lee-W/maigo/blob/main/commands/quick.md) 收尾、[`skills/teammate-flow`](https://github.com/Lee-W/maigo/blob/main/skills/teammate-flow/SKILL.md)（`/maigo:go` / `/maigo:team` 的「Commit message draft」段）、[`/maigo:address-comments`](https://github.com/Lee-W/maigo/blob/main/commands/address-comments.md) 步驟 6 Finale。

## Why this skill exists

改動收尾時，現有流程落地 commit（訊息依 [`skills/commit-message`](https://github.com/Lee-W/maigo/blob/main/skills/commit-message/SKILL.md)），完全沒有回頭核對「這個 branch 如果已經開著一個 PR，它的 title/description 是否還符合現在的實際改動」。PR 的 title/description 常在多輪 review、追加 commit 之後跟原始描述脫鉤——reviewer 讀到的第一印象已經過期，但沒有任何收尾步驟會發現這件事。這個 skill 補上那個核對步驟，需要時草擬更新，但**絕不代跑 `gh pr edit`**——編輯既有 PR description 是使用者自己的動作，不是「開 PR」那個授權範圍的延伸（見下方「絕不自動編輯」）。

## 何時套用

改動完成、收尾階段，且當前 branch **可能**已經對應一個開啟中的 PR 時。三個既有收尾點套用：

- `/maigo:quick` 步驟 4（顯式驗證 passed、commit message 草擬前後皆可）
- `/maigo:go` / `/maigo:team`（經 [`skills/teammate-flow`](https://github.com/Lee-W/maigo/blob/main/skills/teammate-flow/SKILL.md)「Commit message draft」段，Taki 全綠後）
- `/maigo:address-comments` 步驟 6 Finale（這裡已知 PR 存在——步驟 1 的 pre-flight gate 已經核過，可以省略步驟 1）

沒有對應 PR 就直接跳過整個 skill，**不算失敗**——大部分 quick-fix / go / team 任務跑在還沒開 PR 的 branch 上，這是常態不是例外。

## 步驟

### 1. 判斷當前 branch 是否有對應的開啟中 PR

沿用 [`/maigo:address-comments`](https://github.com/Lee-W/maigo/blob/main/commands/address-comments.md) pre-flight gate 的既有慣例：

```bash
gh pr view --json number,title,body,url,state,headRefName,baseRefName,isDraft
```

`gh pr view` 不帶位置參數時會自動解析當前 branch 的 PR；exit 非 0 或回「no pull requests found」→ 視為沒有對應 PR，**跳過整個 skill，不印錯誤、不算失敗**。

`state` 是 `MERGED` / `CLOSED` → 同樣跳過（PR 已經結案，不需要核對描述）。

### 2. 對照現有 title/body 與目前的實際改動

抓目前 branch 相對 PR base 的實際改動（`baseRefName` 用步驟 1 抓到的值，不要假設是 `main`）：

```bash
git log <baseRefName>..HEAD --pretty=format:'%h %s%n%b' --no-merges
git diff <baseRefName>...HEAD --stat
git diff <baseRefName>...HEAD
```

把步驟 1 的 `title` / `body` 拿來跟這份實際改動對照，判斷是否仍準確反映現狀。常見的脫鉤形狀：

- description 講「還沒做完 / draft」，但實際 diff 已經是完整實作
- description 提到的檔案 / 範圍已經被拆掉、改名，或整段 revert
- title 只反映最早一版的改動，後續 review 追加的行為完全沒提到
- description 的 Breaking changes / Test Plan 段落跟目前 diff 對不上

**兩類漂移，逐句判斷是哪一類**：(1) 沒涵蓋新改動＝漏寫，讀者少知道一件事；(2) 描述的行為已不
存在＝**敘述錯誤**，讀者被主動誤導。第 2 類是多輪 review 的 PR 特有的——review 常常就是在改
行為，而 body 寫的是第一版行為。只問「新改動有沒有寫進去」只抓得到第 1 類。

做法：每輪把行為改掉之後，拿反面描述詞（`ignored` / `inert` / `no-op` / `never enforces` /
`silently` / `defaults to`）回掃 body，逐句判斷「這句現在還成立嗎」。案例：某 PR body 留著
「a group's own `timeout` is inert too」，而行為已改成 `__init__` 直接丟 `ValueError`
（apache/airflow #72786）——這句在多輪之前是對的，多輪之後變成敘述錯誤。

### 3. 不符 → 套 `github-title-description` 邏輯草擬新版，交給使用者

依 [`skills/github-title-description`](https://github.com/Lee-W/maigo/blob/main/skills/github-title-description/SKILL.md) 的 Title 規則與 Description 結構，用步驟 2 抓到的 commits/diff 草擬更新。重寫時沿用 `github-title-description` 的「沒有對應 issue 或已知限制時」：既有 body 裡的 issue 連結與已知限制依該小節的保留判準處理，對話提示在對話裡講，不寫進草稿檔。

**草稿正本是檔案**。先取得路徑（H1 就是 `--topic` 的文字）：

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/artifact_path.py" pr-update-draft \
    --topic "PR description update: <title> (#<n>)" \
    --url <PR url> --repo <owner/name> --owner mine
```

`status` 的處理照 [artifact-ownership](https://github.com/Lee-W/maigo/blob/main/skills/harness-discipline/references/artifact-ownership.md)。寫檔前讀 [`references/pr-update-draft-format.md`](https://github.com/Lee-W/maigo/blob/main/skills/pr-sync-check/references/pr-update-draft-format.md)，格式、模板與「舊文字取自哪裡」都以它為準。改少數句子用成對變更；整份重寫、刪除與縮短用 `## 新描述`。沒有過時就不建檔。

對話裡只印檔案路徑與改了哪幾處，不重貼全文。`/maigo:board` 刷新會在 PR 已照草稿改完時刪掉它。

**既有檔是舊形狀**（例如只有「新的 What 段」、或有自由的節）：先整份讀完，把仍有效的待辦搬到 `- **待辦**：…` 欄並告訴使用者，再改寫成現在的格式。

**PR 是別人的**（`scripts/pr_owner.py --url <PR url>` 查）就不寫此檔，更新建議維持在對話裡提出。

**絕不自動編輯**：不執行 `gh pr edit`，不論之前的動作有沒有被授權過開 PR。「開 PR」跟「編輯既有 PR 的 description」不是同一個授權——依
`skills/git-workflow/references/outward-ops-authority.md`「Creating a PR and editing an existing one's description are not the same authorization」那條規則，這裡只交出草稿，由使用者自己貼上。

### 4. 相符 → 一句話帶過

現有 title/body 仍準確反映現狀時，不用特別聲張——簡短一句「PR #`<number>` title/description 仍符合現狀」即可，不需要展開對照細節。

**但「相符」這個結論的證據門檻不能低**：下結論前必須已讀完 body **全文**，並逐句對照步驟 2 抓到的整條
branch 改動（`git diff <baseRefName>...HEAD`，不是只看本輪新增的 commit）。對 body 或 diff 跑關鍵字
grep、「沒搜到某個詞」都不構成相符的證據——它只證明已知的脫鉤形狀不存在，抓不到漏寫的新行為，也抓不到
沒被想到的敘述錯誤；步驟 2 的反面描述詞回掃只是輔助找出敘述錯誤，不能代替逐句對照。
（實例：某 address-comments 收尾只 grep 了幾個關鍵字就回報「描述不需要更新」，使用者追問後才完整讀全文
對照 branch diff；結論剛好相同，但第一次下結論時證據並不成立。）

## 補了新 commit 之後：回覆草稿、PR 描述、board 三樣一起核對

在一個**已經產過回覆草稿**（`.maigo/pr/<n>/reply-draft.md`）的 branch 上又補了 commit 時，收尾不能只回報「commit 好了」就停。主動核對三樣東西有沒有過期，並在回報裡**逐一各說一句狀態**，不等使用者問：

1. **回覆草稿**：有沒有哪一則回覆的說法被新 commit 推翻（例如草稿寫「I couldn't try it」，新 commit 已經實測過）；檔頭的 Local HEAD 也要更新到新的 commit。過期的當場改草稿。
2. **PR 描述**：有沒有句子過期、有沒有新行為要補，沿用上面步驟 2–4 的做法。已有 `pr-update-draft.md` 就更新同一份檔，舊文字一律取自 GitHub 上目前的 body，不取自上一份草稿。只產草稿交給使用者，邊界不變：不執行 `gh pr edit`。
3. **Work Board 上那一行**：board 的狀態來自 GitHub，commit 還沒 push、回覆還沒貼出去時不用改，但回報要明說「沒改、為什麼」。

做法：commit 之後、回報之前，先 `/bin/ls .maigo/pr/<n>/` 看有沒有 `reply-draft.md` 與 `pr-update-draft.md`；有就用這次改動的關鍵詞 grep 它與 `gh pr view <n> --json body`（grep 只用來找候選，結論仍依步驟 4 逐句對照）。worktree 裡的 `.maigo` 可能是本地目錄，而 board 在主 repo 的集中狀態目錄，兩邊都要看。

不核對的代價：照舊草稿貼出去的回覆會與已 push 的內容矛盾，reviewer 讀到的是過期說法。

## What this skill does NOT cover

- 開 PR 本身（`gh pr create`）——那是 [`skills/github-title-description`](https://github.com/Lee-W/maigo/blob/main/skills/github-title-description/SKILL.md) 的 Inputs 前提，不是本 skill 的事。
- 回覆 PR review comment——見 [`skills/github-reply-draft`](https://github.com/Lee-W/maigo/blob/main/skills/github-reply-draft/SKILL.md)。
- 真的執行 `gh pr edit`——本 skill 只產草稿，交給使用者自己貼。
