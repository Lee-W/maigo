# Python code-style conventions (imports, naming, validation, docstrings)

Loaded on demand by `skills/python-aware/SKILL.md` — **static** style rules a reader or a
linter can check without running the code, and that hold in any Python repository. Read this
file when writing or reviewing Python and one of the topics below applies. For execution-time
gotchas see
[`runtime-gotchas.md`](https://github.com/Lee-W/maigo/blob/main/skills/python-aware/references/runtime-gotchas.md);
for test-writing rules see
[`test-conventions.md`](https://github.com/Lee-W/maigo/blob/main/skills/python-aware/references/test-conventions.md).

---

## Imports

### Default to top-level imports in always-called sites

For runtime imports inside `__init__` or any other always-called function,
default to a **top-level** import. Reserve the lazy / function-body form for:
`TYPE_CHECKING` blocks, breaking a known circular-import cycle, multi-process
worker-isolation paths, or deferred-execution callbacks (e.g., a
`deserialize()` body that is not called at module import time).

Self-check before writing a function-body import: "does this function run on
every public touch of the class?" If yes → top-level. Verify no circular-import
risk with a quick `python -c "from <module> import <symbol>"` before falling
back to lazy.

This applies to test code too — the same default holds even in test files.
Hoist `MagicMock`, codec helpers, and class references to the module import
block unless a real exception (circular cycle, worker isolation, deferred
callback) applies. An inline import inside a test method that exists only out
of habit/locality is not such an exception.

A function-local import that re-imports a name the module already imports at
top level is never allowed — it is pure duplication, with no exception case.
Delete the local line and use the top-level name.

A function-body import that stays must have a one-line comment above it saying
why it cannot sit at the top of the file (for example "optional extra: not
installed in every environment", or "circular import with `<module>`"). An
unexplained inline import reads as habit, and the next reader can't tell
whether it is safe to hoist.

Do not leave an import inline because a neighbouring import in the same
function has to be. Only the one that needs it stays: the SDK of an optional
extra, and the adapter module that wraps it, go inline; a standard-library
module or a required dependency imported in that same function goes to the top
of the file.

### Annotation-only imports belong under `TYPE_CHECKING`

In a module with `from __future__ import annotations`, an import used
**only** in type annotations belongs under `if TYPE_CHECKING:`, not at module
top level — annotations are not evaluated at runtime, so no runtime import is
needed. "Other methods still use it" is not a justification when those uses
are all annotations, not runtime calls.

When a file is touched only as a side effect of another change, the target is
**zero diff** in that file once the change settles. If a diff remains (e.g.
an import that moved location because a since-removed code path needed it at
runtime), check: is the symbol used at runtime (as a value/call), or only in
annotations? Annotation-only → move to `TYPE_CHECKING`.

This is the companion rule to "default to top-level for eager call sites"
above: runtime use → top level; annotation-only use → `TYPE_CHECKING`.

### Prefer the plain imported name over an alias

When moving an inline import to top level (or otherwise refactoring
imports), don't preserve an `as <alias>` purely to minimize diff churn at the
call sites. If the plain name works, use it and update the call sites too.
Reserve `as` for resolving a real name collision.

An alias kept only to avoid editing the wrapper/call sites is noise — it
leaves a redundant symbol the reader has to decode (e.g.
`get_user as _real_get_user` when nothing else binds `get_user` in that
module). Smaller diff is not worth a permanently noisier name.

Watch for the case where a monkeypatch test patches `module.get_user`, but
a top-level `from x import get_user` in the *test* module keeps pointing at
the original — the alias (or the bare re-import) bought nothing and the test
silently exercises the un-patched symbol.

The general form of this rule — don't alias an import unless a
module-qualified reference is genuinely impossible — is in
[`skills/strict-review/references/recurring-patterns.md`](https://github.com/Lee-W/maigo/blob/main/skills/strict-review/references/recurring-patterns.md)'s
"Don't alias imports" section.

### When a parameter shadows an imported callable it must call, rename the parameter

When a function parameter has the same name as an imported callable the
function body needs to call, rename the parameter (prefer an existing local
name already used nearby) rather than aliasing the import (e.g.
`send_email as _send_email`). The underscore-aliased import is a code smell
signalling the parameter shouldn't have shadowed a well-known function;
renaming the parameter keeps both the import and the call plain. A public API
field name that happens to match stays untouched — only the internal
parameter name and its keyword call sites move.

## Naming and constants

### Name variables for what the object is, not an indirect reference

Avoid a `_def` / `_ref` suffix on a variable that holds the actual runtime
object (`schedule = Schedule(...)`, not `schedule_def = Schedule(...)`) —
reserve those suffixes for genuinely indirect objects (e.g. a `ScheduleRef`).
Don't copy a `_def`-suffixed name from a neighboring test just because it's
already there if the variable in question holds the real object.

### Function names are verb phrases — private helpers and test helpers too

Name a function after the action it performs: `_read_category`, not
`_category`; `build_row`, not `row`; `_build_env_shebang_error`, not
`_unsupported_env_shebang`. A bare noun reads as an attribute, not a
callable. This holds for private helpers and for helper functions defined in
test files (apache/airflow #77638: a noun-named test helper was flagged in one round
and a noun-named private helper in the next). Predicates (`is_…`, `has_…`) are the one exception.

Copying a sibling file's helper name is not an exemption: a noun-named
function already in a neighbouring file is a debt, not a convention — don't copy it;
whether to rename the sibling is a separate decision. Check your new function's name, not the surrounding
files', and don't reproduce an existing noun-style name for consistency. Airflow's
version of this rule is in
[`airflow-aware/references/code-style.md`](https://github.com/Lee-W/maigo/blob/main/skills/airflow-aware/references/code-style.md)
("Name functions and methods with action verbs").

### Simple default values don't need a named constant

A trivial default (`0`, `0.0`, `None`) doesn't need a named constant — inline
the value in the signature and put the semantics in the docstring `:param`
block. A named constant for a single-usage trivial default (e.g.
`DEFAULT_GRACE_PERIOD = 0.0`) adds indirection without value. Reserve named
constants for non-obvious values (timeouts, sizes, magic numbers) that appear
in multiple places or whose value itself carries meaning.

### Don't add an underscore prefix to a cross-file-called function just because its callers are in the same package

Functions that get imported and called across files within a package stay
unprefixed when the package declares no `__all__` and follows that pattern
elsewhere. Only functions that are purely internal helpers within a single
module get the underscore.

"All the callers happen to live in the same package" is not, on its own, a
reason to add an underscore prefix — check the existing naming pattern in
the same directory (cross-file-called vs. purely-internal) before deciding,
rather than defaulting toward a leading underscore because the call sites
are nearby.

### Name a threshold constant for why it has that value, and cite the source

Name a threshold-style duration constant after the bound it encodes, not the place it is used: `_MAX_DST_SHIFT = timedelta(hours=2)` says why the value is 2 hours; `_FOLD_DELTA_LIMIT` only says where it is read. Next to it, comment where the number comes from and its known exceptions (here: the largest pure DST shift in tzdata 2020–2030 is Antarctica/Troll's 2 hours; Casey's 3 hours is a standard-time change, not DST).

One constant must not be the threshold for two different things. In apache/airflow #75847 the first version used one 1-hour constant both as a shortcut gate and as the look-back width, and both meanings were wrong. Two meanings, two constants, each named for its own bound.

### Comments above constants, type aliases and attributes use plain `#`, not `#:`

Write the comment above a constant, type alias or attribute with a plain `# ` prefix, not the
Sphinx-style `#:`. This is a user preference with no reason given. When delegating code-writing to
a subagent, put the rule in the delegation text. Fix only the `#:` lines the current branch itself
added (check with `git diff <target>...HEAD`); leave pre-existing `#:` comments on the target
branch alone, even in files you are editing.

### A function returning two or more values that callers unpack by position: consider a named type

Prefer a `NamedTuple` (or a small dataclass) over a bare tuple when a function returns two or more values and the callers unpack them by position. A `tuple[bool, str | None]` return forces every reader to remember which slot means what, and the caller writes `stop, reason = check(...)`. With a named type the caller reads `result.stop` and `result.reason`, and the field names document the contract at the definition.

Limits: this is a preference from one self-review comment ("the return type can be a named tuple or something easier to understand"), not a hard rule. It applies where the caller destructures by position; a two-value return whose names are obvious from the function name, or a return the callers never unpack, does not need it. When the module already has a `NamedTuple` for a similar result, follow its style. Do not widen a review to every bare-tuple return in the file; only the one in the diff was named.

## Validation and error handling

### Raise at construction instead of documenting a structural footgun

When a helper has a known structural failure mode that would produce
silently-wrong output (not a runtime error — a counter-intuitive result that
still parses/executes), promote it from a "known limitation" docstring
caveat to a hard `ValueError` at construction time, matching the helper's
other eager-validation cases. A helper that already raises for some malformed
inputs is announcing an eager-validation policy; a silent footgun left in the
same helper breaks that contract.

How to apply: when about to write "Known limitation: ..." or "compiles
silently but ..." in a docstring for a structural defect, ask whether it can
be detected at construction and raised instead. If detection is expensive or
the case is genuinely ambiguous, document it. If eager validation would break
existing callers relying on the silent behavior, prefer a migration path
(deprecation warning + future raise + tracking issue) over leaving the
footgun undocumented-but-silent forever.

A parameter inherited from a base class that is **always** a no-op in a
subclass belongs to the same category — reject it at construction, don't
just document "this is ignored." Judge it by precedent: if the class already
rejects other invalid input in `__init__`, an always-no-op inherited
parameter is the same class of problem and should be rejected the same way.
Shape: `__init__` raises `ValueError` on a non-default value, and the
message names **where to set it instead** ("set timeout on each member
instead"), not just "not supported." Update the property docstring and any
usage guide from "ignores" to "rejects" at the same time — leaving even one
of the two in the old wording gives the next review round the same thing to
re-raise. A documentation-only mitigation is a weak fix whenever an existing
validation shape can reject the input outright instead.

### Impossible or partially-given state raises — never warn-and-continue or fall through

For a state that "cannot happen", or one where only part of the required input was given, raise.
Don't warn and return, and don't fall through into a different behaviour that silently changes
identity or target. Examples: a "can't happen" branch (a consumer that is `None`) that logs a
warning and carries on should be a `RuntimeError`; credentials where only some fields were supplied
must not silently switch to a different authentication chain. Same family as "Raise at construction"
above, and the same deprecation exception applies: for unreleased code or internal state raise
directly; for an already-released behaviour, go through the deprecation path described there.

### Direction flags, `except` breadth, and constructor parameters

1. A parameter that uses an int as a direction flag (`sign=±1`) becomes explicitly named
   functions; if the library you wrap has a public API for it, use that (a `sign=` argument
   becomes `add_usage` / `subtract_usage`).
2. Narrow a broad `except`, but align it with the matching catch layering **upstream** so behaviour
   does not change; where upstream already warns, don't warn a second time.
3. Class constructor parameters default to keyword-only.

### A degrading `except Exception` must re-raise a lost connection first

When you write an `except Exception` that turns a read failure into an empty or
default result, decide first whether the exception can be a connection-level
failure. A lost connection should propagate to the existing connection-error
handling, not be treated as "no data". This matters most when the degraded result
is cached: one transient disconnect then becomes a cached "nothing there", wrong
for the rest of that instance's life with no signal.

How to apply: inside the `except`, call the codebase's existing
lost-connection test (for example `_is_lost_connection` in common.ai's
`SQLToolset`) and `raise` when it is true; only otherwise log at debug level
and return the degraded result. Add a test that a lost connection yields the
connection error and that nothing was written to the cache. When reviewing such
a diff, trace the call chain from the `except` to the outermost error
translation and confirm no intermediate `except` swallows it first. Origin:
apache/airflow #76799, where the plan said only "catch broadly" and review
found the swallowed disconnect.

### A private attribute of stdlib or a third-party package gets a comment at the use site and a local fail-open

When the code reads a private attribute of the standard library or a third-party
package (for example `importlib.metadata`'s `dist._normalized_name`), put a
comment at the use site saying why the private attribute was chosen (speed, or
staying in step with the stdlib's own normalisation). Wrap the read in its own
narrow `except`, and when it fails fall back to the slower or unoptimised path.
Do not leave it to an outer `except` that swallows the error and skips the whole
record: one package losing a private attribute would then silently drop data.
This is a different case from the lost-connection rule above: there the failure
must propagate; here a missing private attribute is expected to degrade, and
only that read is guarded. Origin: apache/airflow #76890.

### A `try` for one step's known failure wraps only that step

When you catch an exception because one specific step is known to raise it (for example
`reduce(operator.or_, output_type)` raising `TypeError` when the members cannot be combined into
a union), put only that step inside the `try`. If the next call (for example
`TypeAdapter(...)`) is inside the same block, a real bug in it raises the same exception type and
is silently turned into the fallback result (returning the raw value). Add a test showing that
the same exception type from the *following* call propagates instead of being swallowed.

Which rule applies depends on what you know about the failure:

- **The failure is a known, specific outcome of one step** → this rule: a narrow `except` around
  that step alone, so nothing else can be mistaken for it. The guarded private-attribute read just
  above is another instance of wrapping only the one step.
- **The failure set is open-ended and the goal is to degrade a read failure** → the broad
  `except Exception` in "A degrading `except Exception`…" above is intended there, and a lost
  connection still re-raises first.

Origin: apache/airflow #74695 (`rehydrate_pydantic_output`).

### `raise X from <expr>` silently suppresses the chain when `<expr>` is `None`

`raise X from <expr>` evaluates `<expr>`; when it evaluates to `None`, Python
treats it exactly like `raise X from None` — the explicit syntax for
suppressing exception chaining. `__cause__` and the implicit context are
dropped, and the traceback stops showing why the original error happened.
This is worse than not chaining at all, because it looks intentional.

Watch for it when re-raising out of a caught object whose payload can be
absent — e.g. tenacity's `RetryError`:
`except RetryError as e: raise MyError(...) from e.last_attempt.exception()`
looks like proper chaining, but `Future.exception()` returns `None` when the
retry stopped for a non-exception reason, quietly suppressing the chain.
Chain `from e` instead — the caught exception object itself is never `None` —
and reserve `e.last_attempt.exception()` for the message text, where a `None`
is merely cosmetic ("last error: None").

Before writing `raise ... from <expr>`, confirm `<expr>` cannot evaluate to
`None` for any code path that reaches the `raise`.

## Concurrency

### Clear a `ContextVar` opened in an async generator with `set(None)`, not `reset(token)`

When an async generator opens a `ContextVar` window before a `yield`
(`token = var.set(x)`) and closes it in a `finally: var.reset(token)`, don't
keep the standard `reset(token)` form if the generator can be resumed from a
different asyncio task than the one that called `set()` — it raises
`ValueError: token created in a different Context`. Use `var.set(None)` to
clear the window instead (only valid when windows don't nest, since clearing
to `None` — not to the prior value — is exactly correct there).

The failure is a runtime context-propagation issue, not something ruff or
mypy will flag: an async generator's `__anext__` runs in whichever task calls
it, and a driver (an `async for` loop, or a test helper resuming past a
`yield`) is often a different task than the one that opened the window.
`ContextVar.reset(token)` requires the token to have been created in the
*current* context, so it rejects the cross-task resume. Confirmed empirically
on a stream-acknowledgement drain: `reset(token)` failed every existing ack
test; `set(None)` fixed all of them.

When writing this pattern, document the invariant in a docstring or comment
("this ContextVar assumes the generator and its consumer share a task /
windows don't nest") so a future refactor that introduces nesting doesn't
silently break it.

## mypy

### Restructure branches so the assignment and the access sit in the same block — don't `assert` past it

When mypy can't narrow an `Optional` from a plain `if` condition, don't reach
for `assert` to silence it — `assert` in production code is not an option
anyway (it disappears under `python -O`). Instead restructure so the
assignment and the access that depends on it live inside the **same**
conditional branch, letting mypy narrow the type at the point of assignment.

Example: a `clear()`-style function that first emits an early guard and only
later resolves a `session` object should instead read
`if has_window: session = get_session(...); if has_start and has_end: ...`
inside one branch, rather than resolving `session` unconditionally and
asserting non-`None` before use several lines later.

### Widening a `Literal` to `str` relocates the mypy error, it doesn't fix it

When a field's declared type is a third-party SDK's `Literal[...]` and you
need it to accept a plain `str` (for example a templated or config-driven
value), widening it to `str` doesn't make mypy pass — it only pushes the
`arg-type` error one layer down: past your wrapper to its call into the SDK
(and further, if that layer is widened too, to the SDK boundary itself,
which still expects the `Literal`).

Only trust `mypy <changed files>` returning exit 0 as evidence the widening
is complete — "both call sites are widened now" from a diff read is not
sufficient, because the same shape of error keeps reappearing one level
lower.

Fix it at the SDK boundary, not by copying the SDK's `Literal` values into
your code — those drift out of date the moment the SDK adds a value. Put a
`# type: ignore[arg-type]` on the exact line of the SDK call, with a
one-line comment explaining why, and split the call across multiple lines so
the ignore covers only the affected argument. `cast(...)` is viable only when
the SDK exports a named type alias for the literal (then
`cast("sdk.module.ModelName", value)` works); a `Literal` inlined in a method
signature has no symbol to cast to, so casting there just recreates the same
copy-and-drift problem.

## Docstrings

### Put `:param` blocks in the class docstring, not `__init__`

Sphinx (and most Python doc tooling) renders class-level `:param` blocks as
constructor parameters. Putting them in `__init__` requires opening a
separate docstring block and can trigger linter issues (e.g. D205) when
there's no summary line.

When documenting constructor parameters, extend the **class** docstring with
`:param name: description` entries. Leave `__init__` without a docstring
unless it has genuinely separate logic to explain beyond the parameters.

### Don't write a boilerplate "Initialize a Foo." lead-in

When an `__init__` docstring is kept (e.g. for genuinely separate logic), drop
a boilerplate first line like `Initialize a ``Foo``.` / `Construct a ...` /
`Create a ...`. It's a pure restatement of the method name and class context —
the `:param` entries are the actual contract. If the only thing the docstring
would say is that boilerplate line, drop the docstring entirely. A one-line
purpose summary is still fine on a **class**-level docstring (right after
`class Foo:`) since there's no `def __init__` name on screen there to restate.

### Comments and log messages follow the implementation, and carry the reason, not the action

Two halves of the same discipline for comments, docstrings and log text.

**Rewrite the text when the design changes.** When the implementation changes
shape (one record becomes N, a single scheduler becomes HA, a synchronous step
becomes a periodic callback), every comment and log message in the touched block
changes with it. Case (apache/airflow #71072, several rounds from a core
reviewer): after an audit write changed from one row to up to 20, comments and
several log messages still said "the audit row" in the singular; after the
same code became a periodic callback, the comment explaining why it did not
de-duplicate no longer held and was not rewritten; a comment that only
explained the next line (`# No SQL-side ORDER BY` above `sorted()`) was called
"very AI-toned" and the author deleted it because the paragraph below already
explained; a hunk that only re-wrapped lines was asked to be reverted; a comment
was flagged as out of date to "revisit". A second case (apache/airflow #74451):
after `common.ai` hooks changed to fail closed instead of falling back, a
reviewer caught one leftover description of the old mechanism per round for
three rounds: an `.rst` note and a test docstring, another `.rst` that still
said it raised `ImportError`, and a test comment that still said it caught
`TypeError` and fell back. Tests and the docs build pass on all of these. A
comment says why, not what the line
does. How to apply: before finishing a PR, for each block touched by a design
change, grep its old name (the singular, the old mechanism name) and read every
comment and log line again; before pushing, scan `git diff` for hunks that
change only wrapping or indentation and revert them. For a behavior change,
first list the old mechanism's keywords (a removed exception class, a function
name, "fallback" / "catches" style wording, a removed environment variable
name) and grep `src/`, `tests/`, `docs/` and examples for **each one
separately**; one combined alternation makes it feel scanned while the misses
stay hidden. It pairs with the
enumeration flow in `maigo:change-site-enumeration`. Evidence strength: two PRs
(#71072, #74451); medium confidence, to be raised if the same shows up on other
reviewers.

**A comment speaks only about the code as it is now.** Do not write a "not X" that argues against the
version the diff replaced: a contributor who never saw the old version cannot tell where X comes from.
The reason for the change goes in the commit message; protection against someone reverting it is a
regression test. Self-check: reread the comment as someone who has not seen the diff, and delete it if it
makes no sense. A reason that still holds for the current code stays (next paragraph). Case: a comment
above an early-return guard starting "Not ``if not <old condition>``: ..." was removed.

**Keep the comments that record a reason through a rewrite or move.** When
code is rewritten or moved, the comments and docstrings that explain why it is
written that way stay: why a function-level import is not at the top, why a
special prefix is needed, why a function is split in two steps. A comment that
only describes what the code does may go; one that records a constraint, a
compatibility concern or a trade-off may not. Case (apache/airflow #74536): a
reviewer pointed out four times on one PR that a reason had been dropped (an
explanation in `example_source.py`, the docstrings of two markdown-doctree
helpers, the `..` prefix in `redirects.py`, the comment on a function-level
import); the author restored the import comment with only half the reason.
These comments are the only record of the limit for the next editor and are
the easiest to delete as "part of the old code", because the diff looks like a
few comment lines removed. How to apply: when refactoring, list each comment and
docstring in the touched block and sort them into "describes the how" and
"records the reason", then move the latter to the new place one by one. When
reviewing, for each comment on a deleted line ask "does this reason still hold
in the new code, and can it still be found?"; if it holds but is gone, raise it.
It agrees with the comment rule in Airflow's `AGENTS.md` (a comment records only
a constraint, an invariant, a compatibility quirk or a trade-off).

### Document all sibling params in the same pass

When adding a `:param` entry for a new parameter, document **all**
parameters of that class/function in the same pass — don't leave siblings
undocumented. A partial `:param` block looks incomplete and inconsistent: if
the class is worth documenting at all, all its public parameters are worth a
line.

Before writing a new `:param name:` entry, scan the existing parameters and
add brief `:param` lines for any that are missing. Keep each line short — one
sentence is enough.

### Adding a per-item qualifier obliges re-checking sibling entries

In a list of parallel entries (a docstring's `:param:` list, a config table,
a set of flag descriptions), the moment you add a qualifier to **some**
entries ("only used when X", "only supported in version Y"), go back and
re-check whether the unqualified **existing** entries in the same list are
still accurate.

The existing entries may not have been wrong before — they can become
misleading purely because of the new context. Once neighboring entries carry
an explicit scope, a reader treats an entry without one (or with a stale one)
as unconditionally true.

Example: an operator docstring starts qualifying `wait_seconds` ("only used
when `deferrable` is False") and the newly added `poll_interval` ("only used
when `deferrable` is True"), while `timeout` keeps its pre-existing "Only used
when `deferrable` is False" — except the deferred path also passes `timeout`
to the trigger, so both modes are governed by it. Before the qualifiers were
added, that line was merely vague; after, it became a specific falsehood.

When adding a qualifier, trace every entry in the same list against the
source (which branches actually consume each field), not just the one
you're editing.

### User-facing docstrings describe behavior, not internal mechanism

User-facing docstrings and CLI `--help` text should describe the
**observable behavior** a user can act on — not the internal mechanism.
Don't name internal helper functions, don't spell out normalization/conversion
steps, don't reference private functions. Say what the user sees and what to
do about it.

The reader of a command's docstring/help is a user, not a maintainer of that
function. Naming an internal helper or describing "normalized to UTC before
`.date()`" leaks plumbing that (a) the user can't act on and (b) goes stale
when the implementation changes.

How to apply: strip references to internal callables and conversion steps.
Replace "parsed by `<internal helper>`, normalized to UTC before `.date()`"
with the behavioral statement: "any time-of-day or timezone offset in the
value is ignored; only the calendar date is used." Keep the *contract* (what
goes in, what the effect is), drop the *how*. Verify the real behavior before
documenting it — the mechanism you assume may be wrong.

---

## Subprocess

### Check `returncode != 0` before reading `stdout`

After calling a CLI subprocess, check `returncode` first and read `stdout` second. An empty
`stdout` does not mean success: `git status` outside a git repository exits 128 with empty
stdout, so a check that only looks at stdout reads that as "clean".

In a fail-open helper the `returncode` check must come before the stdout check:

```python
result = subprocess.run(["git", "status", "--porcelain"], capture_output=True, text=True)
if result.returncode != 0:
    return True  # command failed: fail open, don't assume "clean"
return bool(result.stdout.strip())
```

How to apply: when writing or reviewing subprocess code, ask "what does this branch do when the
command itself fails?" and add a test that runs it where the command fails (for example a
`tmp_path` that is not a git repository).
