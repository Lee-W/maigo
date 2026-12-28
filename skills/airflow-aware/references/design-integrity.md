# Airflow design-integrity conventions (framework / base API design)

Loaded on demand by `skills/airflow-aware/SKILL.md` — **Airflow-specific** design-level conventions
for hot-loop extension surfaces (scheduler / triggerer / API request handler / Dag parser),
`Window` semantics, common.ai adapters, and the Airflow cases behind the generic rules. The generic
framework-design rules (type-pairing guards, symmetric naming, structural closing of sum-types,
version-skew tolerance, normalizing partial data) live in
[`skills/strict-review/references/design-integrity.md`](https://github.com/Lee-W/maigo/blob/main/skills/strict-review/references/design-integrity.md).
Read this file when designing or reviewing a new base/framework API on an Airflow hot loop.

Also here: Core ↔ SDK paired-class symmetry, CLI/REST design consistency, and partitioned / scheduling-range
API granularity (moved out of `SKILL.md`; the hard rule for each stays there).

---

## New extension surface on a scheduler/triggerer/API hot loop: two independent cost axes

Adding a user-extension surface to a framework hot loop (scheduler tick,
triggerer poll, API request handler, Dag parser callback) has **two
independent** scheduler-load dimensions — both must be answered, closing one
does not close the other:

1. **Per-call cost cap**: any user-overridable method on the extension point
   must be O(1) pure computation. A DB query, network call, unbounded loop,
   or file I/O on that path stalls the hot loop — including the framework's
   own builtin implementations, which must obey the same cap.
2. **Arbitrary user-logic risk**: even when every builtin implementation is
   O(1), an open (public, non-closed) extension surface lets a user subclass
   put arbitrary logic into it. The only reliable way to close this is a
   structural reject — an encoder/serializer `BUILTIN_*` allowlist plus a
   `<Foo>NotSupported`-style exception — not a loud disclaimer (Part O in the generic file).

How to apply: when evaluating a new callback / hook / policy object / event
filter / timetable extension on a hot path, answer both axes explicitly — (a)
is every builtin implementation genuinely O(1) (if not, don't expose it to
the hot loop, or cache/pre-compute); (b) does the subclass surface need
closing, and is the closing mechanism structural (Part O in the generic file) rather
than a comment. Don't assume closing one axis buys safety on the other — a
closed subclass surface doesn't stop a builtin method from being slow, and a
fast builtin method doesn't stop a user subclass from adding an N+1 query.

### A change on a per-call scheduler hot path ships with timing in the PR

When a PR changes code the scheduler calls on every evaluation (for example `CronMixin._get_next` / `_get_prev`, or a timetable's next-dagrun computation), the PR attaches before/after microseconds measured on the same machine with the same method (`timeit`), and says whether the new branch is reached on an ordinary day. A branch that looks rare can be the common case: in #75847 a maintainer measured `_get_next` at 2.6x slower because an hourly cron (delta exactly 1h) took the slow path all year; the fix had to bring it back to main's order of magnitude (about 40 µs).

### Work added to the scheduler main loop itself: cheap detection only, enumeration goes elsewhere

The two axes above are about an extension point the loop calls. The loop's own code needs a separate question: for each
new step in the main loop in `scheduler_job_runner.py`, does it block, and does its amount of work grow with the data
(a per-item enumeration, a per-row lookup)? If either is true, record it as a finding with what happens as the data
grows, and propose that the scheduler only do the cheap part, detecting a condition and notifying, while expanding or
listing the items is left to a callback or to the caller. The maintainers repeated on apache/airflow #68359 that the
main loop should stay free of blocking and per-item work. The repo's rule
that bulk writes in the loop are batched covers writes; this covers reads and enumeration. Rubric line: "is the work
this change adds to the loop bounded, and does it block?"; no bound found is a finding.

### A rotation, ring cursor or fairness structure: simulate it alone with items that keep arriving

For rotation, ring-cursor, claim-in-batches or other fairness structures in the scheduler, a static backlog is not
enough to review them. Instantiate the structure alone (no database) and feed it an existing backlog of N items plus M
new items per round that stay pending, for a few hundred rounds. Record: whether a round ends at all; whether the end
point keeps being pushed back by new items; whether any metric that is only updated "at the end of a round" gets stuck;
whether items skipped in a round are counted into the next one. Case (apache/airflow #76463): running `_PartitionRing`
alone with 5,000 pending items plus 240 new ones per round walked to the tail only once in 600 rounds, because new items
were appended at the tail and kept moving the end; the fix ended each round at the largest id present when it started.
Three local review rounds had not run this simulation. Put "does a round still end when items keep arriving?" in the
rubric's edge cases, and ask the verifier for a small database-free script run with the numbers and round counts in the
report.

---

## New `Window` subclass or direction: default to uniform semantics, not calendar special-casing

When designing AIP-76 partition fan-out `Window` direction semantics, prefer
a single uniform rule applied across every window type over special-casing
for calendar alignment — even when the uniform rule produces a
non-calendar-aligned result. The accepted rule is the *trailing period ending
at* the anchor — the half-open `(anchor - period, anchor]` — mirrored by the
*period starting at* the anchor `[anchor, anchor + period)`, with the anchor
as the last/first member respectively. This is deliberately accepted even
when it makes `WeekWindow(2024-03-04)` fan out `02-27…03-04` (Tue→Mon, not a
calendar week) rather than special-casing to align to the calendar week.

Direction-label update (a later review, addressing a reviewer's comment): the
enum labels were swapped to follow the time axis. This was deliberately not
aligned to the linked issue's literal wording; the author chose the
temporally-intuitive reading instead.

How to apply: when a new `Window` subclass or direction raises a "should this
align to a calendar boundary?" question, default to the rule that stays
consistent with the other windows (mirror / fixed-stride / anchor-as-boundary),
and only break uniformity when explicitly asked for calendar alignment.

---

## common.ai wraps vendor agent SDKs as adapters, not operators

When common.ai integrates a vendor agent SDK that brings its own loop, the shape is the adapter
family (`tools/strands.py`, `adk.py`, the anthropic adapter in #73962, `claude_agent_sdk`): the
loop stays with the Dag author; common.ai owns only the tool layer and its guarantees — secret
masker, correctable errors → `is_error`, any other failure → task failure, the
`common_ai.tool_calls` metric. Do not build an Airflow-maintained cross-vendor runtime abstraction
or an operator: that is what pydantic-ai already provides to `AgentOperator`.

Why: in apache/airflow #74026 a `HarnessOperator` / `HarnessBackend` design was challenged by a
maintainer and reshaped into an `AirflowTools` adapter.

How to apply: for a new vendor SDK, compare against the existing adapters' shape and guarantee
list; before proposing an operator, answer "what does it give that `AgentOperator` cannot?"

Naming: an integration for an external specification takes the specification's name, not an
`Airflow` prefix — `AirflowSkills` reads as "something about Airflow" and was renamed
`AgentSkills` (#77638). Before settling the name, check whether other framework integrations on
the same docs page already use that class name (Strands has an `AgentSkills`), and if so say in
the example which framework's class it is.

## A hook that delegates to a server or backend dispatches by duck typing, not by name

When a hook hands work to one of several servers or backends, do not branch on
a provider prefix or class name (`if prefix != "ollama": ... else: ...`) and
bind the concrete classes in the branch. Instead: (1) define a
`typing.Protocol` that lists only the methods the main flow needs, placed in
the consuming module (the `ToolProvider` / `ManagedAgentClient` Protocols in
common.ai are the precedent); (2) have the main flow operate only through that
Protocol; (3) collect the name → implementation mapping in one resolver;
(4) expose a `backend=`-style injection parameter so callers and tests can
pass an implementation directly.

Why: apache/airflow #75369 — a maintainer asked for duck typing on exactly a
prefix check of this shape.

How to apply: when reviewing or writing a hook that picks an implementation
by string, look for the `if name == ...` / `startswith(...)` and ask whether
the branches share a method set that a Protocol could name.

### A built-in branch only makes sense for a prefix the upstream library actually has

common.ai's `PydanticAIHook.ensure_model_ready()` picks a built-in readiness backend from
the prefix of the model string (`model_name.partition(":")`); other prefixes raise
`NotImplementedError` pointing at `backend_factory=`. Before adding a readiness backend for
another self-hosted server (LM Studio, vLLM, ...), ask what the user's model string looks like.
Only a prefix pydantic-ai has a provider for (for example `ollama`) is worth a built-in branch.
LM Studio has no pydantic-ai provider prefix; users connect with `openai:` / `openai-chat:` plus
`base_url`, so a built-in `lmstudio` branch would never be reached. Ship the backend class and
document wiring it with `backend_factory=` instead. Check whether a prefix exists by calling
`infer_provider_class` from the installed pydantic-ai (`ollama` resolves, `lmstudio` raises
`ValueError: Unknown provider`; observed with pydantic-ai 2.63.0, re-run against the installed
version), not from memory.

## common.ai toolset strings and released parameters

- **Hints use the toolset's own tool names.** Any string a model or user sees from a common.ai
  toolset — retry hints, `allowed_tables` rejection messages, conflict hints — must be built from
  that toolset's own (prefixed) tool names, never hard-coded bare names such as `list_tables`.
- **A released major is frozen: restore, don't remove.** Once a common.ai major is on PyPI, a
  minor release must not remove parameters. Restore the removed name as a deprecated alias
  (`warnings.warn(..., AirflowProviderDeprecationWarning, stacklevel=2)`) kept until the next
  major, and make the changelog name every class (hooks included) whose default changed.
- **A column allowlist check has two name lists; both go through the same name rules.** The check
  hands one list (the visible columns) to the SQL parser for qualification and judges violations
  against another (the policy, the allowed set). If a name rule such as case folding, filtering or
  aliasing is applied to only one list, the checker decides a name "does not exist, so nothing to
  block" while the policy decides it "is allowed", and the two together can leave a column unchecked, typically on
  the path where the column sits inside a scalar subquery (apache/airflow #77776). When a diff changes
  the name rule of one list, require the same change to the other in the same commit, plus a test that
  goes through the subquery path. When reviewing, first find where each list is built.
- **`AgentOperator` shallow-copies each toolset (`copy.copy`), so state on a toolset must be rebound,
  not mutated in place.** A shallow copy shares the same dict or list with the original, so a cache
  written in place on one run shows up in other runs, most visibly when several `dag.test()` runs
  share one process. For every container a toolset writes to while a run executes, assign a new
  container (`self.x = {**self.x, key: value}`) instead of modifying it. When the copy can switch
  connection or another rendered field (see `agent_template_fields`, for example `_db_conn_id` on
  `SQLToolset`), that field belongs in the cache key. The test compares both objects: after the
  copy writes, the original is unchanged (apache/airflow #77776).

## An adapter that accepts user config must not let it silently replace the adapter's own required settings

When an adapter sets something itself and marks it required, and also forwards a
user-supplied config to the external program, the external program's merge rules decide whether
the user's value *adds to* or *replaces* the adapter's. Case: apache/airflow #76000 — the
common.ai Codex adapter attaches its own MCP server on the process layer with
`--config mcp_servers.<name>.*` and `required=true`, while users can also pass a thread-level
`config`. Codex replaces a thread-level nested table wholesale, so a user's
`{"mcp_servers": {"github": {...}}}` dropped the adapter's entry, `required=true` included; the
thread still started, with no Airflow tools and no error. A dotted key
(`mcp_servers.github.url`) changes only that leaf. A reviewer found it by running the real
`codex app-server`; the original name-collision check looked only at the nested form and the
single test covered only that form.

1. List every way a user can express the same thing (nested, dotted, non-dict values) and confirm
   none of them replaces or bypasses the adapter's required entries. The collision check must
   cover every form.
2. When the external program's merge rules are undocumented, run a PoC against the real program
   before fixing the implementation, and turn the reviewer's reproduction into a regression test
   against the real binary.
3. Observed Codex behaviour, verified only on 0.167.0: a dotted key can address a leaf; a quoted
   key segment is not accepted, so a server name containing `.` cannot be written as a dotted
   key; server names may contain `:`, `@` and `/`.
4. Before restricting the characters a user may supply, check what the external program actually
   accepts; a stricter rule than the program's is a regression for valid configs.
5. Never mutate the user's dict in place.

## Provider public-surface compatibility: nine checks for trigger / hook / operator changes

Scope: a diff that changes a provider's public trigger, hook or operator surface — signatures,
capability detection, new parameters, serialized payloads, or adds a field to a public type third parties construct. Once a provider is at 1.0 its public
signatures are frozen, and already-serialized state (triggers queued on a triggerer, Dag hashes,
serde payloads written by the previous version) must keep working across a rolling upgrade. Check
each of the following; every rule has at least one reviewer-flagged or run-reproduced instance in
apache/airflow.

1. **A new parameter on a public trigger / hook signature has a default, preferably keyword-only,
   and an unused new feature leaves the call shape unchanged.** A required new parameter breaks
   triggers already deferred before the upgrade (`TypeError` on `cls(**kwargs)` against the old
   serialized kwargs; #65618). When the new parameter is not used, the call made into a
   third-party subclass and the serialized kwargs must be identical to the old version's — pass
   the argument only when it is not `None`, otherwise a subclassed `DbApiHook.get_records` that
   does not accept it raises `TypeError` (#76270). If the same change alters a contract such as a
   `TriggerEvent` status, treat it as breaking too and add a changelog entry. Check: (a) does every
   new parameter have a default; (b) can an old serialized kwargs dict still rebuild the trigger;
   (c) with the feature unused, is what reaches third-party subclasses byte-for-byte the old call.
2. **Detect capability with an explicit class attribute, not method or object identity.** Declare
   it as `supports_async_execution = False` and let the subclass flip it to `True`, following the
   existing `supports_autocommit` / `supports_executemany` pattern on `DbApiHook`. An identity
   test such as `type(self).aget_conn is not DbApiHook.aget_conn` misfires under mixins,
   decorators and intermediate abstract bases (#65618), and `self.selector is not _first_cell`
   breaks for a user who passes `itemgetter(0)` or a deep-copied sensor (#76270). On seeing
   `is not <default function/object>`, ask "can the subclass just declare the capability?"; when
   the identity check stays, add tests for an explicit argument equal to the default, a
   `copy.deepcopy`, and the constructed result after `expand`.
3. **New parameter and method names reuse the repo's vocabulary; no magic values; reject bad
   combinations at construction.** Grep for an existing synonym first (`MinimumCount` /
   `WaitForAll` for partition rollups; the `aget_*` prefix for async variants, so `arun` rather
   than `run_async`; #65618, #70225). A special value standing for a meaning (`-1` for "all")
   cannot express "at least n"; use an explicit flag or enum instead (#70225). List the parameter
   combinations that conflict (`limit < expected_count`) and `raise` in `__init__` so the trap
   never ships, and make the parameter name match the type it accepts (#70225).
4. **A change to serialized content is a compatibility change.** This covers a serde
   `__version__` or semantics change, `repr` used as the serialized value, and any label or
   string that enters the serialized Dag hash. Check: (a) a payload written by the old version
   still reads back (a naive-datetime `timestamp` whose meaning changed without a `__version__`
   bump cannot be told apart during a rolling upgrade; #73748); (b) when the version number moves,
   comparison logic such as the Dag version diff normalizes old and new, since a migration that
   stored version 2 against a new serializer emitting 3 produces a false deadline diff, so keep
   the literal or normalize before comparing, and test that v2 and v3 compare equal (#73748);
   (c) there is a "serialize twice, compare equal" test and a "read the old-format payload" test
   — an object without `__repr__` inside `partial_kwargs` or expand values serializes to a string
   containing the object id and writes a new Dag version on every parse (#70225); (d) a comment
   next to the string says that changing it changes the Dag hash (#70225).
5. **A helper used only inside its own module is underscore-private.** After 1.0 a public name is
   a frozen signature; a test that imports it directly is not an external caller, so rename the
   helper and update the test together (#74695).
6. **Type a callback / factory parameter with a Protocol whose `__call__` is keyword-only, not
   `Callable[..., X]`.** The `...` hides the keyword arguments the factory is called with. Define
   `class XFactory(Protocol)` with `def __call__(self, *, model_name: str, ...) -> X: ...` and
   annotate both parameter and return with it; follow the in-provider precedent (the `AgentFactory`
   Protocol in `durable/strands.py`) and do not add `@runtime_checkable`, which the precedent also
   omits. A class whose constructor argument names are compatible (extra keyword-only parameters
   with defaults are fine) can be passed directly as the factory (#75369).
7. **A new field on a public type that third parties may construct (a listener dataclass and the
   like) has a default and goes last.** A required field, or one inserted in the positional order,
   breaks a third party's tests and mocks that build the instance (`TypeError`, or values landing in
   the wrong field). `kw_only` only avoids the positional misplacement: a required `kw_only` field still
   breaks existing construction calls, and the listener `AssetEvent` cited here now has required
   `kw_only` fields, so know that when asking. Cite a precedent already in the repo (`partition_date` on the listener
   `AssetEvent`, #67285), and ask about intent as a question ("is it deliberate that only core
   constructs this?") rather than ruling; attach a `suggestion` block with the comment line when it
   helps (#76750).
8. **A released provider method that needs a new return type gets a new method instead.** Add a
   verb-named method returning the new type; the old one keeps its return value and emits
   `AirflowProviderDeprecationWarning` with `stacklevel=2`; every caller in the repo moves to the new
   one in the same PR. Verify that the old method's return value is identical at the merge-base and
   at the head, and that the warning points at the caller (#73466, `DataFusionEngine.get_schema()`
   kept returning a string and `get_table_schema()` was added).
9. **A new constructor parameter or attribute on a shared base class (for example a `common-sql`
   operator) is checked in both version-skew directions.** Providers are released separately, so a
   user can run either combination, and each side's own tests stay green. List the subclasses that
   set an attribute of the same name before `super().__init__()`, then run "new base with the
   released subclass" and "new subclass with the old base": in a throwaway worktree, swap in the
   other provider's `main` or released file, construct the operator and print the attribute. Both
   directions are fixed when the base does not overwrite a value already set **and** the
   subclass keeps setting it itself instead of passing it up; raising the dependency floor in
   `pyproject.toml` fixes just the second direction. Case (the proposed change in #65618 as
   reviewed, run): upgrading only `common-sql` turned `SnowflakeSqlApiOperator(deferrable=True)`
   into `False` with no error; upgrading only Snowflake made every `SnowflakeSqlApiOperator`
   construction raise `TypeError`.

---

## Airflow cases behind the generic design-integrity rules

Airflow-specific instances of rules that now live in the generic file; read them alongside it.

- **Part M (type-pairing guards, "two definitions must stay in sync")**: Airflow already has a
  prek-hook precedent for this risk: `scripts/ci/prek/check_partition_mapper_defaults_in_sync.py`
  (see `.pre-commit-config.yaml:344-350`), which diffs the field-name sets core and SDK each
  maintain. A second instance surfaced on PR #69761 — `shared/plugins_manager`'s TypedDict vs. the
  Pydantic response model in `airflow.api_fastapi.core_api.datamodels.plugins` — when review flagged
  the lack of an automated sync check between the two. When a review raises this class of nit,
  point at the existing hook as the concrete pattern to replicate.
- **Part P (version-skew tolerance, dependency floor)**: the Airflow instance is
  (2026-09-17) `common.ai` `external-services`: `snowflake` landed in pydantic-ai 2.27.0 and
  `crusoe` in 2.28.0, while the provider supports `pydantic-ai-slim` from 2.23.0 upward and CI
  exercises that floor. When the new upstream item is a vendor, the declaration itself touches three
  places (`provider.yaml`, the generated `get_provider_info.py`, and the test's `LABELS`) — see
  [`registry-conventions.md`](https://github.com/Lee-W/maigo/blob/main/skills/airflow-aware/references/registry-conventions.md)
  ("New hooks module in a provider …").
- **Part L variant (normalize partial data at its source)**: apache/airflow #72786 —
  `_resolve_agent_ref()` returned `{}` on failure; four callers handled it — three with
  `.get(k, default)`, one with a bare `.get(k)`. That one printed the failover warning
  `Managed agent None on None failed; failing over to None` — exactly the line the docs tell
  operators to read to find the broken member. The fix normalized in the helper on **both** success
  and failure paths, and the four callers now index directly.

## Core ↔ SDK paired-class symmetry

Several public APIs exist as paired classes — one in `airflow-core/` and one in
`task-sdk/` with the same conceptual role and the same name (e.g., the temporal
partition mappers `_BaseTemporalMapper` in `airflow.partition_mappers.temporal`
vs `airflow.sdk.definitions.partition_mappers.temporal`). When the two
implementations drift on a **same-named attribute**, the divergence is a
**bug**, not a nit — even if both sides happen to work in practice because
downstream code (encoders, serializers, consumers) tolerates both shapes.

Things to compare side-by-side when reviewing or self-reviewing such a class:

- Constructor signature (kwargs, positional-vs-keyword, defaults).
- Attribute *type* after `__init__` (e.g., is `_timezone` always
  `Timezone | FixedTimezone` on both sides, or is one side keeping a raw
  `str`?).
- Validation / normalization step in `__init__` (e.g., one side runs
  `parse_timezone()`, the other stores verbatim).
- Eager-raise behaviour for invalid input.

Do **not** accept "this can be a separate PR" framing just because the gap
is "merely" a type or validation asymmetry. Fix it in the current PR. The
related question — whether the overall patch is a **bugfix** or **feature
completion**, which determines newsfragment + backport label — is a
separate axis covered by the SDK/Core release-state framing memory
(check release tags via `git tag --contains <sha>` **and** `git show
<tag>:<file>` to confirm).

### A closed value set is a `str, Enum` on both sides, not `str | None` plus a hand-written tuple

A field whose legal values form a closed set (a policy, a mode, a direction) that is declared
`str | None` next to a hand-written tuple of allowed strings is a **must-fix**.

Why: a string-typed field for such a set accepts anything (apache/airflow #74583). A real run
showed the consequence: an unknown string passed core's construction,
serialization and deserialization, and was later read differently by two consumers (one tested its
truthiness, the other compared it with a literal), so the same stored value meant two behaviours.

The fix follows `Window.Direction` — a nested `class Direction(str, Enum)` in both
`airflow-core/src/airflow/partition_mappers/window.py` and
`task-sdk/src/airflow/sdk/definitions/partition_mappers/window.py`:

- Define one `str, Enum` in the SDK and one in core. The SDK cannot import core, so two copies
  are expected, not duplication to remove.
- Type the field with a converter that builds the enum, so an unknown value is rejected at
  construction. On the core side the same converter rejects it during deserialization.
- Serialize `.value`, not the member.
- Add one test that asserts the two enums have the same members, so the copies cannot drift. The same
  applies to any hand-written list or parallel definition: see Part S of
  [`strict-review`'s design-integrity checks](https://github.com/Lee-W/maigo/blob/main/skills/strict-review/references/design-integrity.md).
- `Literal[...]` is not enough: it is erased at runtime and never rejects an unknown value.

How to check: when reviewing a new or changed field of this kind, list the declared type at every
layer (SDK definition, core model, serialized form, each place the scheduler or another consumer
reads it, the tests) instead of reading one definition.

For guard-type parameters (allow-lists, filters, state selection), the matching input-validation checklist is 10.43 in
[`review-checks.md`](https://github.com/Lee-W/maigo/blob/main/skills/airflow-aware/references/review-checks.md).

## CLI and REST design consistency

Before designing a new CLI command's semantic, filter, or default, **grep
sibling commands first** — cross-command consistency outranks a per-command
UX win. If a proposed behavior diverges from how sibling commands treat the
same semantic field (e.g. a date-range filter, an end-date clamp), be able to
explain *why* this command deviates; if you can't, align with the siblings
instead. Do this before implementation, not after review blocks it.

When adding a REST endpoint that parallels an existing CLI command, name it
after the **CLI's verb** and the existing REST verb vocabulary, not a more
literally-accurate coined word — e.g. `clearPartitions` (mirroring CLI
`airflow partitions clear` and REST `clearDagRuns`) beats a technically-more-
precise `resetPartitionFields`. Consistency across the user-facing surface
beats per-endpoint pedantic accuracy.

## Partitioned / scheduling-range API granularity

Don't type a partitioned/scheduling-range API parameter at `date` granularity
(`datetime.date`) — take `datetime` bounds and walk the timetable's own
cadence instead. A `date`-typed parameter makes a sub-day window structurally
inexpressible, and day-bound expansion logic then silently widens any window
to the whole local day even for an hourly-cadence timetable. When adding or
reviewing timetable/backfill range behavior: pass datetimes and honor bounds
as both-ends-inclusive instants; always add a sub-day cron case
(`"0 * * * *"`) to the tests — day-grained tests alone give a false green on
day-bound bugs.
