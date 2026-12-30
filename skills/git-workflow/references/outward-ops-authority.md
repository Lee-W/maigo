# Git Workflow — Outward Ops Authority

Loaded on demand by `skills/git-workflow/SKILL.md`'s "Pushing and opening a
PR" section — **case studies for why outward/irreversible git and GitHub
operations (push, force-push, opening an issue/PR) stay the user's to run**,
not the orchestrator's default action. `git commit` is deliberately *not* in
that set — see item 1 below.

---

## The user drives outward git ops; the orchestrator commits but never pushes

A peer-level maintainer commonly commits, `--amend`s, `fixup!`s, and
`force-push`es **between** conversation turns, and opens PRs themselves —
branch tip and PR state can change several times across one session without
the orchestrator having run any of those commands.

**Why:** outward / irreversible git actions (push, force-push, opening a
PR) are the kind of thing this user wants to keep in their own hands, not
delegate to the orchestrator. A local commit is none of those things — it
stays on the branch, is trivially amendable, and reaches nobody.

**How to apply:**

1. **Committing is authorized; pushing is not.** Once the change is
   verified green, run `git commit` on the branch yourself — don't stop at
   "here's the `git add` line and the message, paste it yourself". Draft the
   PR/issue title+body in a copyable fenced block with the commands the user
   would run themselves, and don't auto-run `git push` /
   `gh issue create` / `--force-with-lease`. `gh pr create` follows the
   confirmation rule in item 3.
   **After a commit is made, report what changed and its state (committed,
   not pushed) — don't add "push this" as an action item.** He tracks which
   branch/worktree he's on and pushes himself; spelling it out as a pending
   TODO is unnecessary noise, not a helpful reminder. If a push is genuinely
   blocked on something non-obvious (e.g. a rebase is needed first), say
   that — but don't restate the push action itself as something owed.
2. **Re-verify current git state at the start of every turn**
   (`git rev-parse --abbrev-ref HEAD` + `git status --short` + `git log -1`)
   — don't trust a snapshot from an earlier turn. Branch/tip state can have
   moved (amend, branch switch, force-push) since it was last checked; if
   the state doesn't match expectations, investigate (`git reflog`) before
   acting, and report the discrepancy plainly.
