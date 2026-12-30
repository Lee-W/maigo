# Strict Review — Review Judgment Principles (Extended)

Loaded on demand by `skills/strict-review/SKILL.md` — **thirty-one principles for when
NOT to flag, how to calibrate response size to comment weight, and how to verify
a claim before escalating or reverting it**.
Read this file when you are deciding whether a finding is a real must-fix or a
false positive, and when choosing how much change a comment warrants.

---

## 1. Verify repo config before flagging a textbook / PEP rule

Do not open a must-fix based on a PEP or textbook rule alone. First confirm both:

(a) the linter / type-checker config (`pyproject.toml [tool.mypy]` / `[tool.ruff]` /
`setup.cfg`) actually enforces the rule — many "PEP-required" behaviours are off by
default (e.g. mypy `implicit_reexport`);

(b) grep the file and its siblings — if unchanged code already violates the rule without
anyone flagging it, the rule is not enforced in this repo.

Both conditions must hold before upgrading to must-fix.

Rules that are both listed in the ruff config (RUF / B series) and run in CI
can be flagged without per-PR manual grep — the tooling already enforces them
and the developer's editor will have caught them.

---

## 2. Do not escalate a coverage gap to a correctness bug

"This case has no test" must not be promoted to "this is a correctness bug"
until you have verified from the actual code that:

- the case is **reachable** in production, and
- it is **not by design** (no deliberate guard, no documented out-of-scope decision).

Read the caller / class hierarchy before stating the finding. If the case is
unreachable or by design, the observation is at most a docstring nit, not a bug.

Be prepared to **fully retract** the finding if the code proves you wrong — do not
repackage the same claim under a different framing to save face.

**Removing a defensive guard is not automatically must-fix.** Before escalating
"a guard was removed" to must-fix / BLOCKED, also weigh **blast radius**, not
just reachability. A guard often only ever protected an out-of-contract input;
if no in-tree caller and no in-contract default can reach the bad path, removing
it changes nothing observable. Blast radius matters too — a recoverable
log-view 500 for a contract-violating third-party plugin is not the same class
as data corruption or a security hole. Check the default return value,
enumerate in-tree callers/implementations, and read the type contract before
blocking; if only a contract-violating input reaches it and the failure is
recoverable, downgrade to nit/observation.

---

## 3. Do not adopt a reviewer's regression framing uncritically

When a reviewer says a change is a regression and proposes a revert, that is a
**claim**, not a specification. Before agreeing to revert:

1. Verify whether the change in question is an intentional fix (not a careless
   break).
2. Verify whether the reviewer's premise still holds against HEAD — the branch
   may have moved since the comment was written.

If the change is intentional and the premise is stale, the correct response is
usually **reply-only** (explain why it is correct), not a code change. Reverting
a valid fix to close a thread is worse than leaving the thread open.

---

## 4. Proportionality: match response size to comment weight

A `COMMENTED` (non-blocking) suggestion ("using X would be simpler") does not
justify a cross-file or cross-hierarchy refactor. Ask: "what is the minimum
proportionate response?"

Steps:

1. Is the comment blocking (REQUEST_CHANGES / BLOCKED) or advisory (COMMENTED /
   nit)?
2. What is the smallest change that genuinely addresses the concern?
3. Do that change — no more.

If the larger refactor is genuinely worth doing, cut it into a separate follow-up
PR or issue and reference it in the reply. Do not fold it into the current PR to
look thorough.

The comment's own scale words are part of the ask, not a hedge. When a
reviewer writes "a short note", "a quick comment", "just mention", or
similar, that phrasing is an acceptance criterion, not idle politeness —
producing something far larger reads as not having listened, not as added
value.

How to apply: translate a scale word into a **measurable** basis instead of
"write something concise" — the character count of an existing, adjacent
bullet/entry in the same section is a much more useful target than a vague
adjective. When reviewing the result, use the same yardstick: compare the
new content's length against neighboring existing entries, not against how
smooth the new prose reads on its own. Concrete reference: in one review
round, a reviewer's comment asked for "a short note" to be added to a docs
file; the first draft came back several times longer than the neighboring
bullets in the same section — closer to a subsection than a list item.
Measuring against those bullets' character counts caught the mismatch, and
trimming it down to the same order of magnitude lost none of the
informational content.

---

## 5. Do not flag squash-before-merge history issues

If the repository merges via squash-and-merge (as many open-source projects do),
the pre-merge commit history has no bearing on what lands. Do not flag:

- "messy history"
- "fixup commits"
- "squash before merging"
- commit count

These are pre-merge artefacts that vanish on merge.

**Still flag as must-fix**:

