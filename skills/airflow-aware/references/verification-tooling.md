# Airflow verification tooling — false-green shapes, coverage gaps, local false-reds, attribution

Loaded on demand by `skills/airflow-aware/SKILL.md` — apache/airflow-specific
failure modes of `prek`, `pytest`, and the local UI/dependency toolchain that
recur often enough to warrant a shared reference. Read this file before
trusting a "Passed" / "exit 0" as evidence in this repo, or when a test run
gives a confusing or unstable result.

---

## 1. False-green shapes in `prek`

`prek run` reporting `exit 0` is not by itself evidence a hook actually
checked your change. Several distinct mechanisms can produce a clean-looking
run that checked nothing, or checked the wrong content. The general hook-runner
shapes (stashing of unstaged changes, zsh word-splitting of `--files`, `git add -N`,
`git rebase --continue` running no hooks, a `files:` regex that never matches, a corrupted
toolchain cache) are in
[`git-workflow`'s `hook-runner-verification.md`](https://github.com/Lee-W/maigo/blob/main/skills/git-workflow/references/hook-runner-verification.md);
only the Airflow-specific ones are listed here.

Reproduce a hook failure from the repo root (see that file) — with one Airflow exception:
deliberately running from `providers/` is acceptable to avoid a root-level lychee SSH failure
that is unrelated to your change, never to make the target hook pass.

### The `identity` hook can report a false "files were modified" failure

`identity` (labeled "Print checked files") never modifies anything — it's
just where prek's "was this file touched before the hook ran" bookkeeping
gets reported when a *different* hook doesn't claim the change first. If a
commit is blocked with `Print checked files ... files were modified by this
hook`, but `git status --short` shows the working tree matches the index
exactly, that's a false signal. Confirm before dismissing it: run the full
pre-commit stage on just those files (`prek run --files "path/a.py"
"path/b.py"`, quoting each path individually to dodge the zsh word-splitting trap described in `harness-discipline`'s `shell-and-tool-gotchas.md`);
exit 0 and zero modifications means the false signal is real. Escape hatch:
`git commit --no-verify`, then separately run the commit-msg hook against
the already-written message so it isn't silently skipped.

### `prek run --files` on a provider file starts breeze through `check-provider-yaml-valid`

Observed on `providers/common/ai` only; whether other providers behave the same was not verified. In a 2026-12 review of
a local branch there, a verifier ran `prek run --files …` on the changed provider files and the `check-provider-yaml-valid`
hook started breeze and a docker buildx build; the verifier killed it and later confirmed no process was left behind. The
hook is not part of `ruff` / `ruff-format`, so only a `prek run --files` that names no hook reaches it, and a brief saying
"do not run breeze" does not stop it. When local disk space is tight, do not run breeze. When delegating local
verification of provider files, pass `--skip check-provider-yaml-valid` on every `prek run --files …`, and list that hook in
the result as not run (it needs breeze). The other hooks ran to completion with the skip.

## 2. Coverage gaps — prek passing doesn't mean the thing you care about ran

Beyond false greens, several prek hooks have **narrower real coverage than
their name or config implies**. A clean prek run in these cases is honest
about what it checked — the gap is that it checked less than expected.

### The mypy hooks do not cover `providers/`

prek's mypy hooks (`mypy-airflow-core`, `mypy-task-sdk`, `mypy-shared-*`, …)
never run against `providers/`. Provider type-checking runs separately via
`breeze run mypy <path>` (or `uv run --project providers/<name> mypy <files>`)
and is not in the hook set at all. A provider PR with "`prek run --files
<changed>` all Passed" is **not** evidence of type correctness — ruff,
ruff-format, and similar hooks all report clean while mypy simply never ran.
A provider PR's acceptance criteria must list pytest **and** mypy as
separate items; `prek` alone cannot stand in for the type-check gate.

Run the provider type-check **per work item, before that item's commit** —
`breeze run mypy <the changed files>`, in the same gate as pytest and ruff —
not once at the end of the whole task. Green pytest and ruff say nothing about
types: in one batch two work items were each committed after pytest and ruff
passed, the closing `breeze run mypy` then found two errors, and a
type-fix commit had to be added that earlier checking would have avoided.
When a base hook method's return annotation is `X | None` and the caller needs
`X`, narrow it the way the same provider already does (the Databricks provider
uses `cast("str", ...)`); do not invent a new idiom.

### The UI compile hook doesn't rebuild `dist/`

`ts-compile-lint-ui` runs `eslint --fix`, `prettier --write`, and `tsc` in
`airflow-core/src/airflow/ui` — it never runs `pnpm build`, so it never
refreshes `airflow-core/src/airflow/ui/dist/`. The api-server serves
`/static` from that `dist/` directory
(`api_fastapi/core_api/app.py`), so running this hook after adding, say, a
new i18n key and expecting a live server to pick it up is a no-op. The hook
that actually produces `dist/` is `compile-ui-assets`, registered under the
**manual** stage:

```bash
cd airflow-core && uv run prek run compile-ui-assets --all-files --stage manual
```

`breeze start-airflow` (without `--dev-mode`) kicks that build off in the
*background*, so a page loaded too early still serves the previous bundle;
`--dev-mode` sidesteps the race entirely by mounting locale files straight
from source. Acceptance criteria for UI work that name only `eslint` and
`tsc` also miss `prettier` — a formatting-only violation still fails the
first `git commit` via `files were modified by this hook`, with the fix
already silently applied to the working tree by the time you retry.

### `ruff-format` ignores its declared file list — never use its `types_or` to argue scope

`ruff` (lint) and `ruff-format` look symmetrical in `.pre-commit-config.yaml`
but behave differently: the lint hook's `entry: ruff check --force-exclude`
receives prek's matched filenames, so its `types_or`/`exclude` genuinely
scope it. `ruff-format`'s entry is a three-line wrapper script that calls
`ruff format --force-exclude` with **no file arguments** at all, letting
ruff do its own discovery — the file list prek computed is discarded, so
this hook's `types_or`/`exclude` restrict nothing. Since ruff 0.16 this
includes Python code blocks embedded in Markdown. Never reason "this hook's
`types_or` is `[python, pyi]`, so my `.md` change can't be touched by it" —
that inference only holds for the lint hook. Settle it empirically: revert
the file, run `prek run ruff-format --all-files`, and see whether it reports
`files were modified by this hook`. Running `ruff format` / `ruff check` directly with an
empty file list does the same discovery from the cwd — see
[`python-aware`'s `tooling.md`](https://github.com/Lee-W/maigo/blob/main/skills/python-aware/references/tooling.md).

### prek hooks live in per-distribution configs, not just the root one

apache/airflow has a root `.pre-commit-config.yaml` **and** one per
distribution (at least `airflow-core/`, `airflow-ctl/`, `scripts/`, `dev/`,
`dev/mypy/`, `go-sdk/`, `ts-sdk/`, `kubernetes-tests/`,
`airflow-e2e-tests/`, `task-sdk-integration-tests/`). A hook id absent from
the root config is not absent from the repo — all the UI hooks
(`ts-compile-lint-ui`, `compile-ui-assets`, `check-i18n-json`,
`mypy-airflow-core`, …) live only in `airflow-core/.pre-commit-config.yaml`.
Before asserting "there is no prek hook for X," enumerate every config:

```bash
find . -name .pre-commit-config.yaml -not -path "*/node_modules/*"
grep -rn "id: .*<thing>" $(find . -name .pre-commit-config.yaml)
```

Each sub-config's `files:` patterns and `entry:` paths are also relative to
*that config's directory* — invoke those hooks from that directory
(`cd airflow-core && uv run prek run <hook> --files "src/airflow/ui/..."`),
not from the repo root.

### `scripts/in_container/run_provider_yaml_files_check.py` cannot be pytest-unit-tested — verify by behavior instead

This validator script is blocked from pytest coverage by three independent
mechanisms (confirmed by trying both the unit-test and subprocess routes):

1. **An import guard** — `if __name__ != "__main__": raise SystemExit(...)`
   at the top of the file — blocks importing it to call its internal
   `check_*` functions directly. This is not the general convention for
   `scripts/in_container/` — of ~25 scripts there, only this one has the
   guard; a sibling script without the guard is exactly what makes
   `scripts/tests/in_container/test_run_generate_constraints.py`'s
   import-based test possible.
2. **`AIRFLOW_ROOT_PATH` cannot be overridden** — it's hardcoded as
   `Path(__file__).resolve().parents[2]` with no env-var escape hatch, so
   even a subprocess invocation can only ever act on the real repo tree, not
   a tmp fixture. Testing a "broken input" case means mutating a real
   `providers/<p>/provider.yaml` and reverting it — a test that mutates a
   tracked file, leaves the tree dirty on failure, and races with a parallel
   run (the corresponding prek hook is itself marked `require_serial: true`).
3. **The most disqualifying one: it wrecks the dev environment on
   startup.** The script's `sync_dependencies_without_dev()` runs `uv sync
   --no-dev --all-packages` at the top of every execution, stripping dev
   dependencies from the contributor's `.venv`. Running this under pytest
   would sabotage the very environment pytest runs in.

The third point is *why* the first point's guard exists: this script is
designed to run only inside the Breeze container, where wrecking the venv is
a non-issue. Testing it on the host conflicts with that design premise.

How to apply: when changing this script's check logic, don't plan a pytest
unit test — it's a dead end. Verify behaviorally instead: deliberately break
a target field in some `provider.yaml` → run `cd providers && prek run
check-provider-yaml-valid --files <p>/provider.yaml` and confirm non-zero
exit with the broken value named in the error → `git checkout --
providers/<p>/provider.yaml` to restore → confirm `git status --short` is
clean. This matches the file's existing state — all 20+ `@run_check`
functions in it have no unit tests; the prek hook itself is the verification
mechanism. If a reviewer asks for tests anyway, the correct response is "that
needs `AIRFLOW_ROOT_PATH` to become injectable and
`sync_dependencies_without_dev` to become skippable first — suggest a
separate PR," not simply asserting tests aren't needed.

### A provider optional dependency without a matching `dev` group entry silently skips its own test file

Adding a dependency to `[project.optional-dependencies]` alone does **not**
make it available to the unit-test environment. Every optional dependency in
`providers/common/ai` that has unit tests appears in *both* places —
`[project.optional-dependencies]` and `[dependency-groups] dev`. Combined
with the usual `pytest.importorskip("<pkg>")` at the top of the test file,
listing it in only the extras means the entire test file is skipped — **and
CI still reports green**, because skips are not failures. "There are tests"
and "the tests run" are different claims; a green CI badge is only evidence
of the first.

How to apply: when a PR adds an optional dependency plus tests that
`importorskip` it, check the `dev` group in the same diff. To verify rather
than infer:

```bash
uv sync --project providers/<name>
python -c "import importlib.util as u; print(u.find_spec('<pkg>'))"  # None = can't run
```

Also pull a provider CI job log, but know what it can and cannot confirm:

- **Download**: `gh pr checks <PR url>` gives the job id, then
  `gh api --allow-escape-sequences repos/apache/airflow/actions/jobs/<id>/logs > <file>`.
  Without `--allow-escape-sequences` the file is 0 bytes and the error appears only on stderr.
- **Confirms**: the job's conclusion, and whether the provider was selected (the
  `providers-test-types-list-as-strings-in-json` line near the top of the log lists the selected test types).
  Check the job belongs to the run of the PR head you are reviewing.
- **Does not confirm**: whether one test passed or was skipped. The job logs (the Compat jobs, at least) are not
  verbose, so a search for a test file name or test name that finds nothing is the normal case and is not evidence
  that the tests never ran. Treat per-test results as inference from the test's `skipif` / `importorskip` conditions.
- When the question is whether a file's tests execute, the evidence is a local run with a non-zero collected count
  that is not all skipped (see below); without one, say "please confirm the tests execute" rather than asserting
  they never do. A class-level check (metaclass, pickle) also needs a local run or the author's pasted output.

Report such evidence as "the CI job passed and the provider was in the selected list; per-test results are inferred
from the skip conditions", not as a local run. Found via PR #71725 (a sandbox backend's optional dependency added
only to extras, guarding 353 lines of tests over a path that ships user commands/file contents to a third-party
service); the log limits were measured on apache/airflow#78607.

To run such a file while verifying, inject the package for that run only —
`uv run --frozen --project providers/<name> --with '<pkg><floor>' python -m
pytest <file> -q` (take the floor from the version the file's own
`importorskip` expects; don't hardcode one here) — and check that the
**collected count is non-zero and not all skipped**: a summary line that
reads green while everything skipped proves nothing. The same `--with` must
go into `.claude/test-command` (no `&&`; the hook has no shell).

### A newly used third-party symbol or a renamed name: check it at the declared floor

A locked-version run stays green when the declared floor in `pyproject.toml` is older than what the code uses. This
covers writing and reviewing provider code that references a new third-party class, function or node type.

- Import it and run the related tests at the floor:
  `uv run --frozen --project providers/<name> --with '<package>==<floor>' python -m pytest <test file>`
  (`python -m pytest`, so `--with` is not silently ignored). Name the floor version in the verification brief's
  acceptance condition.
- In code that must still run at the floor, look up a symbol the floor lacks with `getattr(module, "<name>", None)`
  rather than a module-level attribute access. An older release may also parse the same input into a different type, so
  run the tests on both versions.
- To detect a deprecated name, load the file under `warnings.simplefilter("error", <warning class>)` with the locked
  version.
- In new code, examples, docs and tests, do not use a name that a pre-1.0 dependency has already deprecated. Use the new
  name and raise the floor (extra and `dev` group) to the first release that exports it; read that release's wheel to
  confirm, not the changelog or memory. Update the floor tables in docs and README and any comment that hard-codes the old
  floor. This matters most when the old name sits in a `try` that guards a whole example file: an upstream removal then
  drops its Dags silently.

Cases: apache/airflow #79578 (a module-level symbol absent at the floor would have made whole modules fail to import while the locked
version was green) and #79337 (a deprecated alias inside an example's `try`). Related:
[`code-style.md`](https://github.com/Lee-W/maigo/blob/main/skills/airflow-aware/references/code-style.md), "Third-party
behaviour that differs across the declared floor".

### A new Sphinx-app test passes alone but breaks its siblings — run all of `sphinx_exts/` in one process

Scope gate: only when the diff touches `devel-common/tests/unit/sphinx_exts/` and adds a test that builds a
`Sphinx(...)` app and calls `app.build(...)`. Skip otherwise.

docutils registers nodes and directives in **process-global** state. A test that builds an app without isolating that
registration leaks it, and the leak only turns *other* test files red, and only when they share the process. Running
the new file alone is green, so a per-file run (or a run scoped to the changed file) proves nothing about it.

How to apply: run the whole `devel-common/tests/unit/sphinx_exts/` directory in a single pytest process, and run the
same directory on `main` as the comparison. One case (PR #74536): the new file alone was all green; in the same process
as an existing sibling test file that file failed with `node class 'toctree' is already registered`. Counts were 33
passed on `main`, 46 passed with the new file removed, and 52 passed after the fixture wrapped its `Sphinx(...)` and
`app.build(...)` calls in `docutils_namespace()` (from `sphinx.util.docutils`).

When reviewing a case where CI is green and the red appears only when two test files share one local pytest process,
report it as should-fix or nit, not must-fix: give the reproduction command, state that CI is green, and suggest
wrapping the app construction and build in `docutils_namespace()`. Must-fix is for a red CI or wrong behaviour a user
sees. Whether CI runs these files in one process was not checked in that case — say so in the report rather than implying CI
would catch (or miss) it.

### A new common.ai test file that needs an agent framework must be listed in `run_agent_framework_tests.sh`

Scope gate: applies only when the diff adds or moves a test under
`providers/common/ai` that needs an agent framework (`openai-agents`,
`strands-agents`, `google-adk`, `llama-index`).

These frameworks are not provider dependencies, so the generic provider test
job skips such a file at its `importorskip` and CI stays green. Only the paths
in the `TEST_PATHS` array of `scripts/in_container/run_agent_framework_tests.sh`
run in the job that installs the framework. A test file missing from that
array has never run, and nothing says so.

How to apply: check the file is covered. As of 2026-11-17 on `upstream/main`,
`TEST_PATHS` lists the `tests/unit/common/ai/tools` **directory** (a new file
there is covered automatically) but lists files under `durable/`, `hooks/`
and `operators/` **one by one** (a new file there needs its own line added in
the same PR). Re-read the array rather than trusting this snapshot. Then open
the PR's agent framework job log and confirm its collected count includes the
new file. To run it locally, add the framework for that run only with
`uv run --frozen --project providers/common/ai --with '<pkg><constraint>' python -m pytest <file>`,
taking the constraint from what the file's `importorskip` and the provider's
extras expect.

A host run of such a file does not prove it ran. Case: `strands-agents` is
declared in neither the provider's `pyproject.toml` nor `uv.lock` (the script's
comment says it caps `mcp`), so `uv run --frozen --project providers/common/ai
pytest` on the host behaves like this:

- the single file `durable/test_strands.py` is skipped whole and pytest exits 5
  (no tests collected);
- the whole `durable/` directory exits 0 while that file sits silently in the
  skipped count, so the new tests never ran. Read the skipped count in the
  summary line; exit 0 is not evidence.

There are two ways to run it for real, and either will do: the `uv run --with` form above installs the framework on the host for that one run; the container script below runs the CI-style setup inside `breeze`. No evidence in hand ranks one over the other, and neither was run end to end by an agent in the case this comes from. The container script:
`breeze shell --backend none --skip-db-tests "bash /opt/airflow/scripts/in_container/run_agent_framework_tests.sh strands-agents && pytest <test file> --skip-db-tests -p no:cacheprovider -rA"`
(the script's own pytest uses `-ra`, which does not list passed tests, hence the
trailing `-rA`). Not run end to end by an agent in the case this comes from, so
treat the command as the plan's, not a proven recipe. At planning time, tell the
user that verification may need them to run the `breeze` command themselves (or
to allow `breeze` in their permission settings), and do not point a Stop hook's
test command at a file that skips whole. Whether the other agent frameworks are
also absent from the lock file was not checked.

### A docs-only provider PR can turn provider tests red, and its own CI skips them

Some provider tests compare the docs' structure, for example common.ai's
`test_toolset_table_entries_match_supported_services_rst` compares the Toolsets table in `docs/supported_services.rst`
with `TOOLSET_TABLE_ENTRIES`. A PR that changes only `providers/*/docs` has its provider tests skipped by selective
checks, so the author sees no red. When reviewing such a PR, add to the verifier's brief the provider's tests that
reference docs files; a red there is a must-fix. Case (apache/airflow #77828): exit 1 on the head, exit 0 on the
merge-base.

## 3. Local-machine false reds

These are environment states that make real, unmodified code look broken.
The tell across all of them: an isolated/scoped rerun is green while the
broader run is red, or the failure set changes between otherwise-identical
runs.

### Node 26's experimental global `localStorage` breaks the UI vitest suite

Running the UI test suite (`airflow-core/src/airflow/ui`, vitest +
happy-dom) under Node v26 fails spuriously: Node's experimental global
`localStorage` shadows happy-dom's `window.localStorage` when
`--localstorage-file` isn't provided, so `localStorage.clear()` in test
hooks throws, and dependent tests time out with misleading
`ECONNREFUSED localhost:3000` symptoms that look like a broken mock server.
Fix (environment, not code):

```bash
NODE_OPTIONS="--localstorage-file=<path>" pnpm exec vitest run <files>
```

This only fixes *whether a store exists* — it does not fix *one store
shared across all workers*. A full-suite run still cross-pollutes tests
that write to localStorage, and **the losing set of files rotates between
runs**. Tell a real regression apart from this pollution by running the
suspect file alone with its own fresh store file: pollution passes in
isolation, a real regression still fails.

**Run one UI test file with `pnpm exec vitest run <file>`**, not
`pnpm test -- <file>`: the package's `test` script is already `vitest run`
and the extra argument does not narrow it, so the whole suite runs. The same
form works in `.claude/test-command` (`pnpm --dir <ui dir> exec vitest run
<file>`).

### The airflow-ctl help-images hook fails at image build on a machine with no local CI image

Touching `airflow-ctl/src/airflowctl/api/operations.py` triggers the
`generate-airflowctl-help-images` hook, which lives in
`airflow-ctl/.pre-commit-config.yaml` (not the root config). With no locally
built CI image it exits 1 at the **image-build step**, before any help text
is compared — that is an environment failure, not stale help. Help output is
generated from method signatures, so check whether the diff touched any:
`git diff --cached -U0 <operations.py> | grep -E '^[+-]\s*def '` (empty =
no signature change). Then **stop and ask the user** how to proceed (for
example building the image first with `breeze ci-image build`); don't decide
on your own to bypass the hook, and say in the report that the hook did not
run.

### Host `uv run` tests: one venv per worktree, and a locale-independent environment

Running `uv run --frozen --project airflow-core pytest ...` on the host has two environment traps that make unmodified code look broken or look green when it should not:

- **Per-worktree venv.** Set `UV_PROJECT_ENVIRONMENT` to a separate directory per worktree. The `airflow-core` editable install inside an environment points at the `src/` of the worktree it was synced from, so reusing that environment in another worktree silently runs the other worktree's code. Before first use, confirm the path is the current worktree: `python -c "import airflow.timetables._cron as c; print(c.__file__)"`.
- **Non-English host locale.** A host with a non-English `LANG` (for example `LANG=zh_TW.UTF-8`) makes `cron_descriptor` emit localized text, which turns `test_valid_cron_expression` and `test_dom_and_dow_conflict` red. Always run with `LC_ALL=C.UTF-8`.

Put the per-worktree `UV_PROJECT_ENVIRONMENT`, `LC_ALL=C.UTF-8`, an isolated `AIRFLOW_HOME` and `PYTHONDONTWRITEBYTECODE=1` together in `.claude/test-command`, so every verifier runs the same environment. Found via #75847, where the first verification round was red on the host and green once isolated.

### A PoC test file under `tests/` must be named `test_*`, and a non-UTC host needs `TZ=UTC`

Two more traps that make a verifier report a failure it did not earn:

- **PoC filenames.** A throwaway test file placed inside a repo's `tests/` tree must have a name starting with `test_`. The conftest fails at setup with `All test method files in tests/ must start with 'test_'`, so the PoC never runs and every verifier that was handed a differently named file burns a round. Name the file in the delegation brief.
- **Host timezone.** Some tests compute an expected time against the machine's local zone (for example assertions on a timestamp computed from the local zone, which come out off by the zone's UTC offset on a non-UTC host). When the host timezone is not UTC, prefix the pytest command with `TZ=UTC`. A red that disappears under `TZ=UTC` is usually the test's sensitivity to the host, not the PR; say in the report that the base branch was not compared under the local zone.

### A fresh worktree has no UI `node_modules`, and naive install can destroy an existing one

A freshly `git worktree add`-ed checkout has no
`airflow-core/src/airflow/ui/node_modules` — UI tooling fails with exit 127
until deps are installed. Plain `pnpm install` aborts non-interactively
(`ERR_PNPM_ABORTED_REMOVE_MODULES_DIR_NO_TTY`); `CI=true pnpm install
--frozen-lockfile` bypasses that. **But `CI=true` alone is not enough when
the host's `pnpm` is newer than the repo's pin** — it converts the abort
into destruction: a newer pnpm no longer reads the deprecated `pnpm` field
in `package.json`, treats the lockfile's `overrides` as unset, deletes the
existing working `node_modules`, and then fails on a lockfile-config
mismatch, leaving nothing installed. Always drive UI tooling through the
pinned version instead of the host's:

```bash
CI=true npx -y pnpm@<pinned-version> install --frozen-lockfile
CI=true NODE_OPTIONS="--localstorage-file=<path>" \
  npx -y pnpm@<pinned-version> exec vitest run <test file>
```

Re-derive the pin from `airflow-core/.pre-commit-config.yaml` (the UI hooks'
`additional_dependencies`) rather than hardcoding a version — it moves. The
`ts-compile-lint-ui` prek hook is unaffected by any of this since it uses
prek's own pinned node toolchain.

### A fresh worktree's first commit/prek run can hang for 10+ minutes — that's env setup, not a hang bug

The first `git commit` (or a full `prek run --files ...`) in a brand-new
worktree can take more than 10 minutes, well past a typical tool timeout —
not because prek is broken, but because a heavy hook (commonly a mypy hook)
is building its per-worktree environment for the first time (e.g. a venv
under `.build/mypy-venvs/`, which is not shared across worktrees). Confirm
this rather than assuming: a light hook (`prek run trailing-whitespace
--files <one file>`) should still return in well under a second, proving
prek itself and its shared cache are fine. Once confirmed as "slow, not
broken": run `prek run --files "<file 1>" "<file 2>"` on the changed files in
the background, and once it passes, commit with `git commit --no-verify`.
Don't retry the full hook set in the foreground repeatedly — each attempt
just gets cut off by the timeout and restarts the same slow build from
scratch. The order is the same as in the next section; list the hooks you ran
in the report.

### Commit hook outruns the Bash timeout in a warm worktree

Unlike the fresh-worktree case (slow environment build), here the whole `prek` set simply takes
longer than the Bash tool's 120-second default timeout, so the commit is interrupted. Don't re-run
it. First run `prek run --files "<file 1>" "<file 2>"` on the changed files (each path quoted
separately; run it in the background or with a longer timeout), and check that the hooks that apply
to those files show `Passed`. `(no files to check)Skipped` lines for other hooks are normal. Only
then `git commit --no-verify`, and list the hooks you ran in the report. `--no-verify` here is for
the timeout situation only, not a general license to skip hooks.

The same run belongs in every delegated verification or review brief: `ruff format` / `ruff check`
alone never reaches hooks such as `check-no-new-unspecced-mocks`, so a change can pass two reviews
and only fail at commit time. Because `prek` can rewrite files, the verifier runs it and a read-only reviewer reads the
verifier's output. For provider files see the `check-provider-yaml-valid` note in §1,
and §2 for what these hooks do not cover (mypy on `providers/`).

### Run one hook by name — a whole `--stage pre-commit` run dirties the tree

`prek run --from-ref <base> --stage pre-commit` also runs the breeze doc
generators, which rewrite dozens of `dev/breeze/doc/images/*` files (svg/txt),
and the datamodel-generation hook fails on some machines regardless of your
change. When you want one check, name it (`prek run mypy-<project> --from-ref
<base>`, `ruff`, `ruff-format`). Before running a whole stage, make sure
`git status` is clean, and afterwards `git status --short` for files you did
not mean to change; revert the generated ones with `git checkout --`.

### Backport (`*-test`) branches: cherry-picks drift in names and imports — run both linters

Cherry-picked code and tests on a `*-test` branch drift from what the branch has: mypy and ruff
each catch a different batch (name, import, or generated-model field drift). A hand-assembled `mypy` command with a
different file set or environment than the hook is not a substitute: it can
return success while the hook fails. Before saying "mypy is fixed" on a
backport branch, run `prek run mypy-<project> --from-ref <base>` **and**
`prek run ruff --from-ref <base>`. If an error lands in a file you did not edit,
find the backport commit that brought it in (`git log -- <file>`) before
choosing a fix; a missing generated-model field needs the user's decision on
direction.

### A stale local `airflow.db` schema breaks a whole provider test suite

Running an entire provider's test directory (as opposed to a single file)
can fail with `no such table: ...` / `UNIQUE constraint failed`, then abort
mid-run with `Unable clear test DB, try to run with flag --with-db-init`.
That abort truncates collection, so the outer symptom looks like: collected
count differs between runs, exit code 2 instead of 1 (automation can't parse
a failure name out of it), and failures cluster in `db_test`-marked tests
while a single file run in isolation is green. **Judge**: whole-directory red
+ single-file green + unstable collected count → suspect the local metadata
DB before calling it a regression. `--with-db-init` is not the fix on an
already-broken DB — it can fail its own re-init and turn "some tables
missing" into "no tables at all," erroring every test at setup. The actual
fix is deleting the DB file (back it up first — it's the user's local dev
DB, shared by every worktree, so ask before deleting) and letting the next
run recreate it automatically.

**A second, unrelated root cause produces a similar-looking but distinct
symptom** — the same test file flickering red/green/red across consecutive
runs while it is always green when run alone. That's concurrent worktrees
sharing the same `~/airflow/airflow.db` (confirm via `ListAgents` showing
multiple sessions active). Deleting the DB does **not** fix this — a
rebuilt DB gets hit by the next concurrent run just the same. Distinguish
by recurrence pattern: **stable, same failures every run → stale schema**
(delete + rebuild); **flickering across runs, single-file always green →
concurrency** (no fix beyond not writing it to a known-failures list, since
that would silence a real future regression too). This is exactly what the
isolated `AIRFLOW_HOME` recipe below (§ "Every worktree shares one sqlite
test DB") prevents — apply it proactively rather than diagnosing after the
fact.

### `providers/common/ai`'s sandbox tests fail on macOS, unrelated to branch content

Running `uv run --project providers/common/ai pytest
providers/common/ai/tests` on macOS locally gets a stable set of failures under
`sandbox/` (`sandbox/test_base.py` and `sandbox/test_sbx.py`; BSD `find` has no
`-printf`). The count varies with the version (12 and 38 have both been observed),
so recognise them by location and shape, not by a number. When the PR does not
touch `sandbox/`, pass
`--deselect providers/common/ai/tests/unit/common/ai/sandbox` and say so in the
report. The first observation was a **12 failed / 1380
passed** run, all in
`.../tests/unit/common/ai/sandbox/test_base.py::TestDefaultFileOperations`
(round-trip, binary content, hostile filenames, `list_directory`, oversized
file). Every failure raises the same shape of `SandboxError` claiming a
temp-directory file "does not exist in the sandbox, or is not readable" —
e.g.:

```
SandboxError: '/private/var/folders/.../pytest-of-<user>/pytest-NNN/<tmpdir>/a.txt'
  does not exist in the sandbox, or is not readable.
```

This is not a regression: confirmed by diffing the branch against `main` —
`sandbox/`'s src and tests were byte-identical, yet the same failures appeared. The
suspected (unconfirmed) root cause is a macOS `/tmp` → `/private/var`
realpath mismatch defeating the sandbox's path allowlist check — that's a
guess, not something read through the comparison logic yet.

The count is not fixed. A later run (2026-10-07, whole
`providers/common/ai/tests/unit`) saw **38 failed / 3096 passed**, all
still under `sandbox/` (`test_base.py` 34, `test_sbx.py` 4), with a second
failure shape: `find: -printf: unknown primary or operator` — BSD `find` on
macOS has no `-printf` — plus a few regex mismatches. That branch did not
touch `sandbox/`, but this run was not compared against a HEAD checkout, so
treat "pre-existing" as an inference. Judge by location and failure shape,
not by matching a remembered number.

A third measurement (2026-11-18, base `upstream/main` at `a58e0d149a`, run as
`uv run --frozen --python 3.12 --project providers/common/ai`; its scope differs from the two
above, so don't compare the numbers directly): running only `sandbox/test_base.py` and
`sandbox/test_sbx.py` together gave **38 failed / 86 passed**; `test_sbx.py` alone gave
**4 failed / 36 passed** (`TestExportFileOverride`:
`test_streams_the_file_byte_for_byte`,
`test_a_file_over_the_budget_reports_its_size_despite_the_notice`,
`test_a_destination_that_fails_stops_the_copy`,
`test_a_file_that_changed_size_while_copied_is_an_error`); the `test_base.py` failures sit in
`TestDefaultFileOperations` and `TestDefaultExport`. The error shape is the same `SandboxError`
(`'<macOS temp path>' does not exist in the sandbox, or is not readable`, plus the same message
for `/dev/zero`). With those two files excluded, the whole provider's unit tests gave
**5023 passed**. The cause is still unverified; a guess is that the sandbox's default file
operations depend on Linux-only tools or path behaviour.

When a PR to `providers/common/ai` is verified on macOS and the whole `tests/unit` has to run,
either put these two files in the task's known-failure list and have the verifier compare the
failure set against it, or pass `--ignore` for them and state in the report what was excluded.
If the PR touches `sandbox/`, the list does not apply — run on Linux (breeze). The list goes
stale as `main` moves: a red outside the list, or failure counts in these two files that differ
from the numbers above, means re-measuring the baseline in a freshly created merge-base worktree
(see the baseline-comparison section below), not borrowing the worktree of another PR that still
has an agent running.

How to apply: when verifying a `providers/common/ai` hook change in this
repo, scope both `.claude/test-command` and manual verification to
`providers/common/ai/tests/unit/common/ai/hooks` (fast — under 5s) rather
than running the whole `tests/` directory, unless the change actually
touches `sandbox/`. If `sandbox/` itself needs fixing later, treat the root
cause as unconfirmed and read `base.py`'s path-comparison logic before
proposing a fix.

### A baseline comparison needs a fresh merge-base worktree that ran the same `--project`, nothing else

The same test can pass or fail depending on which `uv run --project <P>` invocations a worktree has already seen. The
`--project` values of one worktree share a single `.venv`, and switching project does not remove what the previous one
installed. (Inferred mechanism — extra installed packages change test behaviour — not traced step by step.)

One case (PR #75751): `task-sdk/tests/task_sdk/definitions/test_asset.py::test_uri_with_password` failed in a worktree
that had only run `--project task-sdk`, and passed in a worktree that had also run `--project airflow-core` and
`--project providers/common/io`, with identical asset code on both sides. A clean merge-base worktree that ran only
`--project task-sdk` failed the same way, so it was a pre-existing environment dependence, not the PR. Using the
"already-used" worktree as the baseline gave the opposite answer on the first comparison.

How to apply: when a red is not on the known-failure list, build the baseline in a **newly created worktree at the
merge base** and run only the `--project` values the worktree under test has run. Do not borrow another PR's worktree
(especially one an agent is still using) as the baseline. State in the report which projects each side was synced with.
The same rule applies when a known-failure list has gone stale and the failure counts differ from it — re-measure the
baseline this way rather than trusting the list.

**A local "passed" does not mean the sandbox wrapper was tested.** A sandbox backend's
`TestRunWrapper` class (for example OpenShell's) is skipped as a whole on macOS because the machine has
no Linux `/proc` and no `setsid` (apache/airflow #73961: 143 passed, 18 skipped). When reviewing such a
backend, run the skipped class in a Linux container or confirm a Linux CI job ran it, and say in the
report which tests did not execute.

### Searching `providers/common/ai`: restrict the files and exclude the front-end build output

The plugin's `www/` directory holds a built `dist/main.umd.cjs` (a minified single line tens of thousands of
characters long) and a `.pnpm-store/`; a recursive grep over the provider buries Python hits under
browser code (a search for `unload` matched `onunload` there). Use
`--include='*.py' --include='*.rst' --include='*.yaml' --exclude-dir=www --exclude-dir=node_modules --exclude-dir=.pnpm-store`,
and before reporting "term X does not exist" run the same command on a term known to exist
(`ensure_model_ready` worked as the control). If a result line is huge, narrow the search instead of
reading it.

### `Run black on docs` reformats long Python inside RST code blocks, failing the first commit

The `Run black on docs` prek hook rewrites Python code embedded in RST
`code-block` directives when a line runs too long (confirmed: a long call in
`quickstart.rst` got wrapped). Like any hook that modifies files, it fails
the **first** `git commit` with `files were modified by this hook` — that's
not a real problem, just the hook's own rewrite landing on disk between the
first and second attempt. `git add` the reformatted file and commit again;
the second attempt is green because there is nothing left to rewrap. Keep
doc-example lines short to begin with to avoid the extra round trip. The reverse also holds: a line you
split by hand that fits back on one line gets joined again by the hook (observed 2026-11-10). Don't
split lines by hand; let the hook format them.

### `ANSWER=no` skips breeze's interactive rebuild prompt (background for several entries below)

When a tracked file breeze cares about (e.g. `Dockerfile.ci`) has changed,
`breeze run …` stops on an interactive "Likely CI image needs rebuild …
Press y/N/q" prompt that hangs a non-interactive shell. Prefix any breeze
invocation with `ANSWER=no` to decline the rebuild and reuse the existing
image: `ANSWER=no breeze run pytest <tests> -xvs`. The env var answers all
of breeze's yes/no prompts globally — several of the entries below assume
it's already in place.

For a harness `.claude/test-command`, the `breeze run` form with `ANSWER=no` is the default — see "Airflow `test-command` prefixes" below.

### A brand-new worktree's first `breeze run` builds a CI image — that can outrun a harness timeout, and looks like a test failure

In a git worktree (or image cache) that has never run breeze before, the
first `breeze run pytest ...` call builds the CI image first — a
multi-layer Docker build that can take 30–90+ seconds, counted as part of
that call's runtime. maigo's own Stop-hook verification
(`verify_completion.py`) has a fixed timeout (observed ≈90s); if the first
call lands inside the image build, the hook reports a timeout that reads
exactly like a test failure, even though pytest never started. Confirm
before concluding the tests are broken: manually rerun the same command
with a much longer timeout (e.g. 10 minutes) — once the image is built,
Docker's layer cache makes later calls in the same worktree finish in
seconds. Don't assume broken test logic, or narrow the test scope, on a
first-call timeout alone.

### A high-concurrency test hitting `QueuePool limit` in breeze is usually an environment limit, not a code defect

A high-concurrency (many-thread/many-connection) airflow-core test failing
with `sqlalchemy.exc.TimeoutError: QueuePool limit of size 5 overflow 10
reached, connection timed out` under breeze is usually breeze's own test
connection pool being too small for that concurrency level, not a defect in
the code under test. Case: PR #62501's
`test_create_dag_runs_when_concurrent_asset_events_created` (30 threads,
needs postgres/mysql) hit the same `QueuePool` timeout across two
independent review rounds; three separate mutations (removing the
`created_at` ordering, the `NOT EXISTS` reverse-check, the delete guard)
all left the timeout unchanged. **Judgment**: a mutation test not clearing
the timeout does **not** license concluding "so it's a code bug" — that
result is equally consistent with "the pool was never going to be enough
regardless." To actually distinguish the two, inspect breeze's DB pool
configuration or the code path's session lifecycle directly — don't infer
it from a mutation canary that can't discriminate between the two
explanations. Treat this the same as the image-build timeout above: don't
upgrade a verdict on the strength of local reproduction alone.

### `breeze ci-image build` doesn't produce a real image on this arm64 machine

`breeze ci-image build --python 3.10` on this machine does not give an
image reflecting a `uv.lock` change (observed 2026-08-24, trying to get a
real `breeze run mypy` result after a provider's `pydantic-ai-slim` floor
bump):

| Invocation | Outcome |
|---|---|
| default registry cache | exit 0, but a **false green** — image `Created` timestamp unchanged, container still on the old package version |
| `--docker-cache disabled` | fails in ~3s: `ibm-db==3.3.0` native build → `NameError: name 'arch_' is not defined` |
| `--docker-cache local` | same `ibm-db` failure |

`ibm-db` (pulled in via `apache-airflow-providers-ibm-db2`) has no arm64
wheel and its `setup.py` breaks on this platform — nothing about the
provider actually being worked on is involved. **Consequence**: a stale
image reports type errors that don't exist (e.g. mypy complaining an
attribute is missing from a third-party class, because the image holds an
older version of that library than `uv.lock` pins); `prek run --stage
manual`'s `mypy-providers` hook surfaces the same false failure.

**How to apply**:

1. Before believing a `breeze run mypy` failure naming a third-party
   attribute, compare versions: `ANSWER=no breeze run "pip show <package>"`
   against `uv.lock`. A gap means the image is stale, not that the code is
   wrong.
2. `breeze ci-image build` exiting 0 is **not** evidence the image
   changed — check the image `Created` timestamp, or rerun the `pip show`
   check above; the default cache path can no-op silently.
3. **First choice: install the locked version inside the container, then run
   mypy there.** In one disposable container:
   `breeze run bash -c "<print the package version>; uv pip install <pkg>==<version in uv.lock> && mypy <files>"`.
   Run the unchanged command first too, report both exit codes, and label the
   second result as not CI as-is (verified 2026-12-24: the stale image failed
   on a missing `openai` symbol and the same files passed after the install).
   The CI image is shared by every local worktree, so whether to rebuild it is
   the user's decision; do not rebuild it on your own. Put both runs in the
   verifier's brief.
   **Fallback when the container cannot start:** run providers' mypy on the host,
   `uv run --project providers/<provider> mypy providers/<provider>/src/...`
   — but first confirm the host venv actually matches the lock
   (`./.venv/bin/python -c "import importlib.metadata as m;
   print(m.version('<pkg>'))"`), or the fallback just becomes a second
   environment with a different stale version.
4. Two failures with this exact shape in a row is the stop signal — don't
   try a third `--docker-cache` permutation; switch to step 3
   and report the image problem separately. This is distinct from the mypy
   coverage gap noted in §2 above (that one is "the hook set never runs
   against `providers/`"; this one is "the image it *would* run against, if
   invoked directly, is stale").
5. Worth filing upstream as a local-environment defect, but it never blocks
   a PR whose own mypy is clean against the locked version (step 3).

### `check-provider-yaml-valid` failing with an `ibm-db` `arch_` `NameError` is a stale CI image, not your `provider.yaml`

The hook runs *inside* the Breeze CI image. When `Dockerfile.ci` changed and
the image wasn't rebuilt, it fails for reasons unrelated to `provider.yaml`
content: it prints "important files are modified … since last time image was
built" / "Likely CI image needs rebuild", the rebuild prompt is declined by the
forced `no` answer, the in-container `uv sync --no-dev` then fails building
`ibm-db` with `NameError: name 'arch_' is not defined` and ends in `Error 1
returned`. The output contains **no** provider.yaml validation message; the
`Run mypy for providers (manual)` hook fails from the same root cause. On this
arm64 hosts the image can't be rebuilt (previous entry), so the hook yields no
real result locally — record it as an environment limit.

Attribute it instead of reading the 600-line output: run the same hook on a
file you did **not** change
(`prek run check-provider-yaml-valid --files providers/amazon/provider.yaml`);
failing on the same line proves it's unrelated to your diff. Don't filter the
output with grep to decide. To land the commit: `git commit --no-verify`, and
separately run the commit-msg hook that `--no-verify` also skips
(`check-no-conventional-commit-message`, via `--hook-stage commit-msg
--commit-msg-filename <file>`). A *real* provider.yaml error (unregistered
module, wrong key set) looks different — see
[`registry-conventions.md`](https://github.com/Lee-W/maigo/blob/main/skills/airflow-aware/references/registry-conventions.md)
(new hooks module registration).

### After `main` splits or moves a provider, stale installs and the shared CI image raise `ModuleNotFoundError`

Adjacent to the stale-image entry above ("`breeze ci-image build` doesn't produce a real image") but a different cause:
that one is third-party versions older than `uv.lock`; this one is the provider layout. After `main` merges a commit that
splits or moves a provider, provider discovery can fail with
`ModuleNotFoundError: No module named 'airflow.providers.<old name>.get_provider_info'` at collection or tool start,
whatever the PR changes, in three places:

- **A worktree's or the main checkout's `.venv`** keeps the old editable install (pointing at a directory with no project
  left). `uv run --frozen --project <project>` syncs only what that project needs and removes nothing extra.
- **The shared breeze CI image** serves every worktree and matches only one base: a branch based before the split on a
  new image, or after it on an old image, cannot start a docs build or `breeze run pytest`.
- **The Stop hook's tests** go red once the main checkout is pulled to the new `main`, looking like this round's work
  broke something.

How to apply:

- Check `uv pip list --python <venv>/bin/python` for an editable install pointing at the old directory; remove it with
  `uv pip uninstall --python <venv>/bin/python <old package>`, or run `uv sync` in that checkout.
- To leave the `.venv` alone, use a temporary environment:
  `uv run --frozen --isolated --directory <worktree> --project <project> pytest ...`.
- Before a batch of breeze checks over several branches, see which side of the split each merge-base is on
  (`git merge-base --is-ancestor <split commit> <branch>`). Rebase them all onto one base first, or split them into two
  groups and finish one group on its image before rebuilding for the other. Don't rebuild the image mid-batch.

Evidence: seen on three PRs (apache/airflow #79742, #80000, #79997) after the Oracle provider split into
`oracle.oracledb` (#79957).

### `uv run --project` vs `--directory` danger zone

In an Airflow worktree, `uv run --directory "$WT" <cmd>` is safe — it uses the
existing venv for that directory and does not trigger a re-resolve.

`uv run --project "$WT" <cmd>` only becomes dangerous when `$WT` is the
**whole worktree root**: that triggers a full workspace-level dependency
resolve, which pulls in `apache-airflow[all]` → `apache-airflow-providers-jdbc`
→ `jpype1`. Building `jpype1` needs Java, and macOS's default `/usr/bin/java`
is an empty stub, so the build fails at CMake's `find_package(Java)` step.

`uv run --project airflow-core <cmd>` (pointing at a monorepo **sub-project
name**, e.g. `uv run --project airflow-core pytest …`, not a worktree path) is a different, safe
usage: it resolves only that sub-project's dependency set, not the whole
workspace. Don't conflate the two — the danger is specific to `--project` at
a worktree root, not to `--project` itself.

### Sub-project `uv run` quirks that look like the PR broke something

Setup failures in sub-projects look like a regression in the PR but are the scratch environment:

- `dev/registry` has no `uv.lock`, so `uv run --project dev/registry pytest …` must **not** carry `--frozen`. The local
  command that works is `uv run --python 3.12 --no-project --with pytest --with packaging --with pydantic --with pyyaml
  pytest dev/registry/tests` (one verified run: 390 passed). Tests under `dev/breeze/tests/` belong to breeze and run
  separately.
- `uv run --project airflow-core pytest …` fails with `ModuleNotFoundError: airflow_shared` unless
  `PYTHONPATH` lists every `shared/<dist>/src` directory (expand the glob; `PYTHONPATH` does not; the docs-build entry below makes the same point about every
  `<worktree>/shared/*/src`). `--project providers/common/ai` needs the same: without it the `caplog` / `cap_structlog` fixtures error at setup with `ModuleNotFoundError: airflow_shared` (a large number of errors), so the caplog-dependent tests never ran and the result is not evidence (#76974, #76585).
- Breeze's own tests run as `uv run --project dev/breeze pytest …` (inferred from its `uv.lock` existing, not run, so `--frozen` should work there).
- A freshly created verification worktree builds its venv with whatever interpreter `uv` picks, which can be newer than the
  one the main checkout uses (3.15 against 3.12 in the observed case). On that newer version `pyarrow` and
  `confluent-kafka` have no wheels, so every check dies in the build step before `ruff` or `pytest` starts. For a
  `--project` target that has a `uv.lock`, always run `uv run --python 3.12 --frozen --project <PROJECT> …`, and do so for
  `ruff` as well. The `dev/registry` entry above is the exception: it has no lockfile, so it keeps `--python 3.12` but takes
  no `--frozen` and uses `--no-project`. Without `--project`, `uv` builds the root workspace and fails on `confluent-kafka`.
  Put the interpreter, lock and project flags in the delegation brief up front instead of after the first verifier fails
  (observed once in a 10-PR batch, where one verifier lost three checks and two more hit it before the fix was relayed).
- `uv run --frozen …` fails with `Unable to find lockfile for Python script` on a PEP 723 inline script such as
  `scripts/ci/prek/update_providers_dependencies.py`; run that script once **without** `--frozen` (it writes the
  git-ignored `generated/provider_dependencies.json`). The same `uv run --frozen … pytest` run was also seen
  reporting ``Failed to spawn: `pytest` ``.

When delegating verification to 🟣 Taki, write the sub-project's exact command into the brief (including the `PYTHONPATH`,
and `--frozen` only for a project that has a `uv.lock`); otherwise the verifier reports the environment error as a PR defect or burns a
round rediscovering it. A command to copy into the brief (drop `--frozen` for a project without its own `uv.lock`):

```bash
cd <worktree> && env AIRFLOW_HOME=<fresh-dir> PYTHONPATH=shared/secrets_masker/src \
  uv run --frozen --python 3.12 --project <PROJECT> pytest <test-file> -q
```

### `task-sdk` serde tests need the Kubernetes provider's project environment

`task-sdk/tests/task_sdk/serde/` (`test_serde.py`, `test_serializers.py`) imports `kubernetes`, which the `task-sdk` project environment does not install. Under `--project task-sdk` they die at import with `ModuleNotFoundError: No module named 'kubernetes'` — a collection error, so no test runs. To verify a Kubernetes serializer change, run them from a workspace member that already depends on it:

`uv run --project providers/cncf/kubernetes --python 3.12 --frozen pytest task-sdk/tests/task_sdk/serde/`

- Before the run, print `kubernetes.__version__` and `airflow.sdk.serde.__file__` and confirm the path is the verification worktree's, not another checkout's.
- In a brand-new worktree, sync once first with `uv run --project task-sdk --python 3.12 --frozen python -c "import numpy"`; otherwise the provider environment lacks `numpy` and collection dies the same way.
- The pandas and deltalake serde tests can still fail in that environment because `pyarrow` / `deltalake` are missing. Call them unrelated to the PR only after the same tests were run on the base branch.
- Do not add packages ad hoc with `uv run --with <package>`; a subagent doing that is stopped by the permission classifier.
- Case: run locally, task-sdk's `test_task_runner.py` hits three environment-caused reds at once: `test_xcom_pull[dataframe_value-*]` lacking `pyarrow`, a `masks_secrets` test lacking `kubernetes`, and `TestTriggerDagRunOperator` red on a non-UTC host (green with `TZ=UTC`, see the "non-UTC host needs `TZ=UTC`" section above). Don't hard-code a total; reconcile against the merge-base baseline described in "A baseline comparison needs a fresh merge-base worktree" above.

### `verify_completion` in this repo

`repo_detect` writes `.claude/skip-test-verification` on first detection so the
Stop-hook does not try to run a host-side `uv run pytest` (which pulls `jpype1`
→ cmake `FindJava` and fails on machines without a JDK; the 90s timeout also
cannot cover any Airflow subproject's suite). To re-enable verification for a
focused area, delete that file or replace it with a targeted
`.claude/test-command` such as
`uv run --project airflow-core pytest tests/unit/<path>/test_<file>.py`.

**jpype1 fallback**: if the Stop-hook still encounters a `jpype1` / `cmake` /
`FindJava` error (because `.claude/skip-test-verification` was missing or the
hook executed before `repo_detect` had a chance to write it), treat it as a
**known upstream constraint** and move on. Do not try to install a JDK, patch
`jpype1` import paths, or rewire the lock file — those are upstream issues, not
part of any maigo task scope. If verification was genuinely needed, run a
targeted single-file pytest manually instead.

### `fetch.prune = true` turns one Git bundle test red locally

Scope gate: applies only when the diff or test run touches `providers/git`.

With `fetch.prune = true` in the global gitconfig,
`providers/git/tests/unit/git/bundles/test_git.py::TestGitDagBundle::test_refresh_survives_upstream_tag_deletion`
always fails locally with `Failed to resolve 'ephemeral' as a valid revision`, on unmodified code too. An
empty gitconfig passes; CI is unaffected. Prefix the test command with
`/usr/bin/env GIT_CONFIG_GLOBAL=/dev/null`. If only this test is red without the prefix, it is the local
setting, not a regression.

## 4. Attribution — don't accept a red's cause without proving it

### Airflow `test-command` prefixes — the command runs as argv, not through a shell

How a harness-invoked test script (`.claude/test-command`) is executed — `shlex.split` +
`subprocess.run`, no shell, so no `ENV=val` prefix, `&&`, `$(...)` or `~` — and how to verify
it, is in
[`harness-discipline`'s `shell-and-tool-gotchas.md`](https://github.com/Lee-W/maigo/blob/main/skills/harness-discipline/references/shell-and-tool-gotchas.md).
Only the Airflow-specific prefixes are listed here.

**Default form: `breeze run`.** Write the command as
`/usr/bin/env ANSWER=no breeze run pytest <one test file> -q -x -p no:cacheprovider` — one line, no `&&`, with the variable carried by `env` because there is no shell.
Prefer it to a host-side `uv run --project <pkg> pytest` (the fallback, and the shape used in the examples below), because a host environment often lacks a provider
(e.g. `airflow.providers.fab`) or hits a stale `airflow.db` under `AIRFLOW_HOME` (`idx_xcom_key already exists`), so the red is the environment, not the test.
Limit it to one file so each Stop-hook run finishes in a minute or two. The first `breeze run` may build the image: warm it up by hand once (see "A brand-new worktree's first `breeze run` builds a CI image").

Prefixes a provider/breeze `test-command` usually needs, each written with
the absolute `/usr/bin/env` so no shell is involved (the full host-fallback command shape:
`/usr/bin/env AIRFLOW_HOME=<scratchpad>/airflow-home uv run --frozen --project
providers/<p> python -m pytest <files> -q`; `mkdir -p` the home first):

- **`AIRFLOW_HOME=<empty dir>`** — without it, a sqlite DB already sitting under the
  default home makes the whole batch **ERROR at setup** rather than fail
  (`table callback_request already exists`, `index idx_xcom_key already exists`;
  e.g. 205 errors, 0 tests run), which the Stop hook reads as "suite never ran".
  The residue/corruption rules and the per-agent-home recipe are in the next
  sections ("Every worktree shares one sqlite test DB", "A new worktree needs a
  scoped test command") — don't restate them here.
- **`COLUMNS=200`** — the hook's environment has `COLUMNS=0`, so rich falls back to
  80 columns and wraps long lines. A test asserting a contiguous string that
  contains a long `tmp_path` then fails only under the hook (breeze's
  `test_shim_version_check.py::test_warn_if_shim_outdated_older_installed`
  wraps `needs to` / `be upgraded`) while every manual run is green. Put
  `/usr/bin/env COLUMNS=200 uv run pytest -x` in the untracked
  `dev/breeze/.claude/test-command`; don't edit the test (backport branches
  shouldn't carry it) and don't add it to `.claude/known-test-failures`. When
  "hook red, manual green", add `--junitxml=<scratchpad>/hook-junit.xml` to the
  command to capture the real failure message before concluding anything.
- **`python -m pytest`, not `pytest`** — in `providers/common/ai`,
  `uv run --project providers/common/ai pytest <path>` can fail with
  ``Failed to spawn: `pytest` `` (os error 2) while `python -m pytest` works
  (it doesn't depend on a console-script entry point). Observed only in
  common.ai; recheck before generalizing to another provider.

### Code that branches on a 3.3-only SDK symbol: simulate the old SDK before calling it done, and keep 3.3-only imports out of test-module top level

Compat jobs run the provider against Airflow 2.11 / 3.0 / 3.1 / 3.2, where
3.3-only symbols (`iter_pydantic_models`,
`SUPPORTS_OPERATOR_DESERIALIZATION_WALKER`, `NEVER_EXPIRE`,
`airflow.sdk.serde` helpers, …) don't exist. A dev environment that has them
verifies none of that. Three rules, each from a case where a maintainer's
"please handle <3.3 compatibility" came back more than once (#74396, #74695):

1. **Before declaring done on code that branches on whether such a symbol
   exists, rerun under a simulated old SDK.** Write a pytest `-p` plugin
   (scratchpad) that, in `pytest_configure`, deletes **every** symbol the
   target version lacks — the flag *and* the function together. Deleting only
   one produces a self-contradictory environment and a false failure. Confirm
   against the real old source (`git show task-sdk/<version>:<path>`) that the
   deleted symbols truly don't exist there. It is a simulation: the pushed
   Compat job stays the final verdict. Case: in #74695 a helper returned `True`
   when `iter_pydantic_models` was missing; the 2.11.1 / 3.0.6 / 3.1.8 / 3.2.2
   Compat jobs went red on 11 tests at once, because all three roles had only
   run where the symbol exists.
2. **A test that really exercises 3.3-only behavior needs
   `@pytest.mark.skipif(not AIRFLOW_V_3_3_PLUS, reason=...)`** (flag from
   `tests_common.test_utils.version_compat`; same shape as
   `operators/test_llm.py`'s `requires_typed_xcom`). Patching the module's own
   `AIRFLOW_V_3_3_PLUS` to `True` only fools the module's gate: if the code
   then lazily imports a 3.3 symbol (e.g. `TaskStateStoreUsageBudget.save()`
   importing `NEVER_EXPIRE`) inside a `try/except` in `src`, the `ImportError`
   is swallowed and the test fails quietly (`assert_called_once` sees 0
   calls) instead of erroring. Tests that only hit mocks are fine. Don't make
   the helper return a special value on old versions to get a test green.
3. **Don't import a 3.3-only module at test-file top level.** A top-level
   `from airflow.sdk.serde import deserialize, serialize` fails collection on
   the older versions, and pytest stops with `Interrupted: N errors during
   collection` — the *whole provider's* tests don't run, including unrelated
   ones. Put the import in the file's existing
   `try: from airflow.sdk.serde import SUPPORTS_OPERATOR_DESERIALIZATION_WALKER as _CORE_WALKER`
   / `except ImportError: _CORE_WALKER = False` block (ruff isort merges it
   into a parenthesized import); grep every use of the names first and confirm
   each user test is gated by a skipif. Verify with a plugin that sets
   `sys.modules["airflow.sdk.serde"] = None` in `pytest_collectstart` and run
   `--collect-only -q` on the file: the old shape must ERROR, the fixed shape
   exit 0.

How this fits the "check the floor, not just the ceiling" paragraph below
(which says *not* a bare `try`/`except`): the `try`/`except ImportError` here
only supplies the flag/symbols so the module imports at all; **the gate is the
skipif** on each test that depends on them. A `try`/`except` that is the only
thing standing between an old version and a silently-passing or silently-wrong
test is the shape that paragraph rules out. The `AIRFLOW_V_3_3_PLUS` convention
itself is in
[`code-style.md`](https://github.com/Lee-W/maigo/blob/main/skills/airflow-aware/references/code-style.md).

The same Compat jobs also run an older SQLAlchemy (Airflow 2.11 pins `<2.0`):
see "Provider code still has to work on SQLAlchemy 1.4" in
[`runtime-gotchas.md`](https://github.com/Lee-W/maigo/blob/main/skills/airflow-aware/references/runtime-gotchas.md).

For a **private** (underscore-prefixed) Airflow symbol that a test imports, see the next sub-section instead of rules 1 and 2 above.

### A provider test that imports a private Airflow symbol: skip on whether the symbol exists, not on a version flag

Boundary: for a public 3.3-only symbol, use the version flag as in the rules above; for a private symbol, the skip
condition is whether the symbol can be found. A flag such as `AIRFLOW_V_3_x_PLUS` cannot express a backport of a private
helper to some patch releases only.

Case (apache/airflow #78608): a test imported `_serialize_template_field` from
`airflow.sdk.execution_time.task_runner` and was gated only on "Airflow 3.0 or later"; on Compat 3.0.6 it raised
`ImportError`. Checking release tags one by one showed the helper exists from 3.1.6 and from 3.2.0, and not in 3.0.0 to 3.1.5
(2026-12-10).

How to apply:
- First find from which version the symbol exists: for each release tag run `git grep -c <symbol> <tag> -- <file path>`.
- Put the skip inside that one test, not on the whole module. The condition is that the symbol cannot be obtained
  (`getattr(module, name, None) is None` leads to `pytest.skip`, with the missing symbol named in the reason).
- After the change, reproduce Compat once on a version that skips and once on a version that runs, and confirm one is SKIPPED
  and the other PASSED.

### A provider test uses `caplog.records` / `caplog.messages`, not `caplog.entries`

`caplog.entries` exists only on the repo's own structlog-based capture (`devel-common/src/tests_common/test_utils/logs.py`).
The Compat job installs a released Airflow, where `caplog` is pytest's own `LogCaptureFixture`, and reading `entries` fails
with `AttributeError: 'LogCaptureFixture' object has no attribute 'entries'`.

`caplog.records` and `caplog.messages` exist on both sides, and `record.getMessage()` works on both. The structlog-based
`records` carry only the event text, so extra fields are not available through them. Do not fall back to `caplog.text`: the
repo's `AGENTS.md` rules out asserting raw log text.

Case (apache/airflow #78608): two parametrized cases of one test failed on Compat 2.11.1 and 3.0.6 because of `entries`;
after switching to `records` / `messages` they passed on the two versions reproduced locally (2026-12-10). A run on `main`
sources is green, so only a Compat reproduction shows it. When writing or reviewing a provider test, change any `caplog.entries`
you see.

### A whole-list `caplog.messages == [...]` assertion can break on older Airflow when a log call has keyword fields

When a provider test asserts `caplog.messages == [...]`, trace the log call behind every message for structured keyword
fields (for example `log.warning("...", path=str(path))`). Older Airflow's logger merges those fields into the message
text, so the Compat job fails; a log with only `%s` positional arguments does not have the problem. With such a field,
suggest asserting only the operator's own messages, or `in caplog.messages`; not `caplog.text`. A Compat job red while
local is green should raise this suspicion first.

Case (apache/airflow #78308): `test_a_corrupt_journal_before_3_3_embeds_without_failing` failed once each on Compat 2.11.1
and 3.0.6, with `path='file:///...'` appended to the message (a `log.warning` with `path=` in `storage.py`), while 44 tests
passed on `main` locally. The evidence is the CI log only: it was **not reproduced** on an older Airflow locally, the same
test was green on the same two jobs at the previous head, and why was not found.

### A rebase that bumps `uv.lock` makes an installed-package comparison test red — and that's the PR's responsibility, not a false red

When a PR carries a test that compares against an **installed** third-party
package's actual surface (e.g. `TestPydanticAIExternalServicesDrift` in
`providers/common/ai`), rebasing onto a `main` that bumped `uv.lock` for that
package makes the comparison test red. Unlike the false-red shapes above,
**this is a real signal the PR is responsible for**, not environment noise —
the installed package genuinely changed, and the comparison test is doing its
job.

Before attributing, compare the two lockfiles directly rather than assuming:

```bash
git show <base>:uv.lock | grep "<package-name>"
git show HEAD:uv.lock | grep "<package-name>"
```

Once confirmed, classify every newly-appeared upstream item honestly (new
vendor, newly-reachable module, newly-deprecated one — see
[`references/review-checks.md`](https://github.com/Lee-W/maigo/blob/main/skills/airflow-aware/references/review-checks.md)
§10.26 for the classification rules), and give **every** new exclusion-list
entry its own guard test — don't just widen an existing assertion to swallow
the new item.

**Then check the floor, not just the ceiling**: after reclassifying, confirm
CI's "Low dep tests" job would still pass — it installs the version floor
declared in `pyproject.toml`, and a newly-declared vendor (or a module a new
guard test imports) may not exist at that floor. The local `.venv` has the
newer version installed, so this gap is invisible locally. Follow the
existing shape rather than inventing one: a version constant plus
`pytest.mark.skipif` (e.g. `ALL_DECLARED_VENDORS_AVAILABLE_FROM` in
`providers/common/ai/tests/unit/common/ai/test_provider_metadata.py`) — not a
bare `try`/`except` that silently swallows the gap. (A `try`/`except
ImportError` that only sets a flag so a test module still imports is not that
shape, as long as a skipif gates the tests — see the 3.3-only SDK symbol
section above.)

**Vendor-drift tests compare both directions.** A test that diffs the
installed vendor SDK's modules against the declared labels fails forward
(installed module has no label) and backward (declared vendor missing from
the installed version). Classify each new module one of three ways: gets a
label and a declaration (driveable with an API key), goes in the
unreachable-modules list (the model factory doesn't recognise it), or goes in
the hook-incompatible list with its own available-from version constant
(OAuth-only, can't be driven by the hook). When declaring a new vendor, raise
`ALL_DECLARED_VENDORS_AVAILABLE_FROM` to the version where it first appears.
Verify on both the locked version and the new one: `uv run --frozen --project
<p> python -m pytest ...`, then the same command plus `--with
'<sdk>==<new>'`. Use `python -m pytest` — a bare `pytest` resolves to the
project venv's copy and silently ignores `--with` — and print the SDK version
from the same environment to prove the swap took effect.

**Don't stop at making the assertion pass.** Widening it in only one
direction (e.g. dropping a strict two-way equality to a one-way subset check)
just to get past the immediate red reopens the exact defect a two-directional
check exists to catch (§10.26 again). Gate the loosened direction behind its
own version constant, and prove the tripwire still fires with a mutation
canary (§5 below, and `evidence-discipline.md` §24) before considering the fix done.

### `uv.lock` during a rebase, and when `prek` commit blames it on the RST license hook

**Rebase.** On an apache/airflow branch, a conflicted `uv.lock` can show up
staged as *deleted* (AGENTS.md says to delete and regenerate on conflict).
`git rebase --continue` would then commit that deletion into history. Restore
the base version mid-rebase with `git checkout HEAD -- uv.lock`, resolve the
other conflicts, continue, and only after the rebase re-lock **minimally** in a
**separate commit**: restore the target branch's (`main`'s) `uv.lock`, then run
plain `uv lock` with the repo-pinned uv (`uvx uv@<pin> lock`) — no `rm`, no
`--upgrade`. Between the rebase finishing and the re-lock, `uv lock --check`
fails because the new dependencies aren't in the lock yet — that is the
expected state.

**Mechanics of that re-lock.** Mid-rebase, `--ours` is the upstream side, so
`git checkout --ours uv.lock` gives the same restored base as `git checkout HEAD -- uv.lock`; do not hand-edit
conflict markers. Take the uv version from the `ARG AIRFLOW_UV_VERSION` line in `Dockerfile.ci` (the machine's own
uv can be older than the pin). Resolving the whole workspace takes about six minutes, so run it in the background,
wait for the completion notice and don't start a second one. Afterwards check that `uv.lock` has no conflict
markers and that the packages added versus the base are exactly the ones this branch's `pyproject.toml` files
introduce, then `git add` and `git rebase --continue`.

**Don't follow the `rm uv.lock && uv lock` wording** that the repo's AGENTS.md
and the uv-lock-rebase-notice bot suggest for a conflicted lock: it re-resolves
the whole file and drags unrelated upgrades into the PR (#74026 round 4: 52
unrelated packages, e.g. `pydantic-ai-slim` 2.56→2.57, `pyexasol` 2→3, which in
turn forced a vendor-declaration and gate change), and the reviewer rejected it.
`rm` is only the fallback for when plain `uv lock` on top of the restored base
lock cannot resolve.

**`prek` commit blocked by "Add license for all RST files".** In commit mode,
`prek` can report that hook as failed ("files were modified by this hook")
when the real cause is something silently rewriting `uv.lock` during the run.
The `uv.lock` change is unrelated to your commit: a standalone full `prek`
run exits 0 while still rewriting `uv.lock`, and `UV_FROZEN=1` doesn't stop
it. Workaround: `git update-index --assume-unchanged uv.lock` for the
duration of the commit, then immediately `git update-index
--no-assume-unchanged uv.lock` and `git checkout -- uv.lock`. Unknown (not
investigated): which hook does the rewrite, and whether a clean `main`
behaves the same.

### `uv lock --upgrade` can downgrade other packages to fit a new major of a transitive dep

`uv lock --upgrade` does not give "everything latest": it first takes the latest major of a package
nobody caps, then pushes packages that major excludes down to older versions. Case (an automated
CI-environment upgrade PR on a `vX-Y-test` branch): `websockets` 16.1.1 → 17.3 landed, every
`langgraph-sdk` 0.4.x release requires `websockets<17`, so the resolver fell back to `langgraph-sdk`
0.3.15 (a version with a published advisory), which in turn left only `langgraph` 1.2.2 and an older
`langchain`. The rest of the family upgraded normally, so the diff showed just three reversed lines
and CI's "Reject vulnerable dependency changes" check was what caught it.

- **Tell**: a version *decrease* in a `uv.lock` diff. Look for a new upper bound from a new major,
  not at the one package alone.
- **Fix**: re-resolve the downgraded chain with `uv lock --upgrade-package <a> --upgrade-package
  <b> ...` (here the three langgraph/langchain packages); the offending new major then falls back
  by itself. Don't hand-edit the lock, and don't add a `[tool.uv.exclude-newer-package]` override
  for it (the cool-down window passes and the next upgrade converges).
- **Finding the constraint**: `uv.lock` records `requires-dist` only for workspace packages; for
  registry packages read `requires_dist` from `https://pypi.org/pypi/<pkg>/<ver>/json`.
  `uv lock --upgrade-package X --dry-run` only prints "Lockfile changes detected"; to see the
  result, run it for real and then `git checkout -- uv.lock`.

### Minimal re-lock: how to verify it, and keeping the venv, the base diff and nested `uv` in line with the lock

The pinned-`uv` rules (marker churn, `uvx uv@<pin>`, the decisive base-lock
test) are in
[`review-checks.md`](https://github.com/Lee-W/maigo/blob/main/skills/airflow-aware/references/review-checks.md)
("`uv` version must match the repo pin …") — this section only adds what
the rebase paragraph above needs.

- **Verify a minimal re-lock per package, not by eyeballing.** After
  restoring `main`'s lock and running plain `uv lock`, compare the two locks with
  `python3 -I` + `tomllib`, package by package (name + version + marker
  entries). The only allowed differences are the new packages and the new
  extra/specifier entries of your own change. Run the comparison once on a
  known-wrong lock first (positive control): it must catch a version bump and a
  missing second `pyvespa` entry. Two `pyvespa` entries (e.g. `<3.14` and
  `>=3.14`) are a Python-version split, not duplicates — don't delete one. The
  authoritative signal is `uv lock --check` exit 0. If the lock goes back to
  `main`'s `pydantic-ai-slim` version, revert the vendor declarations and the
  `ALL_DECLARED_VENDORS_AVAILABLE_FROM`-style gate to `main`'s too
  (`provider.yaml`, `get_provider_info.py`, `test_provider_metadata.py`), and
  write "tested version" claims in docs from the lock's actual value.
- **After restoring/downgrading the lock, align the `.venv` before any test
  that reads installed versions.** The `.venv` doesn't follow the lock; a drift
  test such as `test_provider_metadata.py` (reads the installed
  `pydantic-ai-slim`) then runs against the old environment and gives a false
  red or green, and the Stop hook eats the same false red. List mismatches with
  `python3 -I` + `tomllib` (lock) vs `importlib.metadata` (`.venv`), then
  `uv pip install --python <worktree>/.venv/bin/python --no-deps <pkg>==<lock
  version>` for just those packages (this touches only the ignored `.venv`,
  never `uv.lock`), and re-read `importlib.metadata` to prove they now match.
  Check `shasum uv.lock` is unchanged and `uv lock --check` exits 0 afterwards;
  treat hook reds during the gap as noise (don't write them into
  `.claude/known-test-failures`).
- **Judge "what did this PR change in `uv.lock`" against the PR's own parent,
  not `git merge-base HEAD origin/main`.** A local `origin/main` that is stale
  while the branch sits on newer upstream puts the merge-base on an old commit
  and the diff fills with thousands of lines of upstream bumps (~7,600 lines
  seen where the PR was +27/−49). Count the PR's commits
  (`git log --oneline`), then `git diff HEAD~N -- uv.lock` and compare
  name + version per package.
- **A broken base lock isn't your branch's fault.** If `uv run`/`uv sync`
  report `Failed to parse uv.lock` or `Found duplicate package <pkg>`, check
  `git diff <base> HEAD -- uv.lock` (empty ⇒ not yours) and
  `git show <base>:uv.lock | grep -c '^name = "<pkg>"'` against
  `origin/main`'s. If `origin/main` already fixed it, rebase. Otherwise,
  re-lock with the repo-pinned uv in its own commit and prove it with
  `uvx uv@<pin> lock --check` plus `uv sync --frozen --project <p> --dry-run`.
  To keep verifying meanwhile, point `.claude/test-command` at
  `<worktree>/.venv/bin/python -m pytest` (still behind `/usr/bin/env
  AIRFLOW_HOME=<empty dir>`, since the hook has no shell), use `uvx ruff` for
  lint, and if the mypy hook blocks the commit because its `uv sync --frozen`
  fails, `--no-verify` under the existing per-commit authorization rule below,
  stating it in the report. Don't edit `uv.lock` to make it parse.
- **Nested `uv run` inside pytest can pick a too-old `.venv/bin/uv`.**
  `devel-common`'s `pytest_plugin.py` runs
  `uv run update_providers_dependencies.py` at import; the inner `uv`
  resolves to `.venv/bin/uv`, and if that is below the repo's required version
  (log line 1: `Required uv version … does not match the running version`) the
  inner call exits 2 and the whole run dies before collection. The
  trailing `CalledProcessError` is only the consequence, and running that script
  alone uses the system `uv` and succeeds, so it looks transient. Fix:
  `uv sync --frozen --project providers/<p>` (touches only the ignored `.venv`,
  but removes other providers' packages — re-sync to test another provider).
  Editing `PATH` instead is an untested inference.
  A `mypy-<project>` hook that reports `Failed` because of this never ran
  mypy — treat it as *unverified*, not as a type error and not as clean.
- **Bumping the repo's `uv` version: `dev/breeze/uv.lock` is a separate
  lock** (`uv` is a transitive dependency of `hatch` there, not listed in its
  `pyproject.toml`), easy to miss after the root files are updated. From
  `dev/breeze`: `uvx uv@<version> lock --upgrade-package 'uv==<version>'` (a
  bare `--upgrade-package uv` jumps to the latest, not the pin), then
  `uvx uv@<version> lock --check` (exit 0). Expect the diff to be only `uv`'s
  version/URL/hashes plus `revision` if the new `uv` bumps the format. Close
  out with `git grep -n -F '<old version>' -- . ':!*uv.lock'` and a
  `grep -c` on both locks (remaining lock hits may be a hash coincidence — read
  the line). Don't `grep -r` the whole monorepo.

### A re-lock from `main`'s lock re-resolves the PR's new dependency to the latest version — pin it back to the documented one

Restoring `main`'s `uv.lock` and running plain `uv lock` (the usual rebase fix above) resolves a
dependency the PR newly added to the **current latest** release, not the version the PR was
tested with. If the provider docs state a "tested with X" version or list X in a version table,
the lock and the docs now disagree — which re-triggers the review rule "docs must match what CI
installs". Case (#74026): `claude-agent-sdk` jumped from 0.2.168 to 0.2.174 after the re-lock
while the docs still said 0.2.168; a verifier caught it, not the re-lock step itself.

How to apply: after the re-lock, `grep -A1 '^name = "<pkg>"' uv.lock` and compare with the
version in the docs. If they differ, either pin back with
`uv lock --upgrade-package '<pkg>==X'` or change the docs after rerunning the tests on the new
version. Finish with `git diff upstream/main --stat -- uv.lock`: only that package's increment
should remain.

When the versions differ and the docs are kept, write both facts (the version first observed, and
the version the lock and CI use now); the wording rules are in
[`docs-conventions.md`](https://github.com/Lee-W/maigo/blob/main/skills/airflow-aware/references/docs-conventions.md)
("Status claims in provider docs").

### Every worktree shares one sqlite test DB — a `db_test` result can be someone else's noise

`AIRFLOW_HOME` defaults to `~/airflow` for every worktree, so
`sql_alchemy_conn` (and therefore the physical DB file) is shared across all
of them — a pytest run in a completely different worktree/session writes the
same file. Symptoms of this (all bogus, none a branch bug): `no such table`
errors from a DB that was never initialized in this worktree; `table ...
already exists` from two processes mid-reset at once; row-count/id-list
mismatches from another session's rows leaking in; FK constraint failures
from stale accumulated rows. The tell is a **changing failure set between
otherwise-identical runs** on your own code. Fix: give the worktree its own
private `AIRFLOW_HOME` (outside the repo, so it doesn't dirty `git status`),
and delete-and-recreate that DB before each run rather than relying on an
in-place reset flag, which can itself fail on a half-broken schema.

Concrete recipe: point `AIRFLOW_HOME` at a fresh directory (e.g. under the
scratchpad) before running, and confirm `ls $AIRFLOW_HOME` shows a
newly-created `airflow.db`. **Every concurrently-running agent needs its own**
`AIRFLOW_HOME`, not just every worktree — sharing one between parallel agents
reproduces the exact same clash. Never delete the user's `~/airflow/airflow.db`
without asking — it's their shared local dev DB, not a disposable artifact of
this worktree.

If this is wired into `.claude/test-command`, remember the "Airflow `test-command`
prefixes — the command runs as argv, not through a shell" entry above: write it as `env AIRFLOW_HOME=<dir>
uv run ...` (a single command, with `env` doing the prefixing) —
`AIRFLOW_HOME=<dir> uv run ...` without `env` fails with `command not found`
under `shlex.split` + `subprocess.run`, the same mechanism as that rule's
`ENV=val cmd` example; it only works under an actual shell.

Instead of a private `AIRFLOW_HOME`, a run can be pointed at a private SQLite file with
`AIRFLOW__DATABASE__SQL_ALCHEMY_CONN=sqlite:///<scratch>/airflow.db` prefixed to the pytest command (checked
2026-11-13 on `providers/common/ai` and `providers/common/sql` runs from a worktree). In `.claude/test-command`
use the `env` form described above. Either way the shared default-home `airflow.db` is left alone.

Two further shapes of the same clash (the Stop hook counts as one more concurrent runner):

- **Parallel agents plus the Stop hook can corrupt the shared DB at init.** Beyond the symptoms
  above: a DB left half-initialised makes *every* later run fail at collection
  (`table callback_request already exists` / `Unable to re-initialize the SQLite test DB`, N
  errors, 0 tests run), it does not self-heal, and it is unrelated to the diff. Treat the hook's
  red from this as environment noise and don't edit `.claude/test-command` because of it; the
  fix is the per-agent private `AIRFLOW_HOME` above (e.g. `<scratchpad>/airflow_home_<agent>`).
- **A verifier and the Stop hook running the same batch against the same `AIRFLOW_HOME` can give
  false reds** (a failure set that differs run to run). Have the verifier copy that home
  (`/bin/cp -R <that AIRFLOW_HOME> <scratchpad>/af-home-<name>`) and use the copy; the point is
  that the verifier's home is its own, wherever the original lives. While a verifier is
  `running` (confirm with `ListAgents`), hook reds are noise: don't write them into
  `.claude/known-test-failures`. Root cause unproven — repeated greens on the isolated DB only
  support the interference explanation.
  The Stop hook skips its test run when the payload's `background_tasks` contains a `subagent`
  entry, so many of these reds should stop appearing while a subagent runs; it does not cover an
  orchestrator's own parallel runner, nor a payload that lacks that field.

### A new worktree needs a scoped test command, a fresh `AIRFLOW_HOME` per verifier run, and a few env fix-ups

Differences from the entries above that bite on every new worktree (state them in the
delegation prompt, not just in your own head):

- **Write a scoped `.claude/test-command` at the start, and run it once.** The repo root has no
  runnable pytest entry point, so the Stop hook's default `uv run pytest -x` dies with
  `ERROR collecting` — a collection error, not a test failure, with no suite run at all. Narrow it
  to the package and directories this change touches and
  confirm it exits 0 rather than swapping one false signal for another. Prefer this to
  `.claude/skip-test-verification`, which turns verification off entirely.
  Prefer the `breeze run` form from "Airflow `test-command` prefixes" as the default; the host `uv run --project <pkg> pytest` is the fallback. When a test is renamed,
  grep the command for the old id (`ERROR: not found:` means the suite never ran), and list only
  files this change touched so an old task's leftover paths don't bring unrelated reds in.
- **Reusing one on-disk `AIRFLOW_HOME` accumulates residue.**
  One fixed directory reused by the Stop hook, subagents and manual reruns accumulates
  state: the same suite was observed going green twice on a fresh dir yet red intermittently
  (`FOREIGN KEY constraint failed`, a different test each time) on the reused one. So have each
  verifier run use a new empty `AIRFLOW_HOME`, sequentially rather than in parallel, and before
  treating a red as evidence, rerun once against a fresh dir.
  Separately, a private home's DB can also be corrupted outright, e.g. by an aborted pytest
  (every test errors at table creation with `table X already exists`, a different table each
  time; `--with-db-init` doesn't help): delete its `airflow.db` and the `.airflow_db_initialised`
  marker (git-ignored; `/bin/rm -f`) and rerun. Never touch the shared default-home DB.
- **`ModuleNotFoundError: No module named 'airflow_shared'` at fixture setup** (structlog
  `caplog` / `cap_structlog`): a fresh worktree's `.venv` lacks the editable `.pth` for
  `shared/*/src`, so the whole batch errors rather than fails. Add those `src` directories to
  `PYTHONPATH` in the same shell call. It doesn't hit every package, so report the original
  result and the patched-env result separately.
  If Docker is not running and the `PYTHONPATH` patch is not enough, stop and report per the repo's `AGENTS.md`
  instead of building a substitute environment, and say in the report which tests were not verified locally.
- **Don't borrow another checkout's `node_modules` by symlink.** A mismatched dependency
  version there made dozens of UI test files fail to load (`tableFeatures is not a function`);
  that run is void. Install inside the worktree (see the pnpm entry above).
- **When `breeze run pytest` is stuck rebuilding the CI image** (over an hour from source), stop
  rather than retry the same command. A fallback is mounting the worktree into the prebuilt CI
  image from the registry and running `uv run --project <pkg> pytest` inside it. It is not
  breeze and not the CI environment, so say so in the report; and tests that need Linux skip
  wholesale on macOS, so a macOS green doesn't verify them.

### Delegating breeze or prek in a worktree: write `env -C <worktree>` on every call

The breeze shim runs `dev/breeze` from the git worktree you are currently in, and a subagent's Bash cwd defaults to the
main checkout. So a brief that runs breeze or prek writes each call as `env -C <worktree> breeze ...` /
`env -C <worktree> prek ...`; giving only the `git -C` and `uv run --directory` rules is not enough. Put breeze and prek
next to git and uv in the brief's hard rules, and at the end check the main checkout's `git status --short` and branch.

Case: the implementer's first `breeze release-management prepare-provider-documentation` ran in the main checkout;
tracked content did not change, but files under `providers/openai/` were rewritten and the main checkout's
`dev/breeze/.venv` was synced. Whether breeze and prek have a native directory option was not checked.

### A delegated breeze run leaves a worktree watcher, and the agent's later hand-backs get rejected

Once a subagent has run breeze in a worktree, a long-lived
`dev/breeze/src/airflow_breeze/utils/worktree_watcher.py` process stays behind (parent PID 1).
The harness counts it as the agent's own background work still running: the completion notice
says the agent is waiting on its own background work, and the reports it sends after a
follow-up message are rejected, because only one report per result is accepted until that
background work ends.

Why: observed once, an implementation agent's full report was lost on two follow-up rounds and
the only signal was a notice that the second report was rejected. It is easy to misread that as
the agent still editing the worktree, or to wait for a process that never exits.

How to apply:

- When the notice says the agent is waiting on its own background work, list processes with
  `/bin/ps -axo pid,ppid,etime,command` and find those that point at that worktree. If only
  `worktree_watcher.py` is left, it is not the agent's work and there is nothing to wait for.
- When a report is rejected, recover it with a script that reads the agent's output file (JSONL)
  line by line and prints only the text of the last `type == "assistant"` message that has text content. Do not read or
  `tail` the transcript file itself: that pours the whole transcript into the orchestrator's
  context.
- Treat the recovered text as a claim: check `git status --porcelain`, `git log` and `ListAgents`
  yourself before relying on it.
- A brief that says "report once, after all background work has finished" does not help here,
  because the watcher never finishes. When a task needs several round trips, expect to recover the
  report from the output file from the second round on.
- An agent that never ran breeze (a read-only review, for example) is not affected; its follow-up
  reports arrive normally.

### A claim that something loads on an older Airflow is checked at the provider's floor

When a PR says an example or module loads or runs on an older Airflow, load it on a real install of the provider's
`apache-airflow>=` lower bound, using the recipe below. Simulating the old version (setting a version flag to `False`)
can surface problems early but is not evidence for that claim; if the real run cannot be done, mark it unverified.
Case: apache/airflow #78310, two examples passed a simulation on 3.5 and still failed to load on 2.11.

### Reproducing a providers Compat job locally (common.ai as the example)

To reproduce a `Compat <older Airflow>` job of a provider such as `providers/common/ai`:

1. **Do not use the documented `breeze shell --use-airflow-version <X> --mount-sources providers-and-tests`.** It installs the *published* `common-compat` (1.15.0 at the time of writing), so tests that import `SET_DURING_EXECUTION` / `AIRFLOW_V_3_4_PLUS` break at import — an environment failure, not a test result.
2. **Build the wheels first, as CI does.** `breeze release-management prepare-provider-distributions --include-not-ready-providers --skip-tag-check --distribution-format wheel common.ai common.compat common.sql http` writes them to the git-ignored `dist/` (`http` is in the list because of the 3.0.x collection failure below). Then run
   `env ANSWER=no breeze shell --use-distributions-from-dist --distribution-format wheel --use-airflow-version <X> --install-airflow-with-constraints --providers-skip-constraints --mount-sources tests "cd /opt/airflow; python -m pytest <tests> -q -p no:cacheprovider -rs -o pythonpath="`.
   **Warning: `prepare-provider-distributions` runs `git clean -fdx` in that provider's directory** (the log shows `Removing …`). Uncommitted new files in the worktree (a new test file, a new helper, a new directory) and ignored build output (`.build/`, `www/node_modules`, `www/dist`) are deleted, and the command still exits 0 with no prompt. Case (2026-12, a verification worktree carrying an uncommitted fix, `common.ai` wheel): two untracked new test files were deleted; a hash list taken beforehand showed it, and copying the files back from the source worktree restored them. The test count then drops instead of a test failing, so it goes unnoticed unless you reconcile. Before building, run `git status --short` and look for `??`. If there are any, either copy the untracked files outside the worktree, build, copy them back and check with `shasum -c`, or build in a worktree where everything is committed. When briefing a verifier to reproduce Compat, put this in the brief.
3. **`-o pythonpath=` is required.** The root `pyproject.toml` puts `airflow-core/src` on `pythonpath`; that directory exists in the image and shadows the installed airflow (`No module named airflow.providers`). `breeze testing providers-tests --use-airflow-version` hits the same problem.
4. **The container has no `/opt/airflow/files`** — do not redirect output there. Save breeze's whole stdout on the host and read breeze's outer exit code (no `| tail`, which replaces it).

Three environment failures stop the run before any test executes. Two of them (the stale wheel and the port clash) exit 1, the same code a failing test gives; the mypy prompt ends the run without running mypy. Attach pytest's summary line when reporting a Compat result; no summary line means nothing ran:

- **A stale wheel of the same provider in `dist/`.** An older build of the provider you are testing (for example two versions of common-ai left from earlier days) makes the in-container `uv pip install` stop with `Requirements contain conflicting URLs for package ...`. `dist/` is git-ignored, so `git status` shows nothing. List `dist/` before building; move older versions of the same provider out, and put back anything you did not build once the run is done.
- **Another breeze container already holds the default ports.** Docker answers `Bind for 0.0.0.0:12322 failed: port is already allocated`. Check `docker ps` first; when another breeze container is up, prefix the command with `SSH_PORT=32322 WEB_HOST_PORT=38080 FLOWER_HOST_PORT=35555` (any free ports) so the two coexist, and leave the other container alone.
- **`breeze run mypy` in a non-interactive shell.** The first run stops at the "build the image?" prompt and exits without running mypy. Set `ANSWER=yes` (or `ANSWER=no` when an image already exists).

Two more red shapes in this recipe have nothing to do with the PR under test:

- **Collection fails with `ModuleNotFoundError: No module named 'airflow.providers.http'` on 3.0.x.** The 3.0.6 environment does not bring the http provider with it (observed on 3.0.6; 2.11.1 did not show this), and CI's Compat job installs it. When the tests under review import it (`git grep -n 'airflow.providers.http' -- providers/common/ai`), build its wheel too (`http` in the list above); then the run collects. Observed on apache/airflow#78344: 3.0.6 exited 2 with nothing run until the http wheel was built.
- **`test_provider_metadata.py::TestToolsetExternalServices` fails with `<name>.rst ... does not exist`.** `--mount-sources tests` does not mount `docs/`, so the container's `docs/` is the image's older copy and a docs page the PR just added is missing. If the PR did not touch that test file, leave it out of the run. If it ran and the failure says a docs file does not exist, compare with the PR's Compat job conclusion on GitHub before blaming the PR, and do not report it as a pass either. Put both points in the verifier's brief.

Measured 2026-10-29: `providers/common/ai/tests/unit` on Airflow 3.2.2 — 4092 passed, 420 skipped.

### Several PRs red with the same error: check `main` and the upstream fix before rebasing

When several PRs (including docs-only or test-only ones) fail the same job with the same error, and the failing line is outside every PR's diff, suspect `main` first.

- **A green `main` push run does not mean `main` is fine.** `main`'s push run does not include the `Provider distributions tests / Compat <version>` jobs, so an incompatibility between `devel-common` and an older Airflow shows up only on PRs.
  - The push run can also skip most test jobs (seen: `TypeScript SDK tests`, `Go SDK tests`, `Basic tests`) and still report success. Read the job's own conclusion for `skipped`, then check a scheduled run (e.g. Tests (ARM)) or run that test file on the latest `main`. Sample: 3 push runs and 1 scheduled run were checked.
  - Two PRs green on their own can break each other once both merge, and the first red shows up on an unrelated PR; use `git log` on that directory to find the pair. Case: #75267 changed TypeScript SDK serialization, and a test added by #79759 still expected the old behaviour.
- **Judge an upstream fix by its own CI.** Open the candidate fix PR and see whether its own run turned the same jobs green; being approved is not evidence.
- **Before the fix merges, rebasing and re-running failed jobs stay red.** Wait for the merge, then rebase, and check that the new base really contains the merge commit.
- **A green PR may be a stale run.** A PR untouched for days shows green only because it has not yet run on the broken `main`.

Case (2026-12-17): 28 Compat jobs across six PRs failed with `ModuleNotFoundError: No module named 'airflow_shared.secrets_masker'`, coming from `tests_common/test_utils/logs.py` in `devel-common`, outside every diff. Two upstream fixes existed: #79146 was approved but its own Compat 3.0.6 to 3.4.1 were still red; #79198 was awaiting review and its own Compat jobs were all green. An earlier rebase, made before the fix merged, stayed red and was wasted.

How to apply: when told "CI is red, fix it", fetch the logs of each failing job, compare the error and whether it lies outside the diff; if it does, check `main` and the fix PRs and tell the user which one to wait for, instead of rebasing first.

### A test fixture, skip guard or version branch that looks redundant: check the oldest Compat version before deleting it

When a review or fix judges a fixture, skip guard or version branch in a provider test to be redundant, first confirm it is
still unnecessary on the oldest Compat version. "The test is still green with it removed in the current environment" shows
only that the current dependency set does not need it. Provider tests run on several released Airflow versions, each with
different third-party versions, and a helper often exists for one of those sets without a comment saying so.

Case (2026-12, common.ai object-storage workspace tests): a review called the module-level `anyio_backend` fixture
(returning `"asyncio"`) redundant, because test IDs stayed asyncio after removing it. That holds with anyio 4.12.1 (the
Airflow 2.11.1 environment). In the Airflow 3.0.6 environment, anyio is 4.10.0; without the fixture every test is
parametrized once more with trio, the environment has no trio, and 185 tests failed. Changing the fixture to return `"trio"`
on the host reproduces the same 185 failures.

How to apply: when a review finding says "this test helper is redundant", mark its evidence level as inference from reading
the code and require a real run on the oldest Compat version before it is deleted. For a helper that stays, add a one-line
comment saying which version's behaviour it guards against, so it is not judged redundant again.

## 5. Generated files: mutation canary and breeze-generated artifacts

Re-running a generator and diffing the resulting shasum only shows "the file didn't change" — that
is indistinguishable from "the generator never touched this file". The general procedure (back up,
corrupt, confirm the shasum changed, re-run, require both a generator failure and a restored
shasum) is in
[`harness-discipline`'s `evidence-discipline.md`](https://github.com/Lee-W/maigo/blob/main/skills/harness-discipline/references/evidence-discipline.md)
§24, "驗證『產生檔』的冪等性". In this repo it applies to the committed-but-generated artifacts:
provider registry modules like `get_provider_info.py`, OpenAPI specs, Task SDK/ctl datamodels,
metrics registries, supervisor schema snapshots — anywhere a "the generator produced this,
don't hand-edit it" claim needs to be verified rather than assumed.

### Backport conflicts on breeze-generated hash files: take incoming + verify with a scoped regenerate, not a global `--check-only`

A cherry-pick/backport that conflicts on breeze-generated hash files
(`dev/breeze/doc/images/output_*.txt`) shouldn't be resolved by guessing
which side is right. Take the incoming commit's value, then run `breeze
setup regenerate-command-images --command <group:command>` scoped to just
the conflicted command(s) to verify the regenerated hash matches exactly. A
global `--check-only` run will likely surface many unrelated pre-existing
hash mismatches (environment/breeze-shim-version drift) — that's noise, not
something to fix as part of resolving this conflict.

### Regenerating the OpenAPI specs and the UI TypeScript client without breeze

**Scope gate**: the diff changes an API model, a `Field(description=...)`, or a query-parameter
description under `airflow-core/src/airflow/api_fastapi/`. The description text is embedded in
generated artifacts, so every one of them must be regenerated (never hand-edited): the three spec
files `core_api/openapi/v2-rest-api-generated.yaml`, `core_api/openapi/_private_ui.yaml` and
`auth/managers/simple/openapi/v2-simple-auth-manager-generated.yaml` (all three written by
`run_generate_openapi_spec.py`), and the
UI client under `airflow-core/src/airflow/ui/openapi-gen/` (`schemas.gen.ts`, `types.gen.ts`, and
JSDoc in the service and query files). The `generate-openapi-spec` prek hook runs through breeze's CI
image, which often cannot start on a dev machine (see the arm64 entry above); the hook reporting
"Failed / files were modified" is the normal sign that it regenerated them.

Without breeze:

1. **Specs.** Run `scripts/in_container/run_generate_openapi_spec.py`'s logic in the
   `airflow-core` project environment (`uv run --project airflow-core python ...`): set
   `AIRFLOW__CORE__AUTH_MANAGER` to the simple auth manager, put `scripts/in_container` on
   `sys.path`, `from in_container_utils import generate_openapi_file`, then call
   `generate_openapi_file(app=create_app(), file_path=<spec>)` once per spec file (the
   simple-auth-manager spec is the third call in that script — read it for its arguments), with
   `only_ui=True` for `_private_ui.yaml`. Skip `validate_openapi_file()` locally — it needs
   `openapi_spec_validator`, which only the container has, and fails with `ModuleNotFoundError`.
2. **Set `AIRFLOW__API__FALLBACK_PAGE_LIMIT=50` for the run.** `limit` defaults come from
   `[api] fallback_page_limit`, read when `api_fastapi/common/parameters/base.py` is imported. A
   local `airflow.cfg` that sets a different value (for example 100) shows up as about 25 unrelated
   `limit` `default: 50 -> 100` changes; the container uses the default 50. Such a diff has nothing
   to do with your change. Decisive control: regenerate with the variable set and no model change
   — if all three spec files come out byte-identical, your own diff is the only source of change.
3. **UI client.** In `airflow-core/src/airflow/ui`, run the two commands of the `codegen` script in
   `package.json` (`openapi-merge-cli`, then `openapi-rq -i openapi.merged.json -c axios -o
   openapi-gen --operationId`). `pnpm codegen` first runs `pnpm install` on some machines and exits
   1 on the approve-builds prompt; when `node_modules` already exists, call the binaries directly
   from `./node_modules/.bin/`.
4. **Clean up.** A pnpm auto-install leaves a `pnpm-lock.yaml` change and a new
   `pnpm-workspace.yaml`; both are drift, not part of the change — restore or delete them and stage
   only the generated files by name. For a description-only change the TypeScript diff should touch only
   description lines, with no structural churn (editing existing description text gives equal
   insertions and deletions; adding a new description mostly adds lines — #71393 was +15/-3);
   anything else suggests a codegen version mismatch. `git diff --stat` on the spec files should show only lines about your description.

Not covered (not re-run when this was written): the airflow-ctl generated datamodels
(`airflow-ctl/src/airflowctl/api/datamodels/generated.py`) come from a `datamodel-codegen` hook
in `.pre-commit-config.yaml`; read that hook for its exact command rather than copying one from
here. Case: apache/airflow #71393 (a `Field(description=...)` on a partition-key field).

### The breeze shim's `uvx` environment cache goes stale when only `dev/breeze/src/` changes

The `breeze` shim (`uvx --from dev/breeze`) caches its ephemeral environment
in `~/.cache/uv/environments-v2/`, keyed by resolution hash. Breeze's own
version stays `0.0.1` and its `pyproject.toml` rarely changes, so an edit
under `dev/breeze/src/` never invalidates the cache — a prek hook that
shells out to breeze (e.g. `update-providers-build-files`) then silently
runs the **old** generator code, dirtying generated files (e.g. re-adding a
section a newer template commit removed). Symptom: a hook regenerates 100+
provider files with changes that contradict a recently merged generator
commit. `uv cache clean apache-airflow-breeze`, `uvx --reinstall`, and
`uvx --refresh` do **not** fix it. Fix — remove the cached env symlinks
whose archive contains `airflow_breeze`:

```bash
for link in ~/.cache/uv/environments-v2/*/*; do
  t=$(readlink "$link") || continue
  ls "$t"/lib/python*/site-packages/airflow_breeze >/dev/null 2>&1 && { command rm -f "$link"; command rm -rf "$t"; }
done
```

Verify freshness by importing a recently-added symbol via `uvx --from
./dev/breeze python -c ...` (needs `SKIP_BREEZE_SELF_UPGRADE_CHECK=1`). A
durable upstream fix would add `cache-keys = [{ file = "pyproject.toml" },
{ file = "src/**/*.py" }]` to `[tool.uv]` in `dev/breeze/pyproject.toml`.

## 6. Docs page screenshot procedure

When a PR adds or changes a docs page, attach a screenshot at PR-open time —
see `airflow-aware/SKILL.md` §8. This section is the how-to.

1. Build only the affected distribution, not the whole docs site:

   ```bash
   ANSWER=no breeze build-docs --package-filter apache-airflow-providers-<x> --one-pass-only --clean-build
   ```

   `--package-filter` takes the full distribution name (a glob is allowed);
   the positional form takes the short name (e.g. `common.ai`) — passing the
   full name positionally exits 2. The default scope already builds the Python
   docs **and** spell-checks them, so there is no separate spelling flag: to
   reproduce a CI docs-spelling failure (`Incorrect Spelling: '<word>'`) rerun
   this same command, and treat its exit code as the authoritative verdict —
   a grep for the flagged word only locates it, it doesn't prove the fix
   worked. This is a repeat mistake (plan text typed flags from memory on
   2026-07-14 and again on 2026-09-11): look the flags up in `breeze
   build-docs --help` of the worktree you are in (see the flags note in the
   last section of this chapter).

2. The built output lands under
   `generated/_build/docs/apache-airflow-providers-<dist>/stable/`. Open the
   HTML file directly with `file://` — no server needed to get real styling.
   Exception: a client-side search that fetches same-origin resources at
   runtime (e.g. Pagefind) is blocked by CORS under `file://` — verifying
   that specific behavior needs an actual `http://` server; a plain
   static-page screenshot is unaffected.

3. Take at least three screenshots:
   - The new page itself (the full page, so the reviewer sees surrounding context).
   - The index/toctree entry that links to it (proof a reader can actually find it).
   - The **after** state of any existing page whose section this PR rewrote.

   Getting a true before/after pair means building `base` branch separately
   too, which doubles the cost — ask before doing that extra build.

4. Before reusing an existing build's output, compare its mtime against the
   current `HEAD`. A stale build predating the current commit will screenshot
   old content while the file still exists and the build command still
   exits 0 — nothing about that failure mode is visible from the command's
   own output. Before trusting a screenshot, assert
   `document.styleSheets.length > 0` in the page to catch an unstyled blank
   capture.

5. **The rendered HTML is the evidence for a cross-reference.** A new `:ref:`
   resolving is only directly visible in the built page; a zero-hit warning grep
   or a bare exit code proves nothing about one specific cross-reference.

6. This machine's own ability to run `build-docs` is unrelated to whether
   its Breeze CI image can be rebuilt. `ANSWER=no breeze build-docs
   --package-filter apache-airflow-providers-<x> --one-pass-only` (with or
   without `--clean-build`) completes with exit 0 here in a few minutes — that's a separate image
   from the one that fails to rebuild on arm64 (see §3's
   `breeze-ci-image-unbuildable-arm64` entry below). Don't read "the CI
   image is unbuildable on this machine" as "skip the docs build check" —
   confirm the specific image involved before drawing that conclusion.

7. **A page containing a `.. mermaid::` diagram needs its own render check
   before a screenshot is evidence of anything.** This theme renders mermaid
   client-side via `mermaid.run()`, and diagrams starting outside the
   viewport are deferred until an `IntersectionObserver` fires — a headless
   screenshot taken before that fire either shows no `<svg>` yet or an `<svg>`
   mid-layout. Poll before capturing:

   ```js
   document.querySelectorAll('pre.mermaid').length ===
     document.querySelectorAll('pre.mermaid svg').length
   ```

   Scrolling a diagram into view to trigger that render has its own trap:
   setting `scrollTop` or calling `window.scrollTo` without an explicit
   `behavior: 'instant'` can pick up a smooth-scroll animation from the
   page's CSS, so a screenshot taken ~300-400ms later lands mid-scroll —
   the capture shows the fixed header overlapping content that should
   already have scrolled past it. Force instant scroll on all of
   `document.documentElement.scrollTop`, `document.body.scrollTop`, **and**
   `window.scrollTo({top, left: 0, behavior: 'instant'})` together, then
   re-read `window.scrollY` to confirm it actually reached the target before
   capturing. The simplest reliable capture is a full-page screenshot with no
   `clip` at all (`Page.captureScreenshot` with no `clip`/`captureBeyondViewport`)
   — a clipped capture computed from a pre-scroll bounding box, or taken
   right after programmatic scroll, has repeatedly produced a blank or
   wrongly-offset image even though the diagram itself rendered correctly.

8. **Judging whether a PR's existing screenshot is stale means comparing against what
   the screenshot captured, not against which files changed.** "The same template was
   modified since the screenshot" is only a lead. Evidence is the intersection of two
   things: the region of the page the image actually shows (read the image, or convert
   its height into screens of the page), and which section of the template or page the
   change landed in. A reviewer's "update the screenshot with recent changes" case: a
   rebase pulled in another PR that edited the same template, so it was asserted that
   the screenshot "will surely show it" — but that change only touched a section the
   screenshots never captured, and the images came out identical. Check in two layers:
   (a) whether the PR's own UI diff changed between the push the screenshot was taken at
   and now (compare the added/removed lines of the affected source per push), and (b)
   whether anything the base brought in lands inside the captured region. If the captured
   region can't be established, say "probably stale/fresh" rather than "definitely".

### Capturing an agent Dag run from the Airflow UI (common.ai evidence)

For the evidence rule see `delivery.md`. A route that worked, with a local model so no cloud API key is needed (the
user's choice at the time):

- **Model.** Run `ollama serve` on the host; from the container `http://host.docker.internal:11434/v1` reaches it
  (Docker Desktop, a 127.0.0.1 bind is enough). Connection: conn_type `pydanticai`, host set to that URL, extra
  `{"model": "openai:<model>"}` (see the Ollama example in
  `providers/common/ai/docs/connections/pydantic_ai.rst`). Check the model can do tool calling. A small model's tool
  retries exceed the default limit, so give the Dag's `SQLToolset` `max_retries=5`; not every run reaches the scenario
  you want to show, so allow for several runs.
- **Airflow.** Without a tty, `breeze start-airflow` fails at tmux attach (`open terminal failed: not a terminal`). Wrap it
  in a pty and run it in the background:
  `script -q <log> env -C <worktree> breeze start-airflow --backend postgres -t tmux --answer yes < /dev/null` (macOS
  `script` syntax), then wait in an `until` loop for `http://localhost:28080` (a delegated agent runs the wait loop only
  when its brief writes the loop out, which overrides the contract's default command shape; otherwise it reports that the
  server is still starting). Dags go in the worktree's `files/dags/`; the login is the simple auth manager's `admin` /
  `admin`.
- **Screenshots.** When the browser extension cannot connect, use the Playwright the UI ships:
  `airflow-core/src/airflow/ui/node_modules/.pnpm/playwright@<ver>/node_modules/playwright` (not
  `node_modules/playwright`). If the chromium that version wants is not installed, point `executablePath` at an existing
  `chromium_headless_shell-*` in the Playwright browser cache. When `recordVideo` lacks the matching ffmpeg, take frame
  screenshots and build the GIF with `ffmpeg` palettegen / paletteuse. Keep the script in the scratchpad, not the repo.
- **`SQLToolset`'s `schema`** is used only for listing and name matching; queries go through the connection's
  `search_path`. For tables outside `public`, set `options: -c search_path=<schema>` in the connection extra, or the
  model's bare table names are not found.
- **Clean up** the Ollama server and breeze that you started.

Evidence: one session (apache/airflow #77776).

### Local docs, chart and prek recipes (companions to steps 1–6 above)

- **Flags — check `--help`, the steps above may name flags your breeze lacks.**
  In current `main` (checked in `developer_commands.py` and `breeze build-docs
  --help` at `01907e047f5`) there is **no** `--docs-only`, `--spellcheck-only`
  or `--python`; `--docs-only` exits with `No such option`. Select a
  provider with `--package-filter apache-airflow-providers-<x>` (or the short
  positional `common.ai`) plus `--one-pass-only`; the default scope already
  builds Python docs *and* spell-checks them (steps 1–6 above use this form).
  `--sdk-docs-only` is SDK-only. On an older release branch whose `--help`
  still lists `--docs-only` / `--spellcheck-only`, those flags are defined there (confirmed in the `v3-1-test` / `v3-2-test` source, not run).
- **A fresh worktree's first `breeze build-docs` is slow.** It first builds that
  worktree's own breeze venv (~10 min, silent), then builds the CI image from
  scratch (30+ min of apt downloads) before Sphinx starts; with a recent CI
  image the image step takes seconds to minutes. Run it in the background,
  output to a file, **after the user has agreed to a CI-image rebuild** (it costs time and disk; ask first):
  `breeze build-docs --package-filter apache-airflow-providers-<x> --answer y
  > <log> 2>&1 < /dev/null`. `--answer` is an option of `build-docs` itself (declared on the command in
  `developer_commands.py`), so this position is the one to use. Without
  `--answer` and with a non-tty stdin, breeze
  asks whether to build the image and aborts with `Errno 22`, exit 1 — which
  looks like a docs failure but is the prompt. The background task's "exit 0"
  is the wrapper's; read the real verdict from an `echo DOCS_EXIT=$?` you add
  and from "Documentation build is successful". Spelling has no separate pass
  line (only the sphinxcontrib-spelling install line appears), so
  "no spelling report" is weak evidence. The spelling verdict is the
  build output file `generated/_build/docs/<dist>/stable/output-spelling-<dist>.json`
  (e.g. `apache-airflow-providers-common-ai` for `<dist>`): the check runs inside the same Sphinx build, and
  a clean run prints no spelling line. The builder deletes that file before building and, when it was not
  written and sphinx exited 0, reports `Spelling was not checked` as an error, so "did not run" shows up as an
  error, not as silence. Even so, the direct evidence is the file: its mtime is from this build and its content
  is `[]`; put that in a verifier's acceptance criteria. (Mechanism: `spelling_output_file`, `build_sphinx_docs`
  and `_read_spelling_errors` in `devel-common/src/sphinx_exts/docs_build/docs_builder.py`, lines 214, 273–282 and
  332–345 of the checked ref.) Verify rendering from the built HTML
  (`generated/_build/docs/<dist>/stable/…/*.html`, newer than the rst), not by
  grepping the rst. If it can't finish in time, say in the PR that the docs
  build is left to CI.
- **`--answer y` answers the CI-image rebuild question only, never a docker volume prompt.** Use it as the
  entry above says, after the user agreed to the rebuild. A different prompt can appear on a rerun in the same
  worktree: docker compose asks whether to recreate a volume whose settings no longer match the compose file
  ("data will be lost"). Don't answer it, and don't extend the `y` to it: recreating a volume deletes data and the
  volume may be shared with other worktrees, so that decision is the user's. Why the volume stopped matching the
  compose settings is not investigated. Report "docs rendering not verified; the user runs the docs build in an
  interactive terminal and decides on the volume" instead; prek's RST hooks are not rendering evidence. This was
  seen once, so don't generalise it to "docs builds always stall".
- **Don't run `breeze build-docs` from two worktrees at once.** All worktrees' docs builds share the Docker compose
  project `breeze-docs` (its network and volume). With two running, the later one exited 1 with
  `error while removing network: network breeze-docs_default has active endpoints` and prompted
  `Volume "breeze-docs_airflow-cache-volume" exists but doesn't match configuration in compose file. Recreate (data will
  be lost)?`; it passed once the other container finished (whether the first build was affected was not checked). Before
  building, `docker ps --filter name=breeze-docs -q` must be empty; to wait,
  `until [ -z "$(docker ps --filter name=breeze-docs -q)" ]; do sleep 20; done` (a delegated agent does not run the wait
  loop: it runs that `docker ps --filter name=breeze-docs -q` once; if the output is not empty, it stops and reports).
  Put the check in the brief of any agent that builds docs, and say to stop and report at the "Recreate (data will be
  lost)?" prompt, never answer yes. A failed build has already cleared its output under `generated/`, so a warning log
  left there is not this run's result and is not evidence of a pass. When another session on the machine is doing
  airflow work, expect the collision. Seen on apache/airflow #79742.
- **Host (no breeze) docs build on macOS can be a false report.**
  `uv run --group docs build-docs` in a provider directory without the enchant C
  library fails to load `sphinxcontrib.spelling`, reports doc-build and spelling
  errors, and still exits 0 — nothing was verified. Look for "Finished docs
  building successfully" and "Finished spell-checking successfully", not the exit
  code. Local route: `brew install enchant`, set `PYENCHANT_LIBRARY_PATH` to the
  `libenchant-2.dylib` under Homebrew's `lib` directory (`$(brew --prefix)/lib`),
  and add every `<worktree>/shared/*/src` to `PYTHONPATH` (else
  `ModuleNotFoundError: airflow_shared` from the `metrics_tables_from_registry`
  extension). Homebrew's dictionary lacks `Anthropic` and yields ~55 extra
  spelling hits, mostly unrelated to your change and never baselined against
  `main`; decide whether a hit is yours with `git show HEAD:<file>` (does the
  line already exist?). The breeze route needs no enchant, but another worktree
  building at the same time competes for the Docker daemon (a CI image build once
  stalled 70+ min).
- **Chart tests need breeze — there is no local `helm`.**
  `uv run --frozen --project chart python -m pytest chart/tests/...` raises
  `FileNotFoundError: 'helm'`. Use `breeze testing helm-tests --use-xdist
  --test-type <component>` (e.g. `airflow_core`; ~80 s, 769 passed, when the CI
  image already exists). Don't add `--skip-image-upgrade-check --answer no`:
  they were taken as pytest arguments (exit 4). For a mutation check, restore the
  template to `main`'s and rerun the same command to see the matching test go red.
- **A local `prek` older than `minimum_prek_version`** in `.pre-commit-config.yaml`
  (currently `0.4.8`) fails with `Failed to parse .pre-commit-config.yaml`
  (exit 2). Run `uvx prek@<required version> run --files <each file listed>`
  instead of touching the global install; the output must actually show
  `Passed` (not `no files to check`), and `shasum` the files before and after to
  prove no auto-fixer changed them.

## After `git worktree move`: Airflow-specific stale paths

The general symptoms and fixes (stale shebangs, stale `.pyc`, an old absolute path in
`.claude/test-command`) are in
[`git-workflow`'s `worktree-hygiene.md`](https://github.com/Lee-W/maigo/blob/main/skills/git-workflow/references/worktree-hygiene.md)
("After `git worktree move`"). The Airflow-specific instances:

- A pre-commit/prek `mypy-<project>` hook fails with exit 126, or with ``Failed to spawn: `mypy` ``
  (os error 2) when the hook runs `uv run ... mypy`: the shebang of `.build/mypy-venvs/<hook>/bin/mypy`
  still execs the old path's python. `head -1 .build/mypy-venvs/<hook>/bin/mypy`; if it shows the old
  path and `git check-ignore .build` confirms it is ignored, delete that hook's venv directory and
  rerun.
- Stale `.pyc` example: `dev/registry/tests/__pycache__`.
- `.claude/test-command` may carry the old absolute `AIRFLOW_HOME`.
- Provider venvs also need `PYTHONPATH=<worktree>/shared/secrets_masker/src` for tests that use the
  structlog `caplog` fixture (otherwise `No module named 'airflow_shared'` at fixture setup), and
  that path goes stale on a move too.
- The `.venv`'s editable-install `*.pth` files (under `.venv/lib/python<X.Y>/site-packages/`) keep the old absolute
  path. Symptom: pytest dies at collection with `No module named 'airflow.providers.<x>'` (raised while
  `providers_manager` loads entry points), which reads like a missing package although the entry point is
  registered and only the editable path is dead. Diagnose: `cat` one `*.pth` and check the path exists, and count
  how many still carry the old prefix. Fix (the `.venv` is untracked): copy the affected `*.pth` files to a new
  directory under the scratchpad first, then rewrite the old prefix with macOS's BSD sed (`/usr/bin/sed -i ''`),
  verify with `.venv/bin/python -I -c 'import airflow.providers.<x>'`, and confirm `git status` is unchanged. A
  full `uv sync --frozen` also works but is slow. The `direct_url.json` files in the dist-info directories are
  metadata only and don't affect imports.
