# Airflow delivery conventions — docs sync, QA/status docs, PR hygiene, backports

Loaded on demand by `skills/airflow-aware/SKILL.md` §6, §8 and §11 — the supporting detail behind
the delivery-completeness, PR/commit and backport rules. Read this file when finishing a
user-facing feature, drafting a QA plan or status doc, opening a docs PR, writing a doc-only
commit subject, or judging a backport drift-check failure.

---

## Public-symbol sync (docs side)

Whenever a public symbol is added or removed,
`task-sdk/docs/api.rst` and the corresponding `airflow-core/docs/` `.. autoapiclass::` entries
must be updated together with `__init__.py` / `__all__` / lazy-import table.
Dropping a removed symbol and adding a new one are both required — a missing deletion causes
`breeze build-docs` to crash at Sphinx import time; a missing addition causes a silent gap
in the API reference. After editing, `grep` the old symbol name across `docs/` to confirm
no stale references remain.

Why: apache/airflow PR #64571 (`Window` / `RollupMapper`) and the partition-mapper
refactor both shipped with example + docs in the same PR; missing either was flagged in
round-1 review.

## QA / status-doc conventions

When drafting or reviewing a manual QA plan, feature-coverage matrix, or
status doc for a feature that ships:

- **Don't add a "serialization round-trip" manual QA item.** The scheduler
  only ever reads serialized Dags, so every functional test in the plan
  already exercises the deserialized form implicitly — a broken round-trip
  would make those functional checks fail first. Field-level lossless
  round-trip belongs in a pytest unit test, not a manual QA row. The one
  legitimate manual touch is a first-time smoke glance at the
  `serialized_dag` JSON when a brand-new param ships — that's dev smoke, not
  a recurring QA item.
- **Don't leave "not done yet" signals in a status/QA doc meant to record
  completed work** — drop header decorations like `✅ merged` / `🚧` / `❌ not
  native`, and avoid absence-wording for deliberately-scoped behavior
  (`not implemented`, `scoped out`, `ad-hoc`/`throwaway` for a fixture).
  Describe an intentionally-scoped feature positively as the current design,
  not as a gap measured against something that was never built. An **empty**
  results column (template waiting to be filled) is fine — that's not a
  not-done signal. Once a results column is actually **filled**, a per-row
  `✅ Pass (...)` marking the verification method is good practice — the
  no-decoration rule governs headers/progress marks and "not done" phrasing,
  not a factual pass/fail record.
- **A defect found in the example Dag / test fixture while QA-ing a feature
  is in scope to fix**, not just to log. If the bug is in the shipped example
  producer/consumer rather than the feature under test, fix it and fold the
  fix into the same PR (ask before editing the shared artifact) — a broken
  example is a broken user-facing artifact, and fixing it is part of
  finishing the QA.
- **Scope an unreleased-version doc/QA plan to the release branch's actual
  HEAD, not just a beta/rc tag.** When only a beta/rc tag exists (e.g.
  `3.3.0b1`), the release branch (e.g. `v3-3-test`) keeps accumulating
  commits after the tag — the tag is not the source of truth. After scoping
  against a tag, run `git log --oneline <tag>..HEAD -- <relevant paths>` and
  fold in the behavior-changing commits found there before calling the doc
  current. A beta tag isn't a real release for this purpose either — it
  doesn't freeze scope or API, the same instinct as treating a pre-release
  tag as authoritative for API stability.

## A docs page PR needs a before/after screenshot at PR-open time

If this PR adds or changes a docs page, attach a before/after screenshot at PR-open time —
a new reader-facing docs page counts as user-facing for the PR template's screenshot
requirement, even though "it's just docs." Don't wait for a reviewer to ask. See the
screenshot procedure in `verification-tooling.md` §6.

## A new-feature PR is run for real before it opens, with a screenshot or demo attached