- Commit messages that contain content violations (e.g. a forbidden
  `Co-Authored-By: <agent>` line, or a body that misstates the scope of the
  change) — these are content problems, not history shape problems.
  Exception: when reviewing someone else's apache/airflow PR, an agent
  `Co-Authored-By` trailer is a non-blocking reminder, not a must-fix; see
  [`airflow-aware/references/review-checks.md`](https://github.com/Lee-W/maigo/blob/main/skills/airflow-aware/references/review-checks.md)
  §10.41.

---

## 6. Prove a security/authz guard is load-bearing by removing it

When pushing back on a reviewer's "this code path isn't hit / this is dead
code" comment about a security or authorization guard, prove the guard is
load-bearing empirically — temporarily delete it, run the relevant security
test, confirm the result flips (e.g. `403` → `200`), then restore the guard.

A static argument ("removing this makes an empty-list check vacuously true,
so it's a bypass") is persuasive but not as convincing as demonstrating it.
The reply should carry "verified: removing it flips
`test_unauthorized_returns_403` to 200" instead of a chain of asserted
call-graph behavior.

How to apply: edit out the guard, run the authz/security test, observe the
flip, then restore the guard (e.g. `git checkout HEAD -- <file>`). This
extends the "verify empirically" instinct from DB/library WHY-claims to
authorization defenses specifically — and it's also how to avoid adopting a
reviewer's framing unchecked (see §3 above): demonstrate, don't just argue.

---

## 7. Ground scope claims ("N other similar issues exist") in the actual checker

Before claiming "there are N other similar issues" in a fix or PR summary,
run the actual checker (linter, type-checker, custom hook) and quote its
output. Never extrapolate a countable scope claim from a raw `grep` pattern.

A `grep` for a superficial pattern (e.g. a config key name) can massively
over- or under-count real violations if the actual checker has narrower
semantics (e.g. it only walks a specific AST node type, or only applies
under a specific decorator). The actual tool defines what counts as a
violation — a grep pattern is only a hint.

How to apply:

- If a checker exists for the issue → run it and quote its output verbatim.
- If no checker exists → state explicitly "based on grep, may include false
  positives" rather than presenting the count as authoritative.
- Applies to `/maigo:quick` summaries, `/maigo:review` findings, and PR
  descriptions — anywhere a countable scope claim is made.

---

## 8. A "minimize changes" instruction never licenses keeping a disproven fact

When something has been empirically verified (e.g. via checking release tags
that a symbol was introduced in a specific version, absent from every prior
release), a later "don't change existing content too much" instruction — or
even the user's own earlier assertion to the contrary — does not justify
preserving the wrong wording.

Minimal-diff discipline and deference to the user's framing are about *style
and scope*, not *truth*. Burying an established fact to shrink a diff, or to
match a stated preference, just forces a re-correction later and erodes
trust in the verification step.

How to apply: when a minimize-changes constraint collides with something
already verified to be wrong, change exactly the incorrect token and nothing
else, and add one line explaining why that single change is non-negotiable.
Don't silently conform to someone's framing when the evidence contradicts
it — surface the conflict instead of hiding it inside a "kept it minimal"
diff.

---

## 9. Prefer conforming new code to an existing checker over extending the checker

When new code makes an existing AST-based lint/sync checker blind to a
field/attribute it used to detect, the default fix is to change the **new
code** to match the checker's existing detection convention (e.g. add a type
annotation the checker's AST walk already looks for), not to extend the
checker's detection logic with a new fallback path.

Reasoning: changing checker logic has cross-cutting side effects (it affects
every other class going through the same rule), while conforming the new
code is a local, predictable change.

Case study: apache/airflow's `check_partition_mapper_defaults_in_sync.py`
walks class-body `AnnAssign` nodes to compare mapper fields between core and
SDK. When `FixedKeyMapper` was rewritten with a manual `__init__`, the
checker stopped detecting its `downstream_key` field. The fix was to add a
`downstream_key: str` class-body annotation to `FixedKeyMapper` (mirroring
how `PartitionMapper.max_downstream_keys: int | None = None` is already
declared) rather than teaching the checker's `extract_class_field_names` to
also parse `__init__` parameters as a fallback — the annotation-only fix let
a prek-hook workaround be fully reverted.

---

## 10. Verify installed-package evidence against the commit actually under test

Before citing "the source code of an installed package" as evidence for a
mechanism claim, confirm that installation matches the **lockfile and
runtime environment of the commit actually being verified** — not just
whatever's in the host's `.venv`.

Two traps:

1. The host `.venv` may have been synced against a different branch's
   lockfile entirely.
2. The same lockfile can resolve different package versions per Python
   version (marker-based resolution — e.g. apache/airflow's `uv.lock`
   resolves sphinx 8.1.3 for py3.10 but 9.1.0 for py3.12).

Checklist:

- (a) `git rev-parse HEAD` + `git status` to confirm the working tree is the
  commit under test.
- (b) Read dependency versions via `git show <commit>:<lockfile>` (a
  commit-object read, immune to what's currently checked out) rather than
  trusting the live filesystem.
- (c) Before citing external package source, confirm the actual resolved
  version for the runtime environment in play (including the Python-version
  marker) — if it doesn't match, go pull the correct version from PyPI/GitHub
  tags rather than reading the host `.venv`'s copy.

Case study: while investigating a PR #69445 docs-build warning, the first
pass cited Sphinx fallback code read from the host `.venv` (sphinx 9.1.0,
sphinx-argparse still at main's lockfile version 0.5.2), but the actual
reproduction ran under breeze `--python 3.10` against the PR's own lockfile
(sphinx 8.1.3) — the conclusion happened to still hold, but the evidence
chain had a hole that only got caught by someone asking "are you sure you're
on the right commit?".

---

## 11. Judge only the current/latest diff state — history is irrelevant to the verdict

Evaluate the current state of the diff on its own merits. Commit history, how
many rounds it took, "this commit addresses round-2 feedback", "prior
reviewers already covered X", and the back-and-forth in resolved threads are
all irrelevant to the verdict — the reviewer judges what will merge (the
final state), not how it got there.

Drop "prior review already addressed", commit-history nits ("messy commits,
suggest squashing"), and resolved-thread recaps from review output. Read the
current diff as if seeing it for the first time. When replying to a single
review comment, address the current code state, not the historical thread
discussion.

---

## 12. Don't silently overwrite a prior round's verdict on re-review — surface the conflict

When re-reviewing a PR that already has a review record from a prior round,
and this round's verdict **conflicts** with it (especially when this round is
*stricter*, e.g. prior round was NEEDS_CHANGES and this round wants to
escalate to BLOCKED), do not silently adopt the new verdict and overwrite the
old one.

A stricter new verdict must earn it with **evidence that can discriminate
between the two hypotheses** — if the new evidence is equally consistent with
the prior round's conclusion (e.g. a mutation test that can't distinguish
"code bug" from "test environment limitation"), it isn't strong enough to
overturn the prior finding. Surface the disagreement to the user: state both
rounds' verdicts and their respective evidence, and let the user pick which
stands. Record the dissenting round as an annotation, not as the final call.

### A verdict that turns on how a contract is read goes to the user

When the verdict depends on how a contract or document is read (a security model, a stability
promise, the scope of a public API) and each reading is supported by the text, do not pick one.
This changes the verdict, so ask at the time with the question tool, even if one reading looks like
a sensible default, and carry on with the work that does not depend on the answer.

- First settle the behaviour difference by running it, so that only the reading is in dispute.
- Each option states the reading, the passage it rests on, and the verdict and send form it leads to.
- Record the chosen reading and date in the local report and keep the other one there with its basis.
  The draft follows only the chosen reading.

Case: apache/airflow #78361 (masking by key name only), a single occurrence.

---

## 13. Verify a cited convention belongs to the same architectural layer

Before justifying a design choice by appeal to "the codebase's convention",
confirm the convention comes from the **same architectural layer** as the
decision being made. A convention from one layer (e.g. task-execution-layer
retry/reschedule semantics) is not automatically a precedent for a different
layer's mechanism (e.g. a scheduler- or triggerer-side design question) — a
plausible-sounding convention cited from the wrong layer produces confident
but wrong design reasoning.

How to apply: before accepting "the codebase does X elsewhere, so this should
too", name the layer the decision actually lives in and check that the cited
precedent comes from that same layer (or the same module/component) — not
just anywhere in the codebase that happens to look similar.

---

## 14. Calibrate naming-nit persistence by symbol visibility

For naming nits that are matters of taste (not the action-verb convention below) and for public-API naming drift, the bar for "must rename" scales with a symbol's visibility:

- **Private / narrowly-scoped names** (single-underscore prefix, narrow call
  sites within one class): high bar to insist on a rename. Offer one round of
  suggestion, then drop it if the author pushes back — repeating the same nit
  after pushback reads as noise, not diligence.
- **Public API** (exported symbols, user-facing kwargs, sibling-class parity):
  worth pushing on — naming drift there is a real, lasting cost to every
  caller.

**Exception — repo-documented naming conventions**: the visibility-based
scale-down above assumes the nit is a matter of taste. When it instead
enforces a convention the repo's own contributor doc states explicitly (e.g.
Apache Airflow's `AGENTS.md` requiring an action-verb prefix on every
function/method name), don't drop it after one round just because the name
is private — the convention's own counter-examples are frequently private
helpers (`_serialize_keys`), so "it's private" carries no exculpatory weight
here. Keep raising it each round until the diff's new/changed `def`s comply —
but its severity stays **nit** (Suggestion): it never drives REQUEST_CHANGES
or a must-fix on its own.

The same severity applies to a "this new branch has no test that would go
red" finding (missing mutation coverage, an untested `except` branch): list
it as a nit, repeat it if it stays unaddressed, and don't let it alone decide
the verdict (apache/airflow #76002). Before raising any must-fix, compare
against `main`: if the behaviour was already the same before the PR, it is
outside this PR's scope.

When the author proposes an alternative naming/design, evaluate it on its
merits and switch to it plainly if it's better than the original suggestion
— don't restate the original just to defend having said it first.

**Exception — the name is fixed by a base class or sibling provider**: before
suggesting a rename, find the base-class call sites. If the base invokes the
method by that name (a hook the framework calls, an abstract property) or
sibling providers use the same shape (S3/GCS-style `except BaseException`),
the name is a contract and the action-verb rule above does not apply. In
apache/airflow #68625 a reviewer suggested renaming `shared_stream_key`; the
author pointed out it is the method `BaseEventTrigger` exposes and the
triggerer calls — the reviewer conceded it was a bad suggestion. #73374's
abstract property and its sibling-matching `except BaseException` are the
same shape.

---

## 15. Verify a hard-limit claim before asserting "impossible" or "breaking"

Don't state a hard limit ("X is impossible", "that would be a breaking
change") unless it has actually been verified. Inflating "not worth it /
shouldn't" into "can't / definitely breaking" misroutes the decision — it
forecloses an option that may genuinely be on the table.

How to apply before asserting infeasibility or breakage:

- *Breaking?* Check whether the symbol/signature is actually released (check
  release tags, not assumption). Unreleased → not breaking, free to change.
- *Impossible?* Check whether the tool/language genuinely can't do it, rather
  than assuming from a first attempt.

Frame advice as "feasible but not worth it" (with the trade-off stated)
rather than "impossible", unless the hard limit has actually been proven.

---

## 16. A reviewer's "strict / validate / enforce" wording may not match the underlying schema

When a reviewer asks for "strict" validation or rejection of some input,
verify the underlying data model / schema **before** implementing the literal
interpretation. Reviewers themselves often don't check the schema before
suggesting a fix, and a literal implementation can silently break a
legitimate use case the reviewer didn't have in mind.

How to apply: before implementing a reviewer's "strict / reject / validate /
enforce X" request, check (1) the underlying column type / data model, (2)
how sibling commands/endpoints handle the same input, (3) whether the
proposed strictness conflicts with any first-class use case. If it does, the
right fix is usually elsewhere (e.g. a different bug in how a boundary value
gets computed), not tightening validation on the wrong field.

---

## 17. Don't demand a wrapper validate semantics that belong to what it wraps

When reviewing code that thinly wraps a third-party client/library (e.g. a
provider hook wrapping an SDK), don't demand it re-validate constraints that
are the wrapped library's own responsibility (a required subdomain format, a
host-naming quirk, a valid-combination-of-options rule). The wrapper should
validate structural inputs it itself needs to not crash and any
platform-side contract it owns — not second-guess what the wrapped library
already validates.

Related: don't flag an eager-to-lazy initialization refactor (e.g. moving
connection setup from `__init__` into a `cached_property` / first-use path)
as a breaking change unless there's a concrete signal a real consumer depends
on eager validation (a test asserting `__init__` raises, a caller that
validates something before any method call). Instantiation is almost always
immediately followed by a method call, so the timing difference is normally
unobservable — treat it as a refactor, not a behavior break.

---

## 18. Rank competing designs by the actual cadence of their cost path, not by feel

When comparing two designs and one has a "cheap-looking" one-time cost (e.g.
a migration, a low-frequency endpoint change) while the other has a cost
embedded in a hot/frequently-executed path (e.g. a per-poll query, a
per-request join), verify the actual **trigger frequency** of that path in
the code (loop interval, heartbeat cadence, reparse interval) before ranking
— don't rank from a general sense of which change "feels" bigger. A once-a-
second polling loop's added join cost is a permanent tax; a one-time schema
migration is not the same currency, even if its diff looks scarier.

Also verify assumed costs before ranking on them — e.g. "information would be
lost" may not hold once the actual source of truth is identified (it may live
somewhere the design already reads from).

