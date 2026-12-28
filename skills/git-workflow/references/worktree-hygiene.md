# Git Workflow — Worktree Hygiene

Loaded on demand by `skills/git-workflow/SKILL.md` — **worktree lifecycle and
git-attribution conventions** that recur across multi-worktree setups. Read
this file when opening, cleaning up, or reasoning about the state of a git
worktree, or when git history looks surprising after a delegated task.

---

## Worktree layout: nested under the main worktree, plain branch name

Worktrees live **nested inside the main worktree's own directory**, under
`.worktrees/<topic>`, on a branch named plainly `<topic>` (no prefix, no
issue number) — e.g. a main worktree at `<root>` gets a new worktree at
`<root>/.worktrees/<topic>` on branch `<topic>`. `<root>` is the **main
worktree's root directory** (not just "current directory" — running from a
linked worktree or a subdirectory would otherwise nest a worktree inside a
worktree), found via:

```bash
git worktree list --porcelain | head -1 | sed 's/^worktree //'
```

(the porcelain output's first entry is always the main worktree, regardless
of which worktree the command runs from).

**Don't open a task worktree with the harness's built-in `EnterWorktree`
tool.** Its defaults don't match this layout: the path is
`.claude/worktrees/<name>`, the branch is `worktree-<name>` (possibly with an
issue number appended), and the worktree is created locked. Run
`git worktree list` first to see where the repo's existing worktrees live,
then create it yourself:

```bash
git worktree add -b <topic> <root>/.worktrees/<topic> <remote>/main
```

If one was already created the wrong way, fix it after the fact rather than
discarding the commit. Unlock first if it is locked, and compare
`git diff | shasum` before and after the move:

```bash
git worktree unlock <wrong-path>   # only if locked
git worktree move <wrong-path> <root>/.worktrees/<topic>
git -C <root>/.worktrees/<topic> branch -m <old-name> <topic>
```

