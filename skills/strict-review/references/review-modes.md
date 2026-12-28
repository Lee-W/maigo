# Strict Review — `/maigo:review` Mode & Bilingual Reference

Loaded on demand by [`commands/review.md`](https://github.com/Lee-W/maigo/blob/main/commands/review.md) —
full semantics for `--mode` / `--bilingual`: the mode-to-checklist-subset table, how the
orchestrator threads mode into the rubric, coverage metadata and Soyo / Taki prompts, and the bilingual
output trigger + Taiwanese Mandarin prose rules. Read this file when parsing `--mode=*` /
`--bilingual` or deciding whether to skip the Taki stage.

---

## Mode 對照表

必要項目的共用資料見
[`hooks/review_modes.json`](https://github.com/Lee-W/maigo/blob/main/hooks/review_modes.json)；
此表保留 command 的 stage 與用途說明。

| Mode | Soyo checklist | Taki 跑驗證？ | 適用場景 |
|------|----------------|---------------|----------|
| `full`（預設） | 9 項全跑 | ✅ | 一般 PR review |
| `design-preview` | 只跑 1 + 4 | ❌ skip | 早期設計討論、介面預審 |
| `compliance-only` | 只跑 4 / 5 / 6 / 7 / 8 | ✅ | 安全 audit、規範對焦 |

`--bilingual` 是**輸出格式 flag**，跟上面三個 mode 正交——可以跟 `--mode=*` 同時用。
偵測到 `apache/airflow` checkout（`hooks/repo_detect.py` 已 load airflow-aware）時 orchestrator 預設啟用 `--bilingual`，不必手動加旗標。

## Mode 旗標處理

Orchestrator 在啟動 Soyo / Taki 前先解析 `--mode` 與 `--bilingual`：
- 把 mode 名稱寫進 review rubric 檔（`.maigo/review/<id>/rubric.md`，自己的 PR 是 `.maigo/pr/<id>/rubric.md`）開頭 `<!-- mode: <mode-name> -->` 註解，讓 Soyo / Taki 啟動時讀得到
- 🟡 Soyo 收到 prompt 時被明確告知 checklist subset，依共用 mode 資料保留完整 9 項，使用 `## Checklist (mode=<name>)`；不在 subset 的項標 `[—]` 且逐項附 `skipped by mode=<name>`。
- mode = `design-preview` → 不啟動 Taki stage；最終報告 Verification 段註記「Skipped (mode=design-preview)」
- mode = `compliance-only` → 正常啟動 Taki stage（與 full mode 相同）
- publish 時顯式傳 `--mode`、`--checklist-items` 與 `--verification`，只記實際查過的項目及實際驗證結果；`design-preview` 未跑驗證填 `skipped`。必要項目仍由 `hooks/review_modes.json` 讀取，不另維護副本。
- 同 head 的舊報告不代表完整審查：批次略過前執行 `review_report.py check-coverage --mode <requested-mode>`，只有來源、head、必要項目與驗證都覆蓋此次要求才復用；`full`／`compliance-only` 必須已有 `passed`，`design-preview` 不要求驗證。舊報告缺 coverage 時保守視為未知，不能補填 `full` 來省略審查。完整 CLI 見 [batch-queue](https://github.com/Lee-W/maigo/blob/main/skills/strict-review/references/review-batch-queue.md)。
- `--bilingual` 旗標**或** repo-detect 回報 `apache/airflow` → orchestrator 在最終 report 前面加一段 Taiwanese Mandarin 快結（見「## 雙語輸出」）；不影響 Soyo / Taki 行為

## 雙語輸出

`--bilingual` 旗標或 repo-detect 自動觸發時，最終 report 在前面加一段 **Taiwanese Mandarin 快結**（1-3 句），後面接英文 detail。版型範本見 `skills/strict-review/references/review-templates.md` 的「雙語版」小節；本段只定行文規範。

zh-TW 行文規範（通用，跨專案）：

- **「Taiwanese Mandarin」**，不寫「Traditional Chinese」
- 三個以上 item 不要 inline `(1)…(2)…(3)…`，拆 bullets
- 中英文之間留一個半形空格；不雙空格
- 技術名詞英文穿插無妨（PR / merge / refactor / cache / token / scheduler）

Repo-specific 命名規範（例如 Airflow 的 `Dag` title case + code token 例外）由各 repo 的 domain skill 負責（如 `airflow-aware` §2），這裡不重述——`--bilingual` 自動觸發那條路徑下 domain skill 已經被 repo-detect 載入。

## Delta re-review against a stored report

When a PR that's already been reviewed gets new commits or a new maintainer
review, don't restart from scratch — do a **delta re-review** against the
stored report:

1. Read the previous report (`files/.../review-<n>.md`) as baseline.
2. Pull the current `gh pr diff` + `gh pr view --json commits,reviewDecision`
   + existing human review threads (GraphQL `reviewThreads{isResolved,...}`
   plus reviews/comments).
3. Report, per finding:
   - **what changed since baseline** — which new commits (watch for a
     rebase; see below)
   - **finding-by-finding status** — each prior must-fix/should-fix as
     addressed / still-open / partial, with `file:line`
   - **maintainer thread state** — flag any `OPEN` thread that names you
   - **new concerns** introduced by the new commits
   - bottom line + updated verdict

The report's PR summary section (why / what, each change with the files it touches)
follows the same rule: if the PR's own patch is unchanged since the stored report, reuse
the previous summary and add only what the new commits changed.

Be precise relaying maintainer thread state: "author replied, awaiting
reviewer re-confirmation" is not the same as "no response" — GitHub's
`isResolved: false` often just means nobody has clicked Resolve yet.

### Establish the delta with a two-step check — not `gh pr diff`, not a raw commit range

"What changed since the stored report" is **not** any of:

- `gh pr diff <n>` / `gh pr diff --name-only` — that's the **whole PR vs
  `main`**, not the delta since the report's `<oldSha>`.
- A pasted GitHub `.../changes/<oldSha>..<newSha>` range — see below, it
  often carries rebase/merge noise.
- `git log <old>..<new>` — only meaningful when `<old>` is actually an
  ancestor of `<new>`.

Two-step check, run before handing a delta re-review to a subagent (put the
resolved SHAs in the delegation prompt, not the stale ones from the stored
report):

```bash
git merge-base --is-ancestor <old_head> <new_head>        # 1. not an ancestor → old..new is unreliable
git log --format='%h %ad %s' --date=short <old>..<new>    # 2. read the dates
```

1. **Ancestor check.** After a force-push/rebase, the old head is no longer
   an ancestor of the new one — `old..new` then lists rebase-rehashed *old*
   content as if it were new commits.
2. **Date check.** Any commit dated before the stored report's review date
   cannot be a response to that review — the cheapest check, and the one most
   often skipped.

For the real content delta, use `git diff --stat <old> <new>`; an implausibly
large file count (hundreds+) means the range still contains a `main` merge —
fall back to reading the actual `git log` commits.

**Case studies** (apache/airflow, three same-session recurrences of this
mistake):

- **PR #70671** — `gh pr diff` read as the delta led to asserting the author
  had responded to three must-fix items and possibly changed design
  direction. `git diff --stat <old> <new>` showed only one new Markdown file
  (+124 lines); the seven previously-reviewed source files were
  byte-identical to the head already reviewed.
- **PR #58543** — `git log old..new` listed 4 "new" commits.
  `merge-base --is-ancestor` returned NO (the branch had been rebased); one
  of the 4 had a commit message identical to the old head's tip (same
  content, rehashed), and 3 of the 4 were dated before the review — only 1
  was genuinely new.
- **PR #68778** — a subagent given a stale worktree SHA in its delegation
  prompt noticed on its own that the head had moved and re-fetched before
  reviewing — a fallback that caught the mistake, not a substitute for
  running the two-step check upfront.

### A `<oldSha>..<newSha>` compare range spanning a rebase is noise

A pasted GitHub `.../changes/<oldSha>..<newSha>` range that spans a
**rebase / merge-main-into-branch** makes `gh api compare/<old>...<new>`
list the entire intervening `main` history (doc links, dependency bumps,
unrelated PRs) — not the PR's own delta. Before treating that range as "the
PR's new change," check whether its `.commits` include commits that
obviously belong to a different, unrelated PR
(`gh api compare/<old>...<new> --jq '.commits[].commit.message'`). If so,
it's a rebase — use the current `gh pr diff <n>` (against `main`) instead to
see the PR's actual delta.

Decide it with `git merge-base --is-ancestor <old> <new>` first: when the old SHA is not an
ancestor of the new head, that is a force-push, and the compare range's hundreds of unrelated
files (230–250 were seen on #76916 and #76783) are rebase noise, not the increment. Take the
PR's own change from `gh pr diff <n>`, or compare the old and new heads with `git range-diff`,
and read only the PR's own changed lines as the increment.

### Pick the delta's endpoints from the stored report and the live PR, not the pasted link

A pasted `.../changes/<oldSha>..<newSha>` link says where the user last looked,
not what was last reviewed. Before diffing:

- **Start = the stored report's reviewed head.** Read the `head_sha` in the existing
  `review/<id>/review.md`. If it differs from the link's `<oldSha>`, diff from the
  stored head and say so in `## Context`. (2026-11-13 #76974: the link started at
  `6645f89`, the stored report had reviewed `316f2d1`, and 13 lines of real change sat
  between them.)
- **End = the PR's current `headRefOid`.** Re-read it before starting; when it is past
  the link's `<newSha>`, review up to the current head and name the extra commits in
  the report (the same #76974 had four commits pushed after the linked `608138a`).
- **Reconcile with what GitHub actually shows before re-reviewing.** Compare the stored
  report's verdict and "sent / approved" claims with
  `gh pr view <n> --json reviews,reviewDecision` (your own login's reviews). When they
  disagree, GitHub wins: carry the submitted state into the new report and correct the
  stale claim. (2026-11-13: #76916 was already APPROVED on GitHub while the stored
  report said NEEDS_CHANGES; #76917's report claimed approvals that did not exist.)

### Rebase-only delta: the pipeline may be compressed

If the delta check shows the PR's **own** patches are unchanged since the stored
report — compare each of the PR's commits against the stored head's commits with
`gh api repos/<owner>/<repo>/commits/<sha>` and find the per-file patches
byte-identical, or differing only in `@@` line offsets — the code under review is
the same code. Skip 🩵 Tomori and 🟡 Soyo and run only 🐱 Raana (what changed in the
base, prior finding status, new CI failures and threads) and 🟣 Taki (re-run what
went red, and prove the fix when it is mechanical). Guards:

- **Say so in the report.** State at the top of `## Context` that the pipeline was
  compressed and why; the prior findings are inherited from the stored report, not
  re-derived.
- **Any new finding needs a Taki run.** Anything only read from CI logs goes under
  unverified, not into a finding.
- **Re-check an inherited read-only finding before offering it to send.** When a prior
  finding rests on reading rather than a run, and this round plans to put it in the review,
  check its premise again against the code and docs at the new head before it becomes an
  option in the decision gate (2026-12-28, apache/airflow #79269: an inherited question
  said a clear keeps task state by default; the PR's own docs said the opposite, and only
  the draft check caught it, after the user had already chosen to send it).
- **A non-offset patch difference, or a new commit that touches code or tests, means the
  full pipeline.** Do not compress when in doubt.
- **Label every carried-over run result with its head and dependency versions.** The
  report may reuse the previous round's runs, but each item under "Carried over" names
  the head it ran on and the versions of the dependencies it depends on, and is compared
  with the current lock first. A rebase can move a lock without touching the PR's own
  patch (one report kept "library X 2.0.1 accepts any case" as present tense while the
  head's lock had already moved to 2.1.0; the independent check caught it, apache/airflow
  #75072). When the versions differ, rerun on the current ones or drop the line.
- **The draft carries only this round's runs.** A sentence in a review draft that states
  any run result (a version number, a test count, an observed behaviour) is limited to what was run this round on this head;
  "tests pass locally" is not carried over either. An observation from an earlier revision can only be
  reworded as a reading of the code, as in Draft hygiene item 2 of
  [`review-templates.md`](https://github.com/Lee-W/maigo/blob/main/skills/strict-review/references/review-templates.md). Put that in the drafting delegation's
  acceptance criteria, and keep "which round and head does the report describe" in the
  verification check of the draft.
- **The verdict can still move.** A rebase brings in new `main` content, so the PR's own
  guards can start failing without the author touching a line (for example PR #74296:
  the rebase pulled in four new zh-TW strings with a plain `{{count}}` and the PR's
  own counter-format guard test went red, which turned APPROVE_WITH_NITS into
  NEEDS_CHANGES).

**Stacked PR whose upstream already squash-merged**: `gh pr diff` and the PR's size
include the upstream's pre-squash commits — find the real delta and report the needed
`rebase --onto` per [`review-agent-handoff.md`](https://github.com/Lee-W/maigo/blob/main/skills/strict-review/references/review-agent-handoff.md).

### Rebase whose merge hand-resolved conflicts: review the resolution, not the whole PR

Applies when the PR's own commits are identical one-for-one (`git range-diff` shows every pair as equal) but the merge
of the target branch into it has a hand-resolved conflict. That is not rebase-only, because the resulting patch is not
byte-identical, and it does not warrant a full re-review either. Hand-resolving a conflict is where a rebase most easily
slips in a behaviour change, so hand the reviewer these three things only:

1. Compare each hunk of the resolution with both parents and confirm the behaviour of both sides survived.
2. For every parameter or call the target branch added, check that each parallel path the PR itself adds (for example a
   sync and an async variant) was wired up.
3. Re-find the line number of every finding from the previous round at the new head, one by one; do not derive them from
   an offset.

Reuse the previous round's rubric, and state in the report which part was actually reviewed this round and which part is
carried over. Get the combined diff of the merge with `git show --cc <merge-commit>`.

## Reviewing the user's own branch or PR: fix the findings, do not run the per-item gate

Applies only when the thing under review is the user's own local branch, commit range or PR. The user is the author, so
the point of the review is to clear problems before the PR opens, and asking "fix or not" item by item is an extra round
trip. For someone else's PR keep the per-item adjudication gate and draft a review as usual.

This section overrides the own-change branch of the per-item adjudication gate in `commands/review.md` section 4.5
(採納／駁回／標記本 repo 不適用): for the user's own changes the gate is not run by default, and the fix pass below
takes its place.

After the report is published, go straight into a fix pass instead of the gate:

- Hand the implementer every must-fix, every should-fix and every nit that can be changed. The edits stay in the working
  tree: no commit, no `git add`, no push.
- Send the result to a reviewer and a verifier that took no part in the edits; if they find something new, send it back
  to be fixed, and repeat until both pass. The final summary has no "nit is up to you" item.
- Two kinds of nit are not changed, and each is listed with its reason: the change would widen the scope, or it needs a
  trade-off only the user can make.
- Collect what is the user's to decide into one "left for you" list and do not touch it: design trade-offs, PR title and
  scope, commit-message wording, whether to write a changelog entry.
- When the fix has several directions and they differ a lot (a rewrite versus a patch), ask which one before editing.

The same default holds when the PR is already open and when the result comes from a re-verification:
APPROVE_WITH_NITS is not left standing as the conclusion; fix the nits and should-fix items, verify, then close. A change
that would not be equivalent is kept as it is, with the reason stated. With a NEEDS_CHANGES self-review, handle the
should-fix items too before asking anyone to review (one sample, apache/airflow #79333, where a reviewer raised
unchanged should-fix items as they were).

Evidence: after a self-review of several local branches the user asked for the findings to be fixed without going through
them one by one and later confirmed that as the default; on a third review round of apache/airflow #77776 the user said they
do not want nits that could be changed left in. The "default" part was proposed by the orchestrator and accepted, not
volunteered.