---

## 19. Verify a mechanism claim empirically before publishing the explanation

When explaining *why* something works or breaks — especially transaction
semantics, constraint enforcement, or other library-internal behavior — write
a small isolated repro and verify empirically before stating the cause.
Don't reason from documentation/spec quotes alone, and don't restate a claim
under pushback without re-testing it. A broad mechanism claim ("X is a no-op
inside a transaction, so Y always defeats it") can be wrong for a subset of
cases (e.g. pure DDL vs DML) that only a real test distinguishes.

How to apply: before writing a "why this works/breaks" explanation that
hinges on transaction state, autocommit semantics, ORM internals, or similar
library-internal behavior, run a small script that toggles each variable
separately and compare the reported state against the actual observed side
effect — they can disagree.

---

## 20. Trace the introducing commit before reverting a shared signature

When a type/lint error points at a use site referencing a **recently-changed
shared signature**, do not assume the signature change itself was wrong and
revert it. Read the commit that changed the signature first (`git log -L` /
`git show`) — the error usually means an **incomplete rollout** of an
intentional change: some call sites/implementations were updated to the new
contract, others were missed.

How to apply: (1) trace the introducing commit to learn the intended
contract, (2) identify which siblings already conform and which lag, (3)
align the laggards rather than reverting the signature. Then re-check every
consumer, not just the one where the error first surfaced — changing a
shared signature back can simply relocate the error to a different file.

---

## 21. Trace the reconciliation/self-heal loop fully before characterizing a bug's severity

Finding a real inconsistency (a hash mismatch, a stale cache entry, a diff
between two derived states) is not the same as knowing its *duration*. Don't
stop the analysis at "these two values disagree" — trace what consumes that
disagreement next: is there a reconciliation loop, a periodic cleanup job, a
retry, or some other mechanism that notices and resolves it? A bug that
self-heals within one cleanup cycle is a materially different severity than
one that repeats forever, and asserting the wrong one either overstates a
minor gap into a blocking issue or (worse) understates a genuinely unbounded
problem.

Real case: reviewing a trigger-kwargs decoding fix, a reviewer found that a
sibling encode/hash path had the same blind spot as the bug just fixed, and
characterized it as "every single Dag parse re-triggers this" — sound alarming,
implying perpetual churn. Tracing the full path (the add/remove diff logic,
then the periodic unreferenced-row cleanup job it feeds into) showed the
mismatch actually self-corrects within one cleanup interval (a bounded ~60s
window, config-dependent) after the first parse that notices it — a real but
one-time, bounded correctness gap, not a perpetual one. The verdict (must-fix)
still held, but the severity framing the user was given was wrong until this
was traced through, and it took the user directly questioning "is this really
still broken?" to trigger tracing it properly.

How to apply: when a finding's severity claim rests on "this keeps happening"
or "this is permanently broken," find and read the actual consumer/cleanup
loop for the inconsistency (a scheduler timer, a retry policy, a garbage
collector, a reconciliation pass) before writing the severity language.
State the actual bound (one-time vs. periodic vs. unbounded, and on what
cadence) rather than defaulting to the scarier-sounding framing.

---

## 22. Whitelist only closed sets — open sets belong to convention + review

Before proposing or approving automated validation (a test, a schema check,
a lint rule) that guards some "set of allowed values," classify the axis
first:

- **Closed, small set** (few values, a new one is a rare and deliberate
  decision) → worth whitelisting. Requiring a constant to be edited before a
  new value is accepted is exactly the friction you want as a gate.
- **Open set** (every new use case naturally introduces a new value) → do
  **not** whitelist. The list will rot, and every legitimate addition now
  costs an extra edit somewhere with no corresponding protection gained.
  Govern this with a convention doc + code review instead.

Concrete reference: in one review round, a reviewer drew exactly this
distinction within a single classification scheme — one axis (few possible
values, a new one is a rare and deliberate decision) was worth a whitelist
test enforcing "exactly one value from this axis per item"; a sibling axis
in the *same* scheme (every new integration/use-case naturally adds a value)
was explicitly called out as the wrong place for a whitelist, because it
would rot and add friction to every future addition. Same taxonomy, two
axes, opposite answers — from the same reviewer comment.

How to apply: when reviewing (or proposing) "add a test/schema to reject
invalid values" for some classification axis, ask "does this set grow with
usage?" If yes, push the rule into a convention document rather than code
constants. If no, whitelist it, and note in the doc that adding a new value
is a deliberate decision. Different axes within the same taxonomy can land
on opposite answers — don't assume every axis in a related group gets the
same treatment (e.g. one axis of a tagging scheme can be closed while a
sibling axis is open-ended, and mixing the two rules into a single blanket
policy produces the wrong call for one of them).

---

## 23. Don't trust review-thread `isResolved` in either direction — read the thread, then verify against code

`isResolved` on a GitHub review thread is a weak signal **both ways**. It
cannot be treated as evidence that a comment was addressed, and it cannot be
treated as evidence that it wasn't:

- An author can resolve their own thread with no code change and no comment
  — resolved-count going up doesn't mean anything got fixed.
- Code can be fixed without anyone clicking "resolve" — an open thread can
  already be moot.

The only reliable method: pull the thread's actual content (GraphQL, since
REST lacks `isResolved`), read what the commenter asked for, then check the
current code to see whether it was actually done. The resolved/unresolved
count only decides which threads to look at first — it is never the
conclusion.

