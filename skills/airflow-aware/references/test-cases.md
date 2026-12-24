# Airflow test cases (instances of the python-aware test conventions)

Loaded on demand by `skills/airflow-aware/SKILL.md` — **Airflow instances and
Airflow-specific facts** behind the language-level rules in
[`python-aware/references/test-conventions.md`](https://github.com/Lee-W/maigo/blob/main/skills/python-aware/references/test-conventions.md).
Each `##` heading below repeats the heading of the python-aware rule it
belongs to; read the rule first, then the case here. Read this file when
writing or reviewing Airflow tests.

---

## Verify before aligning a test to new production behavior

Rule: [`python-aware/references/test-conventions.md`](https://github.com/Lee-W/maigo/blob/main/skills/python-aware/references/test-conventions.md#verify-before-aligning-a-test-to-new-production-behavior) — "Verify before aligning a test to new production behavior".

An Airflow remote-logging provider-dispatch migration dropped a conn-id
fallback; a test asserting the old fallback started failing, and rewriting it
to match the new (fallback-free) expectation looked like the obvious fix.
Confirmed correct only after tracing `AwsGenericHook.conn_config`'s truthiness
check — `aws_conn_id=""` is equivalent to `None` there (both fall through to
boto3's default credential chain), so dropping the fallback was actually safe.
Without that trace, "the test is green" would have been mistaken for "the
change is verified."

---

## Log assertion when the log IS the observable behaviour

Rule: [`python-aware/references/test-conventions.md`](https://github.com/Lee-W/maigo/blob/main/skills/python-aware/references/test-conventions.md#log-assertion-when-the-log-is-the-observable-behaviour) — "Log assertion when the log IS the observable behaviour".

- **The repo rule**: Airflow's `AGENTS.md` says "Do not use `caplog` in tests,
  prefer checking logic and not log output" — a preference for behaviour
  checks over log scraping, not a blanket ban. When a code path's stated
  purpose is "skip and explain to the operator," the log entry is the
  observable behaviour.
- **`LoggingMixin`**: `LoggingMixin.log` is a `@property` backed by `self._log`
  with no setter, so `mock.patch.object(instance, "log")` fails with
  "property has no deleter". Preload the cache instead:

  ```python
  runner._log = mock.MagicMock()
  with mock.patch.object(runner, "_get_current_dag") as mock_get_dag:
      runner._create_dag_runs([dag_model], session)

  mock_get_dag.assert_not_called()
  assert runner._log.error.mock_calls == [
      mock.call("dag_model.next_dagrun_partition_key is None; expected str", dag_id="..."),
  ]
  ```

  The same `instance._log = mock.MagicMock()` form applies to any
  `LoggingMixin`-derived class when you want a `.mock_calls` assertion (see
  "Prefer `.mock_calls` equality over `assert_called_once_with`" in the rule
  file).
- **Structlog `caplog` is an exact match**: `StructlogCapture.__contains__`
  (`devel-common/src/tests_common/test_utils/logs.py`) compares strings with
  `e["event"] == target`. So `"only the prefix" not in caplog` is always true
  and the assertion is decorative (apache/airflow #71072: a reviewer caught
  three of these). Extract the full log message into one module-level
  constant and reuse it in every `in` / `not in` / `e.get("event") ==` check.
  Before writing or reviewing any `not in caplog`, confirm the string is the
  whole event, then run one mutation (make the log actually fire) to confirm
  the assertion turns red.
- **`"event" in caplog` breaks the compat jobs of a provider that supports
  older Airflow** (apache/airflow #76381): the structured assertion that
  `AGENTS.md` prefers works in `airflow-core` and `task-sdk`, but a provider
  is also tested against released Airflow versions (the 2.11.1 and 3.0.6
  compat jobs). Without `airflow.sdk._shared` the `caplog` override returns
  pytest's stock `LogCaptureFixture`, which has no `in`, so the test raises
  `TypeError` there while the local run on `main` stays green. When writing
  or reviewing a provider test whose code path runs on Airflow versions
  before that override, do not accept `in caplog`: assert through a mocked
  logger built with `spec`, or drop the log assertion when `pytest.raises`
  already pins the behaviour. Check the compat jobs in CI before treating a
  green local run as evidence. Does not apply to `airflow-core`, `task-sdk`,
  or a code path that only exists on the newer versions.

---

## Mocking the resolver removes the guard entirely

Rule: [`python-aware/references/test-conventions.md`](https://github.com/Lee-W/maigo/blob/main/skills/python-aware/references/test-conventions.md#mocking-the-resolver-removes-the-guard-entirely) — "Mocking the resolver removes the guard entirely".

Airflow instance of "the drift tripwire must read the source runtime actually
consults": the connection UI's runtime source is `provider.yaml`'s
`conn-fields`. When that is present, the hook's `get_ui_field_behaviour()` is
never called (`providers_manager.py`'s `ui_metadata_loaded` gate — that path
is deprecated since 3.2.0), so a tripwire built on
`get_ui_field_behaviour()["placeholders"]` guards a string nobody's form ever
shows. The gate itself is written up in
[`registry-conventions.md`](https://github.com/Lee-W/maigo/blob/main/skills/airflow-aware/references/registry-conventions.md)
("`provider.yaml`'s `ui-field-behaviour`/`conn-fields` override the hook's
`get_ui_field_behaviour()` entirely"); this entry only adds the tripwire angle. That section also
records that a repo-level check (`check_ui_field_behaviour_matches_hook`) already compares the hook
with `provider.yaml`, so a new unit test asserting the same thing is a duplicate.

---

## Case: patching a property when `check-no-new-unspecced-mocks` is in play

Scope: the diff patches a property (for example a lazily-built `client` property on an
operator or hook) in a test **and** the change trips, or could trip, the prek hook
`check-no-new-unspecced-mocks` (`scripts/ci/prek/check_unspecced_mocks.py`). Not a rule for
every test file.

The hook counts `new_callable=PropertyMock` in `patch` / `patch.object` as a mock with no
spec. Existing violations are recorded per file in `generated/known_unspecced_mocks.txt`, so
a new one exceeds the file's allowance and fails. A property has no usable spec, so the fix is
to build the `PropertyMock` first and install it with `new=`:

```python
client_mock = PropertyMock(return_value=self.client)  # or side_effect=AssertionError(...)
with mock.patch.object(EcsBaseOperator, "client", new=client_mock):
    self.ecs.on_kill()
client_mock.assert_not_called()  # with new=, client_mock is the installed object, so this still asserts
```

The checker accepts a non-`DEFAULT` `new=` and does not inspect a bare `PropertyMock(...)`
call. The condition: the `PropertyMock` returns only a real object (for example a boto3
client wrapped in a `Stubber`), `None`, or raises. It must never return a `MagicMock` — that
sidesteps the checker while still leaking a spec-less mock. Do not run the hook's `--generate`
option to absorb the new violation into the allowlist. Case: two ECS `on_kill` tests carried
into `main` by #74129 were rewritten this way under apache/airflow #78094 (the hook itself is
from #77463).

---

## Parity tests need a one-sided mutation, not just "break both"

Rule: [`python-aware/references/test-conventions.md`](https://github.com/Lee-W/maigo/blob/main/skills/python-aware/references/test-conventions.md#parity-tests-need-a-one-sided-mutation-not-just-break-both) — "Parity tests need a one-sided mutation, not just "break both"".

In apache/airflow #71477, `test_readers_agree_on_which_pages_are_guides`
(working-tree reader vs git-tag reader) was only shown to discriminate by two
one-sided mutations: dropping the filter on the `extract_parameters` side
only (worktree gains 3 keys, tag side unchanged), then on the
`extract_versions` side only. The "shared predicate always returns `True`"
mutation only proves the predicate is used.

---

## Wire-contract tests keep string literals

Rule: [`python-aware/references/test-conventions.md`](https://github.com/Lee-W/maigo/blob/main/skills/python-aware/references/test-conventions.md#wire-contract-tests-keep-string-literals) — "Wire-contract tests keep string literals".

Airflow's serde (`task-sdk/src/airflow/sdk/serde/__init__.py`) takes `.value`
explicitly, so the DB stores a plain string and reads back a plain `str`;
existing tests keep passing after a `str` Enum is introduced.
Case: apache/airflow #72149, `TerminationReason` in the openai provider.

---

## A key that decides resource sharing needs one test per component

Rule: [`python-aware/references/test-conventions.md`](https://github.com/Lee-W/maigo/blob/main/skills/python-aware/references/test-conventions.md#a-key-that-decides-resource-sharing-needs-one-test-per-component) — "A key that decides resource sharing needs one test per component".

In apache/airflow #68625 the shared stream key could lose `kafka_config_id`
with all tests still green; the fix was
`test_shared_stream_key_separates_topics_and_connections`. (Single-PR
evidence so far.)

---

## Tests for "old behaviour removed" must use the real value from the previous release

Rule: [`python-aware/references/test-conventions.md`](https://github.com/Lee-W/maigo/blob/main/skills/python-aware/references/test-conventions.md#tests-for-old-behaviour-removed-must-use-the-real-value-from-the-previous-release) — "Tests for "old behaviour removed" must use the real value from the previous release".

A test Dag used `pydantic-ai-azure` as the "old conn_type", but the previous
release's `provider.yaml` actually said `pydanticai-azure`; the negative half
returned `Unknown hook type` on every version and even passed one
fresh-context verification round before being caught.

---

## Paired fetch + count queries share one predicate helper, with a decoy test per predicate

Rule: [`python-aware/references/test-conventions.md`](https://github.com/Lee-W/maigo/blob/main/skills/python-aware/references/test-conventions.md#paired-fetch--count-queries-share-one-predicate-helper-with-a-decoy-test-per-predicate) — "Paired fetch + count queries share one predicate helper, with a decoy test per predicate".

apache/airflow #71072: the scheduler's partitioned-asset count omitted
`is_paused` / `is_draining`, so paused Dags inflated the backlog and raised
false alarms. The fix extracted one verb-named helper returning the predicate
tuple (`_build_pending_partitioned_apdr_filters`) used with `.where(*...)` in
both queries, plus one decoy test per predicate. Mind DB constraints when
flipping the flags — `is_paused` and `is_draining` cannot both be set
(`CHECK NOT (is_paused AND is_draining)`). The same PR's capped, row-locked
fetch is covered in `review-checks.md` (10.16 / 10.17).

---

## A provider test of a base-class default compares with the installed base

Provider tests also run on the compat jobs against older Airflow versions, using the installed core / SDK base classes.
A test that hard-codes the new default return value of a base method fails there. When one PR touches a core or SDK base
class and a provider test, check that the test's assertion about the base default still holds on the oldest supported
version, and compare with what the installed base returns. A docs skeleton that tells users to call `super()` is walked
through with the old base's return value too.

Case: apache/airflow #74421 changed a store backend's default serialize result, and a provider test asserted the new
`None` while the 3.3.2 and 3.4.0 base still returned `json.dumps(value)` (established by reading; no compat job ran on
that head).

---

## Inserting a new test class between a decorator and its class steals the decorator

Rule: [`python-aware/references/test-conventions.md`](https://github.com/Lee-W/maigo/blob/main/skills/python-aware/references/test-conventions.md#inserting-a-new-test-class-between-a-decorator-and-its-class-steals-the-decorator) — "Inserting a new test class between a decorator and its class steals the decorator".

apache/airflow #74396: new classes were inserted between a
`skipif(not AIRFLOW_V_3_1_PLUS)` and the class it guarded; the local run
(Airflow 3.3+) was fully green, and only the old-version compat jobs went red
(`module 'airflow' has no attribute 'sdk'`), 18 tests across two jobs. See
also the `<3.3` compatibility note in `verification-tooling.md` (#74396,
#74695).

---

## Asserting on a very large string: split into short assertions that never diff the big object

Rule: [`python-aware/references/test-conventions.md`](https://github.com/Lee-W/maigo/blob/main/skills/python-aware/references/test-conventions.md#asserting-on-a-very-large-string-split-into-short-assertions-that-never-diff-the-big-object) — "Asserting on a very large string: split into short assertions that never diff the big object".

apache/airflow #74026 (reviewer measurement): with the surrogate guard under
test removed, the whole-string comparison took about 8 minutes under breeze to
fail (CI's limit is 60 seconds), because pytest diffed two ~250,000-character
strings; after the split, removing the guard turned the `set(kept[1:])` line
red in 2.5 seconds.

---

## Tests expecting a model to be dumped to a dict must gate on the deserialization walker

Airflow-only case (no python-aware counterpart).

After changing how `providers/common/ai` dumps structured output to XCom (`serialize_output`, `output_type`), a test that expects a **nested or unregistered** model to become a dict must carry `requires_typed_xcom` (or that file's `requires_walker`).

Why: Airflow 3.1 / 3.2 task-sdk has `airflow.sdk.serde` but **no deserialization walker** (`iter_pydantic_models`), so the operators there deliberately push the instance. 2.11 / 3.0 have no serde at all, so every existing gate skips on them — a green 2.11 / 3.0 job says nothing about 3.1 / 3.2.

Do not over-gate: a **top-level** model is still `model_dump()`ed there because `_serialize_model_output=True`, so a test expecting a dict for it is correct without the gate.

apache/airflow #74695: Compat 3.1.8 / 3.2.2 went red on the `list-in-output-marker` parameter of the HITL tests in `test_agent.py`, which expected a dict for a nested model.

---

## DST / fold tests must include non-whole-hour zones (Lord_Howe, Troll)

Scope gate: only when the diff touches `airflow-core/src/airflow/timetables/` or other DST / fold logic.

A DST test suite built only from whole-hour-shift zones (Europe/Berlin, America/Chicago) cannot catch a threshold written as "a wall-clock gap under one hour never crosses a DST change". Add at least:

- `Australia/Lord_Howe` — a 30-minute DST shift, so sub-hour gaps do cross it.
- `Antarctica/Troll` — a 2-hour fold; per tzdata 2020–2030 it is the largest pure DST shift (Casey's 3-hour change is a standard-time re-definition, not DST).

apache/airflow #75847: a maintainer review caught the "gap under one hour never crosses DST" threshold with Lord_Howe, which the existing whole-hour zones had all passed.

---

## DB tests: no hard-coded primary keys, and all three backends run the whole file

Airflow-only case (no python-aware counterpart). Applies when a change touches SQL semantics,
primary-key or sequence numbering, or rows that a test leaves behind. Source: apache/airflow #69849,
where the first CI failure was MySQL-only and the fix then failed on Postgres.

### Do not hard-code primary keys or depend on other rows in the table

- A scheduler test hard-coded event ids 1000 and 2000, while the code under test used a table-wide
  `max(id)` as its upper bound. Earlier tests in the same module committed events that their cleanup
  could not delete; on a backend whose auto-numbering never goes back, the leftover ids passed 2000,
  the bound rose, and the test failed only in the MySQL job while local SQLite stayed green. The
  reviewer asked for both sides to change: the test must not depend on a fixed id, and the code
  must not scan the whole table.
- When writing or reviewing a DB test, for every hard-coded primary key ask: "if the table already
  holds a row with a larger id, does this assertion still hold?" Module-level tests have no
  class-level table-clearing fixture, so they pick up leftovers most easily.
- Fix such a test by letting it create the foreign condition itself (for example insert an unrelated
  row with the largest id), so it pins the behaviour deterministically on every backend instead of
  passing by luck.
- Do not read the current `max(id)` and add to it either. An explicit id larger than anything the DB
  has handed out does not advance a Postgres sequence, so when the table is not cleared, a later test
  that relies on auto-numbering collides on the primary key. (This is how the Postgres job failed
  after the first fix; MySQL and SQLite did not.) When the test needs an id that is "smaller but
  inserted later", insert a placeholder row so the DB assigns a number, note its id, delete the
  placeholder once the larger id exists, and reuse that id.
- `session.scalar(select(func.max(...)))` is typed as possibly `None`, so arithmetic on it fails
  mypy; use `session.scalars(...).one()`.
- The production side follows the same rule: an aggregate such as `max()` over a user-data table is
  limited to the rows this operation concerns, not the whole table.

### Rows a test creates must be removed by the module's cleanup or a `clear_db_*` helper

- For every row a new DB test creates (a team, a Dag bundle, a Dag model), find what removes it: the module's own
  cleanup fixture or an explicit helper from `tests_common.test_utils.db` (`clear_db_teams`, `clear_db_dag_bundles`,
  `clear_db_dags`, and the rest of the `clear_db_*` family). Running the same test twice against one database must
  pass; a leftover row shows up as `UNIQUE constraint failed` on the second run (apache/airflow #79107).
- Rows written alongside need clearing too: asset-partition rows and `Log` (audit log) rows. A test that never reads `Log`
  does not need the fixture that clears the audit log (apache/airflow #77588).
- This is a non-blocking test-quality comment: name the rows that remain. The general rule for global state is in
  [`strict-review/references/pre-pr-sweeps.md`](https://github.com/Lee-W/maigo/blob/main/skills/strict-review/references/pre-pr-sweeps.md)
  (b), "Cleanup paths count".

### Verify on SQLite, Postgres and MySQL, running the whole test file

- Before pushing a change in this area, run each backend:
  `breeze run --backend <sqlite|postgres|mysql> --python 3.11 pytest <the whole test file> -p no:randomly`
  (add `--mysql-version 8.0` for MySQL). Run them one after another, not in parallel, so two breeze
  instances never start at once.
- Run the whole file, not only the target test: in #69849 the tests that broke were two later tests
  in the same file, which a target-only run cannot show. Checking only the backend that failed moves
  the problem to the next backend.
- A backend marked "not verified" is not a state to push in. If a backend cannot run, tell the user
  before pushing.
- When delegating the verification, write the acceptance condition as one line per backend, judged
  by breeze's outer exit code and pytest's summary line. Case: #69849's first fix was pushed with
  Postgres marked "not verified", and the Postgres CI job then failed; all three supported
  databases have to be checked.

**When the PR changes a SQL query, a row lock or an internal function that tests mock, the changed test files are not
enough.** A test that patches the old function may sit in a file the PR never touches, and if it is marked
`pytest.mark.backend("postgres", "mysql")` it is skipped on SQLite and a `-k` on the feature name may not select it.

- Search the whole test directory for the name of each function the PR changes or bypasses, to find the tests that patch
  or call it.
- Run those, plus the backend-marked tests in the same file that reach the same logic, on Postgres and MySQL.
- When the number of queries changes, also look for tests that count total queries (a statement budget): they do not name
  the changed function, so a name search misses them. If the extra query is needed, raise the budget and say why in a
  comment.
- On a failure, rerun with the source file put back to base and the tests at head, to tell a regression from an existing
  red.
- If the PR's GitHub checks are only bot checks (common for a first-time contributor), the local run is the only
  execution evidence; say so in the report.

Cases: apache/airflow #74568 (the changed file was green on every backend while a backend-marked test elsewhere failed)
and #79338 (query-count budget).

## httpx2 mock transport: assert the timeout and body the client received

The airflow form of the pass-through assertion rule in
[`test-conventions.md`](https://github.com/Lee-W/maigo/blob/main/skills/python-aware/references/test-conventions.md):
for a hook method that hands a timeout to an `httpx2.MockTransport`-backed client, assert
`request.extensions["timeout"]["read"] == <timeout passed in>` and the full `json.loads(request.content)`.
Mutation check: swap the timeout and add a body key; the matching assertion must go red (observed on
apache/airflow #75369, Ollama `load()`).

## A PR that adds a skip: keep its scope as narrow as possible, and make the reason true for each test it covers

Scope gate: a PR that adds `skip`, `skipif` or `importorskip` to apache/airflow tests, typically to support a new Python version or an optional dependency (`test-cannot-fail` in the [reviewer-comment taxonomy](https://github.com/Lee-W/maigo/blob/main/skills/strict-review/references/reviewer-comment-taxonomy.md): a skipped test cannot fail).

Do not accept a module-level `importorskip` when only a few tests in the module need the package; a skipped module loses the coverage of every unrelated test on the new version. Suggest one of:

- a local stand-in class for the package's type, so the test runs without the package;
- moving the `importorskip` into just the tests that need it;
- a connection type from a provider that installs on that version.

The reason must also hold for every test the skip is attached to. A new test that copies a neighbor's `skipif` (for example `not AIRFLOW_V_3_1_PLUS` with the reason "caplog only supports structured assertions...") loses coverage on older Airflow for nothing if it only compares substrings of `caplog.messages`, which plain pytest `caplog` also provides. Before reusing an existing skip or version guard on a new test, check that the test uses the thing the reason names; when reviewing, compare each skip with its reason test by test.

Cases (apache/airflow): #74557 (Python 3.15 support; a reviewer asked three times for narrower skips in `test_dbapi.py`, `test_format_handlers.py` and `test_connection_command.py`, with the comment that these tests should keep running on 3.15 without pyodbc); #77638 (a copied `skipif` taken off three tests in review round five).
