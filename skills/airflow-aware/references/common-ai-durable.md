# common.ai durable / journal review points

Read this file only when the diff touches `providers/common/ai/**/durable` (the durable / journal
machinery: `DurableRun`, `fingerprint_model_request`, journal replay, retry markers) or tests of it.
Loaded on demand by [`SKILL.md`](https://github.com/Lee-W/maigo/blob/main/skills/airflow-aware/SKILL.md).
Each point below is a **single-PR data point**: treat it as a question to ask in this area, not as a
rule for the rest of the repo.

## Durable tests don't pin a fingerprint digest

A test asserting `entry["fingerprint"] == "<64 hex chars>"` goes red only in the lowest-dependencies job
(`Low dep tests: providers / prov:LowestDeps`): the fingerprint is computed from what
`model.prepare_request(...)` produces, which differs under the lowest supported pydantic-ai, so the
digest changes while the latest-dependencies run stays green. Spy on the fingerprint function instead and
assert its identity argument:
`@mock.patch("airflow.providers.common.ai.durable.capability.fingerprint_model_request", autospec=True, side_effect=fingerprint_model_request)`,
then check `call.args[0]` (for example `"function:solo"` or `"fallback"`). That is independent of the
pydantic-ai version and still goes red if the identity is broken (mutation-checked on apache/airflow
#76801).

## A failure or divergence marker written on retry is reset after success, and a test runs one more attempt

When a retry mechanism writes a failure or divergence marker (for example the journal's `diverge_from`
or `model_at_fault=True`), ask "when is the marker reset?". Require a test that, after a success, runs
one more attempt and asserts no live model/tool call and no extra store write; the reset is written only
when a marker exists. A stale marker makes later attempts on the same journal re-run the model and tools
instead of replaying, and single-round happy/fail tests cannot see that cross-attempt residue. Case:
apache/airflow #76862 (a probe showed attempt 4 making 2 model calls and 1 tool call; fixed in
`DurableRun.complete()`).

## State that only matters within one run or one response lives on the run object

Scratch state valid only inside one run (or one model response) belongs on the object representing that
run (for example `DurableRun`), not in a module-level global cleaned up with `finally`. Case: apache/airflow
#76015 kept reserved tool-journal steps in a module global popped in `run_durably`'s `finally`; review
raised two problems: no global, and a reservation never claimed lingers so a later call with the same
`call_id` collides with the stale step. The fix rebuilt the whole table for each response
(`DurableRun.reserve`) and handed a step out only when `claim_reserved` matched both name and
fingerprint, with the global and the `finally` pop removed. When adding such a table ask whether its
lifetime equals an existing run object's; if so attach it there and replace it wholesale per response
instead of accumulating then clearing. If the journal is shared with another adapter (for example the
strands one), check that adapter's tests still pass.

## Reading or writing a third-party private attribute needs a test that goes red when it changes

If the code must touch a third-party private attribute or internal API (for example pydantic-ai's
`function_toolset._id`), require a test that fails when the dependency changes; if one already covers it,
don't add a duplicate, but its docstring should say it guards that dependency. A branch that overrides
behaviour but can never be called should be deleted rather than left half-tested. common.ai sits close to
pydantic-ai's internals for durable / journal, so private interfaces are where an upgrade breaks silently.
The use-site comment and local fail-open for such a read are in
[`python-aware`'s `code-style.md`](https://github.com/Lee-W/maigo/blob/main/skills/python-aware/references/code-style.md)
("A private attribute of stdlib or a third-party package gets a comment at the use site and a local fail-open"); this point is the test side.
When reviewing, for each `_`-prefixed third-party attribute access ask "which test goes red if this is
renamed?" (apache/airflow #76877: the private-attribute write was already guarded by 5 `TestToolsetIds`
tests, and an unreachable `validate_tool_arguments` branch was deleted).

## Ids and digests used for durable replay or approval resume must be stable across processes and unique

When the diff generates an id or digest for a toolset or capability (it is compared later, on durable replay or when an
approval resumes), check four things:

1. An input containing a `set`, or an object with the default `repr`, must not give a different id under a different
   `PYTHONHASHSEED`.
2. The id must not be recomputed on every later read from a nested dict that a hook or driver modifies in place.
3. Automatic numbering must skip ids that are already taken, including those inside a nested chain.
4. When the user brings a custom path such as an `AirflowDurability`, a component without an id must not make the task fail.

Cases (two PRs, four inline comments): #78860, where an input like
`{"session_parameters": {"QUERY_TAG": {"a", "b", "c", "d"}}}` gave three different ids under three `PYTHONHASHSEED` values,
and nested dicts handed to the hook by reference were the same dicts the id was recomputed from; #78943, where the numbering
ignored ids already taken (two `online_evaluation_0`) and a custom `AirflowDurability` left a component with no id and failed
the task. A local review caught only the custom-durability point; the hash-seed and in-place-modification points were missed.

How to verify: have the verifier compute the id once under each of several `PYTHONHASHSEED` values, and read it again after
modifying the nested parameters in place once the id has been obtained.
