# Git Workflow — Shared Worktree State Volatility

Loaded on demand by `skills/git-workflow/SKILL.md` — **verification discipline for
state that can change out from under a shared worktree or a status claim you're
about to make**. Complements
[`references/outward-ops-authority.md`](https://github.com/Lee-W/maigo/blob/main/skills/git-workflow/references/outward-ops-authority.md)'s
"re-verify git state at the start of every turn" and
[`references/worktree-hygiene.md`](https://github.com/Lee-W/maigo/blob/main/skills/git-workflow/references/worktree-hygiene.md)'s
per-write-action reverification — this file adds the dimensions those two don't
cover: bidirectional external change, base-ref staleness, destructive-reset
safety, delegated-worktree placement, and proxy signals (CI status, changelog
lines) that look like state but aren't. Read this before restating a git/PR/CI
status claim to the user, before a destructive reset on a diverged worktree, or
before trusting a cached base ref.

---

## External change goes both directions, not just revert

A shared worktree's branch or working tree can be altered by something other
than the current session in **either direction** — not only regression (a
tracked change reverted to HEAD, a branch rebased, a whole worktree deleted)
but also forward progress (another process commits work you were mid-review
of, sweeping your own already-verified changes into a state that now looks
"already done"). Don't assume the last snapshot you looked at still describes
reality in either direction.

When a worktree/branch ref vanishes entirely (not just modified underneath
you): confirm the commit content survived in the shared object store by SHA
(`git cat-file -e <sha>`), check whether `origin/<branch>` already contains it
(subjects may match with different SHAs if it was rebased), then rebuild from
the remote rather than recreating the branch from a stale local SHA:

```bash
git worktree add <path> -b <branch> origin/<branch>
```

After rebuilding, gitignored per-worktree state (local settings, installed
dependencies) needs redoing — it isn't part of the object store. If a stale
directory is left at the target path, `git worktree add` fails on a non-empty
directory; move it aside first.

## Recompute base refs live — don't reuse a cached SHA

Any validation that depends on a base ref (`--from-ref`, an `A..B` diff, a
merge-base recorded earlier in the session) must recompute that base
immediately before running it, not reuse a value from earlier in the
conversation. An external rebase moves the merge-base without changing
anything visible in the working tree — `git reflog` showing an unrequested
`rebase (start): checkout main` confirms it happened. Recompute right before
the validation call: `git merge-base HEAD upstream/main`. A stale base silently
validates the wrong commit range while still reporting green.

## Confirm reads survived an external rebase via a file-scoped diff

A long session's worktree can be rebased **externally** (another terminal, another
session) mid-task. Once that happens, anything read earlier in the session is
potentially stale — and this produces **no error signal**: tests still pass, the diff
still looks normal, because whatever gets written afterward is itself new.

Before wrapping up, check the reflog, not just `git log`:

```bash
git reflog -15 --format='%h %gd %gs'   # look for rebase (start) / rebase (finish)
git merge-base --is-ancestor <session-start HEAD> HEAD   # non-zero == that commit fell off the branch
```

Two rebase fingerprints: (1) `git log` shows the same commit subject under a different
SHA — the parent changed; (2) the merge-base check above returns non-zero.

Most external rebases only bring in unrelated upstream commits — don't automatically
redo all session work. Diff the two tips **scoped to only the files this session
actually touched**:

```bash
git diff <old-tip> <new-tip> -- <file1> <file2> ...
```

**Empty output means those files are byte-identical across the rebase — every read
this session made of them is still valid**, and the task is done with zero rework.
Non-empty output is the only case that needs deciding which reads are now stale and
which step to redo.

Compare the session's *starting* tip against its *post-rebase* counterpart, not
against current HEAD — diffing against HEAD mixes in this session's own subsequent
changes and loses the discriminating power. Case: a session's starting HEAD was
`1b48df4f6a`; at wrap-up, `git log` showed the same subject under `5219494d4e` — a
different parent, so a rebase rather than a new commit. `git diff 1b48df4f6a
5219494d4e --stat` showed only an unrelated upstream commit; scoped to the four files
this session had touched, it was empty. All prior reads stayed valid, zero rework.

## Verify before restating a state claim, not just before writing

Per-write-action reverification (see `references/worktree-hygiene.md`) isn't
enough on its own — the same discipline applies to **reporting**. Before
telling the user "not pushed", "no PR yet", "still local", or "still ahead 1",
run the check fresh rather than reusing what was true the last time it was
checked:

- `git status -sb` — ahead/behind, and a tracking ref that wasn't there before
  is itself evidence of an external push.
- `git reflog show HEAD` and `git reflog show <remote-ref>` — push/rebase
  events leave a trail (`update by push`, `rebase (start/pick/finish)`).
- `gh pr list --head <branch> --state all` — the PR may have been opened by
  someone else already.
- `ListAgents` — another session, including a peer session the user opened
  themselves, may already be on the same worktree. If one is, don't touch that
  worktree; tell the user first.

"I haven't run push this session" is not the same claim as "nobody has
pushed." State claims are timestamped facts — restate them fresh each time
before repeating them, and when a fresh check contradicts an earlier
statement, say so plainly rather than quietly correcting course.

## Prove equivalence before a destructive reset

Before `reset --hard` (or otherwise discarding local commits) on a worktree
that diverged from a remote that was rebased, don't reason commit-by-commit —
SHAs differ after a rebase, so comparing `git log` proves nothing. Diff the
**cumulative** change on each side against its own base and compare the
diffs directly:

```bash
git diff <local-base>..HEAD             > /tmp/local.diff
git diff <remote-base>..origin/<branch> > /tmp/remote.diff
diff /tmp/local.diff /tmp/remote.diff && echo "IDENTICAL — safe to reset"
```

Confirm the working tree is clean (`git status --porcelain` empty — never
`stash` to clear it; the stash is a shared global stack across the repo's
worktrees, see `references/worktree-hygiene.md`), and print the SHA being left
behind (`git rev-parse HEAD`) so it stays recoverable from the output as well
as the reflog. Re-verify after handing back — the same branch can be rebased
externally again, taking the commits you just landed off the branch tip
(still reachable via reflog and the object store).

## Verify a delegated agent's worktree-isolation placement independently

When an agent tool call uses worktree isolation (e.g. `isolation: "worktree"`)
while the prompt itself also gives an explicit, already-existing absolute path
to work in, the agent follows the prompt's explicit path via its own tool
calls — the tool's own auto-created isolation worktree is simply left unused.
Don't take the agent's own completion report as proof of where the commit
landed: independently run `git log` / `git status` in **both** the path you
gave it and the tool's auto-created isolation path to confirm the work landed
where intended before treating the task as done.

Placement also differs when the *caller* is already inside a worktree: with
`isolation: "worktree"` the new worktree was observed to be created under the
original repo root (not under the current worktree) and to start from a branch
near `main`, not the current PR branch (observed once, not checked against
official docs). So when the work must build on a PR branch, say in the prompt
which branch to cut from, and require the agent to report the actual worktree
path and its starting commit.

## A Stop-hook red in the middle of a rebase may just be an intermediate commit

While a rebase is stopped on a conflict or on an intermediate commit, a Stop
hook failure can simply mean that commit isn't self-consistent on its own —
not that anything regressed. Finish resolving, run the rebase to the tip, and
verify there. Don't change definitions to appease the hook, and don't add the
failures to `known-test-failures`.

Example (apache/airflow #74695): stopped on the first commit, the hook reported
the same 15 failures (`test_sql.py`, `test_datafusion.py`) eight times, because
that commit's `sql.py` / `datafusion.py` called `_build_tool_name` while only
defining `_tool_name`; a later commit added the definition. After the rebase
finished, the same tests at the tip: 796 passed.

## A green/skipped CI check and a changelog line are proxies, not proof

Two distinct traps in reading state through a proxy instead of the primary
source:

- **Skipped is not passing.** On a branch CI hasn't fully exercised, a
  `skipped` check is not a check that passes — a hard hook-abort or an
  upstream job failure cascades every downstream job to `skipped`, and fixing
  one blocking layer just reveals the next one underneath it. Don't report
  "this is the only red" or "two things remain" after fixing a single layer;
  say "the next failure is X" instead of quoting a remaining count, and check
  whether the run actually evaluated everything (count `skipped` conclusions,
  look for a hook-abort rather than a clean pass list) before quoting any
  count at all.
- **A changelog/release-note line is not evidence of ownership.** A line
  crediting a PR to a distribution's release notes doesn't prove that
  distribution's code actually gained the feature — release notes on release
  branches are generated from the branch's commit range, so a sync/backport
  commit sweeps in entries belonging to *other* distributions. Before citing
  such a line as "this distribution has/claims X," resolve the referenced PR
  number and check what it actually touched
  (`gh pr view <n> --json files -q '.files[].path'`); if no touched path
  belongs to the distribution whose notes you're reading, the line is noise.

## Diff the pushed head against local HEAD before fixing a CI red

A CI failure message describes the **SHA that was pushed**, not the local
working tree. The user often rebases/amends locally without pushing right
away, so the first step on "fix this CI failure" is computing the delta:

1. `gh pr list --head <branch> --json headRefOid` — get the PR's head SHA.
2. `gh run view <run-id> --json headSha` — cross-check that run actually ran
   against that SHA.
3. `git diff <pushed-head> HEAD -- <files the failure touches>` — see whether
   local already fixed it.

Case: of three reported reds, two (a ruff `F811` duplicate test def, a mypy
`already defined`) had already been fixed locally during a rebase; only a
docs spelling one remained. Applying every item in the CI log literally would
have deleted a definition that no longer existed. Report which reds are
"already fixed locally" separately from which ones you fixed this round.

The same applies when deciding whether a review fix is already on the PR: after a local rebase every
SHA differs, so `git log <pushed>..HEAD` and `git merge-base --is-ancestor` say nothing about what
was pushed. Take `headRefOid` from `gh pr view --json headRefOid` and check content, with
`git show <oid>:<file> | grep` for a symbol unique to the fix (a new name, a moved import).

**Look at the local worktree before diagnosing.** When the user asks about a CI failure on their own
PR, check for unpushed commits before dispatching a diagnosis or offering fix options: find the
branch's worktree with `git worktree list`, then run `git -C <worktree> status --short --branch` and
`git -C <worktree> log --oneline <PR head>..HEAD`. These are read-only commands the orchestrator runs
itself. When the local branch is ahead, read those commits first and make the first sentence of the
report "there are N unpushed commits locally" with their titles; CI scanned the old head, so state the
diagnosis against those commits. Case: apache/airflow #79336, where two fix options were offered for a
CodeQL red that an unpushed local commit had already fixed.

Cross-reference "Recompute base refs live" and "A green/skipped CI check and
a changelog line are proxies, not proof" above — same family of stale-proxy
traps, this one specific to CI-red triage.

## Recover overwritten PR versions via the force-push timeline

To find out which PR revision dropped something, the local reflog isn't enough: it only holds
rebase replays, not versions that were pushed and later overwritten by a force-push.

1. Query GraphQL `timelineItems(itemTypes:[HEAD_REF_FORCE_PUSHED_EVENT])` on the PR; each event
   has `beforeCommit{oid}` and `afterCommit{oid}`.
2. GitHub often still serves overwritten commits by SHA: resolve the full SHA with
   `gh api repos/<owner>/<repo>/commits/<short-sha> --jq .sha`, then
   `GIT_CONFIG_GLOBAL=/dev/null git fetch https://github.com/<owner>/<repo>.git <full-sha>`
   (whether an orphaned SHA can still be fetched depends on GitHub's server behaviour and may fail).
3. `git show <sha>:<file>` and compare version by version.

When comparing kwargs inside a call (e.g. `Log(...)`), grep with both `-B` and `-A` so fields
that sit before the anchor line (`event=`) aren't missed; if you suspect you missed one, print the
whole block before concluding.

## A damaged shared object store: missing blobs, `unresolved deltas`, failed fetches

Several worktrees and sessions share one `.git` object store, so an interrupted fetch can leave it
with objects missing. Recognise it by: `git checkout` → `fatal: unable to read tree (<sha>)`;
`git fetch` / `git pull` → `pack has N unresolved deltas` plus `invalid index-pack output`; a
commit → `invalid object <mode> <sha> for '<path>'` (write-tree failed); `fsck` showing a ref
pointing at a missing object; many `tmp_pack_*` files in `objects/pack/` (`git count-objects -vH`
lists them as garbage). A normal fetch uses objects the local store "has" as delta bases, so it can
never complete when they are actually absent, and moving a ref does not bring a missing tree back.

**Hands off first.** Other sessions may be using the store. Do not delete `tmp_pack_*`, and do not
run `gc` or `prune`; tell the user. Diagnose read-only: `git cat-file -t <sha>`,
`git fsck --connectivity-only --no-dangling > <file>` (one to two minutes and long, so write it to
a file).

Pick the smallest fix that fits:

1. **One blob is missing and the worktree holds that exact file** (the commit case): run
   `git hash-object <path>` (without `-w`) and confirm the hash equals the missing blob's; only then
   `git hash-object -w <path>` to write that one object and commit again. This repairs only the
   object the commit needed — the store is still damaged; say so.
2. **Review verification only, and the shared store cannot fetch**: do not repair it or fetch into
   it. In a scratch directory create a shallow bare repo — `git init --bare pr.git`, then
   `git -C pr.git fetch --depth=1 <https URL> +pull/<n>/head:refs/review/pr-<n>-latest`, then
   `git -C pr.git worktree add --detach <path> refs/review/pr-<n>-latest` — and give that path to the
   verifier. After fetching, compare `rev-parse` with `gh pr view --json headRefOid`; stale
   `refs/review/*` left in the shared repo cannot be trusted, since a failed fetch does not update
   them and they point at old commits.
3. **The store itself must be repaired** (needs the user's go-ahead for ref rewrites): back up, then
   move any ref that points at a damaged commit back to a position still present in
   `.git/packed-refs`, and delete the broken remote-tracking ref (it can be fetched again). Then
   `GIT_CONFIG_GLOBAL=/dev/null git fetch --refetch --no-tags https://github.com/<org>/<repo>.git
   <branch>:refs/probe/x` (git 2.36 or newer, takes minutes, run it in the background). Re-run
   `fsck`; if only the commit-graph fails to parse, move `.git/objects/info/commit-graphs` away.
   `git update-ref` the branch and remote-tracking refs to the probe's sha and delete the probe ref.
   Afterwards the main worktree's index and files still sit at the pre-damage commit, so `git status`
   shows many staged changes: save a patch backup first, then align with `reset --hard` or a stash,
   with the user's consent. Claude Code's auto mode blocks commands that rewrite `main` or delete
   refs; ask the user to run those themselves.

The `GIT_CONFIG_GLOBAL=/dev/null` bypass is there because a global gitconfig that rewrites
`https` remotes to `ssh` makes an agent's fetch fail when the ssh agent refuses to sign.

## Another session may be working on the same PRs or writing the same `.maigo` state

The user often runs several sessions on one repo, and they share one `.maigo` (the central state directory). Another
session can be reviewing or fixing the same PR, or can write that PR's draft, detail file or the board while this session
is mid-review. Check twice: before the batch starts, and before each write into `.maigo`.

**Before starting a batch** ("review all of these PRs", "fix all of these PRs"): for each PR, check whether a session is
already on it:
- `git status --short` in that PR's worktree shows uncommitted changes;
- the branch head moved recently;
- the modification time of that PR's report and draft under the state directory is recent.

When someone is already on a PR, leave it out, tell the user which PRs and on what evidence before starting, and proceed
with the rest. Mention the skipped PRs once more in the closing summary, but do not review, change or push them. Case
(apache/airflow, a batch of 8 PRs): the user only said "I think another session is on this" after the work had begun; one
PR had already been reviewed by the other session, which was editing five files in its worktree. A little later both
sessions would have edited the same worktree.

**Before writing into `.maigo`** (a draft, a note, a board refresh): do not assume the files are as this session last saw
them.
- Before writing `draft.md` or `inline-comments.md` under `.maigo/review/<number>/`, check whether either file already
  exists. If it exists and this session did not write it, do not overwrite it: read it, list how it differs from the
  version in hand, and ask the user which one to keep. Write the copy command as "skip and report if the target exists",
  not as an unconditional copy.
- If `board_sync.py refresh` aborts because a detail file "changed during the refresh", it wrote nothing; run it once
  more. Do not fall back to editing the board by hand.
- When writing the `## 筆記` (notes) section of a detail file, append only; do not rewrite existing lines.

Case (apache/airflow batch review): about 3 minutes after one PR's report was published, a draft appeared under that PR's
folder that this session had not written (four inline comments, one of them a point this session's report did not cover
and had not verified). Because the copy command checked for an existing file first, nothing was overwritten, and the user
chose to keep the existing one. The next day the first board refresh aborted because another detail file changed during
it, and the rerun succeeded.
