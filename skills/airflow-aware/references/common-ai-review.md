# common.ai review checkpoints

Read this file only when the diff touches `providers/common/ai` (source, docs, example Dags or tests), or, for the last bullet of §5 alone, `providers/anthropic` tests. Loaded on demand by [`SKILL.md`](https://github.com/Lee-W/maigo/blob/main/skills/airflow-aware/SKILL.md). Each point is a **question to ask in this area**, drawn from one or two PRs, not a rule for the rest of the repo. Durable / journal code has its own file: [`common-ai-durable.md`](https://github.com/Lee-W/maigo/blob/main/skills/airflow-aware/references/common-ai-durable.md).

## 1. A new "pick one of N strings" parameter is a `Literal`

When an operator gains a parameter whose docs or validation list a fixed set of values, the annotation is `Literal[...]`, not `str`, so a typo in a Dag file is caught by mypy. Existing precedents: `on_approval_timeout: Literal["fail", "approve", "reject"]` in `operators/llm.py` and `on_stale_state: Literal["cancel_and_resubmit", "fail"]` in `operators/llm_batch.py`. A test of the bad value passes it through a kwargs dict, otherwise the test itself fails type checking (see the existing operator tests). Case: apache/airflow #78315, `on_empty_page` was typed `str` and a reviewer asked for `Literal["skip", "keep", "fail"]`.

## 2. Code examples in the docs import SDK names from `compat.sdk`

The provider supports Airflow 2.11, where `airflow.sdk` does not exist. In docs examples, SDK names such as `get_current_context` come from `airflow.providers.common.compat.sdk`, as the provider's example Dags do. A local review missed this on #77836 and a reviewer's inline comment caught it; keep it in the checklist for common.ai docs PRs.

## 3. Example Dags have a load test, and version branches are asserted by task id

For a PR that adds or changes files under `example_dags/`, check there is a test that loads them with `DagBag` (the provider's `test_example_dags.py` is the place). If an example adds or drops tasks on a version flag (for example `AIRFLOW_V_3_1_PLUS`), the test must assert the task ids against the flag; a "loads without errors" test stays green when a branch is broken. Look for each `if AIRFLOW_V_*` in the example and the matching assertion on both sides. Case: #78310, no test imported the example files at all, so a parse failure on 2.11 (a missing `start_date`) went unseen; the second review round found the load test still passed with a broken version branch. Loading on the lowest supported Airflow is a separate check (see "A claim that something loads on an older Airflow is checked at the provider's floor" in [`verification-tooling.md`](https://github.com/Lee-W/maigo/blob/main/skills/airflow-aware/references/verification-tooling.md)). Core's example-Dag tests run against `main` only, so the provider needs its own load test.

## 4. A new metadata key on a loader: check what the embedding side does with it

When `DocumentLoaderOperator` or a similar loader gains an output metadata key, look at the consumers. `LlamaIndexEmbeddingOperator` passes the whole metadata dict into the document and embeds with `MetadataMode.EMBED`, so a new key lands in every chunk's embedding text: re-indexing the same files gives different vectors, and a long value eats into `chunk_size`. Ask for the key to be excluded through `excluded_embed_metadata_keys` on the embedding side, or at least a changelog note; a follow-up PR is acceptable. Check this side before you suggest adding a metadata key yourself. Case: #78315, a suggestion to add `has_text: True` to pages was withdrawn after the embedding side was read.

## 5. Shared test fakes and builders live in one shared module

- A fake class, patch-target string, expected-value builder or data-writing helper used by two or more test files goes into a shared non-test module under `tests/unit/common/ai/` (`tool_parts.py` is the existing one) and the test files import it; do not keep a copy per file. Name helpers with a verb (`build_`, `write_`), as `AGENTS.md` requires.
- Two tests running the same scenario with different assertions are merged into one that keeps all assertions.
- An assertion that holds by the class definition (an `isinstance(<parent class>)` on a subclassed exception) is not written; keep the negative assertions that can fail.
- Compare structured output after parsing (`json.loads(output) == expected`), not by string replacement of quotes.
- The behaviour of a shared private helper is tested in one place; each public method's test covers only its own endpoint and rejection message. This applies to `providers/anthropic` tests too (apache/airflow #79333).

When merging or deleting tests, check every assertion of the removed test still exists in the kept one, and compare the test-ID list and the covered lines before and after. Case: #77638 round two, five comments of this kind; a helper copied into three files needs three edits whenever the XCom entry shape changes.

## 6. A tool that hands a file to the model returns the raw text

A tool in `providers/common/ai` that gives file content to the model (for example `AgentSkills`' `read_skill_resource`) returns the file as a string, without parsing it by extension. Parsing changes what the model reads: `yaml.safe_load` turns `on: push` into `{True: 'push'}`, `enabled: no` into `False`, and drops comments. A size limit that measures the bytes on disk does not bound the parsed result either: nested YAML aliases let a tiny file expand to tens of MB after parse and serialize. When reviewing "parse by extension, then return", ask whether the model needs the structure, and whether the limit measures before or after parsing. A test locks it by asserting the return value equals the file content character for character, with a YAML case containing a comment, `on:` and `no`. Case: #77638 round five (JSON and YAML both changed to raw text).

## 7. Code that reads message history to learn "was tool X called successfully" has two blind spots under CodeMode

For gates, counters or XCom publishing that walk the messages, with `CodeMode`:

- **Nested calls are invisible while the snippet runs.** `CodeMode` wraps tools in `run_code`; the nested call and return appear only in the `run_code` return's `metadata` (marked `code_mode: True`, with `tool_calls`, `tool_returns`), which exists after the snippet returns, and a snippet that fails first leaves nothing. A check inside one snippet of the form "call A, then rely on A having succeeded" that reads history always fails. To know at execution time use the capability hook `after_tool_execute` (the one `AgentSkills` implements in `skills.py`): nested calls trigger it with the same `ctx.run_id` as the outer call, and failed, rejected or pending-approval calls do not.
- **After a JSON round trip the nested parts are dicts.** Dumping and validating with `ModelMessagesTypeAdapter` does not rebuild nested parts in the metadata as `ToolCallPart` / `ToolReturnPart`. `AgentOperator` does this round trip on resume after a tool-approval pause, and for the `message_history` XCom. Code that filters parts with `isinstance` misses all of them; restore each with `TypeAdapter(...).validate_python` and skip what does not restore. Fields such as `outcome` survive the restore.

A record made at execution time is valid only within one run id; a resumed run is a new run, so the two fixes cover different cases and cannot replace each other. Questions to ask: does this code see the needed call while called inside a `run_code` snippet? does it still see it when the history was restored from JSON? Tests run a real `Agent` with `CodeMode` on a single snippet, plus a separate history that went through a JSON round trip; a hand-written metadata dict is not a substitute. Not verified: whether nested calls replayed under durable execution trigger `after_tool_execute`. Case: #77638 round four, reproduced on pydantic-ai-harness 0.78.

## 8. A sandbox example that switches a spec field by Dag param must really differ per sandbox

When an example Dag (or a callable `spec`) switches a `SandboxSpec` field by a Dag param, read the backend's docstring and its `_check_spec` first and confirm the field takes effect per sandbox on that backend, and that each param value produces a different sandbox. Fact as of 2026-12 (`sandbox/sbx.py`): `block_network` has no per-sandbox implementation there; `allow_egress_to` is applied per sandbox but can only narrow a host that was declared with `host_network_policy="deny-all"`. Returning `block_network=False` on a deny-all host passes the check, the sandbox stays offline, and `SandboxToolset` still tells the model it has outbound network access.

- Think in both directions: "ask for a restriction the backend cannot do" usually raises; "ask for a relaxation the backend will not grant" does not raise and shows up only by reading the code.
- Example Dags are not run against a real backend, so all checks passing does not mean the example does anything.
- The comment next to the example and the docs paragraph state both directions.

Case: #78608 self-review of an example Dag.

## 9. Masking: order, log calls, capability list and docs examples

- **Mask the whole text, then truncate or serialize.** When a toolset returns text from an external source (an HTTP response, a file, a query result), masking must run first: a cut in the middle of a secret leaves a prefix that no longer equals the registered value, so the masker does not match it. `ObjectStorageToolset` and `toolsets/http.py` show the order. A test uses a secret that the truncation point splits and asserts no prefix of it is in the output. Case: apache/airflow #78344, `toolsets/http.py`.
- **In a log call on a string, call `redact` (from `airflow.providers.common.compat.sdk`), not `mask_secrets`.** For a `str` the masking is the same (`mask_secrets` returns `redact(value)`), and CodeQL reported `py/clear-text-logging-sensitive-data` with the `mask_secrets(...)` call itself as the source; that the function's name (it contains `secret`) is what makes CodeQL treat the result as sensitive is an inference. The CodeQL check is a code-scanning result, not an Actions job: it has no job log and a rerun does not clear it, so read the alert. Case: #79336 (one PR).
- **One more capability can move `MaskingCapability` out of the innermost place.** `create_agent` appends it last so that it is innermost, but with a long enough list the order among `position="innermost"` members did not follow the list (observed on pydantic-ai-slim 2.69.0 and 2.78.0; the cause is inferred from reading pydantic-ai, not confirmed upstream). Another capability then sees unmasked tool output. A change to the number, position or `for_run` expansion of capabilities runs the whole `operators/test_agent.py` (`TestAgentOperatorMasksToolOutput` lives there), and a PoC or test uses a long list (11 or more in total) with the observer not at index 0. Seen with a default `AgentOperator` too: 6 or more user capabilities (11 in total), one declaring innermost and not at index 0, the tool coming from that capability's `get_toolset`, and it saw the unmasked result, while what went back to the model stayed masked. `cache_prompt=False`, `enable_tool_logging=False` and `durable=True` move the threshold (not measured). When you need to observe something the innermost member cannot see (for example an outer capability's recovery), first look for a way that adds no member; if one is unavoidable, fix the order first. That is how this was first hit: carrying one extra private outer observation point in `AttemptFailureCapability.for_run` took the list from 8 to 9 and turned `TestAgentOperatorMasksToolOutput::test_other_capabilities_only_see_the_masked_result` red (the raw fake secret was seen); a minimal reproduction without Airflow holds on pydantic-ai-slim 2.69.0 and 2.78.0. pydantic/pydantic-ai#19644 (in v2.84.0) fixed the ordering among innermost members — found with `gh` by a reviewer, **not run on 2.84.0** — and the provider's floor is `>=2.69.0` with no upper bound, so versions before 2.84.0 are still affected. Case: #79481.
- **A PR that changes masking or security behaviour: walk the docs examples as a reader would copy them**, and ask whether an example leads the reader into a form that gets masked, or stops working because of it. Case: #79388 (one PR).

## 10. SQL checks: tell the model, try each caller's engine, allow-list lateral sources

The general rule for checks over a parse tree (node allow-list, and a precheck that reads input the way the consumer does) is in [`strict-review`'s recurring patterns](https://github.com/Lee-W/maigo/blob/main/skills/strict-review/references/recurring-patterns.md), "Guards must see what the consumer sees". The points below are specific to common.ai.

- **A new rejection rule on model output has two costs to check.** Is the rule in the tool description (`QUERY_TOOL_DESCRIPTION`) or prompt the model sees, so it avoids the mistake up front (missing: nit)? When the check fails, does the whole task fail, or does the refusal go back to the model so `output_retries` lets it rewrite (no retry: should-fix or a follow-up)? Case: apache/airflow #78264, the rule rejecting SQL comments.
- **A fail-closed check that rejects on any of several dialect readings can refuse a query that is valid on the real engine** (MySQL reads `\'` as an escaped quote). List every caller of `validate_sql` with the engine it can reach (`SQLToolset`, `DataFusionToolset`, `LLMSQLQueryOperator` with or without `datasource_config` / `db_conn_id`), check the caller can narrow the readings (`dialect_readings`), and check the error says which reading refused. Try an input valid on only one engine, such as a string literal ending in a backslash, through each caller. Case: #78264.
- **`sqlglot` does not store the source of `CROSS APPLY`, `OUTER APPLY` or `JOIN LATERAL` as `exp.Table`** but under `exp.Lateral`, so a scope check that only walks `Table` nodes misses it, typed table functions such as `read_parquet` included. Accept `Lateral` sources from an allow-list and refuse the rest; tests cover bare and schema-qualified names, and the subquery / unnest / `generate_series` forms that should pass. Do not call `.sql()` on a node while building the refusal message for malformed input, which can raise a different exception. Case: #79578.

## 11. Tool return-value serialization: find which path an object takes

Read this section only when the diff touches how a tool's return value is serialized.

- The `str()` fallback for an object JSON cannot encode is in `_json_default` (`utils/masking.py`), which `json.dumps` calls through `dumps_masked`. The `except (TypeError, ValueError)` branch in `utils/tool_definition.py` runs only when `json.dumps` itself fails (a tuple as a dict key). A circular reference in a dict or list does not get there: `_mask` in `utils/masking.py` first replaces it with `"<circular reference>"`. When the model sees only an object's repr, cite `_json_default`, not that branch.
- `_json_default` is also the normal path for `datetime`, `Decimal`, `UUID` and `Path`, and every `dumps_masked` caller shares it, so a warning there is not a good fit.
- Before you judge a case or ask for detection or a warning, run `serialize_for_llm(<object>)` to see which path it takes.

## 12. The generic `pydanticai` connection: what Host and token mean depends on the provider

The generic `pydanticai` connection renames Host to `base_url`, `api_base` (LiteLLM) or `api_host` (xAI) after the
provider class's constructor, so the format Host needs depends on which parameter finally receives it.

- **xAI**: `XaiProvider(api_host=...)` hands the value to the xAI SDK as a gRPC target. `api.x.ai`, `api.x.ai:443` and
  `dns:///api.x.ai:443` work. With `https://api.x.ai` the provider still builds and fails only at request time, in the gRPC
  layer, with an unhelpful message; the hook now refuses values starting `http://` or `https://` when it builds the
  provider, and still lets other forms containing `://` through.
- **Snowflake**: through the generic connection, Password becomes `token` and is sent unchanged for the hook's whole
  lifetime, with no refresh. A fixed token such as a programmatic access token is fine; an OAuth or key-pair token fails
  after it expires. Use the Snowflake provider's `pydanticai_snowflake` for that, which regenerates the auth header on
  every request.

When reviewing or changing the connection field mapping, check provider by provider whether Host is a URL or a host name
and whether the token expires. The connection docs say only what a user can act on, with no statements about which
versions were verified. Case: apache/airflow #79482.

## 13. `ObjectStorageWorkspaceBackend` against emulators: behaviour only a run shows

Third-party behaviour observed on 2026-12-23, **only on Azurite 3.38.0 and fake-gcs-server 1.56.1, never verified against
the real services**. Quote the observed version when you write a claim about any of it.

- gcsfs 2026.10.1 replaces `GCSFileSystem` by default with a subclass that supports hierarchical namespaces, and every
  operation against fake-gcs-server then waits for a timeout (210 s for one test). Tests switch back to
  `gcsfs.core.GCSFileSystem` and pin it with `type(...) is`; `isinstance` cannot, since the default class is a subclass.
- adlfs lists a 0-byte placeholder object with a trailing slash as a file of the same name. In 2026.8.0, `ls` on any
  directory with a placeholder returns only itself; 2026.5.0 does so only when the placeholder is the only object.
- adlfs `find` on a path that is itself a file returns a list even with `detail=True`; without `withdirs`, objects with
  `hdi_isfolder` metadata are left out.
- adlfs `fs.rm` silently leaves a placeholder object; `rm_file` deletes it only with the trailing slash.
