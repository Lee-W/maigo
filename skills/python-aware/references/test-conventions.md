# Python-Aware — Test Conventions (Extended)

Loaded on demand by `skills/python-aware/SKILL.md` — **expanded rationale
and recipes for test-writing / test-review conventions that recur often
enough to be named**. Read this file when reviewing or writing tests and one
of the patterns below applies.

---

## Default new tests to parametrize, and extract repeated setup/cleanup into a fixture

When delivering new tests, self-check these before calling it done:

- **≥2 tests whose bodies differ only in input/expected value** → merge into
  `@pytest.mark.parametrize`. Write each case's reason for existing (especially a
  regression-guard rationale) above the `pytest.param(...)` line — don't leave it in a
  docstring that disappears once the tests are merged.
- **Repeated setup/cleanup across tests** → extract to a fixture. Look for the repo's
  existing shared helper first (e.g. a shared DB-cleanup helper)
  rather than writing a fresh `session.execute(delete(...))` per test. When the repeated
  piece is the same constructor line, make it a **function-scope** fixture, not a
  module-level variable (a module-level instance is shared by every test that uses it).
  Leave a call that takes different arguments, and a test that builds several instances,
  as it is. Before moving a constructor into a fixture, check that it does not depend on
  state the test body sets up itself (cwd, environment variables, patches).
- **One action, then the same expected value checked on several objects** → 2 or more consecutive
  asserts that differ only in the object become a `for` loop:

  ```python
  for model in (AssetEvent, AssetDagRunQueue, AssetPartitionDagRun, PartitionedAssetKeyLog):
      assert session.scalar(select(func.count()).select_from(model)) == 0
  ```

  The boundary with parametrize: different inputs that re-run the action are parametrized;
  different expected values stay separate asserts.

Don't force tests into the same parametrize when any of these three signals is present —
the judgment call isn't "how many lines would this save" but "does the reader have to
mentally decode the param table after merging":

- A param field carries a flag that steers **which execution path** runs
  (`via="call_tool"` vs `"invoke"`), not just a plain input/expected value.
- The test body needs `if`/`else` to pick a different class or fixture per case.
- The field count is high enough that the `pytest.param(..., id=...)` needs its own
  sentence to explain what the case is testing.

Counter-signal that merging is fine: three cases, each four lines, where the variable
names alone tell the story — the reader never has to look back at the param table.

How to apply: this is a delivery self-check, not something to wait for a reviewer to
ask for — apply it before handing the tests over. When asked to merge tests that hit
one of the three signals above, write out what the merged version would actually look
like and read it once yourself first. If it needs a control field or in-body branching,
report "can merge, but it gets harder to read — recommend keeping these separate" with
the merged draft attached, rather than silently handing over the parametrized version.
When reviewing, treat "should this have been parametrized / had its setup extracted to
a fixture" as part of convention conformance, not an optional nit.

---

## Tests touching global state must reset themselves

A test that registers or mutates **process-global state** (a secrets masker, logging
config, an environment variable, a module-level cache, a signal handler) is
responsible for resetting that state itself — don't assume a fixture or a sibling test
in the same module will handle it.

Criterion: pull the test out to run alone, or move it to run last in its module — does
the result change? If yes, it's missing a reset.

Why: this class of state is a process-wide singleton, not rebuilt per test function.
Without an explicit reset, pass/fail depends on execution order relative to other tests
in the module — green in isolation, red once something reorders the suite (a new test
added nearby, `-p no:randomly`) — and the test that goes red is often a **sibling**,
not the one missing the reset, which makes it hard to attribute.

How to apply: when a test needs to touch global state, reset it explicitly (before use,
and/or via a local teardown) rather than relying on suite ordering. Match whatever
reset pattern sibling tests in the same file already use.

---

## Every mock for a typed collaborator carries `spec=` / `autospec=True`

