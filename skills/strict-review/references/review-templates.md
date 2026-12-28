# Strict Review — `/maigo:review` Output Templates Reference

Loaded on demand by [`commands/review.md`](https://github.com/Lee-W/maigo/blob/main/commands/review.md) —
the markdown skeletons for the review rubric (🩵 Tomori's step 2 output) and the
three report shapes (single PR/branch/range, multi-PR batch roll-up, bilingual). Read this
file when writing the rubric or assembling the final report.

---

## Review rubric 骨架（`.maigo/review/<id>/rubric.md`，自己的 PR 是 `.maigo/pr/<id>/rubric.md`，路徑見 [`pr-context-cache`](https://github.com/Lee-W/maigo/blob/main/skills/pr-context-cache/SKILL.md) 或 `scripts/artifact_path.py`）

版面規範見 [`vim-friendly-artifacts`](https://github.com/Lee-W/maigo/blob/main/skills/vim-friendly-artifacts/SKILL.md)（版面、HTML 與路徑規則）。

```markdown
# Review rubric: <PR title>

## 這個 PR 應該做到什麼（acceptance）

從「為什麼要有這個改動」推導，與報告的 PR 摘要一致；動機查不到就照實寫「PR 沒說明動機」，不代編。

1. <期待行為 1>
2. <期待行為 2>

## 應該涵蓋的 edge case

- <case 1>
- <case 2>

## 可接受 / 不可接受的 trade-off

- 可接受：<例：暫時 hardcode 設定值，下個 PR 抽出來>
- 不可接受：<例：略過 input validation>

## Description 沒講清楚的地方（需要 author 補答）

- <模糊點 1>
```

骨架的標題與清單前後各留一個空行（版面規則 6）；這是範本約束，沒有 script 或 hook 擋，寫的人要自己守。

重審的 rubric 在「應該涵蓋的 edge case」裡，替上輪每條 must-fix 各加一行「修法本身會不會引入新失敗（新的 except 範圍、新分支、新預設值）」，做法見 [`re-review-details.md`](https://github.com/Lee-W/maigo/blob/main/skills/strict-review/references/re-review-details.md)。

## 輸出

報告正文先寫到 scratchpad，再交
[`scripts/review_report.py publish`](https://github.com/Lee-W/maigo/blob/main/scripts/review_report.py)
產生最新 `.maigo/review/<id>/review.md`（自己的 PR 是 `.maigo/pr/<id>/review.md`）。所有版型共用檔頭；不是讓每個模型自行
猜 review 時間。報告正文不放 HTML、不手寫目錄或 anchor，版面規範見
[`vim-friendly-artifacts`](https://github.com/Lee-W/maigo/blob/main/skills/vim-friendly-artifacts/SKILL.md)。orchestrator 讀回最終檔案呈現，檔案與對話使用同一份內容。

共用檔頭由 publisher 產生，鍵值行之間各隔一個空行；`Author` 只在有 `--author` 時出現，`送出形式` 一開始是「尚未決定」（裁決 gate 之後由 `review_report.py set-send-form` 寫入，值是 `gh pr review` 的旗標名，與 verdict 各自一個值），`已看完` 一開始是「尚未確認」：

```markdown
# Review: <title>

<!-- maigo-review: {...} -->

**Source:** <canonical PR URL / branch / range>

**Author:** <@login / git author>

**最後 review：** <ISO 8601，含時區>

**Reviewed commit:** `<full SHA>`

**Verdict:** <verdict>

**送出形式：** <approve | comment | request-changes | 尚未決定>

**已看完：** 尚未確認
```

第二行的 `maigo-review` 註解是 parser 依賴的 marker（白名單見 `vim-friendly-artifacts`），後面接一行 JSON，不要手改。檔頭之後直接是正文的第一個 H2，沒有目錄。

發佈時顯式提供 `--mode`、`--checklist-items` 與 `--verification`，讓 metadata 記錄實際審查範圍；
略過的項目不算已查，舊版無 coverage 不算完整審查。正文照實列出 skipped／unavailable 的驗證，
不可為了讓同 head 可復用而補填 `passed`。模式與復用契約見
[review-modes](https://github.com/Lee-W/maigo/blob/main/skills/strict-review/references/review-modes.md)。

同一 source 只保留最新完整 report。舊的同 source report 在新檔寫入成功後清除；
歸屬不明、其他 PR、草稿與手寫筆記不刪。最後 review 時間在重審才改，刷新 board、
標「已看完」不會改它。呼叫與清理範圍見
[`commands/review.md`](https://github.com/Lee-W/maigo/blob/main/commands/review.md)。

### 單一 PR / branch / range（預設）

```markdown
## 這個 PR 改了什麼、為什麼

**為什麼：** <問題或動機；標明出處（PR 描述／issue／commit message），並標明是「作者的說法」還是「我們核對過」；疊在別的 PR 上時一併說明>

改動前（紅色是會壞掉的地方）：

```mermaid
flowchart TD
    A1["<元件或檔案>"] --> A2["<問題發生處>"]
    classDef problem fill:#fee2e2,stroke:#dc2626,stroke-width:2px,color:#7f1d1d
    class A2 problem
```

改動後（綠色是這個 PR 改動或新增的地方）：

```mermaid
flowchart TD
    B1["<元件或檔案>"] --> B2["<修法>"]
    classDef changed fill:#dcfce7,stroke:#16a34a,stroke-width:2px,color:#14532d
    class B2 changed
```

**改了什麼（括號內是改在哪）：**

- <行為層面的改動 1>（`<path>` 或 `<path>:<line>`）。為什麼：<一句>
- <行為層面的改動 2>（`<path>`）。為什麼：<一句>

**作者自己列的 known issues：** <PR 描述有列才寫；沒有就省略這行>

## Context（🐱 樂奈）

<PR 摘要以外的周邊 context 一段：base 的狀態、相關 PR／thread、CI 狀況；不重複 PR 摘要>

## Rubric（🩵 燈）

<rubric 摘要——詳見同目錄的 rubric.md>

## Verdict（🟡 爽世）

APPROVE | APPROVE_WITH_NITS | NEEDS_CHANGES | BLOCKED（判定規則見 [`output-format.md` 的「Verdict 判定與詞彙對照」](https://github.com/Lee-W/maigo/blob/main/skills/strict-review/references/output-format.md)）

### Must-fix

- ...（對應 rubric 哪一條）

### Should-fix

- ...（非阻擋；沒有就寫 `(none)`）

### Nit / Evidence pending

- ...

## Verification（🟣 立希）

- `<cmd>` — exit <n> — <result>

## Bottom line

<一句話總結>
```

**報告正文引用同一次 review 的 rubric 時，寫檔案相對路徑**：rubric 與 review 同目錄，所以寫裸檔名 `rubric.md`（獨立成行、成為清單項、或包反引號，不緊貼中文標點）。不要照抄 pr-context-cache 印出的 `rubric:` 行——那是給程式讀的 repo-root 相對路徑（`.maigo/review/<id>/rubric.md`），在 `.maigo` 裡面開檔時 `gf` 解析不到。正例：`- 詳見 rubric.md`；反例：`- 詳見 .maigo/review/1/rubric.md`。已寫成後者的舊報告用 `scripts/rewrite_note_paths.py` 整理（預設乾跑）。

PR 摘要的規則（單一 PR 與雙語版的英文 detail 都適用）：

- 每項改動以行為描述，**每項附改在哪的檔案**（括號內放路徑或 `file:line`），並**每項附一句為什麼**；不寫成純檔案清單。
- 摘要排在 Context 之前。查不到動機時，「為什麼」寫「PR 沒說明動機」，並把它列進 rubric 的「Description 沒講清楚的地方（需要 author 補答）」，不得代編。
- Review 報告的 Mermaid flowchart 預設用 `flowchart TD`（由上往下），包含改動前後圖與其他補充流程圖，避免橫向圖過寬、渲染時整張縮小而難以閱讀。只有橫向確實更清楚、且圖寬不會迫使文字縮小時才用 `LR`；圖仍過寬時先縮短節點文字或拆圖。
- mermaid 圖放在「為什麼」之後、條列改動之前，預設畫改動前 → 改動後的 flowchart 對照：兩個獨立的 mermaid 區塊上下排，各自前面一行小標（「改動前：」「改動後：」）；每個區塊只畫一張圖，不用 subgraph 把前後並排塞進同一張。改動前圖把會壞掉、或 PR 要修的節點用 `classDef problem fill:#fee2e2,stroke:#dc2626,stroke-width:2px,color:#7f1d1d` 標紅；改動後圖把這個 PR 改動或新增的節點用 `classDef changed fill:#dcfce7,stroke:#16a34a,stroke-width:2px,color:#14532d` 標綠（再以 `class <節點id,...> problem|changed` 套用）；沒改動的節點不上色；小標寫明顏色的意思。節點文字標出對應檔案或元件。節點只放 PR 描述或 diff 能證實的東西，不代編流程；行為改動很小（純 rename、docs typo、依賴升級）時省略圖，並在「為什麼」後寫明省略原因。節點文字不放 HTML 標籤。節點文字一律用雙引號包起來（`A1["文字"]`）：沒加引號時，保留字（如 `default`、`end`）、`=`、底線開頭的名稱在部分 renderer 會報語法錯誤；文字本身不得含雙引號。
- 增量 review 時，若 PR 本身的 patch 沒變，沿用上次這段，只補新 commit 的改動。
- 多 PR roll-up 是對話內的一頁總結，不加摘要與圖；逐顆報告才有。

### Head moved after this review

發佈前一律再查一次 `gh pr view <n> --json headRefOid`。值與審查時不同，就在正文最末
附這個 H2，並以 publisher 的 `--head <審查的那個完整 commit hash>` 發佈（publisher 要求完整 hash，
短 SHA 會被拒）——不是現在的 head：

```markdown
## Head moved after this review

This report covers head `<reviewed short SHA>` only. At publish time the head is
`<current short SHA>` (<force-push / new commit `<sha>` "<subject>">, touching <files or scope>).
The new head has not been reviewed — re-check before submitting.
```

**為什麼**：用新 head 發佈，board 會把未審的 commit 當成已審；用審查的 SHA 發佈，board 才會
判為 `↩︎ 回你的球`，提醒重審。

> 案例（2026-10 batch）：7 顆 PR 在審查後、發佈前被推新 head（force-push 或追加 commit），
> 都以此 H2 ＋舊 SHA 發佈，交由 board 判為 `↩︎ 回你的球`。

### Refreshing a draft against the PR's current thread state

When trimming a review draft (body items or per-thread replies) against what the PR
already has, an item stays in the draft until **the user** has responded on that thread.
An author reply only proves the other side moved; it doesn't mean the user's concern was
handled, so it is not a reason to drop the item. Drop an item only when the thread is
resolved or its last comment is the user's own.

How to apply: fetch threads via GraphQL `reviewThreads` (REST has no `isResolved`) and read,
per thread, whether it is resolved and who wrote the last comment. Also list what the
user's pending (unsubmitted) review already contains, so inline comments aren't queued
twice. The Work Board's possession rules (a submitted review, approve included, with no
new activity afterwards parks the PR in ⏳; new author activity flips it back to 👀) are in
[`work-board`](https://github.com/Lee-W/maigo/blob/main/skills/work-board/SKILL.md) §2 and
already cover the board side — this note covers only what a *draft* should keep.

### Someone else's PR with only should-fix or nit findings: draft APPROVE and carry the evidenced ones inline as non-blocking

When a review of another contributor's PR ends as "approve with nits" and nothing is must-fix (docs gaps, wording, a missing one-clause mention), the verdict is APPROVE_WITH_NITS (see [`output-format.md` 的「Verdict 判定與詞彙對照」](https://github.com/Lee-W/maigo/blob/main/skills/strict-review/references/output-format.md)), the review draft is an approve, and the should-fix and nit findings that have run or read-the-code evidence go into `inline-comments.md` as non-blocking suggestions, with the nits capped at two or three (see "Keep the inline nits to two or three" below). A review that was run and mutation-tested should not go out as a bare approve that looks like a rubber stamp. The send-form default below ("rank \"empty-body approve, no inline\" first": a maintainer has already approved, or the author is a maintainer) takes precedence over this section when it applies. Anchor each finding on the `+` line that introduces the behavior; a finding with no diff line to anchor on follows item 4 of "Draft hygiene" below (the draft body is only a summary for the user and nothing is sent from it), so tell the user those in the terminal. A nit without evidence is still left out, and a PR with many nits is still collapsed to the few with evidence (see `review-judgment.md` §32).

**Why**: approving keeps the author from paying an extra cycle for a nit, and marking each comment non-blocking keeps it from reading as a request for changes. The comments are what show the PR was actually read. The typical case is a gap the PR merely exposed rather than introduced, which a maintainer can also fold into a follow-up of their own.

How to apply: write each nit or should-fix as a short inline comment that says up front it is non-blocking (for example "Non-blocking:" or "Nit:") and leaves the call to the author; the verdict is APPROVE_WITH_NITS. Offering a follow-up branch or worktree for the same gaps is an extra option for the user, not a replacement for the inline comments; opening it and pushing it is the user's action, and stack it on the PR head only when the edit depends on the PR's change. If the user asks for a particular nit to be left out, leave it out.

**When the only defect is an inaccurate sentence in the PR description or commit message, the verdict is not NEEDS_CHANGES.** If the code, the tests and the docs are all correct and every must-fix item concerns the wording of the description or commit message, send the review as APPROVE (or COMMENT) and move the wording point into the non-blocking section. The description becomes the squash commit's body, so it is worth pointing out, but it should not block correct code from merging. Keep NEEDS_CHANGES for defects in behavior, tests or documentation correctness. Evidence is one ruling by the user (apache/airflow #77159, where an independent maintainer also approved and raised the same wording point), so apply it to description-wording-only cases and do not stretch it further; a description claim that would mislead what the reviewer checks stays a must-fix under the "PR title/description is a contract" pattern in `recurring-patterns.md`.

**When the local report has a must-fix, the sent inline comments carry the must-fix items plus at most two or three nits.** The remaining nits, and inferred problems from reading the code that cannot be shown to be reachable, stay in the local report and are not sent; reconsider them in the next round, after the must-fix items are handled. Compared with what was actually sent, two PRs showed the same trade-off: on #74583 (local verdict BLOCKED) 6 of 7 must-fix items were sent and none of the 5 nits or 2 inferred problems; on #77529, 1 of 2 must-fix items and none of the 5 nits. With no must-fix, the default above still holds: the evidenced nits (at most two or three) and should-fix items go inline as non-blocking suggestions under an APPROVE_WITH_NITS verdict, except where the "rank \"empty-body approve, no inline\" first" default below applies. The `commands/review.md` §4.5 gate is still asked item by item; this rule only sets which option is listed first.

The must-fix items that were left out in those two PRs (a clear-boundary case in one, a PR-description claim in the other) share no feature, so the user decides each one; do not infer a rule from them. One possible reading, from a single data point (#77529): the omitted must-fix there was a PR-description claim that held only on one version, which might mean wording-type findings are also not sent. That is an inference by whoever compiled this note, not a rule the user stated.

**Keep the inline nits to two or three, whether or not there is a must-fix.** This is the one cap on inline nits; the rules above and item 2 of `review-judgment.md` §32 defer to it. Beyond the must-fix items (if any), `inline-comments.md` carries at most two or three nits, chosen as the ones the reader would be misled by if the author did not change them (a document that contradicts the current behaviour, a contract that is not stated). Question-form comments, line length, traceback presentation and test details such as a `skipif`, points another reviewer already raised, and PR-description, docstring-wording or test-rename suggestions stay in the local `review.md` and are not drafted as inline or body. To speak to an already-raised point anyway, reply in the original thread with "+1, reproduced on this head: …" and your own command and result from the same head; without your own reproduction, do not write "reproduced" and do not send a bare agreement (apache/airflow #75404). List the items left out in the conversation so the user can add any back. A round with only nits (APPROVE_WITH_NITS) uses the same filter and cap. Evidence: on #77015 the draft had 12 inline comments and 4 were sent (one must-fix, one `suggestion` the user added, two nits: a document that no longer held, and a resume function that did not check `decision.action`); among the ones left out were four question-form comments, the changelog one, three nits on line length, traceback and `skipif`, and a docstring point another reviewer had raised (the source note's own count of 8 left out does not match this list, so no total is given here). On #76381 (nits only) the local verdict put two points in the body and three inline; two inline comments were sent (a doc that missed a retry difference, and a "must never raise" comment that disagreed with the code) and the description-out-of-date point, the docstring and the test-rename suggestion were not. This is the orchestrator's inference from two samples; the user did not explain each choice.

**When a maintainer has already approved, a must-fix goes out as a COMMENT with an empty body.** The local `review.md` keeps the real verdict; its send form is recorded as comment (`set-send-form --send-form comment`, shown in the `review.md` header), and `draft.md` carries no blocking explanation, with the must-fix only in the inline comments. The rule and its limits (and the single-test-gap downgrade) are in `review-judgment.md` §32 item 1; with no maintainer approval the earlier form is unchanged.

**When a nit needs the author's own judgment, suggest a COMMENT first and approve after the change (one sample, #76381).** If the verdict is APPROVE_WITH_NITS but at least one nit is not a `suggestion` block the author can apply directly (a documentation paragraph to add, code to move), write the local verdict as it is, record the send form as comment (`set-send-form --send-form comment`, shown in the `review.md` header), and make the body one short phrase (for example "a few nits. but mostly good"); the approve (empty body) is drafted in the round after the author has changed it. When every nit is a directly applicable `suggestion` block, approve straight away. NEEDS_CHANGES and BLOCKED do not follow this. Neither does a PR covered by the "rank \"empty-body approve, no inline\" first" default below. Evidence: #76381's local verdict was to send an approve; the user sent a COMMENTED review with that body and two inline comments that each needed the author's work, the author changed them two days later, and the user approved with an empty body and merged. Contrast #77624, whose two nits were both `suggestion` blocks and were approved at once. Reason (inferred from one sample, not given by the user): approving first releases the unchanged version, while a comment first lets the reviewer see the change before releasing it.

**When the local report has no must-fix, and either a maintainer has already approved or the author is a maintainer, rank "empty-body approve, no inline" first at the send-form gate.** The local verdict is APPROVE_WITH_NITS; the nits and the non-blocking questions stay in the local `review.md`, and the draft carries no inline comments and no body. The other options (approve with one inline) are still listed and the user decides. A PR with a must-fix does not follow this.

- **Check who approved.** "Already approved" means a maintainer's (committer's) approval. An approval from a non-committer does not count as "already approved" (one sample, apache/airflow #79427: the only approval was a non-committer's, the report had should-fix items, and the user chose approve plus three inlines).
- **A maintainer as author is enough on its own**, even when nobody has approved yet (one sample, apache/airflow #79321; that the author's role is the reason is an inference, the user gave none).

The already-approved part is an inference from what the user actually sent on several PRs by different authors (apache/airflow #77219, #78988 and #78812, each already approved by someone else and, per the notes, actually sent as an empty-body approve); the user did not state it as a rule. #76699 had three human reviews but no recorded approve; it was also sent as an empty-body approve, reason unknown. One other-author sample (#78682) was recorded as a comment with three inline comments, and the notes do not say whether that was the form actually sent or whether anyone had approved it first, so it is unconfirmed; this is a default for the gate, not a guarantee.

### Draft hygiene (applies to every draft written for the user to post)

Rules for `draft.md`, `inline-comments.md` and the other drafts under `review/<id>/`:

1. **No first-person execution claims.** Runs and measurements were done by the verification and review roles or other tools, not by the user who will post the draft. Write neutral phrasing: "Running X gives Y", "A local run shows…", "Diffing against #N shows only…". Do not write "I ran / measured / fetched / diffed / reproduced / confirmed". Judgment and suggestion voice stays ("I'd suggest", "Could you…"). When the evidence comes from an earlier round on the same head, say "against this head", not as if it were newly run. A `Drafted-by` footer does not offset a first-person claim. On a rebase-only re-review, a sentence that states any run result (a version number, a test count, an observed behaviour) may only state what was run this round on this head; results carried over from the previous round are not written into the draft as observed unless rerun on the current versions (see "Rebase-only delta" in `review-modes.md`).
2. **No backup or extra files; start from the existing file and edit it in place.** When re-reviewing or re-running, read the existing `draft.md`, `inline-comments.md` and `reply-draft.md` first and use them as the base, because the user may have hand-edited them. Change them with `Edit`, never a whole-file `Write`. Keep every entry that still holds verbatim and update only what changed (line numbers against the new head, the head SHA, links); append new entries after the existing ones; list the entries you are about to remove in the conversation before removing them. Verbatim does not cover the evidence level: before keeping a sentence, check it against this round's report. When the head changed (a merge of `main` included) and the result was not rerun this round, reword it as a reading of the code and say it was observed on an earlier revision (or have the verifier rerun that item) (apache/airflow #79427). This is the same discipline as the Tomori rule "edit an existing artifact with `Edit`" and the work-board detail files that keep their hand-written sections. Do not create `*.bak-<date>`, `*.old`, `-premerge` or `b`-suffixed copies. Make the file say what it is based on: which head, which findings are resolved or still open. A file with nothing to paste states why in one line ("no new finding; 3 nits already posted last round") instead of leaving a bare head line that looks like lost content. The one exception is a pure APPROVE with no nit: its `draft.md` is a truly empty file with no explanation line, because the board sends the whole file as the review body; the reviewed head is recorded only in `review.md`. History lives in git and in the resolved / open list inside `review.md`.
3. **Head SHAs come from the tools, never retyped.** The `--head` of `review_report.py publish` and the "Based on head" line of a draft come from `gh pr view <canonical-PR-url> --json headRefOid --jq .headRefOid` or `git -C <target-root> rev-parse refs/review/<owner>/<repo>/pr-<n>-latest`; do not copy 40 hex characters from an earlier report or the conversation (one character off recorded a head that did not exist, and the board then misjudged the PR). `git -C` matters because a delegated drafter's cwd may not be the repo, and a bare `git rev-parse` there silently returns empty. Before publishing, compare the current head with the head that was reviewed; if they differ, say so in the report and keep recording the head actually reviewed. After drafting or publishing, check programmatically (draft's SHA == `git rev-parse` == `gh` head; each `## <path>:<line>` anchor lands on an added line of the PR diff); the drafter's own statement is not verification. After a whole batch finishes, also re-check every `review.md`'s `head_sha` against the live `gh` `headRefOid`, since a retyped or stale SHA only shows up in this full pass. In zsh, write `${var}:` in a refspec, because `$var:` is read as a modifier.
4. **Review body stays empty; every anchorable finding goes inline.** The body segment of a draft is a summary for the user, not something to send. Naming findings (verb naming, a private underscore) are a plain ```` ```suggestion ```` block without a sentence quoting the naming rule. Body-level items (merge order, conflicts, changelog gaps, "No blockers") are not sent. What to send at all still follows the nit and first-round rules above. **Body length follows the verdict.** An APPROVE with no nit to send has an empty `draft.md` body: no summary and no footer, because the body that goes out is empty. An APPROVE_WITH_NITS body is one short phrase (for example "a few nits") plus the attribution footer: do not summarize what the PR does and do not list the nits again; each nit is a `suggestion` block with at most half a sentence of reason. NEEDS_CHANGES and BLOCKED do not follow this. Evidence: the user's own approvals of apache/airflow #77646, #76991, #76381, #77644 and #77675 went out with an empty body while the local drafts had three sentences and a footer that were not used (on #77644 the draft was a request-changes review and only four `suggestion` blocks were sent; #77675 is a bot-opened backport with no local report); #77624 (a zh-TW UI translation, no local report) went out with the body "a few nits" and two `suggestion` blocks. This is the orchestrator's inference from those samples, not a rule the user stated.
5. **In `inline-comments.md`, each comment's text is exactly one outermost fenced block.** The `## path:line` heading and the `<URL>` link stay outside it; what goes inside is the text to paste, verbatim, including a leading `Nit:` / `Non-blocking:` addressed to the author; no self-classification label, note to self or link inside. Do not open the comment text with a hedge such as "As far as I can read"; start with the point itself. The info string is `text`, like the reply-draft blocks. The fence has the larger of 4 and (longest backtick run in the text + 1) backticks, so an inner ```` ```suggestion ```` block cannot close it early. `draft.md` stays a bare file because the whole file is the review body. Shape and example: `commands/review.md` §4.5.
6. **Every sentence reads on its own for someone who has not seen the discussion.** This covers text to be posted on GitHub and docstrings suggested for the code: no shorthand that only arose in the conversation, no omitted subject, and one sentence rather than two when one is enough. Before handing it over, reread it as that reader.
7. **Asking the author for a test: one sentence that names the distinguishing assertion.** Say what is missing and ask for it; don't list suggested test cases (the one-sentence form comes from one sample, apache/airflow #79388). The sentence must carry the assertion whose result differs between the faulty and the correct code. When shortening, cut scenario detail, never that assertion: reading the code, "assert the other team's watcher is still there" would pass with and without the mutation, while "the parsed team's watcher is removed and the other stays" passes only without it (apache/airflow #79107). The drafter takes the assertion verbatim from the report's proposed fix; the checker walks each test request through both versions of the code and rejects it if the results are the same. **If a blocking comment offers more than one fix direction, the test request must hold under every one.** Otherwise word it as conditional ("If … keep the previous behaviour, could you add …") and say whether the assertion passes or fails on the current head.
8. **A body that names the blocking inline comment must match exactly one.** If two inline comments share a topic, point to it by the file plus the detail only that one has.

### 多 PR batch 最終 roll-up

batch 內最後一個 PR 跑完後，orchestrator 把「Queue 還剩...」那行改成 roll-up：

```markdown
**Summary of recommendations:**
- Approve: **#N**, **#N**
- Approve with nits: **#N** (one-line why)
- Request changes: **#N** (one-line why)
- Block: **#N** (one-line why)
- Skipped: **#N** (merged/closed/draft)
```

涵蓋整輪 batch，不只當下這個 PR。roll-up 留在對話；每顆 PR 的最新 report 各自保存，
不能把整輪總結寫進最後一顆的 review.md 取代它的審查。

### 雙語版（`--bilingual` 或 repo-detect 觸發）

正文最前面加 Taiwanese Mandarin 快結（位於共用檔頭之後） + horizontal rule，後面接既有英文 detail（`**PR:**` 行實際寫出的是 `<URL>` autolink，下方 `<PR URL>` 只是占位符）：

```markdown
## 華語快速結論

**PR:** <PR URL>

**PR #<N> — <short title>**

**為什麼：** <一句：問題或動機，標明出處與「作者的說法／我們核對過」；查不到寫「PR 沒說明動機」>

**改了什麼：** <行為層面的改動，每項括號標改在哪些檔案，並附一句為什麼；快結不放圖>

**Verdict：** <APPROVE / APPROVE_WITH_NITS / NEEDS_CHANGES / BLOCKED> — <能不能上、最大一個 concern>

---

## English — Detailed Review

[既有 PR 摘要（含 mermaid 圖）/ Context / Rubric / Verdict / Verification / Bottom line，章節仍用 H2/H3；不新增 H1]

---

<Queue / next-step line | batch 結束的 roll-up>
```

`**PR:**` 這行放原 PR 的完整 URL，與共用檔頭的 `Source` 同值（快結段落獨立可讀，所以再寫一次）。這類給作者看的提示一律寫在 code block 外，不要放進骨架裡的 HTML 註解，否則會被照抄進產物。
