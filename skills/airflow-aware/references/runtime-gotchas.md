# Airflow runtime gotchas (attrs, serialization, sessions, embedded servers)

Loaded on demand by `skills/airflow-aware/SKILL.md` and
[`references/code-style.md`](https://github.com/Lee-W/maigo/blob/main/skills/airflow-aware/references/code-style.md) —
execution-time defects that pass a type checker and a casual read but fail
against a specific SQLAlchemy version, Python version, or session lifecycle.
Read this file when writing or reviewing code that touches attrs eq/hash
conventions, (de)serialization field reads, or a `create_session`/scoped-session
boundary, or that embeds a server such as uvicorn inside a process it does not own.
Python/pydantic version-skew type-system pitfalls (`Annotated`
constraints, nested enums, subscripted generics, `Decimal`→`int`) live in
[`python-aware`](https://github.com/Lee-W/maigo/blob/main/skills/python-aware/references/runtime-gotchas.md).

---

## SDK definitions' attrs eq/hash convention: value objects vs key/ref types

In `task-sdk/src/airflow/sdk/definitions/`, the attrs eq/hash convention is
purposeful per-class, not uniform:

- **Value objects** (`Variable`, `Connection`, `AssetWatcher`, …) use plain
  `@attrs.define` — value-eq, and `__hash__ = None` (unhashable, since
  `@define` defaults to `eq=True, frozen=False`).
- **Key / ref types** used as dict keys or set members opt into hashability
  explicitly: `@attrs.define(frozen=True)` (`AssetUniqueKey`,
  `AssetAliasUniqueKey`) or `@attrs.define(hash=True)` (`AssetNameRef`,
  `AssetUriRef`, `AssetAlias`).
- **Special cases** define their own `__eq__`/`__hash__` — `Asset` hashes by
  its unique key via `@attrs.define(init=False, unsafe_hash=False)` plus
  custom dunders.
- **`eq=False` has zero precedent** across the SDK definitions — don't
  reach for it.

Decide first whether the type is a value object (→ plain `@attrs.define`,
accept unhashable) or a key/ref (→ `frozen=True` / `hash=True`) before
picking a decorator. This is also how the partition-mapper subclasses ended
up on plain `@attrs.define`: they're value objects, never used as keys (no
test or code hashes them). The corresponding core mappers are plain classes
(identity-eq) rather than attrs — that asymmetry with the SDK's value-eq is
accepted in this codebase (`Variable`/`Connection` aren't unified either);
symmetry here is about behavior, not mechanism.

A related attrs mechanic worth knowing: a class can keep a hand-written
variadic `__init__` while still being attrs, via `@attrs.define(init=False)`
plus a declared field and a call to `self.__attrs_init__(...)` inside the
custom `__init__` — so "attrs can't do `*args`" only means attrs can't
*generate* such an init, not that the class can't be attrs at all.

## Serialize side writes unconditionally → decode side reads with `data[key]`, not `.get()`

A field the **serialize side always emits** is read on the **decode side**
with direct `data["key"]` — a missing key then raises `KeyError`, i.e. fails
loud. Only fields the encoder writes **conditionally** are read with
`var.get("key", default)`.

Examples from the codebase: `decode_asset` reads `name`/`uri`/`group`/`extra`
directly but `watchers`/`access_control` with `.get(...)`, matching
`encode_asset_like` writing the first four unconditionally in the dict
literal and the latter two only inside `if` branches. `decode_deadline_alert`
reads the required structural fields (`REFERENCE`/`INTERVAL`/`CALLBACK`)
directly, and on a missing `interval` raises a `ValueError` that names the
downgrade cause explicitly — it does **not** silently substitute a default;
only the genuinely optional `name` uses `.get`. Core `serialized_objects.py`
follows the same pattern: `dag_id`, `task_type`, `_task_module`,
`_operator_name` are all direct `encoded[...]` reads.

**Don't add a defensive `else <default>` fallback for a field the serialize
side guarantees to write** (e.g. `RollupMapper.__init__` normalizes
`wait_policy=None` → `WaitForAll()`, so `serialize()` always emits it) — the
fallback masks data corruption as a valid value instead of surfacing it. If
a required field can genuinely go missing, fail loud with a clear error
message (see `decode_deadline_alert`'s `interval` case above), rather than
documenting the gap as a known limitation — the same posture as
[`python-aware/references/code-style.md`](https://github.com/Lee-W/maigo/blob/main/skills/python-aware/references/code-style.md)'s
"Raise at construction instead of documenting a structural footgun."

## Scheduler session lifecycle: scoped sessions, an escaping exception, and a per-tick event-listener trap

Three facts chain together into one story (all from the same audit-log
case, apache/airflow PR #64571 — logging a misconfigured rollup mapper):

**1. `create_session(scoped=True)` (the default) hands back the thread-local
shared session — an inner write can commit/close the outer caller's
session too.** `airflow.utils.session.create_session(scoped=True)` returns
the same session a scheduler tick's outer caller is already using; a
`with create_session() as s:` block nested inside that tick gets the
*same* session object, and committing/closing it commits/closes the outer
one too — any APDR/DagRun attached to the outer session can become
detached, raising `InvalidRequestError: Instance '<...>' is not persistent
within this Session`. When a write must land even if the outer
`@retry_db_transaction` rolls back (an audit-log row is the motivating
shape), pass `scoped=False` to get `settings.NonScopedSession()` — a
genuinely separate session on its own connection. Pair it with eagerly
extracting any ORM attributes the new session needs
(`target_dag_id = apdr.target_dag_id`) so it never lazy-loads through the
outer session's instance.

**2. That extra connection can raise an exception your `except` clause
doesn't catch.** `sqlalchemy.exc.TimeoutError` (raised on pool exhaustion —
`QueuePool limit ... connection timed out`) inherits directly from
`SQLAlchemyError`, **not** from `DBAPIError` or `OperationalError`
(verified MRO: `['TimeoutError', 'SQLAlchemyError', 'HasDescriptionCode',
'Exception', 'BaseException', 'object']`). So `except OperationalError:`
does not catch it, and neither does Airflow's `@retry_db_transaction`
(`airflow/utils/retries.py`), which only catches `(DBAPIError,
StaleDataError)` — a pool-exhaustion error from an independent
`create_session(scoped=False)` write propagates all the way out of the
scheduler tick unless caught explicitly:

```python
from sqlalchemy import exc
from sqlalchemy.exc import OperationalError
...
except (OperationalError, exc.TimeoutError):
```

Qualify it as `exc.TimeoutError` — a bare import would shadow the builtin
`TimeoutError`, and aliasing it is the wrong fix (don't alias an import
unless a module-qualified reference is genuinely impossible — see
[`skills/strict-review/references/recurring-patterns.md`](https://github.com/Lee-W/maigo/blob/main/skills/strict-review/references/recurring-patterns.md)'s
"Don't alias imports" section). `from sqlalchemy import exc` is the
established form in airflow-core (`assets/manager.py:97`).

**3. The scheduler's session is one object reused for the whole job — not
per tick — so a `once=True` session-event listener silently stops firing
after its first registration.** `airflow.settings.Session` is a
`scoped_session`, and `SchedulerJobRunner` calls `Session.remove()` only
once, when the whole scheduler job ends — not per tick. Every
`with create_session() as session:` inside `_do_scheduling` therefore hands
back the **same underlying Session object** for the process's lifetime.
Two traps follow: `event.listen(session, ..., once=True)` de-duplicates by
*callable equality*, and a bound method (`self._some_handler`) compares
equal across registrations — on the same session object the first
registration fires, every later re-registration is accepted
(`event.contains()` returns `True`) but **never invoked** (verified with a
standalone `create_engine("sqlite://")` PoC and reproduced in
`test_scheduler_job.py`; no listener leak — `dispatch.after_rollback.listeners`
stays at length 1, this is purely a correctness trap, not a resource leak).
And anything keyed to "this session's lifetime" is actually keyed to "this
scheduler process's lifetime."

**How to apply**: don't reach for session events to make per-tick state
survive a rollback — use an independently-committed session instead
(point 1), and if that extra connection must not take down the tick, catch
both exception types (point 2). There is then no rollback coupling left to
compensate for with an event listener (point 3).

## `dict(session.execute(stmt))` raises `TypeError` on SQLAlchemy 2.0.51 — `Result` has `.keys()`

Turning a two-column `select()` into a dict with
`dict(session.execute(stmt))` fails on the SQLAlchemy version pinned in
apache/airflow (2.0.51): `TypeError: 'ChunkedIteratorResult' object is not
subscriptable`. Cause: `Result` exposes `.keys()`, so Python's `dict()`
constructor takes the **mapping** protocol path and tries `obj[key]`
instead of iterating `(key, value)` pairs.

Fixes, in repo-preference order:

1. Dict comprehension unpacking the `Row` — the shape already used across
   this repo (`jobs/scheduler_job_runner.py`, `models/dagrun.py`):
   `{k: v for k, v in session.execute(stmt)}`.
2. `dict(session.execute(stmt).all())` — works, but the comprehension reads
   better and passes mypy without an extra annotation (a bare `dict(...)`
   trips `var-annotated` + `arg-type`).

**A reviewer's suggested code snippet can carry this exact bug too** — it
appeared verbatim in a committer's suggested code on PR #71072, so copying
a `suggestion` block wholesale isn't safe; run it before trusting it (same
posture as
[`skills/harness-discipline`](https://github.com/Lee-W/maigo/blob/main/skills/harness-discipline/SKILL.md)'s
guidance on verifying per target rather than trusting a conclusion).

## An embedded `uvicorn.Config` inside a task process needs `log_config=None`

Scope: the diff builds a `uvicorn.Config` (or starts another embedded server) inside a process that does not belong to
the server — for example an in-process server a task starts to give an external agent a temporary endpoint. Skip it
where uvicorn owns the whole process.

`uvicorn.Config`'s `log_config` defaults to uvicorn's own `LOGGING_CONFIG`, and `__init__` hands it to
`logging.config.dictConfig` immediately. A non-incremental `dictConfig` first clears and closes **every** existing
handler in the process, including the task's own log handler. A remote log handler's `close()` uploads and marks itself
closed, so the remote task log stops at the moment the server starts and the real upload at task end is skipped. Local
test runs do not show it. Airflow's own uvicorn call sites pass `log_config=None` for the same reason
(`airflow-core/src/airflow/cli/commands/api_server_command.py`, `airflow-core/src/airflow/utils/serve_logs/core.py`,
`airflow-core/src/airflow/api_fastapi/gunicorn_app.py`).

How to apply:

1. Pass `log_config=None` wherever uvicorn does not own the process. `log_level` and `access_log` still work with it.
2. Add a test that pins the `log_config` passed to `uvicorn.Config` as `None` (patch the class but let a real `Config` be
   constructed), and check that the test's class is not skipped in CI because an external program is missing.
3. General rule: before embedding a third-party server or framework in a process you do not own, check whether its
   initialisation resets global state (logging, signal handlers, event-loop policy).

## Moving a trigger to an async client

Scope: the diff changes a trigger (or other async path) so that it calls an async client directly instead of running a
sync hook through `to_thread`. Skip it where the trigger still wraps the sync hook unchanged.

**A hook's lazy property blocks the triggerer event loop.** A hook property read the first time on an async path (a
`cached_property` that reads the connection's `extra`, a `platform` or `default_model` property) calls the sync
`get_connection`, which stalls the triggerer's event loop. An async connection getter such as `get_async_conn` only
protects its own read. Before touching any such property, preload the connection with
`get_async_connection(conn_id, hook=self)` (it lives in upstream's `providers/common/compat`), including in the branch
where the caller supplies its own client. Test it without pre-seeding `_connection`: patch `get_async_connection` with
an `AsyncMock` and make the instance's `get_connection` raise if it is called.

**Keep one client for the whole wait, matching the sync version's cached client.** Look at how the sync hook keeps its
client first (usually a `cached_property` reused for the whole wait); the async version must not do worse. Rebuilding
the client every poll redoes TLS setup and credential resolution each time.

1. `run()` creates one client for the whole wait, inside the `try` that already counts failures (a failed creation is
   one failed poll, and the next round builds it again).
2. Close it in `finally`, wrapped in `try/except Exception` with `log.warning(..., exc_info=True)`. Never catch
   `BaseException`: a failing close would hide the terminal event or a `CancelledError`.
3. The hook's async methods take a keyword-only `client=`: use it and do not close it when given; open and close their
   own when not.
4. `on_kill` makes its single call without passing a client.

## Provider code still has to work on SQLAlchemy 1.4

`airflow-core` requires `sqlalchemy>=2.0.50`, but providers' dependency floors still reach Airflow
2.x: common-ai declares `apache-airflow>=2.11.0`, and Airflow 2.11.0 on PyPI requires
`sqlalchemy<2.0,>=1.4.36`; common-sql's sqlalchemy extra is `>=1.4.54,!=2.1.0`. So "everything is
SQLAlchemy 2 now" is true of core, not of provider code. A provider that calls a 2.0-only
SQLAlchemy API (for example `Inspector.get_multi_table_comment`) needs a degrade path such as
`getattr`; the degrade path can only be deleted if the provider raises its Airflow floor.

**Check the API at 1.4.54 before using it**:
`uv run --no-project --with 'sqlalchemy==1.4.54' python -c "import sqlalchemy.engine.reflection as r; print(hasattr(r.Inspector, 'get_multi_table_comment'))"`
prints `False` (checked 2026-11-24).

**The test side has the same trap** (apache/airflow #76799, Compat 2.11.1 / 3.0.6 CI: 5 failed).
With the source degrade done correctly, a test that sets
`MagicMock(spec=Inspector).get_multi_table_comment.side_effect = ...` still fails on 1.4 with
`AttributeError: Mock object has no attribute 'get_multi_table_comment'`: `spec` blocks *getting* an
attribute the spec class lacks, not *setting* it. Assign the 2.0-only method explicitly on the mock
(`mock.inspector.get_multi_table_comment = MagicMock(...)`).

**Absence has a second shape: the attribute exists and raises `NotImplementedError`.**
`Inspector.get_materialized_view_names` exists only on 2.x and only the PostgreSQL and Oracle
dialects implement it, so guard both (`getattr(..., None)` plus `suppress(NotImplementedError)`) and
write one test for each. Also assert the arguments passed (for example `schema=`), otherwise a
dropped argument stays green (apache/airflow #77776).

**A top-level name can be missing too, and one failed import fails more than one file.** On 1.4.54
`sqlalchemy.quoted_name` does not exist (`hasattr` is `False`); import it from
`sqlalchemy.sql.elements`, which works on both lines (checked 2026-12). A test file whose import
fails at collection also fails every other test file that imports it, so one such import shows up
as many red files in the two Compat jobs that install 1.4 (Airflow 2.11 and 3.0) while a local
`uv run` is all green (apache/airflow #77776: 10 test files). For a third-party name in a provider
or its tests, check that it exists at the oldest supported version, not only at the version the
workspace resolves.

**Verifying locally (a simulation, not a real 1.4 run)**: the workspace cannot run provider tests
on SQLAlchemy 1.4 (`ImportError: mapped_column`, raised in airflow-core). Verification is limited to
(a) a plain SQLAlchemy 1.4 API probe against a real DB, and (b) running the test file under 2.0 with
a pytest plugin (kept in the scratchpad) that removes the 2.0-only API, e.g.
`delattr(Inspector, "get_multi_table_comment")`, then
`PYTHONPATH=<plugin dir> pytest -p <plugin module> <test file>`. State in the delivery note that
this is not the same as a real 1.4 run.

**On 2.0, having `get_multi_table_comment` does not mean one query.** A dialect that does not
implement it gets SQLAlchemy's default, which calls `get_table_comment` once per table. A feature
that reads comments for many tables needs a limit or a way for the user to swap the backend. On
SQLite both methods raise `NotImplementedError`. Evidence: Postgres 16 returned a whole schema in
one call (run); MySQL 8 returned the comments (run), but whether it is a single query is not
confirmed; for Snowflake and BigQuery only the dialect source was read (neither implements it),
nothing was run.

## CI's SQLite is older than the one a local `uv run` uses

A test that asserts how SQLite behaves can be green locally and red in CI, because the two
SQLite builds differ (measured 2026-12): the breeze CI image (Python 3.11) ships SQLite 3.46.1,
while a local `uv run` Python bundles 3.47 or newer. For example, `rowid`, `_rowid_` and `oid`
used inside a subquery read as NULL on 3.46.1 and raise `no such column` on 3.47.1, so a test
that expects SQLite to reject (or accept) such a query passes on one and fails on the other
(apache/airflow #77776: six CI jobs failed, local run all green). Run a test that depends on
SQLite's behaviour once more with `breeze run pytest <test>` before pushing.

## Databricks `jobs/runs/get` answers an unknown run with HTTP 400, not 404

Scope: writing or reviewing provider docs, retry logic or a review comment that describes what
happens when a Databricks run "is not found".

Databricks `jobs/runs/get` returns **400 `INVALID_PARAMETER_VALUE`** (message shaped like
"Run ... does not exist") for a run it does not recognise, not 404. The Databricks operator module
detects this by matching the message (`_RUN_MISSING_MESSAGE_PATTERN`) and maps it to its own
`NOT_FOUND:` state. A helper that only checks `status_code == 404` therefore never sees the
missing-run case. Snowflake is different: a missing statement handle really is HTTP 404.

How to apply: do not write "Databricks returns 404 when the run is gone". Write "no longer found",
or state the real 400 `INVALID_PARAMETER_VALUE`; and when a diff adds a missing-run check for
Databricks, look for the message match instead of a 404 test. Sample: apache/airflow #76968 (a
review draft first said Databricks and Snowflake both return 404 until the source was read).

## A callable template field is called by the templater with `context=` and `jinja_env=`

Scope: you need an object to be decided at execution time from the task context, and are about to
change how an operator renders its fields.

When a template field's value is a callable, the templater (task-sdk's `Templater` in
`sdk/definitions/_internal/templater.py`; Airflow 2.11's `AbstractOperator` rendering does the same)
calls it as `value(context=context, jinja_env=jinja_env)` and writes the return value back onto
the field. Other facts about the same path: a dict has only its values rendered, not its keys, and
a falsy field value is skipped.

So no change to the operator's render flow is needed: store in the field an object with
`__call__(self, *, context, jinja_env)` and let the templater resolve it. Related in common.ai: a
toolset declares which of its fields to render via `agent_template_fields` (see
`AgentOperator._render_toolsets`); this is the opt-in, not a callable precedent. Re-read the two templater symbols when relying on this; the exact
call shape is framework internals.

## An asset's name and its URI each map to exactly one active asset

Only one asset is active per name, and only one per URI; `Asset.ref` must resolve to the active one. When reviewing docs,
warnings or error messages about asset resolution, conflicts or aliases, check the wording against this first: any
sentence like "another asset with the same name but a different URI is recorded separately" is wrong. Case (apache/airflow
#77759, two corrections from the user): a doc said an asset ref "only matches the asset Airflow found" (it should say the
active one), and an alias/outlet conflict warning said the other one is "recorded as another asset" (there is only one
active asset).

## The secrets masker registers values by key name, and the name rules differ by version

State of this entry: the version rules below were read from release-tag sources through 3.4.0 in a 2026-12 session
(apache/airflow #78344, `HttpToolset`); they are not re-checked automatically, so re-read the tags before relying on them for
a newer release.

The masker does not hide a secret just because it looks like one. A value must first be registered: reading a connection
makes `Connection.extra_dejson` pass the extra to `mask_secret`, and the masker decides by key name whether to register
each value; the connection password is registered when the connection loads. A registered value becomes `***` anywhere it
appears in the same process. A value passed straight to a hook or toolset as an argument (for example `headers=`) is not
registered automatically; call `mask_secret` yourself, and even then only keys whose name counts as sensitive are
registered.

Name rules per version (from the tag sources of `should_hide_value_for_key`):
- 2.11 and 3.0 to 3.2: lower-case then substring match, with no handling of `-`. `Authorization` and `X-Auth-Token` match;
  `X-API-Key` does not.
- 3.3.0 on: non-word characters are first replaced by `_`, so `X-API-Key` matches.
- 3.4.0 adds camelCase splitting.
- `[logging] min_length_masked_secret` exists from 3.0; 2.11 does not have it.

Case: a self-review saw the key passed through `headers=` masked, but the same value was also in the connection extra and had
been registered earlier in the same process; rerunning each scenario in its own process with a fresh value showed the key
returning to the model in clear text. The docs' version note was then wrong twice, once saying `X-API-Key` is masked only on
the unreleased main because only 3.2.2 had been checked.

How to apply:
- For any claim "this value is masked", ask where the value is registered, and whether the key name matches on the lowest
  version the provider supports.
- Test masking with one process per scenario, a value that appears nowhere else, and a non-sensitive key name as a control.
- Before writing a version boundary in docs, read the source of every tag up to the latest release, and write it at minor
  level ("3.3 and later") without naming patch versions.