A mock standing in for a class the repo defines (including one passed as an
argument to the code under test) is built as `MagicMock(spec=RunContext)` or
`mock.patch(..., autospec=True)`; a bare `MagicMock()` accepts any attribute
and any call signature, so a typo or wrong call still passes. A bare
`MagicMock()` is acceptable only for a logger attribute replaced via
`instance._log = mock.MagicMock()`; asserting its `.mock_calls` is fine, as in
the logger pattern below. Every other mock the test configures or asserts
against needs `spec` / `autospec`. When a fixture already gives the test an instance, use it as
the spec (`MagicMock(spec=session)`); it still rejects attributes the instance lacks, so the
class need not become a runtime import just for the spec when the test uses it only in
annotations (apache/airflow #71072).

---

## Patch the module name inside the module under test, not a function on the shared stdlib module

Use `mock.patch("<module under test>.shutil", autospec=True)`, then assert on `mock_shutil.rmtree`.
Not `mock.patch("<module under test>.shutil.rmtree")`: that resolves to the shared module object and
replaces the function for the whole process, so unrelated calls are recorded too. This matters most for
call-count and "not called" assertions.

- Proving the fix: while the mock is active, call the function once from outside the module under test.
  The old form must go red and the new form green; do not wait for the flake.
- Limit: every other function of that module the code under test uses becomes a mock too; configure
  those it needs.

Case: apache/airflow #80106 did not touch the Git provider, but its Compat 3.4.1 job went red because a
Git bundle test's `assert_not_called()` recorded two `rmtree` calls from another provider's temp-dir
cleanup (that they came from garbage-collection finalizers is an inference).

---

## Prefer `.mock_calls` equality over `assert_called_once_with`

Default to comparing `.mock_calls` against a list of `mock.call(...)` objects
rather than using `.assert_called_once_with(...)`. Focus on the specific
child mock (`m.method.mock_calls`) rather than the root (`m.mock_calls`), so
the assertion stays on the call you care about and doesn't drag in unrelated
method dispatch.

```python
# Preferred
assert service._log.error.mock_calls == [
    mock.call("order.shipping_key is None; expected str", order_id="x"),
]

# Not preferred
service._log.error.assert_called_once_with(
    "order.shipping_key is None; expected str", order_id="x",
)
```

The list-equality form makes the expected and actual values directly
comparable in pytest's diff output and lets you express "called exactly
once, with this exact signature, and nothing else on this child" in one
assertion.

How to apply:

- When writing new tests against a `MagicMock` / `mock.patch` target,
  default to `assert mock_obj.method.mock_calls == [mock.call(args)]`.
- Pick the child-mock form (`m.method.mock_calls`) when the test is about one
  specific method; pick the root form (`m.mock_calls == [mock.call.method(args)]`)
  only when you also want to assert "no other method was called on the
  parent".
- When the logger is a read-only `@property` backed by a cached attribute
  (e.g. `self.log` backed by `self._log`), preload the cache instead of
  patching the property: `instance._log = mock.MagicMock()` before the
  action, then assert on `instance._log.<level>.mock_calls` after. See "Log
  assertion when the log IS the observable behaviour" below.

---

## Don't pin the full arguments of a standard-library `open()` call

Exception to the `.mock_calls` default above. A test that patches `Path.open` / `builtins.open` to prove "the file is read
once" does not assert `assert_called_once_with(path, mode="rb")` or an equal `mock.call(...)` list: how the standard
library calls `open` internally is not a public contract. Assert `call_count == 1` plus `call_args.args`, or assert on
`read_bytes` directly.

Case (apache/airflow #78323): Python 3.14's `Path.read_bytes` also passes `buffering=0`, so one test failed on 3.14
(1 failed, 140 passed, reproduced locally) while the PR's CI ran only 3.11 and could not show it. The suggested change
was run on 3.14 and holds.

How to apply: when writing or reviewing such a test, check whether the assertion pins keyword arguments, and run it on a
newer local Python if you have one. When CI runs fewer Python versions than `pyproject.toml` declares, this kind of
failure appears only locally.

---

## Assert on the full sequence, not head + tail

When a test asserts on iterable output (window expansion, generated keys,
list-returning routes), prefer full-sequence equality over head/tail spot
checks:

```python
# Preferred
assert list(expand_hour(period_start)) == [
    datetime(2024, 6, 10, 14, m) for m in range(60)
]

# Not preferred
members = list(expand_hour(period_start))
assert len(members) == 60
assert members[0] == datetime(2024, 6, 10, 14, 0)
assert members[-1] == datetime(2024, 6, 10, 14, 59)
```

The same applies to multi-element response collections — assert across every
element via list comprehension, not on `items[0]`:

```python
# Preferred
assert [a["is_rollup"] for a in assets] == [True, True]

# Not preferred (loses coverage when len(assets) > 1)
assert assets[0]["is_rollup"] is True
```

A head/tail/length check passes a regression that flips any interior value
(e.g. a timezone-arithmetic bug, an off-by-one in window generation).

How to apply:

- When the expected output is a fixed-length sequence, build the full
  expected list (often via comprehension) and use `==`.
- When testing multi-element responses, broaden via list comprehension
  (`[a["field"] for a in items]`) — and use a multi-element fixture so the
  assertion has something to span.
- Order matters: for `frozenset` outputs, compare against a `frozenset(...)`
  comprehension; for ordered iterables, compare against a list. Pick the
  type that pins the contract.

---

## Numeric caps need an at-cap + one-over-cap test pair

A single test on the trip path (e.g. `cap=2`, `fanout=7` → skipped) does not
distinguish `>` from `>=`. A regression that flips the comparator passes the
same test. Pin the boundary explicitly with a pair:

```python
# At-cap is allowed: cap=7, fanout=7 → all 7 rows queued, no log entry
def test_fanout_at_cap_is_allowed(set_cap, ...):
    set_cap(7)
    ...
    assert count(QueuedItem) == 7
    assert count(LogEntry, event="fanout exceeded") == 0

# One-over-cap trips: cap=6, fanout=7 → 0 rows, 1 log entry
def test_fanout_one_over_cap_trips(set_cap, ...):
    set_cap(6)
    ...
    assert count(QueuedItem) == 0
    assert count(LogEntry, event="fanout exceeded") == 1
```

Applies anywhere a numeric threshold gates behaviour — caps, retry limits,
batch sizes, age cutoffs.

How to apply:

- For any new cap-gated code path, write the trip test plus a same-shape
  "at-cap is allowed" companion.
- If a test uses a cap far below the trip point (e.g. `cap == N - 5`),
  suggest tightening to `cap == fanout` and `cap == fanout - 1` so the
  inequality direction is actually pinned.
- The pattern generalises beyond `>`: for `>=` use `cap=N` (trips) and
  `cap=N+1` (allowed); for `<` use the mirror.
- Same shape for a `max(floor, x)` / `min(ceil, x)` clamp: a single case
  sitting exactly on the floor does not pin the clamp. Pair `x < floor`
  (clamps to `floor`) with `x >= floor` (passes `x` through).

---

## Reject-path tests need one case per shape, not one representative value

Testing "this kind of input gets rejected" with a single representative value can pass
for the wrong reason: that value may trip a *different* rejection branch in the
implementation than the one the test claims to cover. The test goes green, but it isn't
pinning what its name says it is.

How to apply: first ask "what judgment is the implementation actually rejecting on?",
then check whether each param case can only reach that judgment — not some other
rejection path that happens to also fire on that value. A single-parameter generic
(`list[int]`) and a two-parameter generic (`dict[str, int]`) count as different shapes;
empty vs. non-empty container, signed vs. unsigned, finite vs. non-finite are each their
own shape too.

Case: a coercion reduced a type annotation using the **argument count** returned by
`typing.get_args()`. `dict[str, int]` passed because it has two arguments, not because
the code actually recognized it as a container — meanwhile `list[int]`, the case that
would actually misbehave, was never rejected and got silently reduced to its element
type instead. Switching to `get_origin()` was the real fix. When coverage is uncertain,
verify with a mutation canary (see the "Mutation test 作為修法驗證證據" paragraph of [`skills/strict-review/references/re-review-details.md`](https://github.com/Lee-W/maigo/blob/main/skills/strict-review/references/re-review-details.md)).

---

## Tests that stay green when the implementation is wrong

Before calling a test done, imagine the most likely wrong implementation (a clause
dropped, an argument not bound, two loops swapped, a field renamed) and ask whether the
test would turn red. Each shape below is a way a test keeps passing through that change.
Confirm every fix with one mutation: make the wrong change, and the new case must be the
one that turns red.

- **Compound condition: one case per clause.** For `if A and B:`, a parametrized test
  that varies only `A` and hard-codes `B` as true in every case locks nothing about `B`;
  deleting `B` from the condition leaves it green. List the clauses and make sure each
  has a case where only that clause is false. Look first at inputs hard-coded in the test
  body rather than in the parametrize fields: the clause they feed is the untested one.
  Add only the missing case, not every combination. Example: a "login is `token` and a
  password is present" check had three cases that all carried a password, so dropping the
  password clause was invisible and an empty password would be sent as a literal
  `Bearer None` (apache/airflow #76797).
- **A group of members: assert every member's own setting.** When a chain (fallback
  chain, middleware stack, handler list) holds members that each carry their own
  configuration, and the scenario is "first fails, second answers", reading only the
  answering member's marker leaves the failed member's configuration unchecked; building
  it wrong (an identifier of `None`) stays green. Assert over the whole group, for
  example compare `[m.attr for m in members]` with the expected list. If the member type
  is only a base class statically, filter with `isinstance` first; a member of the wrong
  type shortens the list and the same assertion still fails (apache/airflow #76801).
- **Drop a version `skipif` once the dependency floor covers it.** A
  `skipif(<field missing>)` written for an old dependency version never fires after the
  declared lower bound guarantees the field. Worse, its condition still probes for the
  field, so when upstream renames it the test is skipped while production code that
  depends on the old name (a `pop("<field>")`, say) silently stops working. When you
  raise a dependency's floor, search the tests for `skipif`, `importorskip` and `hasattr`
  branches conditioned on that dependency's fields or APIs and delete the ones the new
  floor makes dead; don't write a new one the floor already covers. Afterwards confirm
  the test is PASSED rather than SKIPPED, and that no import is left unused
  (apache/airflow #76801).
- **A documented call form is tested the documented way.** When the docs tell users to
  pass a class or function as a factory or callable, the test passes it the same way.
  Bind test-only arguments (a mock transport) with `functools.partial(X, transport=...)`,
  not a lambda that re-maps the arguments by hand: the lambda never exercises the real
  signature, so renaming a parameter that the caller passes by keyword would break the
  documented usage while the test stayed green. Check whether the caller invokes the
  factory positionally or by keyword and keep that form (apache/airflow #76802).
- **Ordering, loop order, swallowed exceptions.** Test data for a sort should be
  deliberately arranged so the wrong ordering differs from the expected one; names that
  already sort alphabetically make a test pass when only the sort key is wrong
  (apache/airflow #71072). When two nested loops decide precedence (specific rule before
  catch-all), arrange the data so swapping the loops turns the test red (apache/airflow
  #76999). A test for "the exception is swallowed so the flow continues" must assert that
  the flow did continue (the next tick still created its run), not only that nothing
  raised (apache/airflow #71072). Negative `caplog` or structured-log assertions need the
  full event string; see the structured-log capture note in the log-assertion section
  below.
- **A process shutdown order is pinned with a fake process, not a real child.** To lock an
  ordering such as "after terminating the process, read its stdout to EOF, then `wait()`",
  a test that launches a real subprocess is not deterministic: the outcome depends on OS
  scheduling and pipe buffer size. Under mutation (the three lines that read to EOF removed)
  such a test stayed green on two runs and gave different results across three, until the
  verification hit its retry limit. Build the fake from
  `create_autospec(asyncio.subprocess.Process)` with its `stdout` from
  `create_autospec(asyncio.StreamReader)`, and make `wait()` complete only after stdout has
  returned `b""`, so "wait without reading", "wait before reading" and "read only once" all
  time out. Patch the shutdown timeout constant to a small value (it only bounds how long a
  failure takes) and assert the end state (terminated, EOF read, `wait()` finished) with no
  timing threshold. Do not mock the shutdown function under test; replace only the process
  object and the function that sends signals. A real-subprocess integration test may stay, but
  is not the only guard for this behaviour. Confirm with one mutation: remove the pinned lines
  and the fake-process test fails on every one of several consecutive runs.
- **`pytest.raises(match=...)` that must prove nothing was appended anchors the end.**
  `match` uses `re.search`, so it matches a substring. When the implementation appends content
  to a message under a condition (`if body.get("error"): message += ...`) and the test covers
  the side where the condition is false, a short fragment such as `NoneType` also matches the
  longer message, so removing the condition leaves the test green. For the cases without the
  appended part, write the whole message ending in `$` (escape the periods), for example
  `r"'items' of type NoneType, expected a list\.$"`. Mixing substring and anchored patterns in
  one parametrize is fine; change only the params that must lock the end. Confirm with one
  mutation: make the condition unconditional and the anchored case must fail (apache/airflow
  #76802, where a reviewer showed two cases passing with the condition removed).
- **Reviewing someone else's test.** Name the one-line change that would leave the test
  green (for example "this passes if `== 404` is loosened to `>= 400`") and ask for the
  extra case, with the concrete case spelled out (apache/airflow #73926, #76918). A gap
  that is pure mock plumbing (a mocked helper would pass even if a flag were dropped) was
  marked non-blocking by the maintainer who raised it (apache/airflow #76806). That is a
  single data point, so whether a plumbing-only gap should be a nit or a must-fix is not
  settled; treat the nit as the default and raise it to must-fix only when a flag's
  default would make the behaviour go silently wrong.

---

## An async generator stopped after one `__anext__()` never runs its `finally`

A test that calls `await gen.__anext__()` once and stops leaves the async generator suspended at its `yield`, so the
`finally` block does not run and the resource (client, connection) stays open until garbage collection or forever. An
assertion that the close was awaited is then unreliable.

1. Run the generator to the end before asserting release: `async for` or `[e async for e in gen]`.
2. Or change the design: move the loop into a helper that returns the event, and let the generator only
   `yield await helper()`, so the resource is released before the event is handed over.

---

## Once logic moves to a shared helper, delete the caller tests that repeat it

After logic is extracted into a shared helper that has its own test module, delete the
tests in each caller's module that repeat the helper's cases one for one. Keep only the
assertions specific to the caller, such as which step its message names. A test with no
assertion of its own that runs the same path as every other test in its class goes too.

How to apply: when a refactor creates a shared helper plus tests for it, grep the caller
test modules for cases that now duplicate the helper's and remove them in the same PR.
A fallback for error detail that moved into a shared utility with its own test class,
while the caller kept a parametrized test with the same four cases, was flagged for
removal (apache/airflow #76802).

---

## Prose-guard tests need a bounded window and both directions

Tests that guard "does this documentation section list the right N items"
have three independent gaps — any one of them lets the test look like a
guard while actually passing a broken edit:

1. **Unbounded slice.** Extracting the section via `text[start:]` (no upper
   bound) cuts from the marker to the **end of the file**, not to the end of
   that section. Removing the item under test from that slice, then
   re-adding it anywhere further down the file, passes. If the section under
   test happens to be the last one in the file, this gap produces no visible
   symptom until something reorders the file later.
2. **One-directional assertion.** `all(item in section for item in
   expected)` only catches **under-listing** — an item silently dropped. It
   says nothing about **over-claiming** — the section naming an item it
   shouldn't. For a customer-facing page, over-claiming is usually the worse
   defect (a false claim, not just an omission).
3. **Red-only mutation check.** Confirming the test goes red when the
   guarded content is broken only proves the test isn't a no-op — it does
   not prove the test tolerates unrelated edits, i.e. that it hasn't been
   over-corrected into "any edit turns this red."

How to apply during review:

- For gap 1: the slice must stop at the **next same-level marker**, not run
  to EOF — `end = text.find("\n<next-marker>", start); text[start:] if end
  == -1 else text[start:end]`. Normalize whitespace before comparing
  (`" ".join(chunk.split())`), otherwise a name that wraps across a line
  break produces an unexplained failure.
- For gap 2: require a reverse assertion — `others = full_set - expected_set
  - {self}`; none of `others` may appear in the section. Before trusting a
  substring-based reverse check, verify the full set has no member that's a
  substring of another (e.g. `"AWS Bedrock"` ⊂ `"AWS Bedrock Mantle"`,
  `"OpenAI"` ⊂ `"Azure OpenAI"`) — if it does, require a boundary-aware match
  instead of bare substring.
- For gap 3: every red-mutation case needs a paired should-stay-green case —
  an edit that changes something adjacent but immaterial (reorders the
  section, adds an unrelated same-level item elsewhere) — and that case must
  still pass.
- Check all three independently. Passing two of the three while failing the
  third still leaves the guard useless in that one dimension. Related: the
  "Numeric caps need an at-cap + one-over-cap test pair" entry above is the
  same "pin both directions of a boundary" discipline applied to numeric
  thresholds instead of prose sections.

---

## No thin one-use test helpers; assert only the decided value

Don't add thin helper functions to a test for one or two uses — e.g. a
wrapper around a single `datetime(...)` construction, or a builder that
reconstructs the full expected object and is then reused to build the
*input* too. Use module-level constants + inline literals instead. And
assert only the value the function under test actually decides, not a fully
reconstructed object — derived fields are often already covered by sibling
tests, so rebuilding them in the new test just adds an indirection that
obscures what's being pinned.

How to apply: default to module constants + inline literals in
`pytest.param`; in the assertion, pin the one field the branch logic
produces (e.g. `assert info.run_after == expected`) plus the `None` /
not-applicable case. Let sibling tests own the derived-field / round-trip
coverage. Reach for a helper only when it removes real, repeated complexity
— not to shave one line.

---

## Minimize forced churn on an existing test; add a new test for new behavior

When a behavior change forces an existing test to change, keep that
existing test's diff to the **forced minimum** — stay as close to the
original form as possible (same assertion style, only the values the change
actually moves) — and add a **separate, focused new test** for the new
behavior. Don't rework the existing test's assertions into a more elaborate
version "while you're in there."

A large rewrite of an existing test is easy to challenge in review and hides
what actually changed — a reviewer can't tell which part of the diff is
"forced by the behavior change" versus "opportunistic cleanup."

How to apply: diff the existing test against its prior form; revert any
assertion restructuring back to the original shape and change only the
forced values; put the genuinely-new behavior in a new named test (e.g.
`test_..._uses_timetable_timezone`) that asserts it directly.

---

## Verify before aligning a test to new production behavior

When a test goes red because a **production** code path changed behavior (not because
the test itself has a bug), don't accept a code comment or "this looks intentional" as
grounds for realigning the test's expected value. Trace to the actual runtime consumer
and verify the new behavior is genuinely harmless first — **especially for
credential / authentication fallback logic**, where "the test is now wrong" and "the
production change silently broke a fallback" look identical from the test's diff alone.

Case study: a migration dropped a credential fallback (a connection-id default); a test
asserting the old fallback started failing, and rewriting it to match the new
(fallback-free) expectation looked like the obvious fix. Before touching the test, the
real runtime consumer of that value was traced to confirm the empty value takes the same
path as "unset" there, so dropping the fallback was actually safe. Without that trace,
"the test is green" would have been mistaken for "the change is verified."

How to apply: when a test failure traces back to a recent production commit (not a bug
in the test itself), find that value's actual runtime consumer and verify the behavior
change has no real user impact **before** changing the test's expected value — treat
credential/auth fallback paths as the highest-scrutiny case of this pattern.

---

## A missing fixture is not "can't test" — build one

A test/QA case that merely lacks a shipped example fixture (e.g. an example
file) is **not** "can't-test" or "deferred" by default. The default action is
to build the smallest purpose-built fixture and actually run it.

"Needs a fixture" and "cannot be verified" are two different things —
collapsing the former into the latter reads as giving up before trying the
straightforward option.

How to apply: only classify a case as deferred when it is genuinely
unit-level-unreachable, parse-time-only with no observable hook otherwise,
or requires infrastructure that doesn't exist yet. Otherwise build the
fixture: behaviour cases can share one importable file; parse-time negative
cases each need their own file (since the test is "does this fail to
import"). Verify the fixture actually parses/runs before claiming it's
ready.

---

## A test double gated by a value it can't produce should emit that value directly

When the code under test is gated by a computed value the test double
doesn't know how to produce — a cost/usage figure looked up from a
real-world pricing table by model name, a checksum, a signature — don't try
to make the double satisfy the real computation. Make the double emit the
gating value directly in its response.

Case study: pydantic-ai's `UsageLimits(cost_limit=...)` checks
`RunUsage.cost`, normally computed by `genai-prices` from the model's *name*
against a pricing table. A test's `FunctionModel` isn't in that table, so
its cost is always `0` — "set a tiny `cost_limit` and confirm it trips"
never triggers, no matter how small the limit is. The fix is having the
fake model's response report its own cost directly, bypassing the pricing
table:

```python
def _priced_model_fn(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
    return ModelResponse(
        parts=[TextPart(content="the answer")],
        usage=RequestUsage(input_tokens=100, output_tokens=50, cost=Decimal("0.10")),
    )
```

`Agent(FunctionModel(_priced_model_fn)).run_sync(..., usage_limits=UsageLimits(cost_limit=Decimal("0.05")))`
then raises `UsageLimitExceeded` as expected; `run_sync` and async `run` share
the same graph path, so no separate recipe is needed for either.

Two adjacent traps when writing this kind of test: pydantic-ai's comparison
is strict `>`, so `cost_limit` exactly equal to the actual cost is
*allowed*, not tripped — don't write a boundary test expecting a trip at
equality. And match the assertion message against something that
identifies *which* limit fired (e.g. `r"cost_limit.*0\.05"`), not just the
number (`r"0\.05"`), since a bare-number match can't distinguish which kind
of limit tripped when a test exercises more than one.

How to apply: before reaching for a fake object's "real" computation to
satisfy a gating check, ask whether the fake can just declare the gating
value in its own output instead — this generalizes beyond pydantic-ai to
any test double blocked by a value it would otherwise have to genuinely
compute.

---

## Log assertion when the log IS the observable behaviour

A repo rule such as "do not use `caplog` in tests, prefer checking logic and
not log output" is a *preference for behaviour checks over log scraping*, not
a blanket ban on log assertions. When a code path's
stated purpose is "skip and explain to the operator," the log entry **is**
the observable behaviour, and dropping the log assertion drops the test's
value.

The cleanest way to verify it: mock the logger directly and assert on the
call signature via `.mock_calls` (see "Prefer `.mock_calls` equality" above),
instead of substring-matching `caplog.text`.

```python
# .log is a read-only @property backed by self._log — preload the cache to mock.
service._log = mock.MagicMock()
with mock.patch.object(service, "_load_config") as mock_load:
    service.process([order], session)

mock_load.assert_not_called()
assert service._log.error.mock_calls == [
    mock.call("order.shipping_key is None; expected str", order_id="..."),
]
```

Dropping a `caplog.text` assertion outright — reading "no caplog" as "don't
assert on logs at all" — is a misreading of the rule. If the test exists to
prove a scheduler (or other component) tells the operator *why* it skipped,
a mock-only check that never inspects the log call leaves the
operator-visibility invariant unverified. The fix is structural (mock the
logger, assert on call args), not deletion.

How to apply:

- Ask "is this log entry part of the contract this test exists to defend?"
  before dropping a `caplog`-style assertion. If yes, replace it with logger
  mocking — don't delete it.
- When `.log` is a `@property` with no setter, set the backing attribute
  (`instance._log = mock.MagicMock()`) directly —
  `mock.patch.object(instance, "log")` fails with "property has no
  deleter".
- Use the `.mock_calls` form: `assert instance._log.error.mock_calls == [mock.call(msg, kw=v)]`.
- The blanket "no caplog" rule still applies to the common case where a test
  scrapes log text to verify behaviour that could be verified directly (a
  state change, a return value, a side-effect on a model). The exception is
  operator-visibility — diagnostic logs that have no other observable
  channel.
- **When the test uses a structured-log capture helper, assertions must use
  the full event string, not a prefix.** First check whether the helper's
  `in` is an exact match or a substring match. If it is an exact match,
  `"only the prefix" not in capture` is always true and the assertion is
  decorative. Extract the full log message into one module-level constant and
  reuse it in every `in` / `not in` / `e.get("event") ==` check. Before
  writing or reviewing any `not in capture`, confirm the string is the whole
  event, then run one mutation (make the log actually fire) to confirm the
  assertion turns red.

---

## Prefer pytest style over `unittest.TestCase`

Write tests in pytest style — module-level functions with plain `assert`,
not classes inheriting `unittest.TestCase` with `assertEqual`/`assertTrue`/
`assertIn` methods.

Why: the user explicitly asked for tests to be written in pytest style
(plain `assert` + fixtures), not `unittest.TestCase` / `assertEqual` and
friends — this is a stated preference, not a house style invented for this
guide.

```python
# Preferred
def test_parses_valid_config():
    result = parse_config(SAMPLE)
    assert result.name == "x"

# Not preferred
class TestConfig(unittest.TestCase):
    def test_parses_valid_config(self):
        result = parse_config(SAMPLE)
        self.assertEqual(result.name, "x")
```

How to apply:

- Assert with plain `assert x == y` / `assert cond`, not `assertEqual` /
  `assertTrue` / `assertIn` and friends.
- Use fixtures (`tmp_path`, `monkeypatch`, `@pytest.fixture`) instead of
  `setUp`/`tearDown` and `mock.patch` context managers.
- Write tests as module-level functions, not `unittest.TestCase` subclasses.
- If the repo's runner is still `unittest discover`, migrating requires more
  than the test files themselves: add pytest as a dev dependency, set
  `[tool.pytest.ini_options]` (usually `pythonpath = ["."]` so imports
  resolve — `unittest discover` relies on cwd for that instead), and switch
  CI from `unittest discover` to `uv run pytest` (or the repo's equivalent).

---

## `MagicMock(spec=[])` does not guarantee attribute absence

`MagicMock(spec=[])` means "mimic an empty list's interface" — it does not
mean "no attributes." `dir([])` is what `MagicMock` actually consults to
decide which attributes are allowed, so `spec=[]` behaves like "the full set
of `list` attributes," not an empty spec. Relying on it to make
`getattr(mock, "attr", default)` fall back to `default` is unreliable across
mock versions.

How to apply: to make a specific attribute genuinely absent from a mock, use
`MagicMock(spec=["allowed_attr_1", "allowed_attr_2"])` — list the attributes
that **should** be present. `hasattr(mock, "missing_attr")` then reliably
returns `False` for anything not in that list.

---

## Tests must not fire real external side effects

Tests must never trigger real external side effects — system notifications,
subprocess calls, writes to the user's home directory / config files. Any
code path in the system under test that can cause a side effect must be
mocked or no-op'd, with an **autouse fixture** as the module-level backstop
so the whole test module defaults to hermetic.

Why: an integration-style test (one that constructs an app object and drives
a reload/refresh path) is the easiest place to accidentally hit a real side
effect, because the code path that fires it usually isn't the thing being
directly tested — it's incidental to building the test fixture. A test that
builds an app and calls its reload path, without mocking the notification
call inside it, can end up sending a real OS-level notification on every
test run; running the failing test repeatedly during debugging multiplies
into a pile of real notifications with no test-level indication anything is
wrong.

How to apply:

- Integration-style tests (constructing/mounting/reloading an app object) are
  the highest-risk spot for incidental real side effects — add an autouse
  fixture in that test module that no-ops the side-effect entry point (e.g.
  `monkeypatch.setattr(app_module, "send_notification", lambda *a, **kw: None)`).
- Don't let tests depend on the machine's real config file (`~/.config/...`);
  inject a default config object via an autouse fixture instead, otherwise
  test behavior drifts whenever the local user's config changes.
- An unexplained side effect outside the test itself (a stray notification, a
  file that changed) is a signal to suspect the test suite hit a real code
  path — check for a missing mock before assuming the environment is at
  fault.

---

## Mocking the resolver removes the guard entirely

Tests that mock the resolver/factory (`infer_model`, `resolve_backend`,
plugin loaders, URI dispatchers) only prove kwargs were assembled and
forwarded — not that the string values themselves are valid. Under a mock, a
string is an opaque token; swapping in any value produces the same assertion
result. A docstring/placeholder that advertises a value the installed
library no longer accepts can go unnoticed indefinitely, because no test in
that mocked suite will ever turn red.

One layer deeper, the same failure shows up in the data source a drift
tripwire reads: it must be the source runtime actually consults, not
whichever is easiest to parse. A source that's never read at runtime
produces a tripwire that stays green forever while the value users actually
see is wrong. Example: a UI placeholder is read at runtime from a config file,
and a legacy code path that supplied it is shadowed whenever the file defines
the field; a tripwire built on the legacy path guards a string nobody ever
sees.

Discriminating power must be verified **per source**, not once combined:
flip each source back to a bad value independently and name which assertion
turns red for each. If only one source's mutation moves an assertion, the
other source isn't wired in — that's a test defect, not a coincidence.

Asserting what a mocked hook's downstream call (e.g. `run_sync`) received
only proves "the argument was forwarded" — not that the code consuming it
actually honors the value. An upstream reviewer has pushed back on exactly
this pattern before, on the grounds that passing the assertion establishes
nothing about what happens once that value reaches the code that actually
consumes it. Give behavioral evidence instead — swap in a real object (e.g.
wire a real agent/model into the same patched constructor) so the assertion
exercises real downstream logic, not a mock's echo.

Why: all three are the same shape — the mock or the wrong data source
removes the one thing the test was supposed to guard, while the test suite
keeps reporting green.

How to apply during review:

- A resolver/factory mock in the test under review → ask "what proves the
  *string values* are valid, not just forwarded?" No answer → push back for
  an unmocked drift tripwire.
- Any drift tripwire → ask "which source does runtime actually read?" before
  trusting it; a deprecated or shadowed source guards nothing.
- Demand a mutation check **per data source**, not one combined pass.
- A test that only asserts `mock.call_args` on a mocked hook/dependency is
  not behavioral evidence; ask for a real-object substitution or an
  integration path.
- A query-count / N+1 test that mocks a downstream collaborator proves the
  count only for the layer under test; the mocked path's per-row queries are
  invisible, so scope the claim to that layer (review check in
  [`strict-review` claims-and-evidence-checks](https://github.com/Lee-W/maigo/blob/main/skills/strict-review/references/claims-and-evidence-checks.md)).

---

## A fixture returning the same constant everywhere makes paired-field assertions vacuous

When a field returns the same constant from every fixture, asserting on it in a
**paired** way (`from`/`to`, `src`/`dst`, before/after) compares the value against
itself — swapping the two lines in production code that assign them would still pass.
This kind of assertion looks solid on review (it checks the tag together with the full
`call_args_list`) but it only proves "this key was emitted," not "the value came from
the right source."

How to apply: give the fixture an additional kwarg with a default value (existing call
sites need zero changes), and make only one side of the pair use a distinct value; then
run a mutation canary (swap the two production-code values) to confirm the test actually
turns red. When reviewing metric tags, event fields, state-transition fields, or
source/destination fields, ask first: "are these two values actually different in the
test?"

---

## After a path-function migration, green does not prove the join logic is tested

When a change touches a function that **joins a base path with a per-cwd part**,
existing tests can keep stale assumptions from the old layout (for example
building `cwd = tmp_path / "repo"` for a subdirectory the new layout no longer
has) and still pass. The cause: joining with an absolute path overrides the left
side (`Path("/a") / Path("/b/c") == Path("/b/c")`), so a test that monkeypatches
the base to an **absolute** path makes `cwd` irrelevant to the result. The test
is green and never exercises the join.

How to apply: after a path migration, green is not enough. Also verify that

1. the monkeypatched base is a **relative** path, so the join is actually
   computed, and
2. the test's `cwd` layout matches what the new logic expects (e.g. the state
   directory sits directly under `cwd`, with no leftover intermediate layer).

A stale-setup test that passes is the same family as "a verifier missed the
drift, so it passed silently" — ask what would make the test go red, and check
that the migration's core line is on that path.

---

## Parity tests need a one-sided mutation, not just "break both"

When a test's property is "two paths agree" (two readers, SDK vs core, old vs new API, cache vs
raw query), a mutation canary that breaks the shared logic makes **both sides drift together**:
the assertion can stay green, or go red for a reason other than parity. A parity test is most
often vacuous because each side asserts against the same hard-coded constant
(`assert a == {"x"} and b == {"x"}`), which never reacts when both sides move together.

How to apply: mutate **each side alone** and confirm the test goes red *because the two sides are
unequal*. For example, a test that two readers (one reading the working tree, one reading a
tagged release) agree on which items are excluded is only shown to discriminate by two one-sided
mutations: dropping the filter on one reader only, then on the other only. The "shared predicate
always returns `True`" mutation only proves the predicate is used. When two tests cover one bug,
also name which assertion turns red for each (see the mutation-canary rule above).

---

## Assert contract fields on the model, not on a validator's returned payload

A common validation wrapper looks like:

```python
def _validate(model_type: type[BaseModel], payload: dict) -> dict:
    model_type.model_validate(payload)
    return payload  # the input dict itself, never passed through the model
```

Field assertions on its return value check "the key I just put in is still there", not model
behaviour: `assert "field" not in validated[...]` is **always true** (changing the model default
never turns it red), and `assert validated[...]["field"] == value` only discriminates on whether
`model_validate` raises (e.g. `extra="forbid"` rejecting an undeclared field). A test named
`round_trips` / `preserves` on top of that is mislabeled.

How to apply: assert on the model class so the value really goes through parsing —
`Model.model_validate(payload).field is None` / `== value`. Do **not** "fix" the test by making the
wrapper return `model_dump()`: that injects every default (`False`, `None`) into each output and
changes behaviour for all downstream generated files; returning the input payload is usually
deliberate. Whenever you see a `validate_*(payload)["..."]` chain, check what the function returns
first. A file with one such assertion usually has more, including older ones. In one reviewed
change the first round only renamed the sibling test without changing its assertion — a reviewer
flagged it as the same defect in a new coat.

---

## Wire-contract tests keep string literals

When producer and consumer share a string contract across a serialization boundary (metadata DB,
queue, HTTP payload) and you introduce a shared `Enum` / `Literal`, change the production code to
use the type but **leave the tests on bare literals**. The tests assert the value that actually
crosses the boundary; rewriting `== "timeout"` to `== Reason.TIMEOUT` makes the assertion
tautological (green whatever `TIMEOUT`'s value becomes) and loses the free guard that pins the
enum's `.value`. A `git diff --name-only` that shows test files means the change went wrong.

State the protection boundary honestly: the type only catches typos in **member references**
(`Reason.TIMOEUT` is an `attr-defined` error). If the payload value type is `Any`, a bare
`"timoeut"` still type-checks. Run the canary in both directions (misspelled member → red;
misspelled bare string → expected green) before concluding.

Python details (verified, not inferred):

- For `class X(str, Enum)`, `hash(member) == hash(value)`, so `{X.A: v}.get("a")` hits and dict
  annotations can stay `dict[str, ...]`.
- Don't add `__str__` just because a sibling enum has one: without an override `str(X.A)` is
  `"X.A"`, but only add it if a caller needs it — otherwise it is untested dead code.

---

## A key that decides resource sharing needs one test per component

When a key decides whether a resource is shared (stream, connection, cache), every component field
of the key needs a test that differs from the baseline in **only that field**. If dropping a field
from the key leaves the suite green, that is a coverage gap. Example: a shared stream key could
lose its connection-id field with all tests still green; the fix was a test that varies topics and
connections separately. (Single-case evidence so far — treat as a cheap checklist item, not a
settled pattern.)

---

## Tests for "old behaviour removed" must use the real value from the previous release

When testing that an old name / value / behaviour is gone in the new release, take the old value
from the previous release tag (`git show <tag-of-previous-release>:<path>`), never from memory. A
value that never existed fails "now" in every version and proves nothing. When delegating the
check, require the verifier to confirm the old value against the tag. Example: a test used
`old-name-with-hyphens` as the "old config key", but the previous release actually said
`oldnamewithhyphens`; the negative half failed with "unknown key" on every version and even passed
one fresh-context verification round before being caught.

---

## Paired fetch + count queries share one predicate helper, with a decoy test per predicate

When a fetch query and a backlog-count query each hand-write their `WHERE`, the count drifts and
drops conditions. Example: a backlog count omitted two
status flags that the fetch query filtered on, so paused items inflated the backlog and raised false
alarms.

How to apply: extract one verb-named helper that returns the predicate tuple (e.g.
`_build_pending_filters`) and use `.where(*...)` in both queries. Then write one
**decoy test per predicate**: create the data, then flip a single flag. Mind DB constraints when
flipping — a CHECK constraint may forbid two flags being set at once. Apply whenever you add or change a fetch-then-count query pair.

---

## Inserting a new test class between a decorator and its class steals the decorator

When a diff adds a test class at a point that sits between an existing class's
`@pytest.mark.skipif(...)` (or other class-level marker) and its `class` line, the
decorator silently re-attaches to the **new** class and the original class loses its
guard. The failure is invisible wherever the environment is newer than the guard's
threshold: example — new classes were inserted between a
`skipif(sys.version_info < (3, 11))` and the class it guarded; the local run (a newer
interpreter) was fully green, and only the old-version CI jobs went red.

How to apply: when a diff adds a test class, read the lines directly above and below
the insertion point and confirm every pre-existing decorator is still attached to the
class it was written for; give each new class its own `skipif` where it needs one.
Don't rely on the local run — it can't reproduce this when the local environment is
newer than the compat matrix.

---

## A drift-guard test must be green in the commit that introduces it

When a multi-commit PR adds a "every X must have an entry" drift-guard test, the commit that
introduces the test must also add every data entry and doc row that already exists at that point.
Otherwise that commit fails when checked out alone (bisect, cherry-pick, per-commit CI), and the
reviewer will ask for the entries to be folded into the earlier commit.

Case: a registry-list guard test landed in one commit while the data entry and the doc row for one
registry item were added in the next commit.

How to apply: for each commit that adds a guard test, run the guard against that commit's tree, not
only against the branch tip.

---

## A test that depends on a third-party SDK's private module must fail, not skip, when the path is gone

When a test needs a private path of a third-party SDK (for example to reach a real server because
two major versions of a dependency differ), a failed import or a missing attribute must
`pytest.fail`, not `pytest.skip`. A skip turns the whole group into silently skipped tests the day
the SDK renames the path, CI stays green, and nobody sees the coverage gap.

How to apply: in the test helper, separate "SDK not installed" (the existing optional-import
handling) from "installed but the private path is missing". Only the second case fails, and the
message states what was not found and where to update it. Add a comment in the test saying why it
touches a private path at all.

---

## A tripwire test must fail for the drift it claims to catch, and its name must describe the component

Two checks for drift-tripwire tests, both found on one SQL validator's tripwire matrix.

1. **Ask where the assertion actually fails.** An assertion that fails at import time, whose alias
   still resolves, or that is short-circuited by an upstream guard (for example a top-level type
   check) has no power to detect the drift it names. In the reviewed case most of the write
   statements in the matrix were rejected by the top-level type check before reaching the
   deny-list under test, and a deny-list entry only mattered under an option the matrix never
   enabled. How to apply: remove one deny-list entry (a mutation) and name which assertion turns
   red; keep only tests where one does.
2. **Name the test after the component's own behavior.** A name or docstring must not credit the
   component with a rejection that only a downstream function performs. If the validator accepts a
   construct and only a later reference-collection step flags it, a name like `..._rejected` is
   false; name it for the real condition (`..._flagged_only_when_<option>_is_set`) and pin the real
   acceptance with an explicit assertion.

## Asserting on a very large string: split into short assertions that never diff the big object

When a test must verify a string hundreds of thousands of characters long (a truncation result,
a repeated emoji), don't write `assert (kept == expected) is True` and don't compare the whole
string with `==`. pytest still diffs the two huge strings on failure — even inside `(...) is True`
— so the regression shows up as a timeout kill instead of a red test. Split it into the smallest
checks that pin the property, for example `kept[0] == "a"` and
`set(kept[1:]) == {"\N{GRINNING FACE}"}`.

How to apply: find the smallest checkable shape of the property (first element, element set,
length bound) so a failure only diffs a small object; then run one mutation canary and confirm it
fails fast **and name which assertion turned red**. A comment, if any, states only the concrete
constraint (a whole-string comparison makes pytest diff a huge string on failure); don't claim
"fails fast" unless you measured it.

## Don't assert a class attribute equals a literal

Don't write `assert SomeClass.allowed_fields == ("a", "b")` (or the same
pattern for any other class attribute / constant). It only fails when
someone edits the attribute and the assertion separately — it restates the
source line rather than testing behavior.

Test the behavior the attribute drives instead: if the attribute lists the
fields a renderer processes, assert the fields actually render as expected
after calling the renderer.

The diagnostic question is "under what circumstances does this assertion
fail?" — if the only answer is "someone changed the source without updating
the test," it has no discriminating power.

Before deleting an existing literal-equality assertion in favor of a
behavior test, check whether it covers something the new behavior test
doesn't (e.g. `allowed_fields == ("file_id", "endpoint", "metadata")` asserts
`file_id` is present, which a render test might not exercise). If that gap is
pre-existing behavior and the repo's convention is not to backfill tests for
existing logic, leave it untested; if the change introduced it, add a
behavior test for it before deleting the literal-equality assertion.

The input side of the same problem is "Test the shipped config, not a copy of it" below.

## Test the shipped config, not a copy of it

When production code ships a configuration object or constant (a default parameter set, a list of
accepted values, an ordered lookup list), the test reads it from that object. A test that passes its
own equivalent list, or retypes the constructor literal (`Param(1, ...)`), stays green when the
shipped one is wrong, because nothing exercises it.

For each input in a test, ask whether it comes from the shipped object or was written by the test. If
the latter and production has the same config, take it from production (for Airflow, run the task with
`dag.params`). Confirm with one mutation of the shipped config (remove an entry, or reorder it when
order matters): a test must turn red. Cases: apache/airflow #79471 (own tag list), #78892 (retyped `Param`).

This is about inputs. The assertion side is "Don't assert a class attribute equals a literal" above;
input *shape* is
["Tests must feed production-path inputs"](https://github.com/Lee-W/maigo/blob/main/skills/airflow-aware/references/review-checks.md#tests-must-feed-production-path-inputs-not-pre-aligned-ones--the-partition-backfill-tz-case).

## A hand-written stub shape can't contradict the docstring it copies

When a test stubs a third-party object's serialization method
(`model_dump` / `to_dict` / `dict()`) and hand-writes the return value, that
hand-written value is also the assertion's expected value — so it can never
disagree with anything the docstring claims about that shape. The docstring
and the test end up agreeing on a shape the upstream SDK never actually
returns, and CI stays green. `spec=` only constrains the interface (which
attributes/methods exist), not the data shape.

Fix: for a plain value object (pydantic model, dataclass, attrs class),
construct a real instance and let upstream decide the shape; reserve
mocking for actual I/O boundaries (client, connection, hook). Before
switching to a real instance, confirm it works across the supported version
range — if the package's model uses `extra="allow"`, pass fields that are
only required in newer versions too, so the same literal expected dict holds
against both the pin floor and latest. Don't paste a full literal dump into a
*doc* (fields can be added between versions) — that level of literal detail
belongs in the test, not the docstring. If replacing the mock removes an
assertion's discriminating power (e.g. an all-int payload makes
`mode="json"` and the default dump identical), don't reintroduce the mock
just to keep that assertion.

Example: a stub for a usage object's `model_dump` was hand-written as a flat
dict; the real SDK object nests two levels deep. The docstring copied the
same flat shape, so a user following it hit a `KeyError`.

## A deliberate-typo test value can collide with codespell's dictionary

Applies when the repo runs `codespell`. When an invalid-input test case's
value is a *deliberate misspelling* (e.g. a typo'd enum value, to prove
construction raises), the hook will flag it if that typo happens to be a real
dictionary entry — `foward` is in codespell's dictionary (`foward ==>
forward`), so `pytest.param("foward", ...)` fails the hook.

Fix: pick a misspelling that is **not** in the dictionary (e.g. `forwrd` — a
dropped letter, not a known typo) rather than whitelisting the word in the
repo's wordlist — whitelisting suppresses legitimate catches elsewhere in the
repo. Verify a candidate first with `uvx codespell <file-or-scratch>` (exit
0 = unflagged). The test only needs *an* invalid value; it doesn't need to be
a realistic misspelling of the valid one.

---

## Unix domain socket paths in tests are length-limited: don't build them under pytest's `tmp_path`

A unix domain socket path is limited to about 104 bytes on macOS (`sockaddr_un`) and 108 on
Linux. pytest's `tmp_path` is a deep directory that often exceeds that, and the failure is
subtle: `bind` fails, the socket file never appears, and the server process looks alive while
nothing can connect.

How to apply: for a test that opens a unix socket (for example `nvim --listen <path>`), create
a short directory with `tempfile.mkdtemp()` (it lives directly under the system temp dir),
put the socket there, and clean the directory up yourself (a fixture with `yield` plus
`shutil.rmtree`). If a socket-based test hangs or can't connect only on some machines, check the
path length first.

## A reviewer's concrete repro case becomes a named parametrize case, even if it already passes

When a review thread gives a concrete repro (input and expected value), add it as a parametrize case named for the scenario (for example `<zone>-<direction>-<scenario>`) even if the current head already handles it, and name the case id in the reply. First derive the expected value with your own oracle instead of copying the reviewer's. Then check the case goes red on the base branch; if it does not, it is a guard test, and the reply says which mutation it blocks.

## Pydantic `HttpUrl` fields: construct the value explicitly in typed test code

Scope: only a repo whose mypy runs **without the pydantic plugin**. A pydantic model with an
`HttpUrl` field accepts a plain `str` at runtime (pydantic coerces it), but without the plugin mypy
reports `incompatible type "str"; expected "HttpUrl" [arg-type]`. In module-level constants and
annotated functions, write `Model(url=HttpUrl("https://example.com/a"))`. Unannotated functions
aren't type-checked, so a bare `str` there passing mypy doesn't make it legitimate.

## A `# type: ignore[arg-type]` needed to feed a documented value means the signature promise is wrong

When a test needs `# type: ignore[arg-type]` to pass a value that the docstring, the docs or the changelog promises is accepted (for example a docstring saying `None` is accepted while the annotation is `str`), the defect is the signature and its documentation disagreeing, not the test. Make the annotation, the docstring and the docs state the same promise: either widen the type, or drop the promise and record it in the changelog. Do not leave the `ignore` in place so the test passes.

## Every parametrize case must go red when the fix is removed

Each case of a parametrized regression test has to distinguish "fix present" from "fix absent": remove the fix and that case must turn red. A case that is green either way is dead weight; delete it or replace it with a behaviour assertion (for example `pytest.warns`). Prove it with a mutation run, not by reading the test names. Case: apache/airflow #76793, where the `[False]` and `[True]` cases both passed without the fix and only the signature test went red under mutation.

## A test for a pass-through parameter asserts what the client actually received

When a method exists to hand a timeout (or a request body) to an HTTP client, assert the value the client's transport saw: assert the timeout the transport actually received equals the one passed in, and the full decoded body, not one key of it. A handler that raises a timeout error whose message interpolates the same argument passes even if the method silently falls back to the client's default timeout, which is the failure the parameter exists to prevent. After writing it, mutate the pass-through (swap the timeout, add a body key) and name the assertion that goes red. This applies to pass-through parameters, not to every HTTP test (observed in apache/airflow #75369; the httpx2 form is in [`test-cases.md`](https://github.com/Lee-W/maigo/blob/main/skills/airflow-aware/references/test-cases.md)).

## When the expected value is a bool in a parametrized mock test, assert `call_count == expected`

If `expected` is already a bool (or a count) and the code calls the mock zero or one times, write `mock.call_count == expected` instead of branching on `.called`. `.called` cannot tell "called once" from "called twice", so a regression that calls twice still passes; comparing the count also removes the branch. This refines the `mock_calls` / `assert_*` preference above and is only for that shape; one observed review comment (apache/airflow #74483), so don't generalize further.

## `create_autospec` of a Protocol with `__call__`, `instance=True`: a keyword `assert_called_once_with` fails

Mocking a factory defined as a Protocol with a keyword-only `__call__`: `create_autospec(TheProtocol, instance=True, return_value=...)` records calls, but `assert_called_once_with(model_name=..., base_url=...)` fails even though Expected and Actual print identically (a `self` signature-binding problem). `instance=False` passes, but a class autospec checks `__init__`, not `__call__`, so the signature check is weaker. Instead write a named stub `def build_backend(*, model_name, base_url): raise NotImplementedError` and `create_autospec(build_backend, return_value=...)`: the signature check stays and mypy raises no `[empty-body]`. Probed on Python 3.12.8 only (apache/airflow #75369); other Python versions are untested. When replying to a reviewer say "this `instance=True` shape fails", not "autospec can't be used on a Protocol".