**Case studies** (apache/airflow):

*Resolved but with nothing behind it*

- **PR #69757** — `resolved=38 / unresolved=2` looked healthy, but a reviewer
  pointed out directly in the thread that the resolution was a no-op:
  nothing had changed, and no justification had been given for leaving the
  code as-is. At least one of those 38 "resolved" threads was an empty
  self-resolve. An earlier pass had read "40/40 resolved" as a positive
  signal and been misled by it.
- **PR #58543** — all 14 threads were self-resolved by the PR's own author;
  the two people who had raised the objections (one against the state model,
  one against an `isinstance` special-case) never came back to confirm. One
  of them had been reviewing an accidentally-reverted stale version at the
  time.

*Unresolved but already fixed*

- **PR #68778** — `scheduler_job_runner.py` gained a design-intent comment
  and a docstring that adopted the commenter's suggested wording verbatim,
  but both threads still showed `isResolved:false`.
- **PR #71074** — new commits addressed a savepoint-rollback comment and a
  "re-point instead of deleting log rows" comment; checking the code
  confirmed both were actually handled, yet the threads stayed open.
- **PR #70302** — all three commenters had replied "Fixed" and the diff
  matched what they asked for, but GitHub still showed every thread
  unresolved.

How to apply:

- When giving feedback to an author, separate **technically addressed** from
  **not replied to / not resolved on GitHub**. The second is a process gap,
  not a technical one, but a maintainer scanning open threads still sees it
  as "an open objection" and it can block a merge decision regardless.
- Never write "N/N resolved, so no outstanding concerns" in a review report
  — that sentence was wrong on PR #69757.
- Symmetrically, don't assume an open thread means unfixed — check the code
  first.

---

## §24. Relocate a cited line by content before applying it

A `file:line` cited by a reviewer (external or Soyo) is a **lead, not a
coordinate**. Before applying any must-fix, confirm by **content** — print
the actual lines or grep the cited string — that the target really is what
the citation describes.

Two failure modes compound each other:

- **Multiple structurally identical blocks in the same file**: sibling
  entries with byte-identical field names (multiple entries in one config,
  multiple rows of the same table, the same key across several providers).
  The reviewer read content but recorded a line number; the two don't carry
  which block they came from.
