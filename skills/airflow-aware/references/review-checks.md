# Airflow review-time checks (strict-review items 10+)

`skills/airflow-aware/SKILL.md` §10 uses the index below to select review checks.
Screen the diff, changed paths, and available PR description and commit metadata.
A diff can match multiple rows. Read each matching section and apply its stated
scope and severity. Resolve uncertain matches by reading the relevant section.

## Contents

| Signal | Section to read |
|---|---|
| Execution API payload models, SDK generated models or comms payloads, or new Execution API routes | 10.1 |
| Sibling PR references, split rollout, or a dependency on another PR's symbols | 10.2 |
| New top-level Unix-only imports (`fcntl`, `pwd`, `grp`, `resource`) or heavy type-only imports in scheduler, Dag File Processor, triggerer, or worker code | 10.3, 10.4 |
| Possible security finding relative to Airflow's documented security model | 10.5 |
| User-visible Core, chart, or `dev/mypy/` changes, newsfragments, or a claim about migration immutability | 10.6; 10.11 for newsfragment content |
| Provider breaking or notable behavior change, or provider changelog edits; a new kwarg in a trigger's `serialize()`; a user-supplied callable moved to another thread | 10.7, including its "What a behaviour note has to get right" subsection |
| An operator parameter that gains Jinja / XCom support or changes its `__init__` validation; operator parameter or template field that switches a protective behaviour, passthrough kwargs, or declarative spec/schema checks | 10.46 |
| User-controlled values put into an external store's filter or query, or a feature only some backends support | 10.47 |
| Edits made to get a check through (bulk comments or markers), or unrelated `uv.lock` / constraint changes | uv.lock drift diagnostic, "Review angle — changes made only to get a check through" |
| Revert of a recent fix, or a self-discovered bugfix, CI-red fix or newly assigned implementation task | 10.8, 10.9 respectively |
| Deferred work or forward-looking wording in a comment, PR, commit, log, audit entry, or error message | 10.10 |
| Direct `BaseOperator` subclass edits or operator template-field value handling | 10.12, 10.29 respectively |
| Edits to `registry/src/*.njk` or its data sources, or other `dev/registry/` or `registry/` changes | 10.13 for templates and data sources, 10.23 for module category/label |
| New provider or new major capability | 10.14 |
| Cross-timetable `partition_date` comparisons, sorting, or bound validation | 10.15 |
| New or changed log/audit fields, or scheduler-written audit `Log(...)` rows | 10.16, 10.35 respectively |
| Capped row-locked query, repeated queries over the same rows, or dialect-specific dispatch | 10.17, 10.20, 10.22 respectively |
| `providers/common/ai` hook or hook-created object gains a capability, or changes to code, tests, or docs about supported vendors | 10.18, 10.26 respectively |
| Added or removed `DAGResponse`-family fields | 10.19 |
| Provider `docs/index.rst` cross-provider table, `airflow-ctl/RELEASE_NOTES.rst`, or generated files after a `provider.yaml` edit | 10.21, including its `provider.yaml` subsection when applicable |
| Operator pushes extra XCom keys, or `common.ai` pushes Pydantic outputs to XCom or changes a released operator's output/serialization path | 10.24, 10.36, 10.37 respectively |
| SDK/Core capability gap presented as a bugfix or feature | 10.25 |
| Metric ratios, counters used to derive a ratio, or new metric names | 10.27, including its registry subsection when applicable |
| New schema-validated fields or edits to provider metadata schemas | 10.28, 10.30 respectively |
| Cross-provider dependency floor or optional extra | 10.31 for `# use next version`, 10.33 for optional-extra version floors, 10.39 for new or widened extras |
| Zero-argument method that returns derived state | 10.32 |
| Provider hook connection-field parsing or validation | 10.34 |
| Deferrable path, trigger class, or `execute_complete` edits | 10.38 |
| Provider operator diff touching `defer`, `on_kill`, resume logic, or logic that keeps a resource (a pod, a job, a temporary file) for a later retry | Case studies for durable or resumable provider operators (adjacent to 10.38) |
| New or changed exception path in task execution, a hook, or trigger-resume code | 10.40 |
| Agent `Co-Authored-By` trailer on another contributor's PR | 10.41 |
| Added or changed `asyncio` use or supervisor comms calls | 10.42 |
| Diff adds an allow-list, filter, or state-selection parameter | 10.43 |
| New constructor parameter on an existing operator, or a new subclass-set attribute on a mixin or base class | 10.44 |
| Writes to a task state store or durable journal, or a batch helper or its docs example | 10.45 |
| Claim that a symbol is released, a change is breaking, or docs promise support on Airflow X and later | Before calling a symbol “already released” or a change “breaking”, check the release tags |
| Example Dag or parsing rule that reads external data (financial filings, API responses) | Parsing external data: run it on several real sources |
| Scheduler timer callback, `DELETE` built from a subquery, Postgres error-code handling, unique-constraint get-or-create, new scheduler-loop work that creates or resolves rows, a row lock around a check-then-write, or a shared-lock read followed by a write | DB portability and concurrency |

Stop the initial read here. Locate section boundaries with `rg -n '^## ' <file>`
and read the selected line ranges up to the next heading. Honor each section's
scope before assigning severity. Keep the corresponding trigger here when adding
a numbered check.

For any task, look up only the named section when working on secrets-masker
tests, example Dags, lockfile drift or `uv` pin churn, provider metadata, or
migrations, or when a worked case study helps.

## Secrets masker tests: `@pytest.mark.enable_redact` + reset before use

Airflow-specific supplement to `python-aware`'s "Tests touching global state must
reset themselves" convention (`skills/python-aware/references/test-conventions.md`):
a test that calls `mask_secret()` must be marked `@pytest.mark.enable_redact` (a global
autouse fixture otherwise patches redact/mask_secret out) and must call
`reset_secrets_masker()` before registering its own pattern — otherwise it inherits
patterns registered by earlier tests and leaks its own secret to whatever runs next.

## 10.1 Execution API wire-format gate *(Block-level)*

If the diff touches any of:

- `airflow-core/src/airflow/api_fastapi/execution_api/datamodels/*.py`
- `task-sdk/src/airflow/sdk/api/datamodels/_generated.py`
- `task-sdk/src/airflow/sdk/execution_time/comms.py` payload schemas
- `airflow-core/src/airflow/api_fastapi/execution_api/routes/*.py` (new endpoints)