Before opening a PR that adds a feature (a new adapter, a new toolset capability, a new
hook), run an example Dag for it in breeze or against a real workspace, and attach a
screenshot, a gif or the log output to the PR description or the first comment. On three
consecutive provider feature PRs a maintainer asked for a demo of a working Dag after the PR
was opened (apache/airflow #76799, #76000, #76797); supplying it up front saves that round
trip. That it is asked of every new-feature PR is a generalisation from those three, not a
stated project rule.

The same evidence rule governs what the docs may say, and is kept with the docs rules in
`docs-conventions.md`: example output is pasted from a real run, a "tested with" or
"measured" sentence needs a source the reader can check or is deleted, and a published guide
carries no "never run live" note (run it, then remove the note). See "Example outputs and
measurements in docs come from a real run" and "Status claims in provider docs" there.

**For a common.ai / agent feature where a reviewer asks for screenshots or gifs**, the primary evidence is the Airflow
UI of a real agent Dag run: the task log (tool calls, the SQL sent, refusals and retries visible) and the XCom with the
final answer, as in apache/airflow #78860. A chart rendered from a script's report, or a statistics GIF, was judged not
enough (apache/airflow #77776); use statistics only as a short supplement. Run the agent Dag in breeze first, then
capture the UI; the recipe is "Capturing an agent Dag run from the Airflow UI" in
[`verification-tooling.md`](https://github.com/Lee-W/maigo/blob/main/skills/airflow-aware/references/verification-tooling.md).

## A change to a performance-sensitive component: the before/after comparison belongs to verification

The apache/airflow repo's `.agents/skills/airflow-publish-changes/SKILL.md` (step 7) requires, for a diff touching Task
SDK comms, supervisor and task runner, Execution API, logging and secret masking, serialization, scheduler and triggerer
loops, or Dag processing, a before/after performance measurement following that skill's
`references/performance-sensitive-components.md`, with the result reported to the user. Check the diff against that list
at planning time; on a hit, add the comparison to the verification acceptance criteria (read the reference for the method
instead of recalling it) and put the result in the PR draft. The same publish skill also asks, before pushing, for a
rebase onto the latest target branch, the manual-stage prek and `breeze verify`; schedule those at planning time too.
Case: a branch that added masking to every tool result passed implementation, review and verification unmeasured, and
the rule was noticed only at push time.

## A PR that limits what an agent can read from a database: attach a real-database run before it opens

Reviewers of a PR that restricts data reads (a toolset or similar that filters what a query may touch) ask for a run
against a real database; unit tests and the checker's own verdict do not settle what the database does (apache/airflow
#77776 was asked for this only in its second review round). Do it before the PR opens, not after:

- Put a script under `dev/` that is not committed, and run it with `breeze run --backend postgres python
  /opt/airflow/dev/<script>.py`. In a dedicated schema, create the tables, and for each statement under test print
  the real toolset's outcome next to the outcome of running the same statement directly on the database. End with the
  number of statements per verdict and the database version. Write the output under `files/`.
- Why the direct run matters: the checker rejecting a statement is not what the database does. A few statements behaved
  differently on PostgreSQL from what the checker alone suggested.
- The record states its limits: which shapes of statement the access verdicts cover, which dialects were not run
  against a real server, and whether the runs went through an agent loop at all.
- Hand the script to a fresh-context verifier to run again and compare against the record; the outputs must match.
- Put the record in the PR description or a comment only when the restriction is new. If the same PR also closes
  access that already shipped, keep the per-statement record internal and publish only the neutral rule; see
  "Neutral public text when a fix closes access that already shipped" in
  [`github-title-description`'s `verification-discipline.md`](https://github.com/Lee-W/maigo/blob/main/skills/github-title-description/references/verification-discipline.md).

## Deprecating a provider class: migrate its example Dags in the same PR

When a PR makes a provider class emit `AirflowProviderDeprecationWarning`, it also moves every
example Dag that still constructs that class to the replacement.

Why: an example Dag's `@dag` function is called at module level, so the class is constructed when
the Dag is parsed, not when a task runs. The root `pyproject.toml` lists
`AirflowProviderDeprecationWarning` in `forbidden_warnings`, which turns it into an error, so
`airflow-core/tests/unit/always/test_example_dags.py::test_should_be_importable` records the file as
an import error. Case: a review's real run caught a provider-class deprecation where one example had
been migrated and another still constructed the class. The other route, adding the file to
`IGNORE_AIRFLOW_PROVIDER_DEPRECATION_WARNING` in that test module, costs more than migrating: its
comment says such entries should be resolved quickly and need a GitHub issue.

How to apply:

- Before adding the warning, search the whole provider's `example_dags/` for imports and
  constructions of the old class and migrate each hit, not only the example named after it.
- After migrating, run `test_should_be_importable` (select the affected example files with `-k`)
  and confirm it passes.
- A test file that must still construct the old class narrows the warning with a
  `pytest.mark.filterwarnings("ignore:<start of the message>:airflow.exceptions.AirflowProviderDeprecationWarning")`
  whose message condition is specific; do not ignore the whole category.
- If the old class builds another instance of itself internally (for example a method that returns
  a copy), avoid warning the user twice for one construction.

## Graduating a provider out of `incubation`: the graduation PR changes only `lifecycle`

Scope gate: only when a provider's `lifecycle` in `provider.yaml` changes from `incubation`.

- The graduation PR changes only `lifecycle`. Stability docs and removal of experimental notes in code go
  in a separate PR first; bugs found on the way each get their own PR.
- After the stability PR merges, rebase the graduation branch so only the `lifecycle` line is left.

Precedent: Common AI, #74679 (stability docs and experimental notes in docstrings), then #74705 (one line
in `provider.yaml`).

## Don't prefix a doc-only commit's subject with `Docs:`

The subject of a doc-only commit must not start with `Docs:`. `docs` is
itself a Conventional Commits type name, so
`scripts/ci/prek/check_no_conventional_commit_message.py` matches
`Docs:`/`Docs/` against its fixed `CONVENTIONAL_TYPES` list and fails the
hook — even though `AGENTS.md` explicitly allows area-tag prefixes like
`UI:`/`API:`/`Helm:` (those aren't in `CONVENTIONAL_TYPES`, so they pass).
Write plain prose describing user impact instead (e.g. "Sync
`LLMRetryPolicy` docs with the `redact_exception` default" rather than
"Docs: Sync..."). If `check-no-conventional-commit-message` fails, drop
the leading type-like prefix and retry — don't reach for `--no-verify`.

## Review bodies on someone else's apache/airflow PR end with a `Drafted-by:` footer; replies on your own PR do not

When drafting the body of a review on someone else's apache/airflow PR, end it with a `Drafted-by:` line: a blank line,
`---`, then the footer. This takes precedence over `github-reply-draft` Convention 6, which defaults to no footer.

A reply on a review thread of your own PR carries **no** footer. The repo's `AGENTS.md` ("Commits and PRs") and its
`airflow-pr-draft-summary` skill ask for attribution on GitHub messages; leaving it off your own thread replies is the
user's ruling (apache/airflow #78608: all five drafted replies had the footer and it was removed from every one when
posted).

- Put the complete footer string in the delegation text so every review-body draft carries it verbatim (see Convention 6 for the
  reason).
- The user confirms the model string before pasting; the `Generated-by:` line in the PR description must match it.
- Wording such as "reviewed by ... before posting" assumes the user read each draft; remind them of that in the draft's
  notes.
- Other repos keep the default of no footer; when a repo explicitly asks for one, ask the user first.

## Docs PRs and code PRs from the usual provider-docs author: what of the local report is sent

Scope gate: a review of an apache/airflow PR (a docs PR, or a PR with code) whose author is the frequent contributor of provider docs in the samples below. Other authors' PRs do not follow this directly; the generic rule for an already-approved PR is in [`review-templates.md`](https://github.com/Lee-W/maigo/blob/main/skills/strict-review/references/review-templates.md). Within this scope, except the `providers/common/ai` code PRs below, and only when the local report has no must-fix, this section takes precedence over the "empty-body approve, no inline" first default in review-templates.md: when a factual error qualifies, rank the approve with that inline first; with none, rank the empty-body approve first.

**Exception first: this author's `providers/common/ai` code PRs do not take the default below** (neither "at most one factual-error inline" nor "code-level non-blocking points stay local"). At the gate, list the option of sending about three code-level inlines (input validation, an assertion that can never fail and the like). A must-fix may also go out as a comment rather than request-changes, even with CI red (one sample, #79388). Basis: on #79382 the user approved with three inlines and on #79388 sent a comment with four, both on the same day; the same day's docs PR (#79395) still got an empty-body approve. This exception also takes precedence over the "empty-body approve, no inline" first default in [`review-templates.md`](https://github.com/Lee-W/maigo/blob/main/skills/strict-review/references/review-templates.md): do not rank the empty-body approve first for these PRs (this ordering is inferred from the exception not taking that default; the user did not state it).

For the other PRs in scope, a preference inferred from what the user actually sent, not a rule the user stated: the send form is an approve with an empty or one-phrase body plus inline comments only for a **factual error**, meaning a sentence that contradicts another sentence on the same page or states behavior wrongly (for example "a limit that does not hold once the sandbox lifetime shortens it", or a reason string that reports the wrong limit). Wording nits, "could you also mention X" questions, example-style suggestions, and code-level non-blocking points (a narrowed constructor signature on a public exception, a test import placement, a missing symmetric test case) stay in the local report.

- Draft the factual error as the first inline. At the gate, when two or more findings each qualify, list a "several inlines" option next to "one" (#79237, a gate choice, not confirmed as sent); the filter is factual error or self-contradiction, not a count.
- A local verdict of NEEDS_CHANGES can still go out as an approve plus the one or two inline comments that qualify; at the gate, list "approve with one inline" (and "with several" when more qualify) next to request-changes and say it has been sent that way before.
- A code PR carries one exception: a concrete behavior point that no other reviewer has raised (for example several notifiers' wait times adding up, a check that runs unconditionally) was chosen at the gate (#77918, two such inlines; a gate choice, not confirmed as sent). List a "bring these inline" option for those instead of defaulting to leaving all code-level points local.
- Choosing an inline at the gate does not mean it is sent: on #79110 and #79230 the chosen inline was dropped at send time, and on #79230 the user wrote a different inline. Prepare the drafts as usual, but take the board and any statistics from what actually reached GitHub.

Evidence (apache/airflow, 2026-12), kept in two groups because they are different kinds of evidence:

- **Actually sent:** #77836, #77838, #77832, #77829 and #77671 (approve plus at most one factual-error inline); #78423 and #74421 (approve plus one inline); #78420, #79110, #79185 and #79223 (empty-body approve, no inline); #79230 (the gate's inline was dropped, the user sent an inline of their own plus an empty-body approve).
- **Gate choice, not confirmed as sent:** #79236 (approve plus one inline, local verdict NEEDS_CHANGES), #79237 (approve plus two inlines, local verdict NEEDS_CHANGES), #77918 (approve plus two code-level inlines and one reply).

The user gave no reason for any single choice.

## A test that is also green on `main` needs a stated reason, or its own PR

Source: apache/airflow #76015 — a reviewer ran each new test against `main`'s
source and listed the ones that passed.

Before opening the PR, for each test it adds ask: "if I revert this PR's
`src` change, does this test go red?" A test that stays green on `main` is not
covering the change. Either give it a reason in the PR description (one sentence
in the What section, e.g. that it pins a path the change runs through), or move
it to a separate PR. Don't leave it unexplained: the reviewer will ask whether
it belongs here.

## The scheduled "Upgrade important CI environment" PR is bot-regenerated

That PR is produced by `.github/workflows/scheduled-upgrade-check-*.yml` (one per target branch; the
logic is in `upgrade-check.yml`), and its head is the `ci-upgrade-<target branch>` branch that the
workflow recreates on every run. When it goes red, the cause is usually an incompatible new dependency
or an advisory, not the PR's own code. Open a separate fix PR into `main` (the next scheduled run
regenerates from the new `main`); never rebase or push the bot's branch. For an advisory, check
`gh api /advisories/<GHSA>` for `first_patched_version` first — if a patched release already exists,
waiting for the next run is often enough, and the repo's `exclude-newer` window may hide a just-published
fix until it ages in.

## Backport judgment

When a backport branch's drift-check fails because it references something
(a file, a test site) that doesn't exist on that branch, check whether the
**underlying capability** is already present on the branch before deciding
the check should just be narrowed in scope. If the capability shipped but
the newer test coverage for it didn't get backported, the right move is
usually to backport the source PR that added the missing coverage — not to
shrink the check to stop noticing the gap.

**Backporting to `airflow-ctl/v*-test`.** That branch ships only `airflow-ctl/`, and CI runs
`airflow-ctl-tests` only. Three adjustments follow:

- **Drop `airflow-core` hunks.** A cherry-pick from main that also touches `airflow-core` (for
  example a decorator plus its import that main added alongside the ctl change) must be dropped
  unless the symbol exists on the base. Run
  `git grep <symbol> upstream/airflow-ctl/v0-1-test -- airflow-core` before keeping it. Default:
  drop it and do not backport the helper. A reviewer will otherwise find an import pointing at a
  symbol the base does not have.
- **Tests follow the base's datamodel.** `airflow-ctl/src/airflowctl/api/datamodels/generated.py`
  is generated, and its field defaults can differ between main and the release branch (for
  example `ClearTaskInstancesBody.run_on_latest_version` is `None` on main, `False` on
  `airflow-ctl/v0-1-test`). A cherry-picked test that asserts a datamodel default must follow the
  base's `generated.py`: change the expected value, never edit `generated.py` or loosen the
  assertion.
- **Verify in a dedicated environment.** The main worktree's shared `.venv` carries editable
  provider installs that exist only on main (stale `.pth`), so on a release branch any
  `import airflow` dies with `ModuleNotFoundError: No module named 'airflow.providers.<x>'`. Use
  `env UV_PROJECT_ENVIRONMENT=<scratch dir> uv run --frozen --python 3.12 --project airflow-ctl pytest <paths>`
  and pin `--python`; a fresh env otherwise picks a Python without pydantic-core wheels.

**Lighter fix when you reused the checkout instead of a fresh env: repair only the provider that
errors.** Scope: provider tests in a checkout whose `.venv` was built for a different tree, either an
older-branch checkout (for example a v3-x-test backport) that reused the `.venv` built on `main`, or a
rebase onto a newer `main` where a provider moved to another directory (last paragraph of this section);
this is separate from the `airflow-ctl` list above. After
switching the same checkout from `main` to an older branch, `.venv` keeps `main`'s editable provider
metadata, and `uv run --frozen` neither removes extra packages nor refreshes the entry points of an
existing editable install. Tests then fail at collection or plugin load with
`ModuleNotFoundError: No module named 'airflow.providers.<x>...'`. It is an environment/branch
mismatch, not broken code, so do not edit code and do not rebuild the whole env. Check which branch
HEAD is on, then compare
`.venv/lib/python*/site-packages/apache_airflow_providers_<x>*.dist-info/entry_points.txt` with the
provider's `pyproject.toml`:

- provider absent on this branch: `uv pip uninstall --python .venv/bin/python apache-airflow-providers-<x>`
  (case: the huggingface provider, `No module named 'airflow.providers.huggingface.get_provider_info'`).
  First check `uv.lock`: if the package still has a `source = { editable = "..." }` entry, the provider
  moved rather than disappeared; see the third situation below.
- provider present but its registered entry point differs from the branch's source: `uv pip install
  --python .venv/bin/python --no-deps --reinstall -e providers/<path>` (case: common.ai registered
  at a newer version than a v3-x-test backport worktree's source,
  `No module named 'airflow.providers.common.ai.plugins.model_panel'`).

Touch only the provider named in the error and run the same test command at least twice after the
fix: the second error surfaced intermittently, one run went green after the first fix and the next
run exposed it. Both fixes took the same test file to a full pass on two consecutive runs. Back on
`main`, `uv run` reinstalls the removed providers; whether a provider reinstalled at an old version
is updated back automatically was not verified. The root fix is still a dedicated worktree and venv
(the dedicated-environment bullet above).

**Third situation: a rebase onto a newer `main` where a provider moved to another directory.** pytest
exits 4 at startup with `No module named 'airflow.providers.<x>.get_provider_info'` for a provider
unrelated to your change. It looks like "provider absent", but uninstalling is the wrong fix. Compare the
path in `.venv/lib/python*/site-packages/airflow.providers.<x>.pth` with that package's
`source = { editable = "..." }` in `uv.lock`; different paths mean this case. From the worktree root, with
the path taken from `uv.lock`, run
`uv pip install --python .venv/bin/python --no-deps -e <path from uv.lock>`, then run
`.claude/test-command` unchanged. Case: #79957 moved oracle from `providers/oracle` to
`deprecated-providers/oracle`.

## A cherry-picked provider source fix on a release branch does not reach the PROD image

When the provider version already has a final tag, the distribution build prints `The 'final' tag ... exists. Skipping the package.` and the PROD image installs the already-published version that the constraints pin from PyPI instead of the branch's source. The symptom is that the CI-image unit tests are green while the PROD-type jobs (e2e, docker-compose, K8S) are red. Diagnose: look in the build log for "Skipping the package" and at the provider version in the PROD constraints, then run `git merge-base --is-ancestor <fix> providers-<name>/<ver>` to see whether the published version contains the fix. If it does not, cap the dependency's upper bound on the release branch and re-lock, then remove the cap once a provider release containing the fix is published. Case (#76524): celery 5.7.0 removed a module; the cherry-picked #76591 had no effect on the PROD jobs, and a `<5.7` cap fixed them.

## Bot-opened CI-upgrade backport PRs: find the main follow-up, and push only with explicit say-so

Applies to a bot-opened `[v3-x-test] Upgrade important CI environment` backport PR whose checks are widely red while the release branch itself is green. The bot regenerates such PRs on its own schedule.

**Diagnose: the root cause is usually a main-side follow-up that was never backported.** The dependency upgrade in the bot's `uv.lock` bump needed a companion fix on `main`, and that fix is missing on the release branch. Case (#76524): `uv.lock` moved Celery from 5.6.3 to 5.7.0; 5.7 no longer exports `retry` from `celery.backends.database`, so `celery_executor_utils.py` raised `ImportError` at import, and the DB, Non-DB, K8S, Special and PROD e2e jobs all went red together; the matching fix on `main` was #76591. Fixing job by job is wasted work when the failure surface is this wide.

1. Read the failure logs of several jobs from different categories and find the first error they share.
2. Look for the corresponding fix on `main`.
3. Cherry-pick it as-is on top of the bot's commit, and reconcile it with `git patch-id --stable` against the `main` commit.
4. Re-check the PR head (below), then push as a fast-forward to the bot branch.
5. The bot overwrites that commit when it regenerates the PR. For a fix that must last, open a separate backport PR.

**Pushing to the bot's branch on apache is a per-time exception to "push only to your fork", and it needs the user's explicit instruction every time.** Authorization from an earlier push does not carry over. This does not conflict with the push rule in [`git-workflow` outward-ops-authority](https://github.com/Lee-W/maigo/blob/main/skills/git-workflow/references/outward-ops-authority.md): pushing stays the user's action unless the user has explicitly instructed this one push for this PR. Only with that instruction may the orchestrator run the single fast-forward push; without it, hand over the command and stop. Before pushing, all three must hold, otherwise stop and report:

- The user said to push to upstream for this PR.
- `gh pr view <N> --repo apache/airflow --json headRefOid` equals the parent of your fix commit (the bot can regenerate the PR at any moment).
- The push is a fast-forward (`git push <apache remote> <local>:<bot branch>`), never forced. Confirm the apache remote's name with `git remote -v` first; `origin` may be a fork.

## Review fixes on an apache/airflow PR branch land as `--fixup` commits, and the user squashes and pushes mid-review

When handling review comments on a PR branch in `apache/airflow`, the orchestrator lands each work item's
fix as `git commit --fixup=<the PR's main commit>`, with no `Co-Authored-By` trailer, and does not push.
The mechanics (`--fixup` plus autosquash, "commit yes, push no") are in
[`git-workflow`](https://github.com/Lee-W/maigo/blob/main/skills/git-workflow/references/commit-hygiene.md);
this section only adds the Airflow default and the timing.

- Autosquash, rebase onto the latest `main`, and push are the user's actions, and they may happen while the
  orchestrator is still reviewing. Before touching the branch, re-read `git log -1` and `git status` instead of
  assuming HEAD is where it was last seen; an unexpected rebase or commit means the user acted in a parallel
  terminal ([`worktree-hygiene.md`](https://github.com/Lee-W/maigo/blob/main/skills/git-workflow/references/worktree-hygiene.md)).
- Example: across one three-round fixup sequence, the user squashed and pushed twice on their own.

## Taking over or rebasing an old PR: run the mypy hook before changing anything

Scope gate: applies to a PR branch opened before apache/airflow #77494 ("Support SQLAlchemy 2.1 type hints", merged 2026-11-25) that is now being rebased onto a `main` containing it, or taken over from its author.

After #77494, the type checker reads a single-column select as `Select[int]`, not `Select[tuple[int]]`. A branch written earlier that annotates `Select[tuple[X]]` rebases without conflict, and pytest and ruff stay green, but `mypy-airflow-core` fails with `arg-type` / `return-value` errors on annotations the PR already had. Otherwise the first commit made on the branch is blocked by the commit-time mypy hook for a reason unrelated to that commit, or the failure surfaces only in CI after the push.

1. Right after the rebase or takeover, before editing anything, run `prek run mypy-airflow-core --files <the airflow-core files the PR changes>` and confirm `Run mypy for airflow-core` shows Passed. For provider files use `breeze run mypy <files>` (the prek mypy hooks do not cover `providers/`).
2. For a `Select[tuple[X]]` mismatch, change the annotation to `Select[X]` as #77494 does, and write new annotations in that shape.
3. Land the fix as its own commit, apart from any review-comment change, and say in the summary to the user that the rebase surfaced it.

## Your PR is red on an unrelated flaky test: rebase onto `main` to rerun

Once the red test on your own PR is shown to be flaky and unrelated to the PR, rebase onto the latest `upstream/main`
and push so CI runs again in full; do not propose waiting for the run to finish and rerunning the failed job. The push
(`--force-with-lease`) stays the user's action unless the user asks for it in this turn; see
[`git-workflow`](https://github.com/Lee-W/maigo/blob/main/skills/git-workflow/SKILL.md). Re-read
`git log -1` and the remote head before touching the branch, since the user may be rebasing or pushing in another
terminal. The checks in the next section still run before the push. If the upstream fix is not merged yet, say that the
rerun can still go red on the same test.

## A rebase with an unchanged patch still needs the full checks re-run

Scope gate: any rebase of your own branch onto a newer base.

The general rule is
[`post-rebase-recheck`](https://github.com/Lee-W/maigo/blob/main/skills/post-rebase-recheck/SKILL.md); the Airflow commands are:

- Before pushing, run `prek run --from-ref upstream/main --stage pre-commit`, and for a PR that touches the front end also
  run `tsc` and the related `vitest` in `airflow-core/src/airflow/ui`. A `range-diff` showing `=` for every commit proves
  only that the patch is unchanged, not that it still passes on the new base.
- A rebase-only re-review does not stop at `range-diff`: the verification step still runs full prek, mypy and the front-end
  `tsc`.
- When the PR adds a required parameter or prop, find every caller on the new base after the rebase.
- `prek run --from-ref` stashes unstaged changes and checks HEAD, so a fix not yet committed must be listed with `--files`.
- After the rebase, check each test helper the branch added against `devel-common/src/tests_common/`: search for the
  underlying function it calls (e.g. `clear_db_apdr`), not your own fixture name, which only finds itself, and switch to
  the shared helper if one exists. Case: a hand-written cleanup fixture was still there after #77588 added
  `clear_asset_partition_rows` to `main`.

Cases (apache/airflow #71392 and #71393): after a rebase the patches were identical, yet both PRs' CI would have gone red.
In one, `main` had gained the `check-no-new-unspecced-mocks` hook and the PR's tests contained mocks without a spec. In the
other, the PR added a required prop to `TriggerDAGForm`, and a test file added to `main` afterwards also renders that
component without passing it, giving 5 TS2741 errors. Both were seen only by running the checks during a self-review.

## Rebasing a branch that carries a migration: re-chain, change only the number and `down_revision`

Scope gate: a rebase of a branch that adds an Alembic migration under `airflow-core`, onto a `main` that gained a migration in the meantime.

Change:

- The file-name number moves later (`git mv`) so that the final HEAD has no duplicate number for the version.
- The `Revises` line in the docstring and `down_revision` of the branch's first migration point to `main`'s new head.
- The version map in `airflow-core/src/airflow/utils/db.py` (for example `"3.5.0"`) keeps pointing at the branch's own head.
- `airflow-core/docs/migrations-ref.rst`, as generated by the `update-migration-references` hook (it needs Docker).

Do not change:

- The branch's own revision id.
- **`Create Date`.** No check or convention requires it to increase or to be later than the previous migration: Alembic orders by `down_revision`, and the dates of adjacent migrations on `main` are not monotonic. Rewriting it only makes the commit differ from the original patch and adds unmatched commits to `range-diff`.

How to apply:

- Put both lists into the rebase delegation and say "do not touch Create Date" explicitly.
- A duplicate number in an intermediate commit is fine; judge the final HEAD. Verify by reading each file's revision and `down_revision`: one linear chain, one head; then run `airflow-core/tests/unit/migrations`.
- After the rebase, check the branch's commit messages with `git log --format=%B` for a hard-coded previous revision, date or file number; list those to the user rather than rewriting messages yourself.

Case (apache/airflow #71393): re-chained twice in one day; the second time an agent moved both Create Dates to the day of the rebase on the stated ground "it must be later than the new migration", and an independent check found no rule behind it; the last commit's message also named the previous revision and was stale after the re-chain.

## Review-time diff basis: `origin` may be a stale fork, and a stacked PR's base is not `main`

Scope gate: applies when reviewing or addressing comments on a local branch, or when a PR's base branch is not `main`.

- **`origin/main` can be wrong.** In an Airflow checkout `origin` can be the user's fork, whose `main` is out of
  date, while the PR itself lives in `apache/airflow` and the local branch has usually been rebased. A
  `git diff origin/main...HEAD` then lists dozens of files that are not the PR's (one review saw 44 files where the
  PR's real change was 2). Count the branch's commits with `git log --oneline` and diff `HEAD~N..HEAD`, or diff
  against upstream's `main`. When the pushed head's SHA differs from the local HEAD, use `git range-diff` to tell a
  rebase from a content change.
- **Stacked PRs.** Before reviewing, run `gh pr view <n> --json baseRefName,baseRefOid`. If the base is another PR's
  branch:
  - `gh pr diff` is the increment over that base and is the review target.
  - A local `git diff origin/main..<ref>` is **not** the PR diff: it folds in the parent PR and upstream drift
    (one case: GitHub showed 8 files, the local diff against `main` showed 21). For the increment use
    `git diff <parent head> <this head>` after `git merge-base --is-ancestor` confirms the parent is an ancestor.
  - Checks on such a PR may show every job as skipping. Don't read that as evidence either way; say "CI gives no
    evidence" in the report and ask the author to post results after retargeting to `main`. The *reason* they skip
    (a workflow filter on the base branch) is an inference: the workflow configuration was not read to confirm it.
  - Review the parent PR separately.
  - If the parent later squash-merges, the child needs `rebase --onto`; a local review normally doesn't simulate
    that, so list it as unverified.

## When `origin` is a fork: PR heads and `main` live on `upstream`, and maigo scripts take `--repo apache/airflow`

Scope gate: applies in a checkout where `origin` is a personal or organization fork of `apache/airflow` and `upstream` is `apache/airflow` itself (check with `git remote -v`).

- **Build the review worktree from `upstream`.** The PR heads of an apache PR exist only on `upstream`:
  `git fetch upstream pull/<n>/head:refs/remotes/upstream/pr/<n>`, then
  `git worktree add --detach .worktrees/review-<n> upstream/pr/<n>`. Take the merge-base against `upstream/main`, not `origin/main`. `git fetch origin pull/<n>/head` fails with `couldn't find remote ref`.
- **Pass `--repo apache/airflow` to maigo's scripts.** For `review_report.py`, `artifact_path.py` and the like, use the value `gh repo view` returns (`apache/airflow`), not the fork's `<owner>/airflow` taken from `origin`. With the fork's name the artifact path is computed as `review/airflow-<N>` instead of the `apache/airflow` path, and `check-coverage` reports `report_missing_or_legacy` for a report that exists.
- **Compare your own PR's pushed head against local `HEAD` with `git fetch origin <branch>`.** Your own branch lives on the fork (`origin`), unlike another author's PR head. Run `git cat-file -t <headRefOid>` to confirm the object arrived, then `git range-diff <base>..<pushed> <base>..HEAD` to confirm the patches are equivalent (differing SHAs can be just a rebase).