3. **Creating a PR and editing an existing one's description are not the same
   authorization.** Never run `gh pr create` until the user has asked for a PR
   and has then confirmed what you showed them; that confirmation is what
   authorizes the run, as set out in
   [`git-workflow`](https://github.com/Lee-W/maigo/blob/main/skills/git-workflow/SKILL.md#pushing-and-opening-a-pr)
   "Pushing and opening a PR". Editing the description of
   an **existing** PR is different — never run `gh pr edit` on their behalf,
   no matter what authorization was given for creation. Hand over a complete
   replacement body in a fenced code block (one block per PR, labeled with the
   PR number and base branch) and let them paste it themselves; preserve
   whatever `Generated-by:` wording that PR already carries rather than
   normalizing it to a different agent-name string.

## Commit on a feature branch, never on `main`

Open a branch (`git switch -c <type>/<topic>`) before the first commit, once the working tree is
clean, and keep every phase of a multi-phase task on that one branch rather than one branch per
phase. Drafting the push is still the user's step, and the draft names the branch
(`git push -u origin <branch>`), never `main`. Verified-green still means commit directly; it just
means commit on the branch.

If commits have already landed on `main`: only when they are **not pushed** and `git status` is
clean, run `git branch <name>`, confirm the new branch points at those commits
(`git log <name> -3`), and only then `git reset --hard <remote>/main`, where `<remote>` is the
remote main tracks in that repo (often `upstream`, since `origin` may be a fork); the commits survive
on the new branch. Case: a whole batch of
design-refactor commits was made on local `main` of a repo whose history is all feature branches
merged by rebase, and the user asked why `main` was about to be pushed.

## Don't casually open a GitHub issue or PR

Creating an issue or PR is visible to others and hard to walk back — treat
it with the same caution as any other irreversible, outward-facing action.

**Why:** an issue/PR opened as a side effect of a routine gate — e.g. one
"should we open a tracking issue?" option bundled into a batch of otherwise
routine must-fix/nit triage questions — doesn't give the user a real chance
to review the actual title/body before it goes out. It reads as a low-stakes
checkbox, not a publish decision.

**How to apply:**

- Default to *drafting* the issue/PR body and showing it to the user, then
  waiting for an explicit "yes, post this" — never fold the create/don't
  decision into a batch of otherwise-routine gate questions.
- This applies even when the user has already agreed in principle that "a
  tracking issue should exist eventually" — agreeing something should exist
  is not authorization to author and publish the exact wording right now.
- Content requirements for *when* a tracking issue is substantively required
  (as opposed to whether you may open one yourself) are a separate, adjacent
  rule — see the airflow-aware "forward-looking comment" check in
  [`skills/airflow-aware/references/review-checks.md`](https://github.com/Lee-W/maigo/blob/main/skills/airflow-aware/references/review-checks.md).

## Fixing an already-pushed branch: commit locally, don't push

When fixing an already-pushed PR branch (resolving a committed merge
conflict, squashing a `fixup!`, amending a message), do the local
commit/amend and **stop**. Do not list force-push as the recommended action
or run it — the user runs the push themselves.

**Why:** in one session the orchestrator put "squash + force-push" forward
as the *recommended* option; the user interrupted, chose "commit locally, no
push," and had the orchestrator amend and stop instead. History-rewrite +
outward push is theirs to control — distinct from the "don't casually open
an issue/PR" rule above, which covers *creating* new GitHub objects rather
than *pushing* an existing branch.

**How to apply:** after making the branch correct locally, report the commit
hash and that nothing was pushed; mention `--force-with-lease` is needed
when the user is ready, but don't run it or frame it as the recommended next
step.

## A bot's status claim is a snapshot from when it posted, not now

Automated comments state the world as of the moment they last ran. Your own
subsequent rebase, or further upstream movement, doesn't get reflected back
into that comment — it still reads as current.

**Why:** a lockfile-nudge bot comment said a PR "currently conflicts" with
`main` and prescribed a fix-it recipe (fetch, rebase, re-lock, force-push).
By the time it was checked, the branch was already rebased onto the latest
`main` with zero conflicts — the notice was stale. Following it as written
would have produced a wasted re-lock plus an unnecessary force-push (which
resets every CI run's and every reviewer's anchor).

**How to apply:**

- Verify the claim with a read-only command before acting on the
  recommendation — don't rebase/re-lock/force-push on the bot's say-so alone.
  For a conflict claim specifically:

  ```bash
  git fetch upstream main
  git merge-tree $(git merge-base HEAD upstream/main) HEAD upstream/main | grep -c '^<<<<<<<'
  ```

  `0` means no conflicts. Cross-check with
  `git merge-base --is-ancestor upstream/main HEAD` — true means the branch
  is already caught up.
- Generalize beyond conflict bots: any "bot says X, recommends Y" comment
  gets a read-only re-verification of X before you decide whether to do Y —
  especially when Y is force-push, re-lock, or regenerate, all of which
  widen the diff and reset review state.

## Machine-state operations (non-git): hand over commands, don't run them

Operations that change the state of the **user's machine** rather than project
files — package manager removals / untaps / dumps, anything under `sudo`,
uninstalling an app, clearing leftover files in a library directory — are
written up as a copyable command block for the user to run, not executed by the
agent. (The `git push` half of this is the section above.)

**Why:** the consequences land on the user's machine and are often irreversible,
and the user knows better than you which things are still in use. A list of
"things that look unused" built from what you can see will contain items the
user relies on daily.

**How to apply:**

- Make the commands **complete and pasteable**: include any `cd`, and a comment
  saying what each block does; don't write "then you just ...".
- For a destructive step, give the `--dry-run` form first.
- When order matters, say so (e.g. finish every removal before regenerating a
  manifest, otherwise it has to be regenerated twice).
- Separate "what I recommend doing" from "what needs your judgment", and attach
  the facts the judgment needs to the latter.
- This governs **who presses run**. Whether to choose a reversible approach is a
  separate rule — see the「破壞性操作先給可逆做法」section (under Scope discipline) of
  [`harness-discipline`](https://github.com/Lee-W/maigo/blob/main/skills/harness-discipline/SKILL.md).

## Auto mode blocks some local git commands: take the alternative path, don't retry with another tool

Claude Code's auto mode permission classifier can block local git commands that rewrite or discard state. When one is blocked, take the alternative path below. Do not switch tools to retry the same action.

- **`git reset --hard` on a branch that has local-only commits** is blocked as irreversible local destruction. The whole command line is blocked, so a backup tag created earlier in the same command line was not created either. Instead: `git switch -c <new branch> <target sha>`, push with `git push <remote> <new branch>:<remote branch>`, and leave the old branch untouched. Case (apache/airflow #76524): aligning a worktree branch to the PR head was blocked this way; the new-branch route finished the same job with no risk.
- **`git commit --amend`** is blocked as Git Destructive. When the user only said "commit", don't try amend first: make a new commit, or ask whether they want an amend or a new commit. Whether to fixup or squash is the user's call later.
- **A plain `git commit` the agent started on its own** can be blocked too (reason shown: "Destructive or Unwanted Actions"), even after the user gave indirect consent such as "that's fine, I'll clean it up later". The classifier looks for an explicit authorization of this action. Do not swap tools or rephrase the command to get around it: stop, report the blocked command and the reason, and ask the user to say "commit" explicitly or add a permission rule. Once they do, re-run the **same** command unchanged — it passes. Before that commit, do the usual checks: no agent is `running`, and `git status` matches what you intend to stage.