then there **must** be a corresponding new (or updated in-progress) version file under
`airflow-core/src/airflow/api_fastapi/execution_api/versions/v2026_XX_XX.py`
registering `instructions_to_migrate_to_previous_version` for old clients.
Missing version file → **Block**, point at
[`contributing-docs/19_execution_api_versioning.rst`](https://github.com/apache/airflow/blob/main/contributing-docs/19_execution_api_versioning.rst).

Reason: server `StrictBaseModel` payloads default to `extra="forbid"` and 422 unknown
fields, so mixed-version rollouts break silently otherwise.

## 10.2 Multi-PR split: wire-format symbol cross-check

If the PR body says "PR N of M", "split from #NNNNN", "consumes what was added in
#NNNNN", `cc:` mentions the same reviewer across sibling PRs, **or the PR body/commit
message explicitly references a sibling PR** ("see #NNNNN", "lands with #NNNNN") —
that reference alone is a trigger, not just a structurally-declared multi-PR split —
fetch the sibling PR's diff (`gh pr diff <sibling> --repo apache/airflow`) and verify:

1. **Field names** on dict/Pydantic payloads match character-for-character (singular
   vs plural, underscore placement, casing).
2. **Field types** match (e.g. `list[str]` on the producer matching `list[str]`
   reader on the consumer, not `str`).
3. **Method/kwarg names on shared interfaces line up across all three of the SDK,
   wire, and backend layers** — not just one layer against another; a name can agree
   between two of the three and still diverge on the third.

Mismatches are typically **Block-level**: silent end-to-end breakage that the PR's
own tests will not catch because they're self-consistent against the wrong shape.
Past examples: #66699 renamed `retention_days` → `expires_at` in prod but not tests;
#66782 consumer reads `partition_key` while #65447 producer emits `partition_keys`;
#66859's backend test stub kept `retention_days=None`, which works against current
`main` but breaks once sibling #66699's rename lands first.

**How to apply**: when fetching the current PR's diff, also fetch the named sibling
PR(s) in the same pass. Build a small "symbol table" — literally list each wire/API
name from each side side-by-side — and compare it, rather than reading each diff
separately and trusting memory to catch a mismatch.

## 10.3 Top-level imports of Unix-only modules

Top-level imports of `fcntl`, `pwd`, `grp`, or `resource` break Windows.
Flag as **Block** unless the whole file is Unix-gated (e.g., `sys.platform != "win32"`
guard at module top, or the file lives under a `_unix` / `_posix` submodule).

## 10.4 `TYPE_CHECKING` guards for heavy type-only imports

In multi-process code paths (scheduler, Dag File Processor, triggerer, worker), heavy
type-only imports (e.g., `kubernetes.client`, `boto3`, `google.cloud.*`) must be
guarded by `if TYPE_CHECKING:` — pulling them into every fork balloons memory and
startup time. Flag as **Request changes**.

## 10.5 Security finding classification

When flagging a security concern, classify it as exactly one of three before
reporting:

- **Actual vulnerability** — code violates the documented security model
  (e.g., a worker gaining direct DB access, scheduler executing user code,
  unauthenticated user reaching a protected endpoint). Report as Block.
- **Known documented limitation** — gap in the current implementation that's
  already tracked (Dag File Processor / triggerer DB access, shared Execution API
  resources, multi-team not enforcing task-level isolation). Do **not** re-report
  as a new finding; reference the existing tracking.
- **Deployment hardening opportunity** — improvement a Deployment Manager can make
  beyond what Airflow enforces natively (per-component config, asymmetric JWT
  keys, network policies). Belongs in deployment guidance, not a code-level issue.

Authority:
[`airflow-core/docs/security/security_model.rst`](https://github.com/apache/airflow/blob/main/airflow-core/docs/security/security_model.rst).

## 10.6 Newsfragment file presence

If the diff modifies code under `airflow-core/`, `chart/`, or `dev/mypy/` and is
user-visible (feature / bugfix / breaking change / doc change with user impact),
look for a matching
`<distribution>/newsfragments/{PR_NUMBER}.{bugfix|feature|improvement|doc|misc|significant}.rst`
file in the diff. Missing → flag as **Request changes** (not Block) — this is the
author-side rule, for your own diff; for someone else's PR see the last bullet below
and strict-review `review-judgment.md` §32.
**Do not** require newsfragments for changes under `providers/` or `airflow-ctl/`
— their release managers regenerate the changelog from `git log`.

Four related sub-judgments for unreleased-version work:

- **`Guard:` not `Regression:` for a bug caught during the same unreleased feature's own
  development.** A test or comment describing a bug found and fixed while a feature is
  still unreleased must not open with `Regression:` — there is no shipped-then-broke
  baseline, so `Regression:` misleads a reader into thinking a released version broke.
  Reword to `Guard:` and state plainly that it guards against reintroducing a bug seen in
  an earlier draft. Reserve `Regression:` for behavior that worked in a released version
  and then broke.
- **Mutating an existing Alembic migration file for an unreleased version is acceptable,
  and preferred over adding a new revision.** Don't flag this as a blocking issue or
  insist on a new revision just because the migration already exists on `main`. The
  criterion is "has this migration's version shipped?", not "is this migration in
  `main`?" — Airflow's "migrations are immutable" rule applies to released versions;
  additive changes to an in-development version's migration belong in the existing file.
  Released-version migrations remain immutable — still flag those.
- **A `_private_ui` route bug fix doesn't need a newsfragment — judge by same-file
  precedent, not by release status.** Don't resolve this by arguing whether the route
  already shipped; check `git log` on the route file (e.g.
  `airflow-core/src/airflow/api_fastapi/core_api/openapi/_private_ui.yaml` endpoints) for
  a precedent bug-fix commit on the same file and follow what it did, even when the
  endpoint is confirmed already shipped in a release.

  Second instance of the same method, this time for an additive field: for a
  `DAGResponse` new optional field + UI prefill behavior change, walk the last
  ~25 commits touching `api_fastapi/core_api/datamodels/dags.py`
  (`git log --format=%H -25 -- <file>`, then check each for a matching
  `newsfragments/` entry) rather than guessing from the golden-rule intuition
  or the feature's release status. Precedent: an additive optional response
  field + UI detail-page display got **no** newsfragment; an API type change
  got **no** newsfragment; a config-option PR that also introduced a behavior
  tier **did**. Conclusion for this shape (additive optional field + UI
  prefill): don't add one, let a reviewer request it if they disagree — this
  is a convention-conformance input, not a waiver on the checklist item.
- **When reviewing someone else's PR, a missing newsfragment or provider
  changelog entry is not a must-fix and does not by itself justify Request
  changes.** Mention it at most as one optional sentence in the review body.
  Evidence: maintainers approved #73959 (core bug fix, no newsfragment) with no
  comment on it, and #73957 (common.ai retry-behaviour change, no changelog) with
  only a naming inline; `AGENTS.md` itself defaults to *not* adding a newsfragment.
  Downgrade it to a nit or suggestion and keep it out of the verdict. If the PR
  itself admits a breaking change (e.g. its migration path lists removed APIs) it
  may be raised in the body, but leave whether to block to the maintainer. A
  newsfragment whose *content* misleads users is a separate defect — see 10.11.

## 10.7 Provider changelog: breaking/important behavior changes must be hand-edited into `docs/changelog.rst` *(Request changes)*

**Scope gate**: only applies to diffs under `providers/<name>/`. Does not
apply to `airflow-core/`, `chart/`, `dev/mypy/` (10.6's newsfragment rule) or
`airflow-ctl/` (fully RM-generated, PRs must not touch `RELEASE_NOTES.rst`).

`providers/AGENTS.md`'s documented rule runs the **opposite** direction from
10.6's newsfragment rule: a breaking or important behavior change must be
hand-edited into that provider's `docs/changelog.rst`, directly below the
`Changelog` header, in the same PR. Routine feature/bugfix/misc entries are
collected automatically by the release manager from commit messages — most
PRs should **not** touch the changelog at all. pre-1.0 is not an exemption;
the rule applies regardless of the provider's version — confirmed precedents:
#69695 (exasol, `pyexasol` 2.x bump), #69474 (postgres, `psycopg` v3 default),
and #67644 (common.ai, Pydantic XCom — that provider is itself pre-1.0);
`gh pr diff <n> --name-only` on each hits `providers/<p>/docs/changelog.rst`.

Two traps when judging this:

- **Don't use "this provider's changelog.rst has never been touched by a
  feature PR" as evidence the rule doesn't apply.** A young provider's
  changelog only shows `Prepare providers release` entries because the file
  itself is young, not because hand-edited entries are unusual in this repo —
  check a mature provider's changelog (e.g. `providers/amazon/docs/changelog.rst`)
  for the counter-example before concluding otherwise.
- **Don't conflate this with `airflow-ctl/RELEASE_NOTES.rst`, which is fully
  RM-generated and explicitly forbids PR edits** — the two files have
  opposite contribution models; a lesson learned from one does not transfer
  to the other.
- **Don't copy another provider's "unreleased heading" as if it were the
  convention, without verifying insertion first.** Before adding an
  unreleased behavior note, actually simulate where the next release-prep
  will insert the next version by running
  `_find_insertion_index_for_version()` from
  `dev/breeze/src/airflow_breeze/prepare_providers/provider_documentation.py`,
  and cross-check `providers/AGENTS.md`'s `NOTE TO CONTRIBUTORS` template for
  whether a version heading belongs there at all. A version heading that
  looks like established practice may actually be wrapped in the manual
  `.. Below changes are excluded from the changelog. Move them...` staging
  block and have sat there, un-migrated into a real version section, since it
  was added — that's years-old unpaid-down debt, not a convention to cite.
  Copying it makes the next release-prep insert the real release notes
  **above** that fake heading, permanently trapping the behavior note under
  the wrong version and outside the actual release section. The correct
  placement is directly under the `Changelog` header with no version heading
  layered on top.

Judge "is this breaking" by **actual runtime behavior**, not the diff's type
annotations: a return-type change from `tuple[bool, str | None]` to
`tuple[bool, str | None, str | None]` breaks any caller that unpacks it
(needs a changelog entry); a signature narrowing from `-> Any` to a concrete
type, where the `return` statement itself is unchanged, has zero runtime
delta (no changelog entry needed) even though the type annotation looks like
a bigger change. Misjudging toward "breaking" forces a false changelog
entry; misjudging toward "routine" leaves downstream users with an
unrecorded `ValueError: too many values to unpack` after upgrading. This is
a convention-conformance input, not a waiver on the checklist item.

**Did the old behaviour promise anything? (single verified sample, medium
confidence.)** Scope: the diff changes the behaviour of a provider that has
already released — for example "return a result to the caller or the model"
becomes "raise / fail the attempt". Whether that is a hand-written changelog
entry depends on whether the **old behaviour was written down as something
users can rely on**, not merely on whether behaviour changed. Check the last
release tag's artifact, not the PR's rewritten text:
`git show <last release tag>:providers/<p>/docs/<page>` and the old docstring.
Old docs or docstring present the old behaviour as a usable contract → breaking,
hand-write the one-line entry (must-fix; providers use no newsfragment). Old
behaviour is only an implementation detail the docs never mention → raise it as
a question for the author instead of a must-fix. Sample: apache/airflow #76785
changed `run_durably` (already in 1.0.0) from returning `final_output=None` plus
interruptions to raising `UnsupportedToolDeferralError`; the old text described
that return as supported usage, so it was must-fix. A sibling PR (#76783)
reached the opposite verdict ("mostly just fails earlier") **without** anyone
checking whether its old docs made a promise, so the rule rests on the one
confirmed case — when you apply it, do the `git show` check rather than
guessing from the size of the change. Complements the "is this breaking"
paragraph above: that one says what counts by runtime behaviour, this one says
how to tell a promised behaviour from an incidental one.

**Sub-case: a security-hardening PR makes a Stable feature reject input that used to work.**
Scope: the provider documents Stable features (for example `providers/common/ai/docs/stability.rst`,
which says narrowing what a Stable feature does needs a major release), and the PR's stated reason
for the narrowing is security hardening. Accept shipping it in a minor release. The exception costs
users a query that is suddenly refused after an upgrade, so ask the author, as a question, to hand-write
a behaviour-change note in that provider's `docs/changelog.rst` listing what will now be rejected (the
changelog is otherwise generated from `git log`, so without this nobody writes it). Do not ask for an
opt-out switch and do not ask to wait for a major release. Tell hardening apart from other narrowing
first; only the former gets this exception. The point goes in the review body (it has no diff line to
anchor on) and counts as one of the reasons for request changes. When PRs are stacked, raise it once on
each, and the second may point at the first. Basis: a maintainer ruling on apache/airflow #78264 and
#78265 (SQL validation starting to refuse comments, locking reads and engine-specific functions).
For a new check that is not security hardening, the next sub-case asks for an opt-out or a warning instead.

**Sub-case: a new check or rejection turns usage that worked in the previous release into a hard error.** Scope: any PR
in the repo (providers and task-sdk) that adds a validation or a refusal. List the usages that were legal in the previous
release and confirm the new check does not reject them. If the change makes a whole class of input fail hard, ask for an
opt-out or for a warning (or a logged drop) instead of an exception. Where the change alters the behaviour of an already
shipped class (for example `SQLToolset`), also ask for a `.. note::` under the changelog header, and update that class's
docstring and the related doc pages in the same change; "the changelog was updated" does not count unless the note covers
this behaviour change. Cases (two PRs, three reviewers): #77759, a maintainer said turning this into a hard error was too
drastic and that silently dropping the value with an error-level log, or at least an opt-out, would be friendlier, and
another reviewer showed that `yield Metadata(..., alias=...)` used to work and now raised `ConflictingOutletError`;
#76230, a change to released `SQLToolset` behaviour that users would hit on upgrade, with no changelog note. A local review
found the first on its own and missed the changelog note on the second. This is the opposite default from the
security-hardening sub-case above, which excludes an opt-out; tell hardening apart from other narrowing first.

**Never rewrite a released version's section.** A version that is already tagged (`git tag -l 'providers-<provider>/*'`)
describes what was published, so a PR that edits `changelog.rst` must not change the notes under it, and must not add a
note for unreleased behaviour there. New content goes in an upcoming note directly below the `Changelog` header. When
reviewing, check the edited section against the published version (tag, and the release's metadata on PyPI). When writing
your own PR, run the `git tag` command first to see whether the top version heading is already tagged. Cases: apache/airflow
#74557 and #77858; a local review missed it on both (a review of another author's PR on #74557, a self-review on #77858).

**What shape the entry takes** depends on whether the provider's version has
been cut yet. If `pyproject.toml`'s `version =` for that provider is
unchanged vs `main`, the release hasn't happened — the entry is a single
`.. <short label>` rst comment (e.g. `.. Behavior note`, `.. Bug fix`),
followed by a blank line and a plain, fully unindented text paragraph,
placed under the `Changelog\n---------` header and above the
then-current-latest version heading. Don't take the file's current state as
the template for this: an already-released version section shows the same
note as an indented `.. note::` directive — that's the release manager's
release-prep transform of the contributor's original comment form, not what
a contributor should write. Find same-file precedent with
`git show <commit> -- providers/<p>/docs/changelog.rst` on a commit that
*introduced* an entry (not the released state), and match its label style.
Verify with `prek run --files providers/<p>/docs/changelog.rst`, which runs
the `Check changelog format` hook. Case study: openai provider's
`changelog.rst` — precedent commits `ef1a92bd80` (#69408, `.. Behavior
note`) and `b2d1d8183d` (#69534, `.. Bug fix`) both used the unindented
pre-release comment form; apache/airflow#72151 was where a contributor
initially wrote the indented `.. note::` form and was asked to match these
two precedents instead.

### What a behaviour note has to get right

Same scope as above; these also apply to the Breaking changes of a PR description.

- **Verify every "used to work, now fails" item (and the reverse) against `main`, with its condition.** Confirm the old
  behaviour on `main` (or the pushed base): run a probe if you can, otherwise read the code and say "code read only".
  Check each input type named in the sentence one by one (literal, template, native render, XComArg, mapped value are
  different cases) and don't pull an unchecked one in with "or"; re-verify what a rewrite newly covers. When the
  implementation changes the condition, list again which previously working inputs now fail. Case (apache/airflow #79749):
  the note was wider than reality once (upstream output already failed at import on `main`) and narrower once (a
  single-character string as `table_names` was missing).
- **State who is affected and who is not.** Every "fails / is refused after upgrading" sentence carries its condition
  (which capability, which parameter, whether the task can retry) and known exceptions; the reader must be able to tell a
  triggering example from a non-triggering one. When the escape hatch is documented on a page, link there instead of
  rewriting it. When asking for a fix, give the verbatim replacement sentence, say not to add unrequested ones, and
  re-check the whole paragraph afterwards. Case (apache/airflow #79740): across three rounds of review and fact-checking,
  the changelog and the PR description were each caught once written wider than the code (a condition was missing), and
  the sentence added to fix it then left out an exception.
- **Give the reason and link the core doc** *(one reviewer's opinion on one PR — a checkpoint, not a rule)*. In a
  `.. note::` about a behaviour that comes from a core mechanism, add one sentence of why and a
  ``:ref:`text <apache-airflow:label>` `` link, as `providers/common/ai/docs/retry_policies.rst` does. Confirm the label
  exists, also in the docs of the lowest Airflow version the note mentions; if the subsection has no label, link the
  parent section and say where it lands. Then `breeze build-docs <provider>` (`--answer n` in a non-interactive shell,
  or it stops at the image rebuild prompt) and check there is no `undefined label` and the HTML href is right. Case:
  apache/airflow #80113 (`apache-airflow:deferring/writing`).
- **A user callable moved to another thread is a behaviour change.** When the diff wraps a user's `notify()`, callback or
  hook method in a thread, an executor or a timeout wrapper, the entry says it runs on another thread and for which
  Airflow versions. A custom implementation calling `asyncio.get_event_loop().run_until_complete(...)` then raises
  `RuntimeError: There is no current event loop in thread ...`; if that failure is only logged, the user never learns it
  from the task state, so the note matters more. Case: apache/airflow #79670 (one PR).
- **A new kwarg in a trigger's `serialize()` breaks an older triggerer.** With worker and triggerer on different provider
  versions (rolling upgrade or rollback), the old triggerer gets an unknown kwarg, raises `TypeError` and the deferred
  task fails. Don't write the kwarg when it equals the default (ask for a test that pins this). A path that always writes
  a non-default value is the affected scope: the note says which operator or sensor, that it fails while the versions
  differ, that clearing the task recovers once they match, and any setting such as `soft_fail` that changes the outcome.
  A code comment claiming compatibility names the paths it does not hold for. Case (apache/airflow #80113,
  `cancel_on_kill`): the comment was true for the operator's trigger only; the sensor always wrote `False`. See also
  "Provider public-surface compatibility" in
  [`design-integrity.md`](https://github.com/Lee-W/maigo/blob/main/skills/airflow-aware/references/design-integrity.md).

## 10.8 Revert of a recent fix: check for a tracking issue first *(judgment gate — avoid a false-positive regression flag)*

**Scope gate**: only applies when the diff/PR title/description reverts, or
partially reverts, a commit that landed recently.

Before flagging a PR that reverts a recent fix as a regression, check the PR
body / linked issue for a tracking issue that lists the revert as a planned
step. A tightened prek/CI rule sometimes forces code into a worse shape
temporarily; when the rule is later relaxed, a tracking issue enumerating
"Revert / Split / Rewrite" items records the planned cleanup. Finding such
an issue means the revert is a governed wrap-up, not a regression — read the
tracking issue's content and confirm the revert is actually listed in it
before treating it as intentional; absence of any such reference is when to
treat it as a real regression.

## 10.9 Before building: verify nobody already has it *(Request changes if evidence is missing)*

**Scope gate**: applies to a bugfix PR/branch where the bug was
**self-discovered** (found by the agent itself while working on something
else), to a CI-red fix not opened from a tracked issue, and to any new
implementation task the user assigns.

For an assigned task, search **before dispatching exploration** and put the
result in the first reply; when one message holds several tasks, search each.
Besides the commands below, look at the open PRs of the maintainers closest
to the area and at the branches on your own working fork, and say what the
search cannot see (work not pushed yet, internal tickets).

Before investing further in the branch, and again before opening the PR,
check whether `upstream/main` already has an equivalent change in flight or
merged:

```bash
git fetch upstream main && git log upstream/main --oneline -30 -- <the paths touched>
gh pr list --search "<keywords>" --state all
```

The repo's own "Before starting: check for an existing PR" convention is
written for *taking* an issue, so it's easy to skip for a bug spotted
directly in `main` — that's exactly the gap this check closes. Re-check
after a long working session; upstream moves while work is in progress. A
merged upstream fix means drop the branch (verify how much of the diff still
adds value — sometimes only a small leftover, like a missing translation
string, survives); an open PR means review or build on it rather than
opening a near-duplicate.

Full-text `gh pr list --search` is noisy on a large repo; `gh pr list --author <login>` is more
reliable (find the login with `gh pr view <a PR they merged> --json author`). Finding nothing does not
mean nobody is on it — that information often lives only in chat — so put what you searched and "is
anyone already on this?" to the user **before opening a worktree**, not after implementing.

**Claimed in a comment only.** That question is for the case with no claim signal at all. When
someone has said in an issue comment that they will do it but there is no open PR, implement it:
do not first draft a coordination comment on the issue, and still leave out the parts the issue
explicitly reserves. An open PR is what counts as taken.

**Your PR overlaps someone's approved PR.** When both change the same class or function and would
conflict, check the other PR's state (`gh pr view <n> --json state,reviewDecision,mergeStateStatus`),
list the overlapping files, functions and any opposite behaviour to the user, and ask which goes
first; do not choose. When the other PR is approved with green checks, recommend by default that it
merges first, then rebase onto it, delete the overlapping part and keep only the extra behaviour,
and judge every review comment again against the new HEAD. Case: apache/airflow #79578 (one data
point).

## 10.10 Forward-looking code comments need a tracking-issue URL or a neutral rewrite *(Request changes)*

**Scope gate**: only applies when the diff contains a forward-looking phrase
naming a possible future change with no inline tracking-issue URL — e.g.
"switch to X if this becomes a problem", "we might revisit this later",
"could be replaced by Y".

The repo's own
[`AGENTS.md`](https://github.com/apache/airflow/blob/main/AGENTS.md) "Tracking
issues for deferred work" section already mandates a tracking issue (with an
inline URL comment at the workaround site) for the narrower case of a PR
that ships a **workaround, mitigation, or partial fix** — apply that section
as the authority for those PRs, and flag a missing tracking-issue URL there
as Request changes.

For a forward-looking comment **outside** that narrower "workaround" scope
(a stray aside in otherwise-complete code, or PR-description prose), it
still needs one of two forms:

- **Real tracking issue** — inline the issue URL.
- **Neutral trade-off note** — rewrite to describe the design choice and its
  known consequence, without promising a future fix, when no real follow-up
  is actually planned. Don't manufacture a placeholder tracking issue just
  to satisfy this check — delete the promise and state the trade-off
  instead.

Orphan phrases with neither form are must-fix; apply the same posture to
PR-description and commit-body text, not just code comments.

The same judgment also governs log/audit/error message text, not just code comments —
see `skills/strict-review/references/recurring-patterns.md`'s "Log/audit/error messages
state what happened, not why it might change later."

## 10.11 Newsfragment content must reflect a genuine capability delta vs upstream *(Request changes)*

Presence of a newsfragment file (10.6) doesn't mean its content is accurate.
Before accepting one, diff the branch against `upstream/main` to confirm the
capability it describes is genuinely new or changed **relative to what's
already shipping**:

```bash
git show upstream/main:<file> | grep <symbol>
git diff upstream/main -- <file>
```

Two specific traps this catches: a flag/field/behavior added **and removed**
within the same unreleased PR (net: users never saw it, so its removal isn't
user-facing and shouldn't be newsfragmented as a removal); and a newsfragment
describing what reads like a new capability but turns out to be an internal
rework with the same observable behavior already on `upstream/main` (check the
actual pre-PR code, not the PR's own framing of "before"). If the net delta is
"internal rework, no observable change," the newsfragment should be dropped —
apply the repo's own golden rule (`CLAUDE.md` / `AGENTS.md`: only add a
newsfragment when certain it's user-facing).

## 10.12 Operator `__init__` vs `execute()` check placement, and rendered-guard symmetry *(Request changes)*

**Scope gate**: only applies when the diff touches a class that directly
subclasses `BaseOperator`. The `validate_operators_init.py`-style prek hook
only scans direct subclasses — an operator behind an intermediate base class
(e.g. a shared `LLMOperator`) isn't scanned and is not valid precedent to cite
either way.

- **Provision vs rendered-value.** A check that only asks "did the user
  provide this parameter" (`field is None` / `is not None`) belongs in
  `__init__` — even when the field is a template field. A check that needs
  the *rendered* value to answer (is the value itself valid after templating)
  stays in `execute()`. "It's a template field, so it can only be checked in
  `execute()`" is not a valid justification for moving a provision check out
  of `__init__`. Note the hook only sanctions *identity* comparisons
  (`is None` / `is not None`) as provision checks — a truthiness form
  (`not field` / `if field`) is still flagged even in `__init__`, so rewrite
  to the identity form rather than just relocating the check.
- **Template-field type dispatch.** For a template-field constructor
  parameter typed as a non-`str` union (`int | str | None` and similar),
  branch eager-vs-deferred validation on the value's runtime type, not a
  blanket rule. A non-`str` value (`int`/`bool`/`float`) is already final in
  `__init__` — Jinja rendering always produces a string, so a Dag author
  cannot produce a non-str value through templating — validate it eagerly
  in `__init__`. A `str` value may be an unrendered template or a literal
  string, and the two aren't safely distinguishable at `__init__` time
  (sniffing for `{{`/`{%` is brittle at the boundary), so defer its
  validation to `execute()` (after `render_template_fields()`). This follows
  from an architectural invariant: template rendering
  (`task-sdk/src/airflow/sdk/execution_time/task_runner.py`'s `_prepare()`
  calling `render_templates`) happens after `__init__` (Dag-parse time) and
  before `execute()`, in a separate worker phase. Case study:
  apache/airflow#72150 (`OpenAIResponseOperator`) — `max_output_tokens` /
  `max_tool_calls` type checks ran only on the `execute()` path, so
  `max_output_tokens=0` passed Dag parsing silently; the fix added an eager
  validation call in `__init__` gated on `isinstance(value, str)` being
  False, leaving `str` values validated in `execute()` as before. Don't add
  `{{`/`{%` content-sniffing to further narrow which strings could be
  pre-validated — that follow-up was evaluated and rejected on this PR
  (false-positive risk outweighed the boundary cases it would catch).
- **Rendered-guard symmetry.** When `execute()` has a rendered-value guard for
  one template field, every other template field feeding the same downstream
  call in that function needs the same guard. An asymmetric guard is a
  defect, not a style choice: standard Jinja renders `{{ none }}` to the
  string `'None'`, but `NativeEnvironment` deployments
  (`render_template_as_native_obj=True`) produce a real `None` — the
  ungated field then falls into the downstream call unguarded, raising the
  wrong exception type (a bare `TypeError` instead of a clear `ValueError`)
  with no message distinguishing "not provided" from "rendered to None."

Case study: apache/airflow#70628 — `DocumentLoaderOperator.execute()` guarded
`file_type`'s rendered value but not `source_path`'s; the ungated
`source_path` fell into `_resolve_files(None)`, producing
`TypeError: argument of type 'NoneType' is not iterable` instead of a
readable error.

## 10.13 registry `slice`/`first` cutoffs need a sort key *(Request changes)*

**Scope gate**: only applies when the diff touches `registry/src/*.njk`
templates, or the `_data/*.js` layer feeding them.

Moved to
[`references/registry-conventions.md`](https://github.com/Lee-W/maigo/blob/main/skills/airflow-aware/references/registry-conventions.md)
(the "10.13 registry `slice`/`first` cutoffs need a sort key" section) —
read it when this scope gate applies.

## 10.14 New provider, or new major capability surface, needs a governance-gate check *(informational — report separately from the code verdict)*

**Scope gate**: only applies when the diff adds a substantial new
provider-level capability — a whole new toolset, a new integration surface —
not an incremental feature or bugfix on an existing provider.

apache/airflow requires a governance step independent of code correctness for
this class of PR: a dev-list `[DISCUSS]` thread, and a named long-term
maintainer commitment per `ACCEPTING_PROVIDERS.rst`. A clean code-level
verdict does not imply the PR is mergeable. Check for the `[DISCUSS]` thread
on lists.apache.org and a named maintainer commitment *before* treating a
code APPROVE as "ready to merge" — report governance status as a separate
line item, not folded into code must-fix, and don't let a code APPROVE imply
mergeability either. Seen enforced on apache/airflow#68847 (SandboxToolset):
clean code review (APPROVED, full test/mypy/ruff pass) still blocked without
the governance thread and a named maintainer.

## 10.15 Cross-timetable `partition_date` comparisons must normalize via `localize_partition_datetime` *(Request changes)*

**Scope gate**: only applies when the diff compares, sorts, or validates a
`partition_date`-related `datetime` bound across timetables (e.g. an
inverted-window guard, a CLI/API range check).

`Timetable.localize_partition_datetime` has exactly two implementations
repo-wide, with different semantics: the base `Timetable`'s
`timezone.coerce_datetime(dt)` is a no-op pass-through for an already-aware
datetime — it compares as an **absolute instant**, keeping the original
offset. `CronMixin` (the shared base for `CronDataIntervalTimetable`,
`CronPartitionTimetable`, and other cron-scheduled timetables) instead does
`convert_to_utc(make_aware(dt.replace(tzinfo=None), self._timezone))` — it
**discards** the original offset and reinterprets the wall-clock reading
using the timetable's own timezone.

A comparison written against a `datetime` without first normalizing through
`dag.timetable.localize_partition_datetime()` will diverge from downstream
query semantics (e.g. `apply_partition_date_window`) whenever the Dag's
timetable is `CronMixin`-based, because the guard is silently comparing
absolute instants while the downstream query discards the caller's explicit
UTC offset.

How to apply: when reviewing partition-date bound comparison logic, check
whether it normalizes through the same `localize_partition_datetime` call
the downstream query uses — don't assume "aware datetime, direct comparison"
is equivalent to downstream behavior. Case study: PR #69454's inverted-window
guard compared absolute instants, which disagreed with `CronMixin`'s
wall-clock semantics and could wrongly reject a legal window or wrongly
allow an inverted one; the fix moved the guard after `dag` resolution and
compared via `dag.timetable.localize_partition_datetime()`.

## 10.16 Logging/audit field review: cap+sort unbounded collections; reject fields redundant with a sibling *(Request changes)*

**Scope gate**: applies whenever a diff adds or changes a field rendered
into a DB row (`Log.extra`) or a structured log/audit line.

Two related checks surfaced in the same PR review round:

- **Any unbounded, user-data-sized collection rendered into a DB row or log
  field needs a cap and a stable sort, by default — don't wait for a
  reviewer to ask.** An unbounded collection written into `Log.extra` is an
  unbounded DB payload; iterating an unordered `set` also makes the message
  differ between otherwise-identical scheduler ticks, defeating comparison
  across audit rows. Pick the sort key so survivors after truncation are the
  informative ones (e.g. `(-backlog_count, dag_id)` so the most-backlogged
  Dags survive, not an arbitrary prefix), and state *what* was dropped in the
  truncation suffix, not just how many. Don't rely on SQL `ORDER BY` alone —
  it usually lacks a tie-break column, and row order isn't a contract across
  backends. Watch the reverse direction too: if an earlier review round
  already removed truncation at a reviewer's request, say so explicitly when
  re-introducing a cap so it doesn't read as ignoring that round.
- **Before accepting a new log/audit field, check it isn't mathematically
  forced to equal a sibling field already in the same log line, on every
  code path that reaches the log call.** This kind of redundancy passes
  review by inspection (both fields "look" like independent metrics) and
  passes tests that only assert the log dict's shape rather than reasoning
  about whether the two values could ever actually differ. Example: a
  per-tick cap log carried both `cap` and `pending_count=len(pending_apdrs)`,
  but `pending_apdrs` was always sliced to exactly `cap` elements before the
  log call fired — `pending_count` could never differ from `cap`. Reviewer
  caught it on PR #71072; fixed in commit `8b2aaf8e72` by replacing it with a
  real `backlog_total` from a separate count query (see 10.17 for why that
  separate query still needs to avoid a row-locking probe). If a new field is
  provably redundant with a sibling, either drop it or replace it with a
  genuinely independent computation.

## 10.17 A capped, row-locked query must not use a `LIMIT cap + 1` probe row *(Request changes)*

**Scope gate**: applies to any query wrapped in `with_row_locks`
(`SELECT ... FOR UPDATE` / `SKIP LOCKED`) that needs to distinguish "exactly
at the cap" from "more backlog behind it."

A `LIMIT cap + 1` "probe row" trick — fetching one extra row beyond the cap
to cheaply tell "there's more backlog" apart from "this batch is everything"
without a separate `COUNT` query — is unsafe once the fetch is row-locked:
the probe row gets locked too, even though it doesn't belong to this
process's batch and is never processed. Under HA (multiple scheduler
replicas), that's contention on a row another replica may need on its next
tick. Surfaced on PR #71072 (`scheduler_job_runner.py`, partitioned Dag run
per-tick cap) — a reviewer flagged it, fixed in commit `8b2aaf8e72`.

How to apply: when a capped, row-locked query needs this distinction, drop
the `+1`. Only when the capped fetch comes back full, issue a **separate,
lock-free** `select(func.count())` with the same predicates (no
`with_row_locks` — counting is a read, not a claim) to get the real backlog
size (an estimate for reporting; it is not a drained signal). Row-locking reads
should only ever touch rows this tick's process actually claims and processes.
Resetting an episode flag is a different decision: there the empty-fetch path
needs the count too (see the next paragraph).

Episode / edge-trigger flags on such a query: neither an empty fetch nor a short
fetch proves the backlog drained, because under HA another scheduler can hold the
locks on every remaining row. Run the unlocked count **before** resetting the flag on
every path, including the empty-fetch path, and reset only when `count <= cap`; run
that count only while the flag is set. HA test: patch `with_row_locks` with
`mock.patch(..., side_effect=lambda query, **kw: query.limit(0))` (works on SQLite,
which drops `FOR UPDATE`, so a second session cannot simulate it), assert the flag stays
`True` and the next normal tick logs only at debug level and writes no new audit row,
then mutation-check by restoring the unconditional clear on the empty branch (the test
must go red). General rule:
[claims and evidence checks](https://github.com/Lee-W/maigo/blob/main/skills/strict-review/references/claims-and-evidence-checks.md).
The same file's per-entity sibling rule applies when audit rows go one-per-Dag: the
edge-trigger flag must become per-Dag too (apache/airflow #71072 — a global bool left
Dags that joined mid-episode unlogged).

## 10.18 `providers/common/ai` hook capability additions: check three parity axes *(Request changes)*

**Scope gate**: applies when a diff gives a `providers/common/ai` hook (or a
sibling object it constructs, e.g. an embedder) a new capability.

Check for parity with sibling hooks on three axes — catching these up front
turns a multi-round review into one round:

1. **Per-capability `*_conn_id`, with sibling hooks as the reference.**
   Hooks that already support a second capability (e.g. an embedding
   provider distinct from the chat provider) take a dedicated `*_conn_id`
   that falls back to the primary `conn_id`, because the second provider
   often isn't the primary one. A capability that unconditionally reuses the
   primary connection will hand one vendor's credentials to a different
   vendor's provider class — and the generic `{api_key, base_url}` kwargs
   are legal for almost every provider class, so nothing raises. Watch the
   fallback expression itself too: `x_conn_id if x_conn_id is not None else
   primary_conn_id` makes a cross-vendor mis-wiring *avoidable*, not
   *detected* — if both resolve to a `vendor:model` string, compare the
   vendor prefixes and raise `ValueError` when they differ under a fallback.
2. **Instrumentation must reach the new call path.** If the hook's primary
   object applies instrumentation settings, a new object built alongside it
   (e.g. an embedder) must receive the same instrumentation, or the
   provider's OTel-export config silently produces spans for the primary
   path and nothing for the new one. The mechanism can legitimately differ
   per class (one class may not accept an `instrument` constructor kwarg in
   the pinned library version, requiring a sentinel dance, while another
   does) — that's not itself an inconsistency to flag.
3. **`provider.yaml` conn-field parity across the whole connection-type
   family.** If sibling connection types in the same family declare a
   conn-field for a capability, every member of a newly-added family needs
   it too, mirrored into `get_provider_info.py` (see 10.7's sibling
   concern, and
   [`references/registry-conventions.md`](https://github.com/Lee-W/maigo/blob/main/skills/airflow-aware/references/registry-conventions.md)'s
   "`provider.yaml`'s `ui-field-behaviour`/`conn-fields` override the hook"
   note) — otherwise the UI offers no input for that
   capability and users must hand-edit the Extra JSON.

Also check `test_connection()` when two capabilities can be configured
independently: an early `return` after validating only the first means a
misconfigured second capability reports as healthy, defeating the point of
the UI's Test button. Validating both costs the same order of work, since
`test_connection()` only resolves strings and constructs provider classes
without calling a real API.

## 10.19 A `DAGResponse` (or derived-model) field addition must exist on `DagModel` *(Block)*

**Scope gate**: applies when a diff adds or removes a field on `DAGResponse`
or a derived response model in `api_fastapi/core_api/`.

The Dags-list UI route builds `DAGWithLatestDagRunsResponse` by iterating
`DAGResponse.model_fields` and calling **default-less**
`getattr(dag, DAG_ALIAS_MAPPING.get(f, f))` against a bare `DagModel`. Adding
any `DAGResponse` field that is **not** a `DagModel` attribute (one only
populated by route-level `setattr`, or one that only has a pydantic default)
raises `AttributeError`, and the Dags-list UI route returns a 500.
`computed_field`-based fields (e.g. `is_backfillable`, `file_token`) are
unaffected — they never enter `model_fields`.

**The two consumer routes fail differently, so both must be checked
separately.** The public `GET /dags` route goes through pydantic's
`from_attributes` and only silently falls back to a default (wrong value,
no exception) — passing `routes/public/test_dags.py` is not evidence the UI
route is fine. The route that actually breaks is
`routes/ui/test_dags.py`; a self-review or CI run that only exercises the
public route's tests can miss the regression entirely (confirmed instance:
two sibling PRs each added one field, each showed a clean public-route test
run and a failing UI-route test run).

How to apply: for any new `DAGResponse`-family field, require either (a) the
route defines a `DAG_RESPONSE_ROUTE_SUPPLIED_FIELDS`-style frozenset and the
UI route's comprehension explicitly excludes fields it supplies via
`setattr`, or (b) confirm the field genuinely maps to a `DagModel` attribute.
Flag a bare `getattr(dag, name, None)`-with-default rewrite as insufficient —
it silently converts a real typo in the field-mapping into a quietly-`None`
value instead of a loud error. A tripwire that asserts
`hasattr(DagModel, name)` for every non-excluded field name is the
preferred shape, since it surfaces the next add-a-field mistake at the
route rather than 500ing in production.

## 10.20 Two queries scanning the same rows under the same `WHERE` predicate should merge *(Request changes)*

When two queries share the same `WHERE` predicate over the same rows, and
each derives one value (e.g. a total count and a distinct-id count), prefer
merging them into a single `group by` / aggregate query and deriving both
values from that one result, rather than issuing two separate queries.

Why: a single query scans once instead of twice, and a single query's
result is internally consistent by construction — two separately-issued
queries can drift apart if only one of them is updated the next time the
predicate changes, with no compiler or test catching the mismatch.

How to apply: when reviewing a diff (or writing a query) that issues two
queries with an identical or heavily-overlapping `WHERE` clause, check
whether both derived values can come from one `group_by(...)` call —
e.g. a `count()` and a `sum()` both computed off the same grouped result —
before accepting two separate round trips.

## 10.21 Don't flag release-manager/CI-generated docs as scope creep, and don't require a per-PR edit to them *(judgment gate)*

**Scope gate**: applies when a diff touches `providers/<name>/docs/index.rst`'s
"Optional cross provider package dependencies" table, or
`airflow-ctl/RELEASE_NOTES.rst`.

Two files in this repo are generated/release-manager-owned in a way that's easy
to misjudge in review — in the opposite direction from 10.6's newsfragment rule
and 10.7's changelog rule (those require an edit; these two must **not** be
hand-edited or requested):

- **`providers/<name>/docs/index.rst`'s cross-provider dependency table** is
  generated by `breeze release-management prepare-provider-documentation`
  (template `dev/breeze/src/airflow_breeze/templates/PROVIDER_INDEX_TEMPLATE.rst.jinja2`)
  from `generated/provider_dependencies.json`'s `cross-providers-deps`. It is
  not a prek hook, but CI's `.github/workflows/test-providers.yml` runs the
  same regeneration step, so a committed `index.rst` that drifts from the
  metadata (e.g. a batch of providers gaining a new cross-provider dep without
  a synced `index.rst`) fails CI. When a diff shows a large, seemingly
  off-topic `providers/*/docs/index.rst` change, don't suggest `git restore`
  as scope creep before confirming whether it's this CI-enforced
  regeneration — the correct move is to keep the regeneration as its own
  focused commit, not discard it. (The `README.rst` cross-provider table is a
  separate pipeline, regenerated by the `sync-provider-readme` prek hook from
  `pyproject.toml`.)
- **`airflow-ctl/RELEASE_NOTES.rst`** is release-manager-generated after
  cutting a release candidate — its header (introduced in #67128) states
  "This file is populated while releasing after cutting the release
  candidate. Please do not edit in PRs." It follows the same contribution
  model as a provider's `docs/changelog.rst` *routine* entries (release
  manager generates from `git log`), not the newsfragment model. Don't ask an
  `airflow-ctl` PR's author to add a `RELEASE_NOTES.rst` entry, and don't flag
  a missing one as incomplete.

**How to apply**: before flagging either file as missing an entry, or as
unrelated scope creep, identify which of these two categories it falls into.
Both call for the reviewer to *not* act — the opposite instinct from
10.6/10.7's *require an edit* — so mixing up which file follows which model
produces a false-positive finding either way.

### `provider.yaml` edits: which derived files regenerate, and by which pipeline

`provider.yaml` is the source of truth for a provider's description text, but
its derived files split across two independent pipelines — conflating them
produces either a missed regeneration or an incorrectly "fixed" file:

- `prek run update-providers-build-files --files providers/<name>/provider.yaml`
  (hook defined in `providers/.pre-commit-config.yaml`) regenerates exactly
  two files: `src/.../get_provider_info.py` and `docs/index.rst`. Run ruff
  on the regenerated `.py` afterward.
- `README.rst`'s **Requirements table** specifically is re-rendered from
  `pyproject.toml` by the `sync-provider-readme` prek hook
  (`.pre-commit-config.yaml:1246-1252`) — a separate mechanism from the
  `update-providers-build-files` hook above.
- The **rest** of `README.rst`, and all of `docs/commits.rst`, are rewritten
  only by the release manager's `prepare-provider-documentation` flow (the
  changelog/release-prep step) — not by any prek hook. After editing
  `provider.yaml`, these two files legitimately keep old wording until the
  next release prep runs; that's expected, not a missed regeneration
  (confirmed 2026-07-10: an openai provider "DAGs"→"Dags" text fix left
  `README.rst`/`docs/commits.rst` unchanged on purpose).

**How to apply**: after a `provider.yaml` edit, run
`update-providers-build-files` and expect exactly `get_provider_info.py` and
`docs/index.rst` to change. Don't hand-edit `README.rst`'s Requirements
table (that's `sync-provider-readme`'s job) or the rest of `README.rst` /
`docs/commits.rst` (that's the release manager's job), and don't flag their
stale wording as an omission in review. See `references/verification-tooling.md`
§2 "`scripts/in_container/run_provider_yaml_files_check.py`" for the
`check-provider-yaml-valid` hook's own scope (run from `providers/`), and
this skill's SKILL.md §3 for why it must run from that directory.

## 10.22 Dialect-dispatch catch-all `else` branch defaulting to sqlite is a footgun — reuse the canonical upsert helper or fail loud *(Request changes)*

apache/airflow has a canonical dialect-specific upsert builder at
`airflow-core/src/airflow/utils/sqlalchemy.py` (around lines 65-101). Its
docstring documents "Build a dialect-specific `INSERT ... ON CONFLICT DO
UPDATE`" and states `:raises ValueError: if the dialect does not support a
known upsert syntax`; the dispatch shape is `if dialect == "postgresql": ...
elif "mysql": ... elif "sqlite": ... else: raise ValueError(...)`.

**The footgun**: several call sites hand-roll their own dialect dispatch with
a catch-all `else` branch that assumes sqlite (e.g. the pg/sqlite helper
introduced in `assets/manager.py` by #62501, and
`dag_processing/collection.py:873`'s `if postgresql / elif mysql / else
<sqlite>`). Once Airflow supports a future metadata backend, that `else`
silently treats it as sqlite and issues
`sqlalchemy.dialects.sqlite.insert().on_conflict_do_update()` against a
non-sqlite database — a silent, wrong write with no exception raised.

**How to apply**: when reviewing a diff that adds a dialect-specific branch
(`if dialect == ...`), require either (a) reuse of the `utils/sqlalchemy`
helper, or (b) the same fail-loud shape — enumerate the known dialects
explicitly and `raise ValueError` on `else`, never assume the last-known
dialect as a default. Airflow's currently-supported metadata backend set
(postgresql/mysql/sqlite) is closed, so an *existing* catch-all-sqlite branch
is a latent robustness gap rather than a live bug today — flag it as Request
changes rather than Block, but do not accept a *new* catch-all-sqlite branch
in a PR under review. A known follow-up is a one-time sweep across the
existing call sites (at least `assets/manager.py` and
`dag_processing/collection.py:873`) to convert them to the fail-loud shape —
a reviewer spotting a new instance should point at that plan rather than
treat it as a fresh discovery.

## 10.23 registry class-level module `category` string is not user-visible — don't confuse it with the type `label` *(narrow — only applies to `dev/registry/` or `registry/` diffs, Request changes)*

**Scope gate**: only applies when a diff touches `dev/registry/` or
`registry/`.

Moved to
[`references/registry-conventions.md`](https://github.com/Lee-W/maigo/blob/main/skills/airflow-aware/references/registry-conventions.md)
(the "10.23 registry class-level module `category` string is not
user-visible" section) — read it when this scope gate applies.

## 10.24 Operator's own `xcom_push()` calls for extra keys need their own `do_xcom_push` guard *(Request changes)*

`do_xcom_push=False` only suppresses the task runner's single push of the
operator's **return value**. Any extra key an operator pushes itself inside
`execute()` via `context["ti"].xcom_push(key=..., value=...)` is **not**
controlled by that flag — a user turning it off to keep the metadata DB lean
still gets extra XCom rows every run.

Repo precedent to follow (don't invent a new shape):

- `providers/amazon/src/airflow/providers/amazon/aws/operators/emr.py:196` —
  wraps the push directly: `if self.do_xcom_push: ... xcom_push(...)`.
- `providers/amazon/src/airflow/providers/amazon/aws/operators/ecs.py:545` —
  same shape.
- `providers/amazon/src/airflow/providers/amazon/aws/operators/eventbridge.py:83`
  — a variant that gates the return value instead of the `xcom_push` call.

**Trap**: the guard must wrap only the push, not the `return`. Indenting
`return` inside the `if self.do_xcom_push:` block makes the operator return
`None` when the flag is off — a behavior regression distinct from the extra
XCom row issue.

**How to apply**: when reviewing a new `xcom_push()` call added inside a
provider operator's `execute()`, require it wrapped in `if
self.do_xcom_push:` in the same PR, and require a test asserting
`xcom_push.assert_not_called()` when the flag is off. Case study:
apache/airflow#72151, caught by a reviewer.

For `providers/common/ai` model output pushed to XCom, see 10.36 (helper routing and dump mode) and
10.37 (released-behavior check before changing or unifying output paths).

## 10.25 Frame an SDK/Core capability gap as feature completion, not a bugfix — but check release state first *(judgment gate)*

**Scope gate**: applies when a branch adds a kwarg/attribute to a Task SDK
class that Core already had (or vice versa), and the PR/commit framing calls
it a "fix."

When one side of a Core/SDK pair (e.g.
`airflow-core/.../partition_mappers/temporal.py` vs
`task-sdk/.../partition_mappers/temporal.py`) gained a kwarg the other side
never got, don't default to "bugfix" framing — verify the introducing
commit's release state first:

1. `git tag --contains <introducing-sha> | grep -E '^3\.'` — **empty is not
   conclusive on its own**: a cherry-pick to a `v<X>-<Y>-test` branch rewrites
   the SHA, so a feature already released via cherry-pick won't show up under
   `--contains` for the original commit.
2. Cross-check by reading the actual release artifact: `git show
   <latest-3.x-tag>:<path>` and `git show upstream/v<X>-<Y>-test:<path>`, and
   compare the surface (kwargs, exported symbols, dispatch body) against
   `main`.

If both checks confirm the capability is missing from every released
artifact → feature completion: no newsfragment, no backport label (same
posture as 10.11's "internal rework, no observable change" case). If a
released tag already ships part of the feature → it is a user-visible bug for
that release and needs a newsfragment plus a `backport-to-v<X>-<Y>-test`
label (same posture as 10.7's breaking-change classification — judge by
actual release state, not by which branch the diff targets).

Also check where the serializer registers its dispatch (e.g.
`airflow.serialization.encoders._Serializer`, registered against SDK
classes). If the SDK class lacked the attribute before the branch, the
encoder was internally consistent — it had nothing to read and nothing to
emit. Don't describe that as "the encoder silently dropped the field";
describe the real gap as "the SDK constructor didn't accept a kwarg the Core
constructor accepted, making the capability unreachable through
`airflow.sdk`."

**How to apply**: for any branch/PR framed as "fix SDK X" or "fix X
serialization," run the two release-state checks above before accepting the
framing, and read the SDK class to see whether the attribute existed
pre-branch. Get both right before requesting a newsfragment/backport label or
accepting "feature completion" framing.

## 10.26 `common.ai` vendor enumeration must come from `infer_provider_class`, not `known_model_names()` *(Request changes)*

**Scope gate**: extends 10.18's three parity axes for `providers/common/ai` —
applies when a diff enumerates, tests, or documents which vendors a
`pydanticai` connection can reach.

The authoritative source for "which vendors can this connection reach" is
`pydantic_ai.providers.infer_provider_class`'s accepted string set, not
`pydantic_ai.models.known_model_names()`. The reason is the resolution path
itself: `PydanticAIHook.get_conn()` hands the user's model string to
`infer_model(model_name, provider_factory=infer_provider_class)`
(`providers/common/ai/src/airflow/providers/common/ai/hooks/pydantic_ai.py:170-184`),
so reachability is defined by what `infer_provider_class` accepts, not by
which vendors happen to have pre-listed model names.

Enumerating from `known_model_names()` alone produces three concrete errors:
it drops already-supported vendors that have no model-name prefix (e.g.
`ollama`); it misses OpenAI-compatible routing layers with no models of their
own (e.g. `openrouter`, `litellm`, `vercel`); and it needs the
`gateway/<vendor>:<model>` prefix handled separately — that vendor set is a
subset of the direct set, but `gateway` itself is a separately-reachable
service and must be listed on its own.

Two further filters apply before a module name counts as a real vendor:
**unreachable** modules (e.g. `voyageai`, `sentence_transformers`) exist under
`pydantic_ai.providers` but raise `UserError: Unknown model` from
`infer_model` — the exception type itself is the discriminator (unreachable
raises `UserError`; reachable raises a stub's `AttributeError` instead); and
**reachable-but-deprecated** vendors (e.g. a retired API whose upstream
provider class is marked `@deprecated` with its backend already shut down)
should be excluded from anything user-facing even though the module still
resolves, on the basis that listing a shut-down vendor is worse than omitting
it.

**How to apply**: don't generate this list via docs-build-time import (the
result depends on which optional extras happen to be installed on the build
machine, and would drift from what `provider.yaml` declares). Treat
`provider.yaml` as the single source of truth, and gate it with a
**two-directional** set-equality test (a one-directional subset check lets a
missing vendor pass silently) comparing `provider.yaml`'s declared connection
types against `infer_provider_class`'s accepted strings, with any exclusions
named explicitly and each carrying a one-line justification comment.

## 10.27 Metric ratio three-question check *(Request changes)*

**Scope gate**: applies whenever a diff turns two counters into a ratio
(a rate, a success percentage, a per-call average). Same family as 10.16
(logging/audit field review).

Before accepting a metric written as a ratio of two counters, ask three
things:

1. **When does the denominator increment?** It must increment **before**
   the counted operation starts. A counter that only increments on the
   success path disappears exactly when it's needed most — under total
   failure the numerator keeps climbing, the denominator stays flat, and the
   ratio spikes to its highest value at the moment the system has stopped
   working, or there's nothing to divide by at all. Case: a counter was
   originally placed **after** `await invoke(...)`, counting answers, not
   attempts; moving it to before the `await` is what makes it a valid
   denominator. Require a test that asserts the counter still fires when
   every call fails.
2. **What is this ratio's upper bound?** If the numerator increments once
   per conversion/retry, a single call can contribute more than once, so the
   ratio isn't bounded by 1 and **must not be called a rate**. Name it "per
   call" instead, and document an example where it exceeds 1 (e.g. a
   three-member group where the first two fail: numerator +2, denominator
   +1).
3. **Do the two counters share the same population?** If not, say so and
   don't force a ratio. Case: one counter existed only at the group level
   and counted successful replies only, while the other counted a call path
   that a direct call bypasses entirely — a warning documenting that the two
   don't share a denominator is better than shipping a success rate that
   misleads.

### New metric names need a registry entry, and its `description` field has no CI gate

Any new `Stats.incr` / `gauge` / `timer` metric name must be registered in
`shared/observability/src/airflow_shared/observability/metrics/metrics_template.yaml`,
or the prek hook `check-metrics-synced-with-registry` fails outright: `N
metric(s) found in the code but missing from the registry YAML`. Required
fields: `name` / `description` / `type` (counter, gauge, …) / `legacy_name`
(`-` if none) / `name_variables` — the tag-key list the code actually passes
in `tags=`, read from the real `Stats.incr` call site, not from the plan or
PR description. **The file is not alphabetical** (`api_server.dag_bag.*` /
`resumable_job.*` / `connection_test.*` are all counter-examples) — entries
group by counter/gauge block, then roughly by feature, and within one metric
family follow actual emission order. `description` is a YAML double-quoted
scalar, so literal values (class names, tag values) use double backticks,
never quotes — the file's only single quotes are English possessives
("we've", "server's").

**`description` itself has no CI gate.**
`scripts/ci/prek/check_metrics_synced_with_the_registry.py` only reads
`name` (`:85`), `legacy_name` (`:154`), and `type` (`:475`) — nowhere does
it read `description` (verified 2026-09-19). But `description` renders
verbatim into the public metrics reference docs, so a wrong description
ships silently: on PR #72786, `managed_agent.invoked`'s description carried
three clauses describing a design a later commit had already replaced
(a stale `unknown`-bucket meaning, a wrong claim about warn-then-continue,
and a wrong claim about group members emitting the same counter), and it
survived several review rounds before a reviewer caught it by inspection
alone. `prek run check-metrics-synced-with-registry` passing is **not**
evidence the description is correct — treat it like code and re-read it
against the current implementation whenever the metric's behavior changes.

## 10.28 A schema-validated new field needs an authoring-schema cross-check *(Request changes)*

**Scope gate**: only triggers when a diff adds a new schema-validated field
(e.g. a `provider.yaml` sub-key) to drive a new screen or new behavior.

Don't only look at the consumer side (extraction/display logic) and judge it
correct in isolation — go back and check the **authoring schema** (the one
that actually validates authored data, e.g. `provider.yaml.schema.json`) has
been opened up for that field too. Otherwise the feature is dead for any
real data: the code never receives real values and the screen stays empty
until a separate schema PR catches up. Running a pytest fixture or hand-fed
fake data that renders the screen is not sufficient proof that "this PR
makes the feature usable." Cross-reference the "New provider.yaml module
section: registry + validator touchpoints" section in
[`references/registry-conventions.md`](https://github.com/Lee-W/maigo/blob/main/skills/airflow-aware/references/registry-conventions.md).

## 10.29 Template-field value-path check *(Request changes)*

**Scope gate (important — do not reuse 10.12's gate)**: this item applies to
**any** operator with a template field, not just direct `BaseOperator`
subclasses — 10.12's gate is deliberately narrower (that prek hook only
scans direct subclasses, so an intermediate base class such as a shared
`LLMOperator` isn't scanned), and this item's source case is precisely an
operator behind such an intermediate base. State this difference up front
when citing this item and cross-reference 10.12.

- **Coercion/validation belongs at the top of `execute()`** — after the
  existing cheap guards, but before **any** I/O or expensive construction.
  "Validate at the point of use" reads clean, but it gives up fail-fast: a
  typo'd or empty Variable ends up reported only after the file finishes
  reading, every connection finishes schema introspection, and durable
  storage plus the agent are already built. When adding any check that can
  only run post-render, count how many I/O or construction steps precede it
  in `execute()` — more than zero means move it up. It **cannot** live in
  `__init__`, because the field may still be an unrendered Jinja string when
  the constructor runs (this coexists with 10.12's provision-check rule:
  "was it provided" belongs in `__init__`; "is the rendered value valid"
  belongs in `execute()`).
- **Check every entry point that shares the same coercion.** A class with a
  second entry point (e.g. HITL's `regenerate_with_feedback()`) needs the
  same fix — patching only `execute()` misses it.
- **The native value and the rendered-string paths must accept the same set
  of values.** A template field has two paths to runtime: the native value
  an author writes directly, and the string Jinja renders. When the two
  disagree, the same Dag expression succeeds or fails depending on whether
  that Dag has `render_template_as_native_obj` turned on — a Dag-level
  setting the field's author doesn't control. Case: a `_coerce_int` accepted
  only integer literals natively — `5.0` (and `Decimal("5.0")`, `1e3`)
  passed and coerced to `5` — while the templated `"5.0"` raised. **Jinja's
  `/` is true division**, so `{{ a / b }}` renders as `"5.0"` even when it
  divides evenly — meaning the same expression passes in one Dag and raises
  in another purely because of the render mode. The fix parses the templated
  path through `Decimal` first, then applies the same integer check as the
  native path. Write paired tests: the same value's native form and string
  form should assert the same result (cross-reference the "reject-path
  tests need one case per shape" section of
  [`skills/python-aware/references/test-conventions.md`](https://github.com/Lee-W/maigo/blob/main/skills/python-aware/references/test-conventions.md)).

## 10.30 Two checks before touching a provider metadata schema *(Request changes)*

**Scope gate**: applies when a diff modifies `provider.yaml.schema.json` or
`provider_info.schema.json`, or proposes a new globally-registered Sphinx
directive to expose a provider-specific concept.

1. **A concept only one provider has doesn't belong in the shared mechanism.**
   A single-provider concept (e.g. `common.ai`'s toolsets) should not be added
   to core's `provider.yaml.schema.json`, nor turned into a global Sphinx
   directive registered in `devel-common` — either move invites every other
   provider to adopt a shape that doesn't fit them. Keep it in that
   provider's own docs, and let that provider's own tests guard against
   drift (e.g. a hand-written table checked against `provider.yaml`'s
   `python-modules` by a test in that provider's own test suite). Only a
   field that is genuinely cross-provider (e.g.
   `connection-types[].external-services`) belongs in the shared schema.
   Source: apache/airflow #72939.
2. **Only the authoring schema may be tightened — never the runtime one.**
   Two schemas look similar but their tightening safety is opposite.
   `provider.yaml.schema.json` is the authoring/dev schema — it validates
   only in-tree `provider.yaml` files via the `check-provider-yaml-valid`
   prek hook, so adding `required` or `additionalProperties: false` there is
   safe. `provider_info.schema.json` is the **runtime** schema — it
   validates metadata submitted by an **installed** third-party provider
   through the `apache_airflow_provider` entrypoint, and tightening it is
   unsafe: the validation call in `discover_all_providers_from_packages`
   isn't wrapped in `try`/`except`, and neither of its two callers —
   `ProvidersManager.initialize_providers_list` and task-sdk's
   `providers_manager_runtime.py` — wrap it either, so one provider failing
   this schema aborts **all** provider discovery for the whole process
   (including workers), not just that one provider. Contrast with an entry
   that merely fails `_correctness_check` instead of the schema: that path
   *is* wrapped in `except Exception`, logs a warning, and skips only that
   one provider — tightening the schema converts this survivable
   single-provider failure into a process-wide one. The root cause is a
   design constraint: providers must be installable against **older** Airflow
   versions, so the runtime schema has to tolerate fields a newer schema
   version might add later — `additionalProperties: false` there locks the
   API shape permanently. If a runtime-schema description is itself wrong
   (e.g. a stale bare-key `items` entry that's actually invalid JSON Schema
   and silently ignored), rewriting it as correct `properties` for
   documentation is fine — just never attach `required` or similar
   enforcement alongside that fix. Source: apache/airflow #71104 (kaxil,
   potiuk).

## 10.31 `# use next version` on a cross-provider floor is a documented convention, not an anomaly *(judgment gate — avoid a false-positive must-fix)*

**Scope gate**: applies when a diff adds or keeps a cross-provider dependency
line in a provider's `pyproject.toml` with a trailing `# use next version`
comment (e.g. `"apache-airflow-providers-common-compat>=1.12.0",  # use next version`).

- **It is the documented mechanism, not an undeclared hack.**
  `dev/README_RELEASE_PROVIDERS.md` ("Update versions of dependent providers
  to the next version") says contributors add the comment when they need the
  next release of a dependent provider, and
  `breeze release-management update-providers-next-version` (also run by the
  `prepare-providers-documentation` skill) rewrites the floor to that next
  version and removes the comment at release prep.
- **Zero hits in the current `pyproject.toml` files is not evidence of "no
  precedent".** The last release prep already replaced every marker, so a
  grep over today's tree finds none. Don't call it an orphan, and don't
  demand the author drop it on that basis.
- **The real question is whether the marker is needed.** List the dependent
  provider's APIs the diff actually uses, then check each against the latest
  released tag (`git tag --list 'providers-<name>/*' | sort -V | tail -3`,
  then `git show <tag>:<path>`):
  - Something used is **not in any released tag** → the marker is correct;
    the written floor may be stale, and that's fine because release prep
    rewrites it.
  - Everything used is **already released** → the marker is unnecessary.
    Ask for an explicit floor at the earliest released version that has all
    of it, and drop the comment (the `hook=` parameter of
    `get_async_connection`, added in common-compat 1.17.0, is the 2026-10-01
    example on apache/airflow #73967). How to choose that floor: see 10.33.
  - **Decide "is this already released?" from the full tag list, not a hand-typed
    glob.** Enumerate with `git tag --list | sort -V` (or name the suspected version
    directly) and read the artifact with `git show <tag>:<path>` /
    `git ls-tree --name-only <tag>:<dir>`. A filter such as `--list '*2.*' '*3.0*' '*3.1*'`
    silently skips whole series — it missed `3.2.0`, where the API had shipped, and the
    change was wrongly judged non-breaking. Trust the artifact read over an existence-probe
    loop (`git cat-file -e <tag>:<path>` reported "absent" where `git show` returned the
    file). Status is per symbol: in that case a variadic constructor shipped in 3.2.0
    (turning it into a list field is breaking) while a kwarg added to the same class was
    still unreleased (additive).
- **When something the diff uses is not in any released tag (the first case above): do not
  hand-edit the `>=` floor in the PR; only add the comment.**
  `contributing-docs/13_airflow_dependencies_and_extras.rst` says the floor
  must not be changed in the PR: the release manager's tooling sets it to
  the next version at release prep. A hand-edited floor trips the
  provider dependency bump check in
  `dev/breeze/src/airflow_breeze/utils/selective_checks.py`
  (`provider_dependency_bump`; the override is the "allow provider
  dependency bump" label), so in that case asking the author to bump it by
  hand is the wrong request. A live example of the marker on origin/main:
  `providers/modal/pyproject.toml`.
- **Residual risk (a note for maintainers, not a finding on the author).**
  Possibly, if the depended-on version already has a final tag, the release
  tooling does not substitute it automatically, so the release manager would
  have to set that floor by hand. This is an observation, not confirmed in
  the upstream docs; check the release tooling yourself before relying on it.

Source: 2026-10-01 batch review. Reviewers called the marker "zero precedent,
wrong" on #73967 and #73532; the second one was even a must-fix. The
orchestrator overturned both from this README section.

## 10.32 A zero-argument method that returns derived state should be a `@property` *(nit)*

When the diff adds a method that takes only `self`, has no side effects, and just returns a value
derived from instance attributes, suggest `@property` (with a ```` ```suggestion ```` block).
Maintainers hand-posted exactly this on apache/airflow #73984 (`_declared_capabilities`) and #73990
("maybe making it a property?") — both were misses our review had not caught. When mechanically
listing new `def`s for the naming check (strict-review item 4), also judge each one: is it a
zero-arg derived-value getter? Methods that do I/O, mutate state, or compute expensively are not
candidates. This does not conflict with the action-verb rule for callables: once it becomes a
property, a noun name is correct.

## 10.33 Setting a cross-provider optional-extra floor: check every API used against released tags *(Request changes)*

**Scope gate**: applies when a diff adds or changes a cross-provider optional-extra dependency
floor in a provider's `pyproject.toml`. For the `# use next version` marker itself and the "is
everything already released?" question, see 10.31 — this section covers how to *choose* the floor.

Don't copy a sibling provider's floor. (1) List each API the code actually uses — constructor
parameters, overridden methods, imported symbols. (2) For each candidate version run
`git show providers-<dist>/<ver>:<path>` to confirm they all exist. (3) Take the lowest
**released** version where all exist (a real tag, not an rc, with a changelog section for it).
(4) Check the transitive lower bounds that version brings in are enough — install it and verify
(e.g. a version that raises `pydantic-ai-slim` to a floor that really ships the class needed).

Case: a vendor provider's `common.ai` extra was set to `>=0.9.0` by copying another provider's
line in apache/airflow #73532, but the model hook called `super().__init__(llm_conn_id, model_id,
fallback_conn_ids, **kwargs)` and `fallback_conn_ids` is absent from the 0.9.0 tag (added in
0.10.0, #72156) — a `TypeError` on 0.9.0. A sibling's floor reflects only the APIs it uses. Put
the evidence (tag:path:line) in the PR description; once the floor is a released version, drop the
`# use next version` marker. In-workspace dev-group dependencies carry no version and need no
floor.

Source: 2026-09-29 vendor-provider extra-floor fix (apache/airflow #73532 sibling floor).

Three more rules for choosing the floor (apache/airflow #78344, an `HttpToolset` extra floor):
- **A changelog entry or a PR title is not evidence.** It says which release a PR landed in, not whether the change was
  sync or async, or which method. Read the source at that release's tag (`git show providers-<name>/<version>:<file>`, or the
  matching tag naming) and confirm the behaviour you depend on exists on the exact code path you call.
  Known fact: the sync `HttpHook.run` of `apache-airflow-providers-http` applies the connection extra's timeout, proxies
  and verify, and lets the caller's values win, only from 5.2.0. The changelog lists the related change under 4.9.0, but that
  entry changed only the async hook; the real change is recorded in 5.1.0, which was yanked. The tag sources of 4.9.0,
  4.10.0 and 5.0.0 all drop the connection's timeout in the sync hook. Any floor taken from the changelog would make the documented "connection settings take effect" false at
  the floor version. (The review suggested 4.10.0, and the changelog pointed at 4.9.0.)
- **A yanked version has no tag and cannot be installed from the package index.** Write the next installable version as the
  floor and explain why in a comment in `pyproject.toml`.
- Write the floor's evidence as "commit, first released tag containing it, and file:line at that tag", and ask for the same
  three items when reviewing someone else's new floor. This pairs with the check, once a floor is set, that the code really
  loads at that version; this rule is about how to find it.

**A floor on a shared third-party dependency also moves the whole workspace.** In the uv workspace's
lowest-direct CI ("Low dep tests: providers"), every workspace member's dependencies count as direct,
so a floor on a shared third-party package (for example `mcp`) in one provider's extra or dev group
decides the single version every provider resolves. Too low breaks other providers' drift tests
(#76000: an extra's `mcp>=2.0.0` made lowest-direct install mcp 2.0.0, and a Databricks test that
checks an error message only mcp 2.2.0 added went red). Too high can block co-installing with another
framework (one framework pins `mcp<2.2`). Put a floor that only tests need in the dev group, and keep
the extra at the floor the code actually needs. Verify with `uv run --with <pkg>==<floor>` on the
affected test, plus a negative control at the old floor.

Source: 2026-11-13 shared-dependency floor (apache/airflow #76000).

## 10.34 A provider hook's connection-field parsing: rejected credentials fail closed, nullable form strings accept `null` and JSON, validation errors never echo the value *(Request changes)*

**Scope gate**: applies when a diff touches how a provider hook reads or validates connection
fields — a credentials path that a provider class can reject, or an `extra` field that
`provider.yaml` declares as a nullable string.

1. **Rejected credentials fail closed.** When the provider class rejects the connection's
   credentials, raise a named `ValueError` (connection id, provider, the ignored field *names*,
   never the values). Don't silently fall back to environment-variable auth: that authenticates as
   a different identity than the one the connection names. Delete any state that existed only to
   report the old fallback, so no always-empty dead state is left behind. Surfaced in the
   apache/airflow #74451 review (`PydanticAIHook`'s provider factory).
2. **A nullable string `extra` field must tolerate `null` and a JSON string.** The connection form
   stores an empty field as `null`, and users may type a JSON array string as the field help
   suggests. The hook should treat `null` as empty and parse a string that starts with `[` as JSON
   (bad JSON, or a non-string item, raises with a named error) — not just type-check the value.
   Same review (`MCPHook` stdio `args`).
3. **Validation errors on `extra` values report the type and the key or index, never the value.**
   The secrets masker registers `extra` values only under sensitive key names, so a field such as a
   stdio `args` list is not masked, and one item can carry a Bearer token that then lands in the task
   log. Report `got <type> at index <i>` / `got <type> for key <k>` (see `_validate_env_dict` in the
   common.ai MCP hook), including in the invalid-JSON branch, and never interpolate the value (no
   `{args!r}`). Add a test that passes a secret-looking string and asserts it is absent from the
   exception text. Same review (`MCPHook` stdio `args`).

How to apply: for (1) ask "what identity does this connection authenticate as after the
fallback?"; for (2) feed the hook an empty form value and the documented JSON string and see
both parse; for (3) grep the new validator's f-strings for `!r` on the input and check the test
asserts the secret is absent.

## 10.35 Scheduler-written audit `Log(...)` rows must set the owner and, for Dag events, `dag_id` *(Request changes)*

**Scope gate**: applies only when a diff adds or changes a `Log(...)` row written from the
scheduler side (background work in `jobs/scheduler_job_runner.py` and its helpers), not API or CLI
audit rows.

A row the scheduler writes on its own has no request user, so without an explicit owner the audit
log shows an empty one. Set `owner="scheduler"` and `owner_display_name="Scheduler"`, copying the
existing precedent (the drain-completed row), and assert both fields in the test.

Also set `dag_id` whenever the event belongs to a Dag. `PermittedEventLogFilter`
(`airflow-core/src/airflow/api_fastapi/core_api/security.py`) treats a row without `dag_id` as a
non-Dag event: only someone holding `AUDIT_LOGS_ALL` sees it, on the global Audit Log page. Any
Dag's audit page (filtered by `dag_id`) never shows it, and there is no Dag-level authorization
for it. When the event is scheduler-level with no single culprit Dag, write one row per affected
Dag, with an upper bound on the number of rows. Leave `dag_id` as `None` only when no Dag is
involved. Public instance: the apache/airflow #71072 review (a partition cap event written as a
single row without `dag_id`).

How to apply: `grep -n 'owner="scheduler"' airflow-core/src/airflow/jobs/scheduler_job_runner.py`
for the precedent. If the row is committed through a separate session (so it survives an outer
rollback), the test must also use the `clear_audit_log_rows` fixture, otherwise the row leaks into
other tests.

## 10.36 `common.ai` model output pushed to XCom: route every path through the `output_type.py` helpers, and pick the dump mode deliberately *(narrow — only when a diff adds or changes a `providers/common/ai` path that pushes a pydantic model into XCom; Request changes)*

**Scope gate**: `providers/common/ai` operators/utilities that turn model output into an XCom value.
Companion to 10.24 (the extra-`xcom_push` guard) and 10.37 (check each path's released behavior
before changing or unifying paths).

- **Helper provenance**: the helpers named here (`is_model_dump_required`, `dump_output_for_xcom`
  in `providers/common/ai/.../utils/output_type.py`) come from apache/airflow #74695; confirm they
  exist on the base branch before citing them, and otherwise apply the same decisions to
  whatever the branch has.
- **Never hand-roll `serialize_output and isinstance(output, BaseModel)`.** Decide whether a dump
  is required through the shared check (`is_model_dump_required`). The worker only registers
  classes that `iter_pydantic_models(output_type)` can find; with a `list` / `tuple` /
  `ToolOutput` `output_type` it finds none, so the model must be dumped to a dict or the
  downstream task fails with "not found in allow list". A subclass that overrides `execute` (e.g.
  `LLMFileAnalysisOperator`) does not inherit the parent's decision — it must call it itself.
- **Enumerate every site that decides whether to dump** when adding a return path or an operator,
  including those inside utilities (`rehydrate_pydantic_output`), not just the ones the reviewer
  named (`change-site-enumeration`).
- **Dump mode — the one decision rule (10.37 refers back to it):**
  1. Is a dump required at all? Only when the shared check says so (above).
  2. Default: python-mode — `model_dump()` for a top-level model, `TypeAdapter(Any).dump_python(...,
     mode="python")` for list / tuple / dict (except the plain list / tuple case marked
     Unconfirmed below) — which keeps `date`, `Decimal`, `UUID` as their
     types (released behavior; see 10.37).
  3. Switch the **whole** output to JSON-mode (`to_jsonable_python(output, by_alias=False)`, in
     `dump_output_for_xcom`) only where python-mode cannot work: a model sits in a set, frozenset
     or dict key at any depth (the dumped model is a dict → `TypeError: unhashable type:
     'dict'`; the walker `_iter_models_in_output` marks these `in_set=True`), or the worker
     cannot register the class. Such outputs get string dates, which the docs must state.
  An earlier version of the helper (#74695 round C10) used JSON-mode everywhere because
  python-mode leaves `HttpUrl` / `Path` / `Enum` as objects that `airflow.sdk.serde.serialize`
  can reject; round C11 narrowed it to the rule above (see 10.37).
  Unconfirmed: whether a plain `list` / `tuple` output (whose classes the worker's
  `iter_pydantic_models` lookup does not find, per the first bullet) counts as "worker cannot
  register the class" for step 3 or stays python-mode — the notes only establish that such a model
  must become a dict. Compare with the helper's actual behavior once #74695 is merged, and don't
  assert either mode for that shape until then.
- **Tests**: cover set, frozenset, set inside a list, frozenset inside a dict value, and a model
  as a dict key (the last two are the ones a top-level-only test misses; a review caught the
  dict-key case), and feed at least one result to the real `serde.serialize` instead of
  asserting on the dump alone.
  Also add one test that runs two different operators against the same `output_type` and asserts
  they push the same value, so a copy of the dump logic in one operator is caught.

## 10.37 Before changing or unifying output paths of a released `common.ai` operator, read each path's behavior in the last release tag *(narrow — when a diff changes the output / serialization path of a released, stable-listed `common.ai` operator, or folds its divergent paths into a shared helper; Request changes)*

Companion to 10.36 (which dump mode; this one: whether a path may change at all).

The trigger is wider than unification: it applies whenever a fix for a new problem touches the
output or serialization path of a released, stable-listed `common.ai` operator. List every path the
fix can change (top-level model, container, review path, no-walker path) and compare each against
the released behavior. A path whose behavior must stay the same needs a test that locks it.
Beyond `date` / `Decimal` (below), two more error shapes came up in the same review: an `HttpUrl`
inside a container made the XCom push fail, and a code comment falsely claimed 1.0.0 pushes python
mode.

For each path being folded in, read what it did in the last **released** version —
`git show <last-release-tag>:<path>` (e.g. `providers-common-ai/1.0.0`) — before deciding which
paths can share one mode. A stable-listed operator's behavior may not change in a minor release,
and "make the helper uniform" often silently changes some paths. Build a table: path × released
behavior (`file:line`) × the helper's new behavior; for every row that differs, ask "can a user
of the released version see the difference?"

Case (#74695, `dump_output_for_xcom`): 1.0.0 used python-mode `model_dump()` on every path, with
one extra fork on the agent human-in-the-loop path ("class not registered"). The first unification
used JSON-mode everywhere, so with `serialize_output=True`, and on the no-walker path, `date` /
`Decimal` / `UUID` fields turned into strings — a regression for a minor upgrade (downstream
`inv["due"] < today` raises `TypeError`). The fix applied 10.36's rule: JSON-mode only where
python-mode cannot work (model in a set / dict key, or class not registrable by the worker); keep
`model_dump()` elsewhere. Also check whether two
paths were already merged into one boolean at operator level (there,
`serialize_output or not _CORE_WALKER`) before assuming the helper has to tell them apart: in
1.0.0 those two had the same behavior, so splitting them was unnecessary.

## 10.38 Deferrable path: validate on the worker before deferring, and prove parity with the synchronous path *(narrow — only when a diff touches `deferrable`, a trigger class, or `execute_complete`; Request changes)*

Trigger when the diff adds or changes a `deferrable` parameter, a trigger, or `execute_complete`.
Two obligations, four checks.

**(1) Validate on the worker, before the task defers.** A task that defers and then fails inside
the triggerer fails late and far from the cause.

- Does `execute()` verify, before `defer()`, that the hook can run on a triggerer (async-capable,
  read-only, and so on)? An unsupported hook must either fail immediately on the worker or fall
  back to worker-side execution. Case: `deferrable=True` by default combined with a non-Postgres
  `DbApiHook` deferred first and then died in the triggerer with `NotImplementedError` (#65618).
- Does the "should we defer?" guard cover every override that changes what the trigger would do,
  not only `poke`? A guard that only blocks a `poke` override lets an overridden `_get_hook` or
  custom `hook_params` bypass the check once the trigger runs; fall back to the worker for those
  too (#76270).
- Does trigger code call an Execution API endpoint the triggerer does not have (for example the
  asset-event lookups by asset or by alias)? Tests that mock the real API call hide this, and
  native async is preferred over wrapping sync code in `sync_to_async` (#70225).

**(2) Prove the deferrable path equals the synchronous path.**

- Kwargs and results must survive a serialization round trip unchanged. Values that go into trigger
  kwargs change shape: a tuple comes back as a list, and `date`, `Decimal`, `bytes` and
  timestamp-with-timezone values may fail to serialize (#76270). Normalizing one result field
  (`descriptions`) while returning another (`results`) unchanged is the same bug at half the
  scale; require a check with numeric / timestamptz / bytea / uuid columns against the
  `deferrable=False` result (#65618).
- A trigger timeout is not `AirflowSensorTimeout`, so `soft_fail` and `retries` behave differently
  unless the mapping is explicit (#76270). Ask for a test that exercises that mapping with
  `deferrable=True`.
- The tests must go through real serialization and compare values one by one against the
  synchronous path; a mock that replaces serialization proves nothing.

## Case studies for durable or resumable provider operators: decision functions, `on_kill`, retained resources *(narrow, not a numbered check — read only when a diff touches a provider operator's `defer`, `on_kill`, resume logic, or logic that retains a resource; adjacent to 10.38)*

Three shapes seen in this area (apache/airflow #77015 for the first two, #77197 for the third; each is from one PR). They are case studies for the reviewer
to hold in mind when the scope above applies, not items to list in every review. They do not repeat 10.38, which covers
validating on the worker before deferring and parity with the synchronous path.

1. **A function that returns "what to do" must not do it.** A decision function (a `get_*_decision` or `decide_*`
   method, for example `ResumableJobMixin.get_resume_decision`) only decides; it does not run an action that changes
   external state (submit a job, repair a run, cancel). A deferrable caller calls the decision function before
   `defer()`, so an action it performs on the side happens at a moment it should not. Execution belongs in a separate
   function the caller invokes explicitly (#77015 added a `"resume"` decision plus `resume_stored_job`). How to apply:
   for each such function, check for a remote call or state write inside it, and confirm where the deferrable and the
   non-deferrable path each execute the action.
2. **Set the external job id on `self` before a remote call whose reply can be lost.** Before an operator sends a
   remote call that may succeed without the reply coming back (for example Databricks `repair_run`), write the external
   job's id to `self` (for example `self.run_id`). `on_kill` cancels that job through the id; set it only after the
   call returns and a job accepted during the gap cannot be cancelled (#77015). How to apply: find each submit or
   repair call in the diff, confirm the id is assigned before it, and that a test covers "the call raised, `on_kill`
   still cancels the job". Also read the failure path once: if the later resubmit also fails, does the id stay on the
   old job? That last question was a reading of the code in #77015, not a run.
3. **A change from "clean up" to "retain, reclaim later" needs the last reclaimer named on every path.** When a PR
   keeps a pod, a job or a temporary file for a durable retry to reconnect to, walk these paths and write who finally
   reclaims the resource on each: there is no next retry (`retries=0`, already the last attempt); the retry is blocked
   by a policy (`retry_policy` returns FAIL); the retry never comes (`dagrun_timeout`, a manual failure, the Dag run
   deleted); another path deletes the resource and defeats the retention (a subclass's `on_kill`, a cleanup callback).
   Case (#77197, a KPO timeout that keeps the pod for a durable retry to reattach): a first local review raised
   only one "nobody reclaims it" question, while the maintainer's review of the PR found four gaps of this same shape: the last attempt
   also retained, the pod orphaned after `retry_policy` returned FAIL, the pod cleanup callback still called after
   retaining, and `SparkKubernetesOperator.on_kill` always deleting the job. The author fixed them one by one over six
   commits. How to apply: list those four paths as edge cases when writing the rubric; attach a `file:line` for each
   in the review, and report a finding where no reclaimer exists; grep subclasses that override `on_kill` or cleanup
   once more. When there is no clean fix, documentation that names the backstop setting (for example
   `active_deadline_seconds`) is an acceptable ending.

## 10.39 A cross-provider extra that pulls in another provider's extra: check root `[tool.uv] conflicts` *(narrow — only when a diff adds or widens a cross-provider extra in a provider's `pyproject.toml` `[project.optional-dependencies]`; Request changes)*

**Scope gate**: the diff touches a provider's `[project.optional-dependencies]` and the entry is
`apache-airflow-providers-<other>[extra,...]` (adding the dependency, or adding an extra inside
the brackets). For *choosing the floor* of such a dependency see 10.33; for the marker see 10.31.

The root `pyproject.toml` `[tool.uv] conflicts` lists extra combinations that are mutually
exclusive (for example common-ai's `llamaindex` and `openai`). Anyone installing
`A[extra]` is bound to every extra written inside the brackets of `A`'s dependency on provider B,
so they can no longer install a B extra that conflicts with it — including users who installed
`A[extra]` only for unrelated features.

1. Look up the pulled-in extra in root `[tool.uv] conflicts`; if it has a conflicting partner, flag
   it. List which features the existing extra serves today, because those users are the ones
   affected.
2. A dependency needed only by a new feature belongs in that feature's docs ("also install
   `apache-airflow-providers-B[y]`") or in a dedicated extra; do not widen an existing extra.
3. When a dependency moves out of an extra, a test that imports the package directly must list
   it explicitly in the provider's dev dependency group instead of relying on the transitive
   install. (The provider-source side of the same idea, a module-level import of an undeclared
   transitive package, is in
   [`code-style.md`](https://github.com/Lee-W/maigo/blob/main/skills/airflow-aware/references/code-style.md).)

Case: apache/airflow #76797 — widening `databricks[common.ai]` from `common-ai[mcp]` to
`common-ai[mcp,openai]` made it impossible to combine with `common-ai[llamaindex]`, and also hit
users who only used the Unity MCP toolset or an agent hook.

## 10.40 An error that retrying cannot fix should use a skip-retry exception *(narrow — only when a diff adds or changes an exception path inside a task's execution, hook or trigger-resume code; Request changes)*

When reviewing an error path ask: "what happens to a task with `retries=N` when it hits this?" If
the answer is "it fails the same way every time" (corrupt stored data, a configuration error, an
invalid argument), the code should raise an exception from the `AirflowFailException` family,
which skips the remaining retries (example: common.ai's `DurableJournalError`). Retrying a
deterministic failure only reruns the task N times and delays the failure signal. A transient
failure (an interrupted I/O call, a timeout) must stay retryable; confirm it does not use the
skip-retry exception. Ask the question in both directions for every new `raise`: "would a retry
behave differently?" and "does redoing the work have a side effect?" A scan with no text layer
(`on_empty_page="fail"` on a page that has none) never gains one on retry, and a retry would re-read
the files before it (apache/airflow #78315); where a rerun has no side effect and can succeed, the
skip-retry exception is the wrong choice (apache/airflow #78308).

Source: apache/airflow #76381 (missed in one review round, caught by a second reviewer).

## 10.41 Someone else's PR with an agent `Co-Authored-By` trailer: a non-blocking reminder, not a must-fix *(judgment gate — only when reviewing another contributor's apache/airflow PR; never for your own commits)*

The repo's contributor instructions say never to list an agent as a commit co-author. When a
commit in someone else's PR carries an agent's `Co-Authored-By` trailer, do not list it as
must-fix and do not let it change the verdict. List it in the report as a nit and remind the
author in a separate general PR comment (not inline, and not in the review body, so an empty
approve stays empty). When the same author has several PRs in one batch and each carries the
trailer, mention it on one of them only and leave the rest silent. The reason is that Airflow
merges by squash, so the committer can drop the trailer from the merge message.

How to apply:

- When delegating the review of another contributor's Airflow PR, say explicitly that an agent
  co-author trailer is a nit and does not affect the verdict.
- For a batch of PRs by one author, the orchestrator checks all of them once
  (`git log --format='%h %(trailers:only)' <merge-base>..<head>`) and decides the single place
  to mention it, instead of letting each reviewer find it separately.
- This covers only other people's PRs. The author's own commits still never carry an agent
  trailer, so this note does not relax that rule. The generic "commit content violation is
  must-fix" line in
  [`strict-review/references/review-judgment.md`](https://github.com/Lee-W/maigo/blob/main/skills/strict-review/references/review-judgment.md)
  §5 defers to this entry for the trailer case.

Source: apache/airflow #77024, #76982 and #76750 (same author, every commit carried the
trailer; the reviewer flagged it as must-fix on only one of the three, so the standard was
inconsistent). The "non-blocking, once per batch" choice was inferred from one maintainer
decision in that batch, not from a stated project rule; revise it if the maintainer decides
otherwise.

## 10.42 Lazy supervisor comms must not make their first call inside a coroutine *(narrow — only when a diff adds or changes `asyncio` use, or code that talks to the supervisor through `SUPERVISOR_COMMS`; Request changes)*

When a Task SDK accessor defers its supervisor query until the first read, ask where that first
read can happen. If it can happen inside a coroutine, it uses the blocking
`SUPERVISOR_COMMS.send()` on the loop's thread. On current `main`, while an `asend()` is in flight
that call waits for the other request's round trip and stalls every coroutine on the loop;
`DeadlockImminentError` is raised only by a `send()` on a thread that is itself in the middle of a
request (`CommsDecoder.send` in `task-sdk/src/airflow/sdk/execution_time/comms.py`). Before
apache/airflow #76545 the loop-thread case could raise it as well. Require the lookup to finish at
a synchronous point before user code runs, so the first read never has to talk to the supervisor.

How to check: for each lazily evaluated value the diff touches, trace the first read to its caller
and note whether that caller is `async`; if it is, ask for the value to be resolved ahead of time.

Source: apache/airflow #75751 — a reviewer pointed it out in review and the author changed the
code to resolve the value during preparation, before user code runs. The version-floor half of
reviewing async and fork code (does the event loop reset after a fork on the oldest supported
Python?) is language-level and lives in
[`python-aware/references/runtime-gotchas.md`](https://github.com/Lee-W/maigo/blob/main/skills/python-aware/references/runtime-gotchas.md).

## 10.43 A guard-type parameter (allow-list, filter, state selection): check its input validation item by item *(narrow — only when a diff adds or changes an allow-list, a filter condition or a state-selection parameter)*

Scope: apache/airflow diffs that add or change a parameter whose job is to restrict or protect, most often under
`providers/common/ai`, but any provider with an allow-list can use it. For each such parameter ask:

1. Does validation accept only the legal set, or does it reject just one known bad value?
2. Are these shapes blocked: a single string treated as an iterable (iterated by character), a multi-part name, `nan` / `inf`, a bool?
3. Can an explicit `None` make the Dag run with "no restriction" when a variable is missing? Use a sentinel to tell "not passed" from "passed `None`".
4. Is a prerequisite that makes the check read differently from the real database (such as the dialect) required?
5. Does a bad value fail at construction time, not at execution time?

Cases (four `common.ai` PRs, seven or more inline comments of this shape): #76230, where `allowed_tables="orders"` was
iterated by character, a reviewer asked whether a `str` and entries with more than one dot could be rejected, and an explicit
`None` still meant no restriction (`SQLToolset` uses an `_UNSET` sentinel to reject it); #77908, where only `success` was
rejected and a reviewer asked to reject anything outside `REPAIRABLE_STATUSES`; #78882, where `float("nan")` and
`float("inf")` got through; #78860, where a reviewer required bad values to fail at construction. A local review caught
only part of this (falsy filter values, entry shape) and missed the bare string, the explicit-`None` sentinel and "reject
everything outside the legal set". Run all five items as a checklist.

Related: a field whose legal values form a closed set is covered by "A closed value set is a `str, Enum` on both sides" in
[`design-integrity.md`](https://github.com/Lee-W/maigo/blob/main/skills/airflow-aware/references/design-integrity.md);
item 1 here is the same principle applied to validation.

## 10.44 A new operator parameter or mixin attribute meets existing `default_args` and subclasses *(narrow — only when a diff adds a constructor parameter to an existing operator, or a mixin or base class gains an attribute that subclasses set)*

- **A `default_args` entry of the same name flows in.** When the parameter name is already used by other operators,
  values users put in `default_args` for those now apply to this operator too after upgrading. Work out what happens
  on each supported version and configuration (error, silent behaviour change, extra writes), and have the verifier
  run a Dag that carries that `default_args`. Case: apache/airflow #78308 (`durable`).
- **A mixin attribute that subclasses set needs a class-level default.** Ask what happens when a custom subclass of
  the released version first reaches this code after upgrading. Require a class-level (empty) default and an updated
  "must set" list in the docstring; push harder when the failure would come after an expensive step. Case: #78541,
  an `AttributeError` raised after the LLM call had run.

## 10.45 Data written to a store or moved in bulk: estimate the volume *(narrow — only when a diff writes to a task state store, a durable journal or similar storage, or adds a batch helper or its docs example)*

- **State store or journal.** Estimate from the real data shape: the size of each key against the store's configured
  limit, and the total written over a whole task (a backend that rewrites the whole file on each write grows with the
  square of the item count). When the feature is on by default, also check whether existing tasks start writing after
  upgrading. Write the formula and the assumptions; when it cannot be estimated, ask the author. Case: #78308, about
  1.6 MB per key for a batch of 100 vectors.
- **Batch helpers** (`providers/common/ai` repair, merge and the like, possibly 100k rows). Check whether the helper
  or the docs example reads everything into memory or passes it through XCom, and whether that contradicts a bounded
  memory or "results never go to XCom" statement in the same module or page. If so, ask for streaming, or for the
  docs to state the scale it applies to. Case: #77908 (one PR, low confidence).

## 10.46 Input a user can write but that never takes effect fails loudly, at the right time *(narrow — only when a diff gives an operator parameter Jinja / XCom support or changes its `__init__` validation, adds or changes an operator parameter, a template field that switches a protective behaviour, a passthrough kwargs parameter, or a declarative spec/schema and its checks)*

"The right time": a literal fails at Dag parse time; a template string, XComArg or other resolvable fails after
rendering. Placement basics are in 10.12, 10.29 and 10.38(1); this item adds the silent-no-op cases.

**Literal versus deferred arguments.** When a parameter gains Jinja or XCom support, don't move all validation to
`execute()`. In `__init__`: validate a non-empty list / tuple / set immediately; raise `ValueError` for an obviously wrong
literal (a Mapping, a Number, a single config object); defer strings (they may be templates), XComArg and other
resolvables (10.12's "a non-`str` value is already final" is about Jinja rendering, not XComArg). Validate the deferred
value again in `execute()`, including a render to an empty string or container (decide between failing and treating it
as not passed, and put that in the changelog). `.expand()` values go through `__init__` again at unmap time: confirm that
path and document it. Compare the handling of literal falsy values (`0`, `False`, empty containers) with `main`; changing
it is a behaviour change to ask the author about. An `__init__` check on a type from an optional dependency must skip the
import when that provider is not installed. Case (apache/airflow #79749): moving validation after rendering delayed
parse-time errors to task runtime, and the first fix still let a literal dict, number or single config object through.

**A template field that decides whether a protective behaviour runs.** If a field's presence decides whether the task
waits for review, validates or cleans up, ask what happens when it renders to `None`
(`render_template_as_native_obj=True`) or `.expand(x=[None])` passes `None`: with a `None` default and `is not None`, the
task skips the protection and succeeds. Use a private sentinel with a fixed `__repr__` as the default to tell "omitted"
from "became `None`", compare with `isinstance` (Dag copying deep-copies attributes), and don't use `NOTSET` while the
provider supports Airflow 2.11 (2.11.1's `ArgNotSet` has no stable repr and serialization goes through `str()`). The check
lives in `execute()`: only it sees the rendered value, and `scripts/ci/prek/validate_operators_init.py` does not allow
value logic on a template field in `__init__`. Tests: a template rendering to `None`, `.expand` with `None`, and still
"omitted" after Dag copy and serialization. In self-review, list every `if self.x is not None:` that guards a protective
behaviour. Case: apache/airflow #79742 (`outcome`).

**Passthrough kwargs that bypass the operator's own flow.** For a parameter forwarded verbatim to a third-party API
(`session_kwargs` and the like), check how the vendor's docs show the same feature and what happens when that snippet is
pasted in. If the result is "the step is silently skipped and the task succeeds", a docs warning is not enough: raise
`ValueError` naming the right parameter. Refusing something previously accepted is a behaviour change: edit
`docs/changelog.rst`, no newsfragment. Case: apache/airflow #79742: the vendor guide shows this `set_outcome` event form;
pasted into `session_kwargs["events"]`, the task would succeed before the verdict exists.

**Declarative config.** Look for combinations that can be written but are silently ignored or cannot be honoured; refuse
them at load time. A limit that cannot be enforced yet, or only half enforced, is stated in the docs as not checked. Ask
it as a question ("Should `_check` refuse it?", "should the docs say it isn't checked yet?"). Case (apache/airflow
#79468): a missing `section_headings` silently disabled item numbers, `unique_keys` checked names only, and `default`
never applied under count `"0-1"`; this is another reviewer's review angle.

## 10.47 A user value sent to an external store, or a capability only some backends have: check real backends *(narrow — only when a diff puts user-controlled values (IDs, file names) into an external store's filter or query, or adds a feature only some stores or backends support)*

A fake or in-memory stand-in hides both problems.

- **Values.** List which user-controlled values reach a backend query and ask how the real backend reads each one: type
  coercion, `text()` bind parameters, quoting. Have the verifier run a number, a colon-plus-name and an apostrophe sample
  against the real backend (or the SQL it generates); the test looks at the query the real backend builds. A predictable
  permanent failure that lands after an expensive step (embedding) is paid again on every retry: move the check earlier,
  or document the rule for the value. See also 10.40. Case (apache/airflow #78764, one PR): `document_id=7` became
  `(metadata_->>'ref_doc_id')::float = 7.0`, invisible with `MemoryVectorStore` because it ignores the operator; a colon
  plus name was taken as a bind parameter after embedding; an apostrophe in a file name failed.
- **Capabilities.** Run at least two real backends and confirm an unsupported one raises, instead of succeeding with a
  different result. For a `getattr` / `hasattr` capability test, list common backends without the attribute, run each and
  compare whether the result really differs. Case (apache/airflow #78890, one PR): keyword search was detected by
  `hybrid_search`; Chroma and Qdrant lack it, ignored `TEXT_SEARCH`, ran a second vector search and succeeded. A comment
  there also says OpenSearch and MongoDB lack the attribute yet support it (not verified), so requiring the attribute to
  be `True` is not right either.

## Parsing external data: run it on several real sources *(narrow — only when a diff adds or changes an example Dag or parsing rule that reads external data, such as financial filings or API responses)*

Green tests on hand-made fixtures, or one or two well-behaved samples, don't show that a rule holds on
real data: it can drop a whole record or pick a wrong value.

- List what the rule assumes about the source: which field carries the value, that the first match is
  the answer, that the listing covers all history.
- Ask the verifier to run it on three to five real sources, including at least one very large one and
  one atypical one.
- When writing such code yourself, put the sources you ran and their results in the PR description.

Cases: the first matching tag was not the total (a filer's latest report had `0` under it) and some
filers used only a different revenue tag (apache/airflow #79471); a "recent" listing reached back only
about a year for a high-volume filer (apache/airflow #78892).

## Before calling a symbol "already released" or a change "breaking", check the release tags *(judgment gate — when a review comment or recommendation rests on a compatibility claim)*

Companion to 10.25 (framing) and 10.37 (reading each path's released behavior). Before saying a
symbol or behavior is "released, can't touch" or that a change "would be breaking", find which
release tags (rc included) actually contain it:

```bash
git tag --contains <commit>
git ls-tree <tag> -- <path>
```

A symbol that exists only on `main`, or was added after the latest tag, is unreleased and imposes
no compatibility constraint. Case (#74695): `AgentOperator._dump_unregistered_models` (added by
#74729) was in none of the `providers-common-ai` 1.0.0, 1.0.0rc1-rc3 or 1.1.0rc1 tags; recommending
"docs only, keep two dump paths" without checking made the shared helper look impossible until the
user asked whether a helper was feasible.

**Variant — a provider doc that states which Airflow version it applies to** (scope: the doc says "on Airflow X and
later" or similar, and then describes core behavior). Every core behavior the page goes on to describe (what a clear
does to stored task state, whether an API field or UI option exists, a config default) must have reached a **final
release no later than X**. Comparing the page with core `main` only proves it matches core today, not that it holds for
users on X. Provider and core release separately, and the provider's declared minimum Airflow version is often well
below `main`.

- Find the commit that introduced the behavior, run `git tag --contains <commit>`, and take the earliest final release
  (leave out rc and beta). Then read the code at the X tag with `git show <tag>:<path>` or `git grep <symbol> <tag> --
  <dir>`.
- Also check whether the provider enables the feature on X at all (a version gate, or a compat shim that only takes
  effect below some version), and the provider's declared minimum Airflow version, to judge whether affected users
  exist.
- A behavior inferred from reading and not run on that version goes in the report as a reading-based inference.

Case (#76918): a page said a feature applied from Airflow 3.3, then said without a version qualifier that clearing a task
instance drops the stored run id by default. That behavior, and the parameter that controls it, exist only from 3.4.0.
The first round compared against core `main` and passed; the second found that a 3.3 user following the page's advice
to clear the task instance gets the old id back from a run that already succeeded, so the work never reruns.

## DB portability and concurrency: seven review checks *(narrow — when a diff touches a scheduler timer callback, a `DELETE` built from a subquery, Postgres error-code handling, a unique-constraint get-or-create, new scheduler-loop work that creates or resolves rows, a row lock added around a check-then-write, or a shared-lock read followed by a write in the same transaction; Request changes)*

- **A scheduler timer that queries the DB and recomputes from scratch each round gets
  `non_fatal=True`.** For `timers.call_regular_interval` callbacks where skipping one round is
  harmless, leave it unset and a `statement_timeout` escapes `timers.run()`, `_execute` re-raises,
  and the `SchedulerJob` exits. Precedent: #69487 (`_remove_unreferenced_triggers`,
  `_reap_stale_connection_tests`); raised again in the #75404 review. Check it whenever a timer is
  added or changed.
- **Feed a `DELETE` from `.subquery()`, not `.cte()`.** In `airflow-core`, for
  `delete(...).where(col.in_(select(q.c.x)))`, Vitess/PlanetScale reject a `WITH` inside
  `DELETE`. A query that is only referenced by `SELECT`s, even several times, may stay a CTE
  (#75127; pointed out in the #75404 review).
- **Postgres error codes: read `pgcode` (psycopg2) *and* `sqlstate` (psycopg3).** Airflow's default
  driver is psycopg3 (`_USE_PSYCOPG3` in `airflow-core/src/airflow/settings.py`: `find_spec("psycopg")`
  present). `DeadlockDetected` is `orig.pgcode` on psycopg2 but `orig.sqlstate` (`"40P01"`) on
  psycopg3, whose `args` hold only the message; MySQL (pymysql) uses `args[0]` (an int such as
  1213). A check that reads only `pgcode` returns False on the default driver, and a test with a
  `Mock` carrying a fake `pgcode` cannot show it. Test with real `psycopg.errors.*`
  (`pytest.importorskip` inside the test function), and set `sqlstate=None` explicitly on a
  `Mock` (Mock attributes are truthy by default). The sibling `is_lock_not_available_error` had
  the same gap when this was found.
- **A unique-constraint race loser retries the whole get-or-create, not just the `SELECT`.** The
  winner may already have been consumed (scheduler sets `created_dag_run_id`, a validator clears
  the key), releasing the constraint so a re-`SELECT` returns `None` and the code still raises.
  Re-run "find latest pending → `INSERT`" each round, rebuilding the object (it can't be reused
  after the savepoint rolls back), and bare-`raise` on the last round so the original traceback
  survives. A mock that returns `None` can't show this: the test must assert DB state, not
  `call_count`, and reproduce "consumed after the `IntegrityError`, before the re-query" on a
  real DB.
- **New scheduler-loop work that creates or resolves rows locks its source rows and catches
  per-item exceptions.** For a "check, then insert" or a "resolve" step added to the scheduler
  loop (the missed-deadline handling is the model), the source rows are read through
  `with_row_locks(..., skip_locked=True)`; without it two scheduler replicas both pass the check
  and the same row is created twice or a callback fires twice. Exceptions that user definitions
  can cause (a missing Variable, an invalid interval) are caught per item, otherwise one bad item
  crashes the scheduler and it crashes again after restart. The scheduler is a single point, so
  this outranks a missed alert. The same applies to new code in a function the existing loop calls
  every round. List the other inputs a Dag author declares and the scheduler resolves too: a run or
  asset that does not exist and comes back as `None`, and callback definitions; have a verifier run
  the scheduler path with a Dag that lacks that input. Two events arriving together are the same
  race as two replicas (read unresolved rows, then queue a callback and mark them), so ask whether
  a row lock or a unique constraint backs it up; when the tests use a single session, report it as
  unverified, not as passed. Evidence level: one PR (apache/airflow #77023), so ask it as a
  question; it blocks only with a reproduction.
- **A row lock sits right before the check-then-write it protects.** With `with_row_locks` /
  `SELECT ... FOR UPDATE` held until commit, everything done inside is time other writers are
  blocked: parameter validation, walking a timetable and assembling data move to before the lock.
  List each step inside the lock and mark the ones unrelated to the race. The bullet on
  scheduler-loop work asks whether to lock; this one asks how much. Case: #75982, a backfill held a
  `DagModel` row lock while walking the whole timetable.
- **A shared-lock read followed by a write to the same row in one transaction can deadlock on
  MySQL.** If the read takes a shared lock (`LOCK IN SHARE MODE`, `FOR SHARE`) and the same
  transaction later `UPDATE`s that row, two concurrent producers can each take the shared lock and
  then both wait to upgrade to an exclusive one. Ask the author to show it cannot happen, or to
  pair the lock with the later write (an exclusive lock up front), or to turn "read then write" into
  one conditional `UPDATE`. Have a verifier run two concurrent transactions on MySQL, not only
  Postgres or SQLite (in apache/airflow #78336 MySQL 8 deadlocked 5 of 5 runs, and 0 of 5 once the
  lock was removed; Postgres 0 of 5). A docstring that says "no deadlock" or "concurrency-safe" must
  name the backend and the statement.

## Don't proliferate example Dags — fold into an existing one

When a PR demonstrates a new trigger / operator / scheduling pattern,
**extend an existing example Dag** (more watchers / more tasks / more
schedule entries in the same Dag) instead of adding new Dag files or new
`with DAG(...)` blocks in the same file. Airflow's "Examples Refurbish"
effort actively tries to reduce the total number of example Dags; adding new
ones works against that, even when the new Dag is scoped tightly to the
feature.

How to apply:

- For an opt-in feature on an existing class (e.g. a new trigger variant),
  keep the same example Dag id and same `with DAG(...)` block; add
  additional `Asset` / `AssetWatcher` / trigger instances alongside the
  original ones. A single Dag scheduled by `[asset_old, asset_new1,
  asset_new2]` fires on any.
- Update the file's module docstring to explain both patterns in one place.
- Update any doc references (e.g. `event-scheduling.rst`) to point at the
  single consolidated example, not "alongside the X case".
- Only add a brand-new example file when the feature genuinely cannot be
  shown alongside an existing example — and even then, confirm first.

**When NOT to flag in review:** only raise this when the new Dag is
**clearly duplicative** of an existing demo. Skip it when the new feature's
semantics make folding impossible — e.g. a fan-out (1→N) pattern needs a
coarser-cadence producer than any existing hourly producer, so it cannot be
attached as a watcher to existing rollup (N→1) examples. If the only way to
fold would break existing example semantics or produce a degenerate demo
(e.g. an identity fan-out), do not list it even as a nit. Most reviewers
don't care about that level of consolidation when folding would force a
worse demo.

## uv.lock drift diagnostic (extended recipe)

The SKILL.md §3 covers the summary. Use this section when you need the full
diagnostic, the "find when it was introduced" step, or a concrete case study.

### Full diagnostic recipe

1. Inspect the diff — identify which package changed:
   ```bash
   git diff HEAD uv.lock | head -50
   ```
2. Find which `pyproject.toml` declares (or should declare) that dependency:
   ```bash
   grep -rn "<package-name>" --include=pyproject.toml -l
   ```
3. Cross-check: is the package in the *committed* pyproject and the *committed* lock?
   ```bash
   grep "<package-name>" <pyproject>           # current HEAD
   git show HEAD:uv.lock | grep "<package-name>"   # committed lock
   ```
   If pyproject lacks the package but the committed lock has it (or vice versa) →
   **drift confirmed**.
4. Find when the drift was introduced:
   ```bash
   git log -p -- <pyproject>
   ```
   Look for a commit that changed dependencies without a companion `uv.lock` change
   in the same commit.

### Why it recurs

Airflow is a large `uv` workspace monorepo with 100+ provider packages.
Contributors sometimes edit a `pyproject.toml` and push without running `uv lock`,
especially for small changes ("just remove an unused extra"). CI lock-validation can
be partial and miss the drift.

### Not just `uv sync`/`uv lock` — any `uv run <cmd>` triggers it too

The trigger point is wider than the two commands above. `uv run` implicit-syncs the
environment before executing, so a command that has nothing to do with the
lockfile — `uv run ruff format <file>`, `uv run ruff check --fix <file>`, `uv run
pytest ...` — surfaces the exact same phantom `uv.lock` diff the first time it runs
against a workspace that already has pyproject↔lockfile drift. Treat it identically
to the `uv sync`/`uv lock` case: `git status --short` after any `uv run` call, and
`git checkout HEAD -- uv.lock` on sight if it shows up. It is not evidence you broke
something.

### Concrete case

`dcdd124431` ("Add Langchain hook to common-ai provider", 2026-05-20) committed a
`uv.lock` containing `langchain-openai`, but `providers/common/ai/pyproject.toml` at
HEAD no longer declares that dependency. A contributor trimmed the pyproject without
re-running `uv lock`, leaving the committed lockfile out of sync. Every fresh `uv sync`
regenerates the lock to match the current pyproject and surfaces the delta as a phantom
diff in every worktree.

### How to handle in a feature PR

1. Run the diagnostic above before touching anything else.
2. If drift is confirmed, do **not** fold the lock regeneration into the current feature
   PR. Open a separate worktree off `upstream/main` and submit a focused
   `chore: re-lock <pyproject>` PR.
3. For the current feature PR, `git checkout HEAD -- uv.lock` keeps the diff out of the
   commit. The diff will re-appear locally on the next `uv sync` — that is expected.
4. If another contributor suggests "just commit the lock diff with your feature work,"
   push back: it pollutes the PR diff and creates a force-push risk if `main` re-locks
   before merge.

### Exception — when your own PR legitimately changes `uv.lock`

If the PR's own point is a `pyproject.toml` version-floor bump (2026-08-11,
`common.ai` cost-limit PR: raised the `pydantic-ai-slim` floor), step 3 above
does **not** apply — `git checkout HEAD -- uv.lock` would throw away the
change the PR actually needs. Don't hand-revert just the drift lines either:
a partial revert leaves the lockfile inconsistent with the committed
pyprojects, so `uvx uv@<pinned> lock --check` fails — that turns a correct
lock into a broken one to make the diff look tidier. Keep the drift lines and
call them out explicitly in the PR description as pre-existing `main` drift,
so a reviewer doesn't read them as part of this PR's change.

Recognize the drift in this shape too: it doesn't always show as a package
being added or removed. An *existing* line can simply gain
`specifier = ">=X"` for an unrelated package — e.g. `akeyless-cloud-id`,
`pyspark`, `krb5`, `pytest` all gained specifiers on one `pydantic-ai` bump.
Those lines also often contain `marker = `, which false-positives any
acceptance criterion that counts `marker = ` occurrences as a
"serialization noise" proxy for "nothing legitimate changed" (see the uv
version-pin section below). The authority on lock consistency is
`lock --check`'s exit code, not a grep count.

### Review angle — a PR that re-locks, such as adding a Python version

`uv.lock` must resolve the already-supported Python versions exactly as the merge-base does; only
entries specific to the new version differ. List every downgrade, upgrade, addition and removal and
ask the author to explain it. Redo the comparison after every rebase (the PR re-locks each time, so
a clean result does not carry over), and state the head and merge-base sha with the conclusion. The
comparison method is in
[`verification-tooling.md`](https://github.com/Lee-W/maigo/blob/main/skills/airflow-aware/references/verification-tooling.md).
Case: apache/airflow #74557, where one head held 35 downgrades and 4 upgrades for 3.11–3.14.

### Review angle — changes made only to get a check through

Look twice at edits that exist so a check passes: comments or markers added in bulk, `uv.lock` version moves unrelated to
the feature, a constraint no longer needed. For each lock or constraint change ask whether this PR's feature needs it.
When an existing label or setting skips the check, suggest that instead of editing files. Case (apache/airflow #74557,
another reviewer's angle, raised three times): lock entries moved for other interpreters, an unneeded pydantic
constraint, and `# use next version` added across 101 providers where the `skip common compat check` label was the
answer (a single floor comment is normal, see 10.31).

### A `generate-airflowctl-datamodels` prek failure that never names `uv.lock`

A clean `prek run --from-ref main --stage pre-commit` can fail on
`generate-airflowctl-datamodels` with `- files were modified by this hook`,
while `git diff -- airflow-ctl/src/airflowctl/api/datamodels/generated.py`
is **empty**. The hook shells out through `uv run`, which re-locks and
churns `uv.lock`; prek sees a modified file (`uv.lock`, not the datamodel)
and reports the hook as failed. The codegen output itself never drifted.
Confirm by checking that `git status --short` shows only `M uv.lock` after
the run, then `git checkout -- uv.lock`. Don't go hunting for a datamodel
mismatch that isn't there.

## `uv` version must match the repo pin, or `uv.lock` fills with meaningless `marker =` churn

If `uv lock` produces a huge `uv.lock` diff (hundreds of lines) that's
almost entirely `{ name = "...", marker = "python_full_version < '3.13'" }`
style entries, and **no package actually changed version**, the cause is
usually the `uv` binary's own version — not the resolution, and not the
change being made. Older `uv` writes explicit `marker = ...` on dependency
entries that newer `uv` omits or normalizes away, so re-locking with an
older `uv` than the one that generated the committed lock rewrites the whole
file into the older serialization format.

For the rebase-time procedure — restore `main`'s lock, then a plain minimal `uv lock` (no
`rm uv.lock`, no `--upgrade`) — and how to verify it per package, see
[`verification-tooling.md`](https://github.com/Lee-W/maigo/blob/main/skills/airflow-aware/references/verification-tooling.md)
("Minimal re-lock …").

**Check before locking:**

```bash
uv --version
grep UV_VERSION dev/breeze/src/airflow_breeze/global_constants.py
grep '"uv>=' pyproject.toml
```

**Fix** — pin the `uv` used for the lock, don't trust whatever is on `PATH`:

```bash
uvx uv@<pinned-version> lock --upgrade-package <package>
```

Observed 2026-07-30 on the ruff 0.16 bump: `uv` on `PATH` was `0.11.15` while
the repo pinned `0.11.29`; `uv lock --upgrade-package ruff` produced a
**356-line** diff, and re-locking with `uvx uv@0.11.29` produced **40
lines** — nothing about the resolution itself differed.

When the repo's `.venv/bin/uv` and the `uv` on `PATH` report different
versions, the repo venv's binary is the one to use (`.venv/bin/uv lock`,
then `.venv/bin/uv lock --check`). If `uv.lock` still shows changed lines
unrelated to the change, do not hand-edit them away and do not commit them;
compare `uv --version` with `.venv/bin/uv --version` first.

**How to apply:**

1. "Only one `version =` line changed" is the *wrong* check — it passes
   while hundreds of marker lines are being rewritten. Also run
   `git diff uv.lock | grep -cE '^[-+].*marker = '`, but don't treat `0` as
   a hard requirement — see point 4 below.
2. Any large lockfile diff a subagent explains as "a normal side-effect of
   re-resolution" deserves this check before being accepted — that exact
   wording was the tell in one instance.
3. Confirm the result with `uvx uv@<pinned> lock --check`.
4. **This is the same symptom as the uv.lock drift diagnostic above, from a
   different cause — and the two can be live at once.** That recipe's cause
   is a committed `pyproject.toml` and lockfile disagreeing; this section's
   cause is the `uv` binary's own version. Don't let confirming one
   explanation stop you from checking the other — the ruff 0.16 bump hit
   both simultaneously in the same PR.
5. **Marker churn with the *pinned* `uv` is not automatically a bug — it can
   be your own dependency change re-resolving.** Seen 2026-08-24 raising a
   provider's `pydantic-ai-slim` floor `>=2.0.0` → `>=2.23.0`: re-locking
   produced 168 lines where every changed line stripped a marker and zero
   `version =` lines moved, with both the host `uv` and the pinned `uv`
   producing the same result — so the version-mismatch explanation above did
   **not** apply.

   **Decisive test** — isolate the environment from your own change: put the
   *base branch's* `pyproject.toml` **and** `uv.lock` together in the tree,
   then in the same environment run `uvx uv@<pinned> lock --check` (expect
   exit 0) and `uvx uv@<pinned> lock` (expect zero diff afterward). Both
   clean means the environment reproduces upstream's lock exactly, so the
   churn belongs to your own dependency edit and must ride along; either
   failing means the environment itself is the suspect.

   Then prove your own result is reproducible, not a one-off resolve: run
   `uv lock` twice and compare `shasum uv.lock` (expect identical), plus
   `lock --check` exit 0 on the result.

   Don't hand-edit the lock down to a "minimal" diff — mirroring only the
   `specifier = ">=X"` lines to match `pyproject.toml` looks tidier but fails
   `uv lock --check`, since `uv` wants the whole resolution, not just the
   mirrored metadata. Same trap as the drift-diagnostic section above: the
   "tidier" lock is the broken one.
6. **When your PR must legitimately change `uv.lock` *and* the environment
   has the version-pin problem, you can't use the drift-diagnostic
   section's `git checkout HEAD -- uv.lock` escape either** — any `uv lock`
   run with the corrected pin is forced to also repair whatever pre-existing
   drift is sitting on `main`. Let that correction ride along in your
   commit rather than fighting it back out, and name it explicitly in the
   commit body ("also repairs pre-existing drift from PR #NNNNN") so a
   reviewer doesn't read it as unrelated scope creep.
7. A host `uv` **newer** than the pin breaks prek codegen hooks outright,
   not just `uv.lock` — e.g. `error: Project directory 'apache-airflow-ctl'
   does not exist` from `generate-airflowctl-datamodels` when a
   workspace-member *name* passed to `uv run --project` is accepted (with a
   deprecation warning) by the pinned version but rejected as a hard error
   by a newer one. That's a pre-existing local-environment failure, not a
   defect in the diff — run the codegen yourself with the pin instead of
   chasing it: `uvx uv@<pinned> run -p 3.12 --no-dev --active --group codegen
   --project apache-airflow-ctl --directory airflow-ctl/ datamodel-codegen`.
   The pin also lives in `Dockerfile.ci` as `ARG AIRFLOW_UV_VERSION`. Same
   family as `verification-tooling.md`'s "A fresh worktree has no UI
   `node_modules`" entry (host `pnpm` newer than the repo's pin) — when a
   pinned-toolchain hook fails inexplicably, compare the host binary's
   version against the repo's pin before chasing it as a code defect.
8. A version mismatch can also dirty `uv.lock` passively, without anyone
   running `uv lock` on purpose — `uv run`, `breeze build-docs`, and even a
   Stop-hook's own `uv run pytest` each re-dirty it on their own. Treat
   "clean" as a claim with a timestamp: re-check `git status --porcelain` in
   the same tool call as the commit, not before, and ask for the raw
   `git status` output rather than a summarized conclusion about it.
9. **A general shell trap, not specific to `uv`**: piping a command's
   output to `tail`/`head` before checking `$?` reports the pipeline's last
   stage exit code, not the command's — `cmd 2>&1 | tail -3; echo $?`
   reports `tail`'s status. Redirect to a file and read `$?` directly
   instead, or the whole diagnosis in this section rests on a number that
   means nothing.

## New provider.yaml module section: registry + validator touchpoints (narrow — read only when this applies)

**Scope note**: this only applies when a diff introduces a brand-new
`provider.yaml` **module-section type** — a new category alongside
`sensors`/`operators`/`hooks`/`triggers`/`bundles`/`toolsets` — not a new
entry under an existing section.

Moved to
[`references/registry-conventions.md`](https://github.com/Lee-W/maigo/blob/main/skills/airflow-aware/references/registry-conventions.md)
(the "New provider.yaml module section: registry + validator touchpoints"
section) — read it when this scope applies. The same file also has the
sibling "New `provider.yaml` `connection-types` sub-field" checklist for the
narrower case of adding a sub-field to an existing connection type.

## `provider.yaml`'s `ui-field-behaviour`/`conn-fields` override the hook's `get_ui_field_behaviour()` entirely (narrow — read when a diff changes connection-form UI text)

**Scope note**: applies when a diff changes a connection type's user-visible
field text (placeholder, label, hidden fields, external-services) by editing
a hook's Python methods.

Moved to
[`references/registry-conventions.md`](https://github.com/Lee-W/maigo/blob/main/skills/airflow-aware/references/registry-conventions.md)
(the "`provider.yaml`'s `ui-field-behaviour`/`conn-fields` override the
hook's `get_ui_field_behaviour()` entirely" section) — read it when this
scope applies.

## Migration PR conventions (narrow — read only when the diff touches `airflow-core/src/airflow/migrations/`)

**Scope note**: this only applies when a diff touches
`airflow-core/src/airflow/migrations/`. Skip it entirely otherwise.

### Rebasing onto a new head requires four synced sites, not two

If the PR adds a new migration and rebasing onto `main` pulls in a
**different** new migration, a conflict is guaranteed — but `git` only marks
**two** of the four sites that actually need updating:

1. **Migration filename's numeric prefix** (`0131_3_4_0_xxx.py` →
   `0132_3_4_0_xxx.py`, via `git mv`) — `main` already claimed `0131_`, and a
   numeric collision produces no git conflict, so it passes through silently.
2. **Two lines inside the file**: `down_revision = "<main's new head>"`, and
   the matching `Revises: <same id>` in the docstring — the docstring line is
   easy to miss since nothing points at it.
3. **`airflow-core/src/airflow/utils/db.py`'s `_REVISION_HEADS_MAP`** — the
   entry for that Airflow version must point at *your* revision (you are the
   new head). Git does flag a conflict here.
4. **`airflow-core/docs/migrations-ref.rst`'s table** — your row's
   `Revises ID` must point at main's new revision while keeping the `(head)`
   marker, **and** main's newly added row must be re-added — a three-way
   merge keeps only one side's row, not both. Git does flag a conflict here.

Confirm the chain is actually linked (more reliable than eyeballing):

```bash
cd airflow-core/src/airflow/migrations/versions
grep -H -E '^(revision|down_revision) = ' 01[23]*.py
```

`revision`/`down_revision` should chain head-to-tail with exactly one head.
Verify site 4 with `prek run --from-ref main --stage pre-commit`'s
`Update migration ref doc` hook (it regenerates `migrations-ref.rst`; a pass
confirms the table is right). Verify sites 1–3 with
`prek run migration-round-trip --hook-stage manual --all-files`.

### Reviewing: a single head on the PR head is not enough, check the latest `main`

"Alembic has a single head on the PR head" does not hold while the review is
open: `main` can merge another migration whose `down_revision` is the same
revision as the PR's migration, and the author gets two heads on the next merge
of `main`. A run on the old head cannot show it.

How to apply: before publishing, re-check the PR head. If it changed, or the PR
is behind `main`, list the last few files in
`airflow-core/src/airflow/migrations/versions/` on the latest `main` and compare
their `down_revision` with the PR's migration. If one matches, ask the author to
renumber the file, point `down_revision` at the one on `main`, and regenerate
`docs/migrations-ref.rst`. When the revision id stays the same, the version map
in `utils/db.py` does not need a change.

Evidence strength: one case only (apache/airflow #77667). The two heads were
confirmed by reading the two files' `down_revision`; alembic was not run on the
new head, and "`utils/db.py` needs no change" is a reading of the code, not a
verified renumber.

### A migration touching a parent table needs `disable_sqlite_fkeys` around the whole body

A new migration that uses `op.batch_alter_table()` on a **parent table** (one
a child table declares `ON DELETE CASCADE` against — `dag` is the most common)
must wrap the **entire body** of both `upgrade()` and `downgrade()` in
`disable_sqlite_fkeys(op)`:

```python
from airflow.migrations.utils import disable_sqlite_fkeys


def downgrade():
    with disable_sqlite_fkeys(op):
        with op.batch_alter_table("dag", schema=None) as batch_op:
            batch_op.drop_column("...")
```

**Why**: SQLite has no real `DROP COLUMN`; alembic's batch mode rebuilds the
table (create temp → insert-select → drop → rename). During that rebuild the
FK is still enforced, so `DROP TABLE dag` raises `IntegrityError: FOREIGN KEY
constraint failed`. Worse, `PRAGMA foreign_keys` only takes effect while the
connection is in autocommit mode — the batch rebuild's internal `INSERT`
takes the connection out of autocommit, so a `disable_sqlite_fkeys` call
placed **after** that point is a silent no-op. The convention is therefore
stricter than the underlying rule: always wrap the outermost scope, never
narrow it down. Wrap `upgrade()` too even if it's "just" an `add_column` —
at write time it's hard to predict whether a given `batch_alter_table` will
trigger a rebuild.

**How to apply**:

1. Copy the shape from an existing migration in the same repo that already
   does this correctly rather than inventing a new pattern.
2. **Local `prek run --stage pre-commit` does not catch this** — the
   round-trip hook is registered under `stages: [manual]`. Verify locally
   with `prek run migration-round-trip --hook-stage manual --all-files`
   (runs through Breeze, takes minutes; first run may build the image).
3. The corresponding CI job is `Migration round-trip check`, which only
   triggers when the diff touches
   `airflow-core/src/airflow/migrations/`.
4. Authoritative doc: `contributing-docs/26_migration_round_trip_check.rst`.

---

## Case studies backing strict-review recurring patterns

Concrete Airflow incidents behind two of `strict-review`'s recurring must-fix
patterns. Read when applying those patterns to an Airflow diff and a worked
example helps.

### Commit body is a contract — the `RollupMapper` case

A trigger-policy commit claimed _"pre-existing serialized Dags default to
`WAIT_FOR_ALL` on deserialize"_ but `RollupMapper.deserialize` used
`data["wait_policy"]` with no `.get()` fallback — any cache-resident payload would
`KeyError`. Fix was to align prose with code (rewrite the commit body), not the
reverse. Pre-release status does **not** downgrade this: wire-format mutations are
acceptable pre-release, but the commit body's promise about behaviour must still
align with the diff.

### Commit body is a contract — the `SharedStreamManager` case

`airflow.triggers.shared_stream.SharedStreamManager`'s module docstring and
`event-scheduling.rst` both promised an at-most-one-in-flight guarantee in
ack mode — "the producer waits for acks before yielding the next event." The
actual code does not implement this: `_poll` is a plain `async for` over
`open_shared_stream`, and nothing awaits an outstanding ack between
iterations. The real backpressure comes entirely from the **subscriber
queue's bound** — a full queue force-fails that subscriber with `QueueFull`,
which is a different mechanism than the documented one and a different
failure mode for callers who design around the doc's promise (e.g. an
SQS/Kafka producer built assuming at-most-one-in-flight). A green test suite
does not catch this class of defect, because it's a mismatch between the
documented contract and the code, not a logic bug — treat any "producer
waits for acks" / "does not yield until all subscribers ack" phrasing in
ack-mode shared-stream docs or docstrings as a claim to verify against the
actual `_poll` implementation, and require the wording rewritten to describe
queue-bounded backpressure (full queue force-fails the subscriber) rather
than producer-side awaiting.

### Underscore-private exception promotion — the `_AckTimeout` case

`_AckTimeout`, `_PollTerminated`, `_SubscriberOverflow` were all private, but test
files imported `_AckTimeout` to write `isinstance(sentinel.exc, _AckTimeout)` —
its `isinstance` result drove consumer behaviour, making it de-facto public API.
Fix: rename only `_AckTimeout` → `AckTimeout` (add to `__all__`); the siblings that
consumers never branch on by type stay underscore-private. Selective promotion is
the discipline; do not broadcast the whole hierarchy.

### Tests must feed production-path inputs, not pre-aligned ones — the partition-backfill tz case

In apache/airflow's AIP-76 partitioned backfill, the production paths that feed
`from_date`/`to_date` into the timetable — CLI `--from-date/--to-date` via `parsedate`,
API `from_date/to_date` via `coerce_datetime` — always attach the core `default_timezone`
(UTC in standard deployments), never the Dag's timetable timezone. A test asserting
tz-boundary behavior (cross-timezone daily backfill not dropping the first day, sub-day
window not widening) must feed the bound in that same production shape — a
UTC-midnight-aware datetime (e.g. `pendulum.datetime(2026,2,15,tz="UTC")`) — not a bound
pre-aligned to the timetable's own timezone (e.g. `pendulum.datetime(2026,2,15,tz="Asia/Taipei")`),
which bypasses the internal wall-clock rebase and can pass while hiding a real gap.
Case study: PR #68718's `test_create_backfill_partitioned_non_utc_boundary` fed a
pre-aligned Taipei bound, baseline ran green, but a UTC-hosted Taipei `0 0 * * *` Dag
was silently dropping its first partition day — 9 runs instead of 10 — caught only
because reviewer phanikumv flagged it. When a diff touches partition/backfill
tz-boundary tests specifically, ask "what does the production path actually feed?"
and check the test input matches that shape.
For shipped config and constants (`dag.params`, module lists), see
[`python-aware`'s "Test the shipped config, not a copy of it"](https://github.com/Lee-W/maigo/blob/main/skills/python-aware/references/test-conventions.md#test-the-shipped-config-not-a-copy-of-it).

### `skip_locked` short fetch is not "backlog drained" — the edge-flag reset case

Scope gate: applies when a diff touches code that fetches with `skip_locked` /
`with_row_locks` and infers "everything handled" from the fetched row count. It is the
sibling of 10.17 (same HA, row-locked family).

Under `skip_locked`, getting fewer rows than `limit` — or none — does not mean the backlog is
empty: under HA, replica A can lock 500 rows and replica B get only 100, or replicas A and C
can lock everything and B's fetch comes back empty. If B resets an edge-triggered flag on
that short or empty fetch, the next tick repeats the warning and audit row for the same
episode (apache/airflow #71072 review, two rounds: short fetch first, then empty fetch).

- Reset the flag only when an **unlocked** count is `<= cap`; that includes the empty-fetch
  path, which is not exempt.
- A short or empty fetch while the flag is True still has to run the count; while the flag is
  False it may skip the count.
- SQLite doesn't lock rows, so an HA test can't rely on real locks: mock the module's
  `with_row_locks` with a side effect that makes the query apply `.limit(1)` to simulate a
  short fetch and `.limit(0)` to simulate an empty one while the backlog is still above the
  cap.

### A new required field on an API response model: every `airflowctl` construction site needs it

Scope gate: applies when a diff in `airflow-core` adds a **required** field to an API response model that
`airflow-ctl/src/airflowctl/api/datamodels/generated.py` mirrors (for example `DAGResponse`, and
`DAGDetailsResponse`, which subclasses it). This is a case study, not a numbered check.

The generated `airflow-ctl` model makes the field required too, so every place in `airflow-ctl` that constructs
those models must pass it. Otherwise `mypy-airflow-ctl` reports `call-arg: Missing named argument` and pytest fails
with a pydantic `ValidationError: Field required`. One PR fixed some tests and missed two construction sites that
other PRs had added to `main` after the field first appeared, so a grep at writing time could not find them; they
arrived on rebase and CI failed on the old head.

How to apply: after adding the field and after every rebase, parse the `airflow-ctl` Python files (from
`git ls-files`, excluding `generated.py`) with `ast`, list each `DAGResponse(` and `DAGDetailsResponse(` call as
file:line, class and "passes the new field?", and require all True. Also look for `**kwargs` passed into the
constructor. A symbol grep alone is not enough, because the sites that fail are the ones added to `main` recently.
Run the check locally with `prek run mypy-airflow-ctl --files <each file listed>`; the uv in the worktree venv must
satisfy the project's `required-version` or the hook aborts before mypy runs, and `no files to check` is not a pass.
