# common.ai review checkpoints

Read this file only when the diff touches `providers/common/ai` (source, docs, example Dags or tests), or, for the last bullet of §5 alone, `providers/anthropic` tests. Loaded on demand by [`SKILL.md`](https://github.com/Lee-W/maigo/blob/main/skills/airflow-aware/SKILL.md). Each point is a **question to ask in this area**, drawn from one or two PRs, not a rule for the rest of the repo. Durable / journal code has its own file: [`common-ai-durable.md`](https://github.com/Lee-W/maigo/blob/main/skills/airflow-aware/references/common-ai-durable.md).

## 1. A new "pick one of N strings" parameter is a `Literal`

When an operator gains a parameter whose docs or validation list a fixed set of values, the annotation is `Literal[...]`, not `str`, so a typo in a Dag file is caught by mypy. Existing precedents: `on_approval_timeout: Literal["fail", "approve", "reject"]` in `operators/llm.py` and `on_stale_state: Literal["cancel_and_resubmit", "fail"]` in `operators/llm_batch.py`. A test of the bad value passes it through a kwargs dict, otherwise the test itself fails type checking (see the existing operator tests). Case: apache/airflow #78315, `on_empty_page` was typed `str` and a reviewer asked for `Literal["skip", "keep", "fail"]`.

## 2. Code examples in the docs import SDK names from `compat.sdk`

The provider supports Airflow 2.11, where `airflow.sdk` does not exist. In docs examples, SDK names such as `get_current_context` come from `airflow.providers.common.compat.sdk`, as the provider's example Dags do. A local review missed this on #77836 and a reviewer's inline comment caught it; keep it in the checklist for common.ai docs PRs.

## 3. Example Dags have a load test, and version branches are asserted by task id

For a PR that adds or changes files under `example_dags/`, check there is a test that loads them with `DagBag` (the provider's `test_example_dags.py` is the place). If an example adds or drops tasks on a version flag (for example `AIRFLOW_V_3_1_PLUS`), the test must assert the task ids against the flag; a "loads without errors" test stays green when a branch is broken. Look for each `if AIRFLOW_V_*` in the example and the matching assertion on both sides. Case: #78310, no test imported the example files at all, so a parse failure on 2.11 (a missing `start_date`) went unseen; the second review round found the load test still passed with a broken version branch. Loading on the lowest supported Airflow is a separate check (see the Compat recipe in `verification-tooling.md`).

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

- **Nested calls are invisible while the snippet runs.** `CodeMode` wraps tools in `run_code`; the nested call and return appear only in the `run_code` return's `metadata` (`tool_calls`, `tool_returns`), which exists after the snippet returns, and a snippet that fails first leaves nothing. A check inside one snippet of the form "call A, then rely on A having succeeded" that reads history always fails. To know at execution time use the capability hook `after_tool_execute` (the one `AgentSkills` implements in `skills.py`): nested calls trigger it with the same `ctx.run_id` as the outer call, and failed, rejected or pending-approval calls do not.
- **After a JSON round trip the nested parts are dicts.** Dumping and validating with `ModelMessagesTypeAdapter` does not rebuild nested parts in the metadata as `ToolCallPart` / `ToolReturnPart`. `AgentOperator` does this round trip on resume after a tool-approval pause, and for the `message_history` XCom. Code that filters parts with `isinstance` misses all of them; restore each with `TypeAdapter(...).validate_python` and skip what does not restore.

A record made at execution time is valid only within one run id; a resumed run is a new run, so the two fixes cover different cases and cannot replace each other. Questions to ask: does this code see the needed call while called inside a `run_code` snippet? does it still see it when the history was restored from JSON? Tests run a real `Agent` with `CodeMode` on a single snippet, plus a separate history that went through a JSON round trip; a hand-written metadata dict is not a substitute. Not verified: whether nested calls replayed under durable execution trigger `after_tool_execute`. Case: #77638 round four.

## 8. A sandbox example that switches a spec field by Dag param must really differ per sandbox

When an example Dag (or a callable `spec`) switches a `SandboxSpec` field by a Dag param, read the backend's docstring and its `_check_spec` first and confirm the field takes effect per sandbox on that backend, and that each param value produces a different sandbox. Fact as of 2026-12 (`sandbox/sbx.py`): `block_network` has no per-sandbox implementation there; `allow_egress_to` is applied per sandbox but can only narrow a host that was declared with `host_network_policy="deny-all"`. Returning `block_network=False` on a deny-all host passes the check, the sandbox stays offline, and `SandboxToolset` still tells the model it has outbound network access.

- Think in both directions: "ask for a restriction the backend cannot do" usually raises; "ask for a relaxation the backend will not grant" does not raise and shows up only by reading the code.
- Example Dags are not run against a real backend, so all checks passing does not mean the example does anything.
- The comment next to the example and the docs paragraph state both directions.

Case: #78608 self-review of an example Dag.