- **Your own edits since the review shifted the line numbers**: the reviewer
  reviewed after your last edit, but the cited line may have been counted
  against a prior layout, or counted against a neighboring block by mistake.

The danger is that applying the citation literally produces **no error
signal** — the line hit is syntactically valid and semantically plausible,
tests stay green, and the diff looks completely normal.

A third failure mode, harder to catch than the first two: **when the same
file goes through several consecutive work items, line numbers shift after
every commit.** The most common failure here isn't a wrong judgment — it's a
*correct* judgment pointing at *stale coordinates*: the conclusion holds but
the location it names no longer exists, or now names something else, and the
reasoning itself has nothing wrong with it. That's exactly what makes it hard
to notice on your own. Rule of thumb: any time a deliverable will pass
through multiple rounds of edits, or a cited line number wasn't produced by
a command you ran this minute, treat it as already stale.

How to apply:

- When turning a must-fix into an instruction (for yourself or a delegate),
  locate the target by content first, then write the instruction with a
  **content criterion, not a line number** ("change `<old string>` to
  `<new string>`, in the X entry") and explicitly list neighboring
  structurally-identical blocks as no-touch zones.
- If the cited location falls inside a range the task has explicitly
  declared off-limits, treat that as a **citation error first** — don't
  touch the content before resolving the mismatch.
- If the line number turns out wrong, correct it back to the reviewer before
  re-submitting for re-review; otherwise the re-review will reuse the same
  wrong coordinates.
- When delegating across multiple rounds, say explicitly that line numbers
  are for locating the rough neighborhood only — use content — and attach a
  searchable string alongside any cited line.
- Before reporting or citing any `file:line`, re-run `grep -n` yourself that
  minute rather than trusting a number carried over from an earlier turn.
- When citing across files, cross-check with `wc -l` that the target file
  actually has that many lines — this immediately surfaces a wrong filename.

Case: across four commits touching the same file, a reviewer's citation read
`<file>:510-511`, but that file only had 493 lines — the real target was a
different file. The implementer's own reported line numbers were all
systematically off by 3 lines from where the content actually was.

---

## §25. A reviewer's style nit is a sample, not a list

Treat a style/markup/naming/quoting nit as "one spot the reviewer happened to
sample." A reviewer reads the diff hunk, not the whole file's distribution —
you have the entire file. Before fixing it, ask "what's this file's existing
convention for this," then sweep **every section your own change touches**
for that convention (grep for the convention's positive pattern, not the
literal token the reviewer named).

Case: a reviewer flagged a newly added description for a symbol missing
double-backtick wrapping. Checking the file's convention before fixing it
turned up a more obvious deviation in the same section — a value wrapped in
single quotes, the only place in the whole file written that way; every
other value of that kind used double backticks. Both were fixed together,
so the next round didn't have to re-raise the same class of issue.

---

## §26. Wording inside an unmerged PR: improving it beats internal consistency

The internal-consistency argument only holds for content that is **old,
already used across contexts, and already depended on externally**. While a
PR is unmerged, its wording is something this PR itself just introduced —
"it's already consistent within the PR" is a coincidence, not an existing
convention worth protecting. Change it directly, and sweep the PR's other
commits for the same wording while you're at it. Content already merged to
mainline, or wording stabilized and reused across multiple independent
already-merged PRs, is not covered by this rule.

**Anonymized on purpose — don't write branch names or commit hashes into
this case.** Case: an unmerged fork branch used the same anthropomorphizing
phrase describing a timeout in both a changelog entry and a commit message;
"the same commit already reused it" was floated as a reason to keep it, and
the user overruled that ("this PR just introduced it, didn't it?").

---

## §27. Re-review a rewritten claim: check the carried-over clause, not the one you rewrote

When a reviewer flags multiple false clauses in one sentence and you write a corrected
version, attention concentrates on what you rewrote. **The clause carried over verbatim
from the original is at least as likely to still be wrong** — it reads smoothly, so it
never triggers a fresh check.

Case: apache/airflow #72786 — a review flagged three inaccurate clauses in a metric's
description. The rewrite fixed two but reused a third verbatim ("emitted whether the
toolset stands alone or is a member of a failover group"), which was itself wrong — a
group member never emits that counter directly; the group only calls
`member.invoke()`. Only cross-checking the rewrite against the reviewer's original
three points caught it.

How to apply: split the flagged sentence into clauses, mark each "changed" /
"carried over" *before* submitting the rewrite, and re-verify every carried-over
clause against the source of truth (the actual code, not "does it read plausibly") —
the same standard applied to the newly-written half.

## §28. A reviewer's diagnosis being right doesn't make their proposed wording right

A reviewer who flags a sentence as wrong usually also supplies what they consider the
correct version. **The defect existing and the reviewer's replacement being fully
accurate are two different claims** — the reviewer read from a diff fragment, not
necessarily every shape the code can produce. Adopting the replacement verbatim can fix
one inaccuracy while introducing a second, harder to challenge later because it now
carries the reviewer's authority.

Case: apache/airflow #72786 — a reviewer correctly flagged a guide's blanket claim
("`unknown` is never the identity-resolution-failure bucket") as unqualified, and
proposed "for `served`/`failover`, `unknown` *is* that bucket." Rebuilding the fact
from source showed the bucket actually covers two distinct causes that a shared helper
collapses into the same sentinel, and one of those causes leaves the log with **no**
accompanying warning at all — the reviewer's replacement implied a warning would
always be present, which doesn't hold.

How to apply: verify the flagged defect and the proposed replacement **separately** —
the defect against the reviewer's own evidence, the replacement by rebuilding the fact
from source (a truth table crossing every failure shape against every affected object
surfaces what the reviewer's sentence missed). When the rebuilt version differs from
what the reviewer proposed, say so explicitly in the reply — name where it diverges and
why — rather than silently landing your own version.

## §29. A reviewer's stated success criterion outranks nit severity

A reviewer proposing a fix often states, in passing, what "done" looks like for it —
"builds a byte-identical dict," "same semantics," "no behaviour change." That sentence
is not color commentary; it is the acceptance criterion for that fix.

When a later finding shows that stated criterion was not actually met, **it is not a
nit** — regardless of whether whoever raises it labels it one, has verified the current
output is unaffected, or the practical impact is small. The grading axis is not "does
this break anything right now" but "did this satisfy what the reviewer explicitly asked
for" — on the next round the reviewer checks against their own stated bar, and the gap
resurfaces.

Case: apache/airflow #71477 — a reviewer asked to replace a per-file `git show` loop
with a single batched `git cat-file --batch` call, explicitly describing the goal as
building "a byte-identical dict." The replacement changed the membership test from a
falsy-content check to a key-existence check, so an empty file now produced an extra
`relative: ""` entry the original never had. An internal review labeled this a nit
because it had no visible effect on the final rendered output; it was elevated to
must-fix because the reviewer's own stated bar ("byte-identical") was not met,
independent of downstream effect.

The reverse holds too: where a reviewer states no explicit success criterion, a nit
raised by whoever reviews the fix really is just a nit, and can be left for judgment.

## §30. When a must-fix asks for a test, derive the expected value from the contract, not the current output

A must-fix that says "add a test asserting X" must state what X *should* be
by reading the docstring, user-facing docs, or changelog entry that
describes the contracted behavior — never by running the current code and
copying whatever it happens to output. Copying the current output turns a
possibly-wrong behavior into a permanently pinned "correct" one; the test
now defends the bug instead of catching it.

When the contract and the implementation disagree, that disagreement **is**
the finding — write it up as its own must-fix (fix the code, or fix the
docstring if the code's behavior turns out to be the intended one and the
docs are stale) rather than silently writing a test that encodes whichever
side you happened to read first.

Case: a must-fix asked for a test asserting "the value pushed to XComs
equals the seeded cumulative total." That pinned a behavior contradicting
the operator's own docstring, which promised "this attempt's own usage" —
the mismatch only surfaced because the next review round re-derived the
expected value from the docstring instead of trusting the prior round's
test.

How to apply: before writing (or asking for) a test's expected value, name
the source of truth first (docstring / doc page / changelog line, quoted)
and derive the assertion from it. If no such source exists, say so
explicitly and treat the expected value as undetermined rather than
inferring it from current behavior.

## §31. `gh pr checks`, `reviewDecision`, and a pasted compare range are all surface signals — verify each against the actual head SHA

Same family as §23 (`isResolved` isn't trustworthy in either direction):
three more GitHub surface signals that look authoritative but aren't, each
verified against the PR's actual head commit rather than trusted at face
value.

**`gh pr checks` can look like "no real CI ran" when it did.** On an
external-fork PR it can render as just 2 bot checks (`Mergeable`/`WIP`),
reading as if no CI ever executed — but a full CI run may have already
passed against the actual head commit. Before writing "CI never ran" /
"only author self-reported" into a review, get the true head SHA
(`gh pr view <n> --json headRefOid`) and cross-check the checks/statuses
reported against that exact commit, not just whatever `gh pr checks` prints
by default. Caught on apache/airflow#70096 (2026-07-23): the initial read
assumed no real CI ran; re-checking against the head SHA showed mypy plus
multiple `common.ai`-scoped provider test jobs had actually passed.

**`reviewDecision` does not track the head SHA.** apache/airflow does not
dismiss stale reviews, so a branch approved at one SHA and then force-pushed
(rebase, fixup, extra commits) still reports `APPROVED` for content the
reviewer never saw — force-pushing does **not** reset `reviewDecision`.
Before treating an approval as merge authorization, get both SHAs and diff
the paths the PR owns:

```bash
gh pr view <n> --json headRefOid --jq .headRefOid
gh api graphql -f query='...reviews(first:100){nodes{state url submittedAt author{login}}}...'
git diff --stat <approved-sha> <head-sha> -- <pr-paths>
```

The approval's own SHA isn't in `--json reviews`; find it in the review
body / the `#pullrequestreview-<id>` page, or infer it from `submittedAt`
against the push history. An empty diff means the approval still covers the
head; a non-empty one is unreviewed content to judge on its own merits
(docs-only cross-reference with a green docs build is usually fine to
carry forward; behavior changes are not). Caught on
apache/airflow#72156 (2026-09-19): `reviewDecision=APPROVED`, approval at
`8d68806`, head at `c47da8210f` — the delta inside `providers/common/ai/`
was a two-line `:ref:` the reviewer had never seen.

**A pasted `/changes/A..B` compare range is frequently merge/rebase noise,
not the author's real work.** Observed repeatedly (2026-07): #65618's range
spanned 104 commits `ahead_by` while the author changed 1 line; #62501's
range was 100% rebase-picked `main` files; #67637's range was a lone `Merge
branch 'main'` commit; #69575's range ended 27 commits before the current
head. Use `gh pr diff <n> --repo apache/airflow --name-only` for the true
file set the author touched relative to `main`, and
`git merge-base --is-ancestor <oldSHA> <newSHA>` — a `no` answer means the
branch was rebased/force-pushed, so GitHub's three-dot compare is showing
merge-base→head noise, not old-head→new-head content. `gh pr diff <n>`
(full, no range) is the source of truth for current state.

**A `gh pr checks` job marked `fail` may actually be cancelled, not
failed** — and a cancelled pytest job loses its failure detail permanently.
When one CI job goes red, Airflow's workflow cancels the other still-running
jobs; those also render as `fail` in `gh pr checks`, but their log ends in
`##[error]The operation was canceled.` A cancelled pytest job does **not**
print a short test summary — `airflow-core`'s parallel runner only leaves an
aggregate progress-bar number (`1 failed, 1979 passed, 9 skipped`), and the
actual failing test name is gone: grepping the full log for `FAILED` /
`::test` / `short test summary` is zero-hit no matter how much of it you
read.

**How to apply**, for the cancelled-job case specifically:

1. Split jobs by conclusion first:
   `gh run view <run-id> --json jobs -q '.jobs[] | select(.conclusion=="failure") | "\(.databaseId)\t\(.name)"'`,
   then check whether each job's log ends in `Process completed with exit
   code 1` (real failure) or `The operation was canceled` (collateral).
2. For a cancelled job, don't keep digging in that log — check the **same
   branch's previous run** instead
   (`gh run list --branch <branch> --limit 10 --json databaseId,headSha,conclusion,createdAt`);
   if it ran to completion, the real failure is visible there. (Confirmed
   case: a `Static checks` job's true failure, a `DagCard.test.tsx` TS1360
   error, was only recoverable from the prior run — the current run's job
   had been cancelled.)
3. If the previous run doesn't have it either, say plainly "the failing
   test name is not recoverable" rather than guessing one from the diff;
   re-triggering CI is the only reliable path.
4. CI logs carry heavy ANSI coloring — strip it to a file first
   (`sed 's/\x1b\[[0-9;]*m//g'`) before grepping, or color codes can split a
   pattern across lines and produce a false zero-hit.

Across all four: the common discipline is the same as §23 — a GitHub-surface
status field (a check list, a decision field, a compare range, a job
conclusion) answers a narrower question than it appears to, and the actual
head SHA / actual job log is the only thing that answers the real one.

## §32. Reviewing someone else's PR: an evidence-backed must-fix is Request changes unless a maintainer has already approved, then a COMMENT; nits need evidence

When the reviewer is not the PR author, the verdict gate in
[`/maigo:review` §4.5](https://github.com/Lee-W/maigo/blob/main/commands/review.md)
decides what goes into the submitted review. Default ordering for the
recommended option:

1. **A must-fix with evidence is submitted as Request changes — unless a
   maintainer has already approved the PR, in which case it is drafted as a
   COMMENT.** A PR with merge conflicts is the exception (item 4). Check the
   PR's reviews before drafting (for example
   `gh api repos/<owner>/<repo>/pulls/<n>/reviews`).
   - *No maintainer approval*: Request changes. An approval pinned to a
     commit that no longer exists does not count as an approval for this
     purpose and does not lower the bar.
   - *A maintainer has already approved* (an approval posted before the
     concern was raised counts too): the local report keeps the real
     verdict (NEEDS_CHANGES) and its send form is recorded as comment
     (`review_report.py set-send-form --send-form comment`; the `review.md`
     header shows it). The
     draft body is empty or one short sentence, with no request-changes
     explanation; the must-fix appears only as an inline comment.
   - *A maintainer has already approved, and the only must-fix is that one
     failure path has no test*: reclassify it as a should-fix (the
     local verdict follows the counts and becomes APPROVE_WITH_NITS) and still
     list the gap with its evidence. The approver must be a committer. This does not apply to a
     behaviour error, data loss or a compatibility break, which keep the
     standard above.
2. **A nit goes in only with run or read-the-code evidence.** Skip points
   that another reviewer already marked "acceptable / non-blocking / pure
   suggestion" and that carry no evidence of their own. This is the order for
   nits that are sent at all. The sent inline comments carry the must-fix
   items (if any) plus at most two or three nits, in a round with or without a
   must-fix; the rest stay in the local report (see
   [`review-templates.md`](https://github.com/Lee-W/maigo/blob/main/skills/strict-review/references/review-templates.md),
   "Keep the inline nits to two or three").
3. **A concern that is only inference, with no run or read-the-code evidence,
   is not a must-fix.** In a docs or build-tooling PR, a worry such as "the
   upstream will change and this copy will fall behind" or "a screen reader
   might read out the source" is sent as APPROVE with a non-blocking inline,
   not listed as must-fix. When the PR copies or vendors an upstream
   implementation, compare it with the matching upstream version step by step
   first and write down the version and the differences; if they agree, the
   maintenance risk is a nit and does not justify asking for a pinned version
   or an upper bound. Behaviour errors, data loss and compatibility breaks are
   not covered by this item. The comparison with upstream is work for 🟣 Taki
   or 🐱 Raana to do first. Case: in #77257 (docs diagram zoom) the local
   review listed "copies upstream's SVG visitor, dependency unbounded" and
   "pointer-events may affect accessibility (inference)" as two must-fix; the
   maintainer ruled them down to suggestions with an approving tone, and they
   were deliberately not sent. Another reviewer compared against upstream
   2.1.1 step by step and approved, two more approved, nobody asked for an
   upper bound, and the PR merged. #77668 (a docs example fix) was the same:
   the local REQUEST_CHANGES was sent as an APPROVE. Separately, the drafts for
   #77257, #77197 and #77668 were deliberately left unsent by the user
   (other reviewers had already approved or the PR had merged); that is a
   delivery decision, not part of this item (see the delivery note in
   [`review-batch-queue.md`](https://github.com/Lee-W/maigo/blob/main/skills/strict-review/references/review-batch-queue.md)).
4. **A PR with merge conflicts (`mergeable` is `CONFLICTING`) gets a rebase request first, even with
   a verified must-fix.** Only in a round with a finding; with none, the normal flow is unchanged.
   Before listing the gate options, run `gh pr view <n> --json mergeable`. The first option is "only
   ask the author to rebase"; it overrides items 1 and 2 and the defaults below. Silence means that
   option, and any other choice by the user is followed. `draft.md` holds only the one-sentence
   rebase request plus the attribution footer (the board sends the whole file as the body); the
   findings stay in `inline-comments.md`, marked as not sent this round, and in `review.md`; the send
   form is `comment`. After the rebase, re-check them against the new head before sending. Why: a
   rebase changes the diff, so lines and comments sent now may no longer match. Cases: #74568 (only
   the rebase request was sent) and #65618 (BLOCKED with two run-confirmed must-fix items, and the
   option chosen was still to only ask for a rebase).

Why: the earlier default was Request changes even when an approval existed. In
an apache/airflow batch review (#74272, #74334, #74355, #74296, #68517) the
maintainer picked it for every gate option — all must-fix into the review,
evidence-only nits (among the nits that are sent at all), and Request changes
kept even where an approval existed (#68517's approval was on a commit that was
gone; #74334's approval came after the offload concern; both are history
under the earlier default, not conditions of the current rule). Two later samples
replaced it for the already-approved case, and the maintainer ruled to follow
them. In #77015 the local verdict was NEEDS_CHANGES and the draft proposed
Request changes with a blocking body; after two maintainers approved, the
review that was actually sent was a COMMENT with an empty body, and the
must-fix (which Databricks terminal states a retry will repair) appeared only
as one inline comment. In #75751 the only must-fix was "the unknown-ref failure
path in `_prepare()` has no test"; the PR merged after two approvals, and a
single grep of one file afterwards found no matching test (one file and one set
of search terms do not establish that none exists). Each of the two is one PR;
the reason was not given for #77015 and is an inference for both: when
approvals already exist, a request-changes review costs more than the concern is
worth, and the community's real merge bar did not treat a single missing
failure-path test as blocking, so a verdict stricter than that bar mostly
leaves the draft unsent. A case with no maintainer approval is unchanged.

**With no must-fix, check who approved and who wrote the PR.** Rank an
empty-body approve with no inline first when a maintainer has already approved,
or when the author is a maintainer even though nobody has approved yet (the
latter rests on one sample). An approval from a non-committer does not count as
"already approved" (one sample, apache/airflow #79427: the only approval was a
non-committer's, the report had should-fix items, and the user chose approve
plus three inlines). Details and evidence are in
[`review-templates.md`](https://github.com/Lee-W/maigo/blob/main/skills/strict-review/references/review-templates.md),
"rank \"empty-body approve, no inline\" first".

How to apply: when listing the gate's options, mark the form that item 1 gives
for this PR's approval state (or, when the default above applies, that default) as Recommended first; for the nits that are sent (see item 2),
collapse a PR with many nits (e.g. 14 on #68517) to the few with evidence. This coexists with "a missing changelog/newsfragment is not a
blocker" (airflow-aware `review-checks.md` 10.6): the missing file alone is
not a blocker, but a newsfragment whose *content* would mislead users can
still be a must-fix.

Calibration (someone else's PR; this narrows §32 item 1, it does not replace it): in a round with no must-fix where the empty-body-approve default above does not apply, the evidenced findings go into the review, with the nits held to the two-or-three cap in item 2 (item 2 still applies to nits, and the "collapse nits" rule above still holds); in a round whose local report has a must-fix, the must-fix items are sent plus at most two or three nits under the same cap. Request changes is reserved for an error the PR **newly introduces**, and only where item 1 gives Request changes (no maintainer approval). A pre-existing problem the PR merely exposes, a rare risk, or a convention-style improvement is submitted as a comment / suggestion and does not block, because gradual improvement is worth having. The severity in your report and the submitted verdict can differ; in a round with no must-fix, do not drop an evidenced suggestion just because the verdict is Approve (within the cap in item 2), except where the empty-body-approve default above applies.

---

## §33. A reviewer's performance claim: measure what it actually buys before applying it

When a suggestion carries a performance rationale ("filtering these out cuts
most of the cost"), measure before/after on **the metric the claim names**
(time), not the proxy mentioned in passing (file count, bytes). A correct
diagnosis does not make the cost model right; reviewers usually read diff
fragments without running anything.

Case (apache/airflow #71477): a reviewer noted `read_guide_docs` spawns one
`git show` per `.rst` (102 files, 1.45s for one release tag; `changelog.rst`
alone 140KB) and suggested filtering `_`-prefixed dirs and
`changelog.rst`/`commits.rst`. Measured: 102 → **98** files (~4%), time
1.852s → **1.898s** — unchanged. The cost was the fixed per-file subprocess
overhead, not bytes; with 242 tags `--all-versions` multiplies that 242×. The
real fix is batching (`git cat-file --batch`).

How to apply: if the change fixes a *different* real defect (here: the two
readers saw different file sets), keep it, but say plainly in the commit
message and reply "this is not a performance fix" with the numbers, and
leave batching as a follow-up. Do not copy the unverified rationale into the
commit message — that fossilizes a cost model nobody checked. For any "this
saves X" suggestion ask: which quantity, and did I measure it? If no
difference shows, say so.

---

## §34. At APPROVE, ask the reviewer what they did not verify independently

An APPROVE does not mean every piece of evidence was re-run. Under time
pressure a reviewer accepts some items on the implementer's word —
performance numbers, mutation results, external-data counts — which are
exactly the items that most need independent confirmation.

How to apply: when asking for re-verification or receiving an APPROVE, ask
for one more line beyond the verdict: "Over these rounds, which parts of this
diff did you **not** verify independently and only accept from the
implementer's report?" Use that list as the brief for a fresh-context
verifier. It also gives the follow-up a clear completion criterion (check the
listed items one by one) instead of repeating the same-scope review.

Case (apache/airflow #71477): after three rounds the reviewer APPROVED, and
when asked listed three: the perf-comparison numbers and dict equivalence
(read the output file, never re-ran the script), one mutation result
(reasoned it was unrelated to protocol parsing), and a claimed 111/107 file
count (only reconciled two existing sources, was not a third). The verifier
confirmed all three — and found a precision problem: the mutation's two
assertions would each fail, but one pytest run only shows the first
(`assert` aborts), so the write-up must not say "both assertions go red".

---

## §35. A "the tests do not cover this branch" claim needs a remove-and-rerun proof

When a review says "no test pins this branch or line", do not argue it from reading the code: a test often reaches the
line through a different path. Remove the line (or branch) and run the named test selection (for example
`-k <keyword>`). Report the removed line, the command, and the pass count that stayed green (for example "with the
`EXISTS` clause removed, `-k asset_orphaning` is still 4 passed"). Make the mutation in a separate worktree, and after
restoring it compare with `git diff` or `shasum` to show the file is back.

This is the opposite direction of the mutation canary: a canary shows that some assertion turns red; this shows that
no assertion does. Two reviewers reproduced the same gap independently this way on apache/airflow #75404, which is far
more convincing than an inference.

---

## §36. Before judging a design trade-off, read the author's own measurements and motivation

Applies when evaluating a design proposal: a PR, an enhancement proposal, or a comparison of approaches on a mailing list.

- Read the measurement tables and the motivation in the PR description before judging cost or extrapolating. A number the
  author measured is more reliable than one inferred from how a query is written.
- Before proposing an alternative, confirm it solves the same problem. Making one query cheaper does not necessarily
  reduce the work that follows or shorten latency.
- Don't judge the benefit only by the number the author emphasizes. Derive the rest from the mechanism: what does the
  design change about who is processed when, and how does the worst-case wait grow with scale?
- When your assessment of a proposal has been consistently negative, go back and look for its strongest argument before
  settling on a position. Before recommending a position, be able to say that argument in one sentence.
- When delegating the check, make "the measured data and the author's stated motivation in the PR description" required
  items of the report. Asking only "is the claim right and what are the risks" returns only risks.

Case: while comparing two Airflow scheduler PRs, three negative judgments were made before the evidence was read: a cost
extrapolation that the description's measurement table contradicted, an "index plus rotation" alternative that did not
reduce the number of evaluations, and a benefit stated as milliseconds per loop that missed a full-rotation start-up
delay. The draft reply leaned on them and was nearly sent.

---

## See also: parallel batch review safety

Read-only discipline for fanning out multiple PRs to parallel reviewers on a
**shared worktree** (no checkout, no stash, no test runs — runtime
verification is serialized separately) is covered in
[`skills/teammate-flow`](https://github.com/Lee-W/maigo/blob/main/skills/teammate-flow/SKILL.md#worktree-safety-in-parallel-batch-review)
rather than duplicated here — that's an operational safety rule, not a
judgment-calibration principle.