After a move, git-ignored files keep the old absolute path and cause false failures; see the "After `git worktree move`: stale absolute paths cause false failures" section below (Airflow-specific instances are in [`airflow-aware/references/verification-tooling.md`](https://github.com/Lee-W/maigo/blob/main/skills/airflow-aware/references/verification-tooling.md)).

A new worktree needs its own per-worktree tooling setup (e.g. a repo-specific
environment bootstrap script) run once — don't assume it's inherited from the
main checkout.

This `<repo>/.worktrees/<topic>` path template is the same shape a personal
worktree manager (such as [worktrunk](https://github.com/max-sixty/worktrunk))
uses for a repo's own worktrees, so `wt list` / `wt switch` / `wt remove` can
manage worktrees maigo's delegation flow creates for you too, without a
separate mental model. [`/maigo:repo-audit`](https://github.com/Lee-W/maigo/blob/main/commands/repo-audit.md)'s
merged-worktree cleanup section works off `git worktree list --porcelain`, so
it catches worktrees regardless of where they actually live.

When you hand the user a copy-pasteable command to load a PR or branch locally,
give the worktree-manager form if the user uses one, not `gh pr checkout` (which
switches the branch of the worktree you run it in). With worktrunk:
`wt switch pr:<N>` for a GitHub PR, `wt switch <branch>` for an existing branch
(creates the worktree; makes a local tracking branch when only the remote branch
exists), `wt switch --create <branch> [--base <ref>]` for a new branch. Don't
hard-code `wt` for everyone: the Work Board's load line comes from the user's own
`board-load.txt` template (see `work-board`'s format spec), and a user who has no
worktree manager gets a plain `git worktree add` command.

The target repo needs `.worktrees/` excluded from git before a worktree is
created there — via the repo's own `.gitignore`,
`$(git rev-parse --git-dir)/info/exclude`, or a global `core.excludesfile`
(any of the three counts; maigo checks with `git check-ignore`, not by
reading `.gitignore` directly) — see
[`references/worktree-automation.md`](https://github.com/Lee-W/maigo/blob/main/skills/git-workflow/references/worktree-automation.md)'s
pre-flight check for the exact command.

## When to open a new worktree for a pre-existing issue

When reviewing or working on a feature branch and a **pre-existing** issue
surfaces (bug, nit, refactor, missing test that would still be a problem if
the current feature branch didn't exist), don't fold the fix into the current
branch. Open a new worktree from the upstream default branch with its own
branch and commit there — this keeps the fix independently reviewable,
mergeable, and back-portable, and keeps the feature branch's own review
focused.

Don't conflate "pre-existing" with "ancient" — a bug introduced last week on
the default branch is still pre-existing for an unrelated feature branch.

Two counter-cases:

- **Directly blocking**: if the pre-existing issue blocks the current branch
  (broken test infra, broken build, makes review impossible), discuss before
  splitting rather than mechanically opening a worktree. Exception: when a commit is blocked by a
  hook that is also red on the base, don't discuss first; see
  ["A red CI check or hook"](https://github.com/Lee-W/maigo/blob/main/skills/git-workflow/references/hook-runner-verification.md#a-red-ci-check-or-hook-check-the-base-branch-before-fixing).
- **Proportionality**: for a genuinely trivial pre-existing change (e.g. a
  few-line test parametrize fix), a whole worktree + branch + separate PR is
  disproportionate ceremony. Surface the actual diff size and let the user
  choose between "fold it in as a standalone commit" and "keep it split out"
  — don't mechanically default to a worktree for a tiny diff.

**Reviewer-labeled follow-up on an already-approved PR is a preference, not a
prohibition.** When a reviewer raises something they themselves label a
follow-up (not a blocker) on a PR that already has an approval, prefer giving
it its own PR — adding it to the approved PR is still allowed when a separate
PR isn't practical, it just resets the approval that PR already earned, so say
so. If the follow-up depends on something only that PR introduces, don't stack
a new branch off the PR branch — wait for the merge and start a fresh worktree
+ branch from the default branch instead.

This preference does **not** extend to what the reviewer actually asked about
in the same thread — fixes for that stay in the same PR even after an
approval; re-requesting review afterwards is the normal address-comments path,
not a case for splitting out.

## Cross-provider/cross-feature batches: one branch and worktree per item

A batch of changes spanning multiple independent items — multiple provider
packages (even when unified by one theme, e.g. a docs-correctness pass across
`openai`/`anthropic`/`common.ai`), or several independent sub-features under
one umbrella topic — should land as **one branch, one worktree, one
commit per item**, not a single combined branch.

Why: providers (and independent sub-features generally) release and get
reviewed on their own timeline; bundling them into one branch couples
otherwise-independent review and merge decisions.

How to apply:

- It's fine to implement centrally in one worktree first — parallel agents
  editing different providers/items don't collide — then split the result:
  `git diff --cached -- providers/<name>` exported per item, `git apply
  --index` into each item's own new worktree for its own commit. There's no
  requirement to implement centrally first, either — going straight to one
  `git worktree add <path> -b <branch> upstream/main` per item and delegating
  each independently is equally valid.
- Before basing a new split-out worktree on the current in-flight branch,
  check whether the infrastructure it needs already exists on the default
  branch (`git diff main..<in-flight-branch> -- <relevant-paths>`). If the
  dependency is already on the default branch, base the new worktree there
  instead of on the unmerged branch — basing on in-flight work drags unrelated
  review noise into the new PR.
- Name each split-out worktree/branch per the layout convention above.
  The combined worktree used for central implementation is an intermediate
  artifact — remove it once the split verifies clean.
- Before calling a split independent, verify each side's tests pass standalone from a clean worktree in both directions — see [`references/commit-hygiene.md`](https://github.com/Lee-W/maigo/blob/main/skills/git-workflow/references/commit-hygiene.md)'s "Splitting one working tree into multiple PRs needs a standalone test run per side" section.

## Colliding work: defer the overlapping subset

When starting a batch of approved work, first check for in-flight branches;
if some items overlap the same files as an active branch, default to **doing
the non-colliding subset now and deferring the colliding subset**, rather
than landing everything straight on the default branch to "get it all done
in one pass."

Why: forcing all items through at once when several collide with an active
branch's files creates merge conflicts in every touched file once that
branch lands — a worse outcome than a short delay. Users asked to choose
consistently pick "do the non-colliding items now, defer the rest" over
either "do everything now and resolve conflicts myself" or "fold it into the
existing branch."

How to apply:

- Before starting, run `git diff --name-only main <active-branch>` to
  compare the **file sets**, not just branch names, for overlap.
- Defer colliding items until the active branch merges into the default
  branch; proceed with non-colliding items normally.
- Report the split explicitly to the user (what's happening now, what's
  deferred, why) — don't silently skip items.
- Check whether a deferred refactor/deprecation may already have been picked
  up incidentally by the active branch — re-doing it would be wasted work.
- **If work truly must happen in parallel with the in-flight branch (can't be
  deferred), open a separate `git worktree` — don't run both flows against
  the same working tree.** Sharing a tree risks switching to the other
  branch unnoticed and clobbering the other flow's uncommitted staged
  changes.

This is the same judgment as "when to open a new worktree for a pre-existing
issue" above — look at what's actually changed before deciding scope, rather
than defaulting to doing the whole approved list unconditionally.

## Batch worktree/branch cleanup

Cleaning up multiple worktrees/branches at once is a batch, destructive
operation — treat it with two extra safeguards beyond the general "confirm
before destructive ops" rule:

1. **Show the actual command list before running anything.** A yes/no on "do
   you want to clean up merged worktrees/branches" is not the same as
   approval to run specific `git worktree remove` / `git branch -D` commands.
   List the exact commands (including which directories/branch names they
   touch) and let the user review the concrete list, not just the direction.
2. **Don't chain many worktree/branch operations in a single shell call.**
   Chaining 8-9 `git worktree remove` + `git branch -D` invocations with `&&`
   or newlines in one command, against a large repo, can accumulate enough
   wall-clock time to trip a shell tool's default timeout partway through —
   the trailing commands look "stuck" when they're actually just queued
   behind the earlier ones. Either split into several smaller calls, or pass
   an explicit longer timeout. If a batch call is interrupted, check actual
   state (`git worktree list`, `git branch`) before assuming everything
   failed or everything succeeded, and only re-run what's left.

### Determining "already merged" needs `gh`, not just git ancestry

`git branch --merged upstream/main` is unreliable for deciding whether a
branch is safe to delete when the repo uses **squash-and-merge**: squashing
produces a brand-new commit on the target branch, so the original feature
branch's commits never become ancestors of it — `--merged` will report the
branch as "not merged" even when its PR landed weeks ago.

Correct approach: list merged PRs by author (`gh search prs --repo <repo>
--author <user> --merged --json number,title,closedAt`), then compare each
candidate branch's commit subjects (`git log upstream/main..<branch>
--oneline`) against a PR's commit list (`gh pr view <n> --json commits`) to
confirm which branch corresponds to which merged PR.

**Rebase-and-merge repos are the exception where plain git is enough.**
Rebasing keeps each commit's patch-id (only the hash changes), so
`git cherry upstream/main <branch>` answers locally: every line prefixed `-`
means that patch already exists on `upstream/main`, and a branch whose lines
are all `-` is safe to delete. Any `+` line is a commit whose patch is not on
main — stop and look at it before deleting. Only squash-and-merge needs the
`gh` cross-check above, because squashing throws the patch-ids away.

### `gh` CLI blocked by organization SSO enforcement

A `gh` command against a repo under an organization with SAML SSO
enforcement can fail outright with a "Resource protected by organization SAML
enforcement" error — this is not a transient network issue, retrying does
nothing; the token needs one-time browser authorization against that org
first. When the task is just "check whether a PR merged", prefer querying the
canonical upstream repo directly rather than a fork under an SSO-enforced org
that isn't actually needed for that query.

## Shared `.git` across a repo's worktrees: stash is a single global stack

All of a repo's worktrees share the main checkout's `.git`, so
`refs/stash` is **one global stack** — two agents stashing/popping
concurrently in different worktrees can pop and drop each other's WIP. When
a parallel task needs a "does this fail without the fix" check, use a
temporary edit + restore (`git diff > patch; git checkout --; ...; git apply
patch`) instead of `git stash`. The read-only verification discipline for
*review* tasks specifically lives in
[`strict-review`](https://github.com/Lee-W/maigo/blob/main/skills/strict-review/SKILL.md)'s
"共用 working tree 上的審查紀律" section — this note is the underlying
mechanism (why stash is unsafe at all), and applies beyond review too.

This isn't limited to `refs/stash`: any shared-object-store operation can be
affected by another session — another worktree's branch has been observed
rebased twice by something other than the current session, visible only via
`git reflog` (unrequested `rebase (start): checkout main` events with no
stash involved). After any commit in a shared-checkout worktree, confirm the
branch still contains exactly the expected commits (`git log --oneline
upstream/main..HEAD` or equivalent) — don't assume a stable commit hash
across the session, and don't assume a reflog-visible rewrite is
self-inflicted just because no stash was involved.

## Shared `.git` also shares tracking refs: pin the diff base with `merge-base`

A repo's worktrees don't just share `refs/stash` — they share every remote's
tracking ref too. A `git fetch` in *any* worktree moves that remote's
tracking ref (e.g. `upstream/main`) for **all** worktrees immediately; it is
not a per-worktree snapshot.

Seen: a branch was created from `upstream/main` in worktree B while worktree
A had already fetched `upstream` earlier. After finishing the change, `git
diff upstream/main --stat` pulled in a pile of unrelated files — a *different*
worktree had fetched `upstream` again in the meantime and pushed the local
`upstream/main` ref forward. At first glance this looks like the branch was
cut from the wrong base; it wasn't — the branch was fine, the tracking ref
used for the diff had simply moved out from under it.

**How to apply**: to answer "what did this branch change relative to where it
started", don't diff directly against `<remote>/<branch>`. Pin the actual
divergence point first — `git merge-base HEAD <remote>/<branch>` — and diff
against that commit instead (or confirm the expected commit count with `git
rev-list --count HEAD ^<merge-base>`). If a diff against a remote branch
suddenly contains files you don't recognize, suspect another worktree moved
the tracking ref before suspecting your own branch base.

## Start a task in its own worktree from the outset, and detect peer sessions with `ListAgents` before writing

Two conventions that trace back to the same root cause — a shared main
checkout can have another interactive session on it with zero mutual
awareness — at opposite ends of a task's lifecycle: before starting, and
before every write.

**Open the worktree before the first tool call, not partway through.** Start
a new task with `git worktree add <root>/.worktrees/<topic> -b <topic>
upstream/main` immediately, rather than beginning work on the shared main
checkout and moving into a worktree only once a collision surfaces. If a task
is already partway done on the shared checkout when this is noticed, **stay
there and finish it, then commit** — don't switch mid-task. The switch costs
more than the risk it avoids: untracked files don't follow a branch switch,
an already-running agent has to be interrupted, and partial work gets
discarded and redone. Apply the worktree-from-the-outset rule starting with
the *next* task, not the current one. Exception: the maigo repo itself is worked on directly on
local `main`; see "maigo repo 直接在本機 main 上做" in
[`maigo-self-check`](https://github.com/Lee-W/maigo/blob/main/skills/maigo-self-check/SKILL.md).

**Before touching the git index (`git add`) or committing on a shared
checkout, run `ListAgents`** to rule out an active peer session on the same
checkout/branch. Two interactive sessions can be open on the same main
checkout, on the same branch, with no way to discover each other except by
proactively checking — `git status` only shows current file-level effects,
not a peer session's intentions.

**Treat every git command's output as a snapshot of right now, not a fact
carried forward across turns or tool calls.** Concretely:

- Commit SHAs quoted earlier in the conversation can go stale mid-conversation
  if the branch gets rebased onto a newer upstream outside this session's
  knowledge — re-run `git log` rather than reusing an earlier-turn SHA.
- Before reverting or "fixing" something that looks inconsistent (a comment
  that doesn't match what's expected, a change not remembered making), check
  whether it was an **intentional manual edit** by a peer session first —
  don't silently overwrite it while fixing something unrelated.
- Before treating uncommitted-looking content as lost, check `git branch
  --list` and `git stash list` — it may already be safely committed on a
  peer session's own separate branch, not lost at all.

**Concrete incident** (same session, two collisions back to back): a peer
session read this session's uncommitted diff, mistook it for its own work to
continue, verified it, and pushed the branch to `origin`; both sessions then
repeatedly ran `git add`/`git reset` trying to get `prek` to see the same
untracked files, churning the index back and forth between them. Neither side
had run `ListAgents` before touching the index.

## Reverify branch and status before any write action

A shared workspace (multiple parallel sessions/terminals against the same
checkout) can have its current branch, commits, or even a push+merge change
underneath a session without that session seeing it happen. Don't assume
the git-status snapshot from the start of the conversation — or the last
time it was checked — still holds. Before any commit, mass file edit, or an
assumption that "my earlier changes are still there," re-run `git branch
--show-current` and `git status`.

**Not even a worktree you just created is private.** A newly-created
worktree/branch has been observed to already exist on `origin` (matching
SHA, without the current session ever running `git push`) minutes after
creation, with an unrequested rebase stuck mid-conflict — no push hook or
reflog entry explained the source. Before a key operation, in addition to
`git branch --show-current` + `git status`, also check:

```bash
ls "$(git rev-parse --git-path rebase-merge)" "$(git rev-parse --git-path MERGE_HEAD)" 2>/dev/null   # in-progress rebase/merge?
git ls-remote --heads origin <branch>                                                                # does origin already have this branch?
```

If origin already has the branch, any further amend/reset rewrites an
already-published ref — ask the user first (see
[`references/outward-ops-authority.md`](https://github.com/Lee-W/maigo/blob/main/skills/git-workflow/references/outward-ops-authority.md)
for who runs the eventual push). If a rebase/merge shows up that this
session didn't start, don't `--abort` it unilaterally — report it first.

## Don't over-attribute unexpected git state to a rogue agent

On a user's own WIP branch, commits / `fixup!` commits / staging / force-pushes
that appear unexpectedly are more often the **user working in a parallel
terminal** than a rogue agent — author name alone isn't evidence, since agent
commits are typically authored under the same identity as the user (repo git
config). Over-claiming "an agent went rogue" erodes trust and costs
round-trips to walk back.

How to apply: when delegating a pure file-edit task, give the delegate an
explicit "no git writes" instruction so the working tree stays clean for the
user to stage/commit themselves — the orchestrator doesn't auto-commit and
doesn't raise git alarms on its own. If git state looks surprising, verify
attribution quietly (reflog timestamps, what's actually staged) and report
the factual state plainly, asking what happened rather than asserting an
agent went rogue.

## Verify a delegated agent's git state before committing

Don't trust a delegated agent's self-report ("tests green / done") at face
value before committing on top of its work. Verify independently: `git
reflog` for unexpected rebase/commit/amend events, `git log` for changed
SHAs, `git status` for stray generated/drift files. When an agent claims a
failure is "pre-existing" or "unrelated to my change", confirm it yourself
(stash the change and re-run, or run against the base) rather than accepting
the claim as-is — a delegate that was explicitly told not to commit/rebase
can still do so, tangle unrelated changes together, and misreport a bug it
introduced itself as pre-existing.

## Don't write to a worktree while a dispatched verifier is running there

The read-only discipline in
[`strict-review`](https://github.com/Lee-W/maigo/blob/main/skills/strict-review/SKILL.md)'s
"共用 working tree 上的審查紀律" covers what a *reviewer* must not do to a
shared tree. The symmetric rule applies to the orchestrator itself: after
dispatching a verification/review agent (Taki/Soyo-equivalent) against a
worktree, don't also `Edit`/`Write`/`commit --amend` that same worktree
yourself while the delegate is still running — even a one-line, seemingly
safe fix. A delegate reading the tree mid-edit can observe a transient,
non-final state (a change appearing then reverting) and can't tell whether
that was a real regression or just caught the orchestrator's own edit window;
its final report may then carry an unresolved "can't 100% rule out
contamination" caveat even when the edit itself was correct.

Apply one of two orderings instead: finish your own edit and let it settle
(commit) *before* dispatching the verifier, or wait for the currently-running
verifier to finish before editing the worktree it's using. Don't interleave.

## Sweep other worktrees for stray contamination after parallel dispatch

When dispatching several delegated agents in parallel, each assigned its own
worktree (e.g. implementing parallel tracks of the same issue), a delegate
can write to the **wrong** absolute path — a stray
`cd`, a copy-pasted path from a different track's prompt — and land its early
edits in a completely unrelated worktree instead of the one it was told to
use. That worktree's own commits stay untouched, but its working tree picks
up an uncommitted, unrelated diff that looks like someone else's WIP.

This isn't caught by verifying the target worktree alone — it's clean there
by the time the delegate finishes, because the delegate typically
self-corrects and finishes the real work in the right place. The evidence
only surfaces by checking the *other* worktrees in play:

```bash
for d in <other-worktrees>; do
  git -C "$d" status --porcelain
done
```

A worktree that should be untouched showing unstaged modifications is the
signal. Confirm before discarding: diff the stray files against the
delegate's actual (correct) output — if byte-identical, it's this class of
mistake, not independent unrelated work in progress; check `git log --oneline
-5` in the contaminated worktree to confirm its own commit history is
untouched. Since these are only unstaged working-tree changes, `git checkout
--`/`git restore` on just the stray files is safe — it doesn't touch that
branch's real commits. Don't assume which delegate caused it from directory
naming alone; a delegate can genuinely have never touched the wrong path
itself (always-absolute-path tool calls), in which case a separate parallel
session is the more likely source — verify via file mtimes relative to each
delegate's actual working window before attributing blame.

## Verify the landed commit subject, not just the tool's printed output

After every `git commit`, immediately confirm with `git log --oneline -1` (or
`-3`) that the landed subject line actually matches what was passed — don't
trust the shell tool's echoed command string as proof of what happened. A
commit can silently land with the wrong subject (e.g. folded into an
unrelated `fixup!` target) with no error surfaced. If the subject is wrong
and the commit is still local/unpushed, `git commit --amend` is safe to fix
it — but check before assuming a git write did what the command string said.

## "Fix the commit message" on a tmp/mislabeled branch means squash, not reword

When a branch carries `tmp` commits or commits with a mislabeled/leftover
message (e.g. a message copied from unrelated prior work), and the user asks
to "fix the commit message," the intent is usually to **squash the entire
branch** (including any uncommitted working-tree changes) into a single
commit with a correct message — not to `reword` just the tip. This kind of
branch's commit boundaries are throwaway/staging artifacts with no
preservation value; leaving them as separately-reworded commits keeps noise
in the history for no benefit.

How to apply: `git reset --soft $(git merge-base main HEAD)`, stage the
relevant files, and land one commit with a message that follows the repo's
own convention (see [`commit-message`](https://github.com/Lee-W/maigo/blob/main/skills/commit-message/SKILL.md)).

## Backup branches around a rebase: only for unpushed commits, deleted once verified

Before a rebase or any other history rewrite, compare the remote head (`gh pr view <n> --json headRefOid`
or `git ls-remote --heads <remote> <branch>`) with local `HEAD`. This applies to the recipes below too.

- **They match (`HEAD` is already pushed):** don't create a backup branch. The remote and the reflog
  already hold the old head; report its SHA. When delegating the rebase, write "don't create a backup
  branch" into the brief.
- **There are unpushed commits:** a backup branch is fine. Delete it as soon as the result is verified
  (`git range-diff`, tests); don't leave it for a closing list the user has to decide on.
- **A `backup/*` branch you didn't create:** leave it alone and list it to the user.

Why: leftover `backup/*` branches pile up, and the user has to clean them by hand.

## Follow-up of an already-merged PR stays in the original worktree

When a squash-merged PR needs a follow-up (e.g. local commits were never pushed before the merge),
keep the fix in the **original topic worktree and branch** — don't open a new worktree and
cherry-pick. The user manages worktrees and pushes themselves; each extra worktree is one more
thing for them to clean up.

1. `git status` clean, then `git log origin/main..HEAD` to see which commits the squash already
   absorbed.
2. If `HEAD` has commits the remote doesn't (see the backup rule above), create a backup branch at
   the current HEAD; otherwise note the old SHA. Then
   `git rebase --onto origin/main <last-merged-commit>` to drop the merged ones.
3. Compare `git show HEAD:<file> | shasum` against the pre-rebase version (backup branch or old SHA)
   for each touched file; delete the backup branch, if any, only when the hashes match.
4. Don't push or open a PR; hand it back to the user.

## A branch stacked on a feature that later merged: don't rebase the whole stack

When the feature your branch was stacked on lands in `main` (squashed or rewritten), a plain rebase
replays every stacked commit and stops on both-added conflicts whose resolution is just an older
copy of what `main` has.

1. Judge first whether `main` is newer: `git diff <branch-tip> origin/main -- <the feature's files>`.
   If the branch holds content `main` lacks, decide it item by item; don't drop it wholesale.
2. Before moving anything, note the old tip's SHA; create a backup ref only if it has unpushed
   commits (see the backup rule above). If a rebase is already in progress and has no resolved
   conflicts yet, `git rebase --abort`.
3. Move only your own commits with `git rebase --onto origin/main <last commit to drop> <branch>`
   (check that `<your first commit>^` is exactly that commit).
4. For a conflicted `uv.lock`, take `main`'s version and re-lock with the repo-pinned uv; read the
   diff to confirm only your own dependencies were added.
5. Then catch up to `main`'s version of the feature: for each change `main` made to it after your
   branch diverged, decide whether your commits need the same shape, and write down why when not.

Stacking decisions up front are in
[`commit-hygiene`](https://github.com/Lee-W/maigo/blob/main/skills/git-workflow/references/commit-hygiene.md).

## Before replying "fixed" / "linked it", confirm the PR head contains the commit

A local commit isn't on the PR. Before drafting or posting a review reply that claims a fix or
added link, run `gh pr view <PR> --json commits --jq '.commits[].oid'` and check the commit is in
the list (or `git branch -vv` shows no `ahead N`). If it isn't, tell the user it's not pushed yet
instead of replying first. Why: a reply promised a link whose commit never got pushed; the PR merged
without it, the reviewer asked where it was, and a separate follow-up PR was needed.

## Repo-scoped commands need a pinned working directory across worktrees

When multiple git worktrees of the same repo exist side by side, the Bash
tool's working directory **gets reset between invocations**, and `cd` can be
intercepted by a directory-jump wrapper (e.g. zoxide) that fails silently on
a miss instead of raising an error and without changing directory. Running
any repo-scoped command with relative paths — a hook runner (`prek`),
`uv run --project`, `pytest`, a code-generation script — while sitting in the
wrong worktree does not error. It matches nothing, and every hook/step
reports `0 files` / `(no files to check)` / `Skipped`, with the overall exit
code still **0**. Confirmed shape: `prek run --files <relative paths> --stage
pre-commit` run from the wrong worktree reported 250 hooks `Skipped` and only
4 `Passed`, exit 0 — the relative paths resolved to unmodified files in that
worktree, not the ones actually changed.

How to apply: wrap repo-scoped commands in a subshell that pins the
directory explicitly, and print `pwd` in the *same* invocation as evidence —
don't rely on "the previous command already put me there":

```zsh
(builtin cd "<worktree>" && pwd && prek run --files <paths> --stage pre-commit)
```

`builtin cd` bypasses a directory-jump wrapper that shadows the `cd`
builtin. For pure git operations, `git -C <worktree>` is enough on its own
and needs no subshell.

Judgment: seeing a large fraction of `Skipped` / `(no files to check)` /
`0 files` while the exit code is still 0 is itself the signal to suspect the
wrong directory or an unexpanded argument — never read it as "passed."

## After `git worktree move`: stale absolute paths cause false failures

A moved worktree keeps the absolute path of its old location in git-ignored
files, which survive the move. Before debugging code, confirm the failure is
path-related (the same test file is green on a clean checkout of `HEAD` in
another worktree and red only here), then check these. The symptom depends on
how the tool is invoked.

| Symptom | Cause | Fix |
|---|---|---|
| A hook that runs a tool from a hook-managed venv under an ignored directory fails with exit 126, or with ``Failed to spawn: `<tool>` `` (os error 2) | the shebang of that venv's `bin/<tool>` still execs the old path's python; the hook runner's re-sync reinstalls packages but not this shim | `head -1 <venv>/bin/<tool>`; if it shows the old path and `git check-ignore <venv-dir>` confirms it is ignored, delete that hook's venv directory and rerun |
| ``Failed to spawn: `pytest` `` | the `.venv/bin/<cmd>` shebang | run `python -m pytest` |
| Many tests red with tracebacks into a directory that no longer exists, or source lines shown as `???` | stale `.pyc` files embed the old path | delete the ignored `__pycache__` directories (the package's and its parents) and rerun |
| Stop hook reports `ModuleNotFoundError` or runs in the wrong directory | `.claude/test-command` contains an old absolute path in an environment variable (`PYTHONPATH`, a home directory) | rewrite the file; the hook splits it with `shlex.split` and runs it without a shell, so carry variables with `env VAR=...` |

Look at the shim first when you see `Failed to spawn: <tool>`: do not ask for
`--no-verify` before the root cause is checked and cannot be fixed, and
confirm each such authorization per commit.
