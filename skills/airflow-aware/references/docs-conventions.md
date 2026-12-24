# Airflow docs-writing conventions (subset framing, symbol stability, shared examples)

Loaded on demand by `skills/airflow-aware/SKILL.md` — conventions for writing
or reviewing Airflow docs prose (`.rst` files, provider guides, docstrings)
that recur often enough to warrant a shared reference. Read this file when
writing or reviewing docs prose and one of the topics below applies.

---

## Label an upstream-driven subset as representative, and link the full list

When a list's membership is **not fixed by local code but decided by an
upstream package or by a caller-supplied identifier**, presenting it as a bare
heading/section reads as the complete set — a reader concludes anything not
listed is unsupported. Two things are required together: **label it as
representative/non-exhaustive**, and **link the upstream's full list**.

Case studies (recurring across providers):

- apache/airflow PR #69552: two review rounds both circled extras
  discoverability — one reviewer asked for an extra-name-to-package mapping,
  another asked for a link to the upstream extras list. Fix: after listing
  four model extras, add "extra names mirror the same-named
  `pydantic-ai-slim` optional group; see upstream install docs (`#slim-install`
  anchor) for the full list."
- apache/airflow PR #70497: a registry's `external-services` field rendered as
  a bare `<th>External services</th>`. A reviewer noted the base hook just
  maps `conn.password` to `api_key` for whichever provider the model id
  names, and dozens of that library's provider classes take `api_key` — ten
  listed out of many more means a reader concludes the rest are unsupported,
  and the list needs an edit every time the upstream package adds a provider.
  Fix: the header became "External services (examples)", with the schema
  description and contributing docs using the same vocabulary
  (representative / non-exhaustive / examples / compatibility matrix) and
  stating **why** an exhaustive list is impossible. This round didn't add a
  link to the upstream full list — a later review flagged that as the
  remaining gap in this same recurring pattern.
- apache/airflow PR #72049, `providers/openai/docs/operators/openai.rst`: a
  guide enumerated `service_tier`'s legal values (`'auto'`/`'default'`/
  `'flex'`/`'scale'`/`'priority'`) with no link to OpenAI's own API reference.
  The docstring on `operators/openai.py` already linked the Responses API
  reference — but the guide (`.rst`) and the docstring are two separate entry
  points, and a reader who lands on the guide never sees the docstring's
  link. Fix: added the authoritative link at the start of the section, before
  the enumerated values, so the list reads as "full list is here, here are a
  few worth knowing" rather than a closed set.

Why: "N picked out of M" is itself a claim about support coverage, and a
reader has no way to know it was a sample. An open set also needs a local-list
edit every time upstream adds a member — not labeling it representative signs
a maintenance commitment nobody intends to keep. Labeling it representative
without an exit (a link to where to find the full list) leaves the reader
knowing the list is incomplete but not where to look — that only solves half
the problem.

How to apply: before writing or reviewing an enumerated field/list, ask "who
decides this set's membership?" — a caller's model id, an upstream optional
group, or a third-party package's provider classes all mean an open set. For
an open set: (1) use the **same vocabulary** everywhere a reader encounters
the field (rendered heading, schema description, contributor docs) — don't
let three documents each invent their own phrasing; (2) state the mechanism
that makes exhaustive listing impossible, not just "this list is incomplete";
(3) link the upstream's full list, placed at the **start** of the section
before the enumerated values (not buried at the end), and added to **every**
entry point (guide and docstring) rather than assuming one covers the other.
If the set is actually fixed by construction (e.g. hardcoded subclasses of a
single vendor's hook), keep it exhaustive and don't add a disclaimer — a
disclaimer there would misrepresent it as open when it isn't.

---

## Connection docs stay actionable-only — cut implementation-mechanism detail

Connection docs (`provider.yaml` descriptions, hook docstrings,
`docs/connections/*.rst`) should only carry what a user can act on: what to
do, why, the concrete consequence, and a diagnostic clue (e.g. "check the
task log for the XX warning"). Cut:

- exception mechanism detail ("raises a TypeError that the hook catches")
- log strings copied verbatim
- version-verification provenance ("verified against pinned `<lib>` X.Y.Z")

Why: this content belongs in a commit message or PR description — evidence
for a reviewer, not guidance for a user. It reads like an internal debugging
note, and a version-verification note goes stale the moment a follow-up PR
lands, with nobody thinking to clean up a stray version string in a docs
file afterward.

Case study: `providers/common/ai/docs/connections/pydantic_ai_vertex.rst`'s
`vertexai` field warning box was rewritten from an internal-mechanism
description to pure consequence + diagnostic clue.

How to apply: before shipping a connection-doc edit, re-read it and cut any
sentence whose audience is actually "the reviewer of this PR" rather than
"the user configuring this connection" — move that content to the PR
description instead.

---

## Name a default in its own module — don't tell users to import a symbol that moves

Docs must not tell a user to import a private or unstable symbol that belongs
to someone else's internals. The strongest reverse signal that a symbol will
move again: **if the repo already has a compatibility/fallback import chain
written for it**, that chain is evidence of past churn — don't point docs at
it.

Case study: apache/airflow PR #70830, `common.ai` provider. `LLMRetryPolicy`'s
default redactor was originally an inline lambda in the signature, and the
docs told Dag authors to write `from airflow.sdk.log import redact` to layer
their own on top. A reviewer pointed out `redact` isn't in Task SDK's public
interface (`task-sdk/docs/api.rst` only autodocs `mask_secret`), and it has
moved four times — `providers/common/compat/.../sdk.py` carries exactly four
fallback imports for it (`airflow.sdk.log` →
`airflow.sdk._shared.secrets_masker` →
`airflow.sdk.execution_time.secrets_masker` →
`airflow.utils.log.secrets_masker`). Fix: extracted to a module-level
`default_redactor`, added to `__all__`, and the docs now point at
`from airflow.providers.common.ai.policies.retry import default_redactor`
instead.

Why: an import path in docs is a compatibility promise to the user. Pointing
at a private symbol you don't control turns someone else's refactor into
silent user-facing breakage — their custom redactor `ImportError`s or quietly
stops working after an upgrade. A named default exported from your own module
is a stable surface regardless of how the internals move.

How to apply: before telling users to import a symbol, confirm it's in that
package's public API docs. If the repo already has a compat/fallback import
chain for a symbol, treat that as proof it will move again and keep it out of
docs. If the default value in question is that kind of symbol, wrap it in a
named function in your own module, export it via `__all__`, and point docs at
that layer instead. Check docstring `:func:` cross-references for the same
symbol while you're at it — don't fix only the `.rst`.

User-facing doc snippets teach the canonical import (e.g. `from airflow.sdk import dag, task`), never a
provider-internal compatibility shim path meant only for in-package shipped code.

---

## Shared examples use the ecosystem-standard endpoint, not a single backend's private path

A doc that supports **multiple backends** must keep its shared (tool-neutral)
example on the ecosystem-standard API — hardcoding one backend's private
endpoint in the shared example secretly locks the reader into that backend,
contradicting the doc's own "any compatible backend works" premise. Per-tool
tabbed sections, explicitly labeled for one backend, are the place for that
backend's private paths — leave those as-is.

Case study: apache/airflow PR #69867, `common.ai` self-hosted-models guide.
The shared `example_agent_self_hosted` hardcoded Ollama's private
`/api/tags` model-list endpoint — flagged as "too Ollama-focused." Fix:
switched to `GET /v1/models`, the standard endpoint every OpenAI-compatible
server (Ollama/vLLM/LM Studio) exposes — which the guide's own "curl check"
section already recommended. The per-tool tabbed setup sections elsewhere in
the same guide stayed backend-specific, unchanged.

How to apply: when writing or reviewing a multi-backend provider doc, first
separate "shared example" from "per-tool section." Shared examples default to
the ecosystem standard (for OpenAI-compatible servers: `/v1/models`,
`/v1/chat/completions`, etc.); only a section explicitly labeled for one
backend's tab uses that backend's private path. A private single-backend
endpoint showing up in a shared example is the signal to neutralize it.

---

## AI/agent example prompts ask naturally; procedural knowledge goes in `system_prompt`

An AI/agent framework example's `prompt=` should read like a natural user
question, not an instruction that spells out API paths or steps. Endpoint/
procedural knowledge belongs in `system_prompt` instead.

Case study: apache/airflow PR #69867, `common.ai` provider. A reviewer pushed
back on an agent example's `prompt="Call /api/tags and summarize which models
are available."` with "should we just ask — 'Which models are available' —
instead of telling how." Resolved to `prompt="Which models are available?"`,
with the endpoint knowledge moved into `system_prompt` (e.g. "...the server's
model list is served at `GET /api/tags`."). Verified deterministic
tool-calling across repeated runs after the change.

Why: an example teaches the user's perspective — the prompt is what a person
would say, so it should read like human speech; "how to do it" is the agent's
own configuration layer (`system_prompt` / tool descriptions), not something
the user should have to say out loud. Grounding the endpoint in
`system_prompt` also avoids the model guessing at a path (which then hard-fails
on a 4xx from an HTTP-based tool).

How to apply: when writing or reviewing an example for `common.ai` (or any
agent framework), keep `prompt=` free of API paths or step-by-step
instructions. If the model needs grounding, put it in `system_prompt`, and
verify determinism by actually running the example more than once.

---

## `:any:` roles fan out to every domain — use a precise role instead

A `` :any: `` cross-reference asks every Sphinx domain to resolve the target.
A domain that doesn't implement `resolve_any_xref` falls back to Sphinx
calling `resolve_xref` once per role in that domain — normally a silent miss,
but not every domain stays silent on a miss.

Case study: apache/airflow PR #69445, upgrading `sphinx-argparse` 0.5.2 →
0.6.0. The new version's `commands` domain (absent in 0.5.2) logs
`WARNING: Error, no command xref target from <docname>:<target>` on every
`resolve_xref` miss instead of returning `None`. Docs builds treat Sphinx
warnings as errors, so any `` :any: `` target elsewhere in the docs — even one
with no relation to CLI commands, like `` :any:`os.environ` `` — now fails the
build. This is an upstream sphinx-argparse bug (an any-fallback probe
shouldn't itself warn), but the fix is local: stop using `` :any: ``.

Why: `` :any: `` is a "guess which domain this belongs to" role. It's
convenient to write, but every domain in the build gets probed for it, and a
badly-behaved domain (or a newly added one, as here) can turn an unrelated doc
elsewhere into a broken build. There's rarely an upside — the writer
typically already knows what kind of symbol they're linking.

How to apply: replace `` :any: `` with the precise role. To find which role a
target actually resolves under (Python stdlib symbols in particular), query
the target inventory directly instead of guessing:

```bash
python -m sphinx.ext.intersphinx https://docs.python.org/3/objects.inv | grep <target>
```

`os.environ` resolves under `py:data`, so `` :data:`os.environ` `` — not
`` :meth:`os.environ` ``, which is for callables like
`unittest.mock.patch.dict`. If a docs build newly starts failing after
bumping a Sphinx extension that adds a domain, grep the whole docs tree for
`` :any: `` first — it's likely the only affected role, and the fix doesn't
need touching every doc, just the handful using `` :any: ``.

---

## `.rst` pages need full-path `:meth:` / `:class:` / `:attr:` references

On a `docs/**/*.rst` page (outside an autodoc class context), write the full dotted
path, e.g. `` :meth:`~airflow.providers.common.ai.tools.claude_agent_sdk.AirflowTools.run` ``.
A bare `` :meth:`run` `` or a `~` plus a partial path does not resolve: Sphinx renders
plain unlinked text and the build does not necessarily warn. Short forms are fine inside
a docstring, where the class context resolves them.

How to apply: after editing, build the docs and count the rendered `<a>` links in the
HTML for each reference, using a known-good reference as the positive control; grepping
the `.rst` source is not verification.

---

## Provider docs' source links are version-pinned — a pre-release 404 is expected

Provider docs link back to GitHub source using
`blob/providers-<name>/|version|/...`, where `|version|` is a Sphinx
substitution that resolves to the package's current version. This is the
standard convention across the monorepo (core docs and every provider follow
it), because it points the reader at the exact source that shipped in the
version they're reading about — not whatever happens to be on `main` today.

Why it matters: if the version being documented hasn't been tagged yet (only
released as an rc, or not released at all), the rendered blob URL 404s until
the real tag lands. That's expected, not a defect to fix by pointing the link
at `main` instead — `main` drifts out from under a pinned doc the moment the
next PR merges, silently making the link describe different code than what
the version actually shipped.

How to apply: if a version-pinned blob link 404s during review, check whether
the corresponding tag exists yet (`git tag -l 'providers-<name>/<version>'` or
the GitHub tags page) before "fixing" it. Only escalate if the tag exists and
the link is still wrong (wrong path, wrong provider slug).

---

## New sub-pages nest into their parent page's own toctree, not the top-level index

When a topic already has its own page hierarchy (`operators/index.rst`,
`hooks/index.rst`, etc.), a new sub-page under that topic must be added to
*that page's* toctree, not appended as a new sibling entry in the top-level
`index.rst`'s Guides toctree.

The repo's convention: a parent page with a directory of children uses
`` .. toctree:: :glob: * `` to sweep every file in its own directory in one
shot, and the top-level `index.rst` lists that parent exactly once (e.g.
`Operators <operators/index>`). Adding a page directly as a new top-level
Guides entry duplicates it across two places in the nav and misrepresents it
as a peer of `operators/` or `hooks/` rather than a member of one of them.

Why: Sphinx warns "document not in toctree" for any `.rst` that isn't
reachable from a toctree somewhere, so a new page has to land in *some*
toctree to clear that warning — the glob-based parent toctree is the one
meant to catch it. Bypassing it and hand-adding to the top-level index
produces a flat, undifferentiated nav instead of the intended hierarchy.

How to apply: before wiring in a new sub-page, check whether its topic
already has a parent `index.rst` with `.. toctree:: :glob:`. If so, the new
file just needs to exist in that directory — the glob picks it up
automatically, and the top-level `index.rst` doesn't need touching. Only add
a brand-new top-level Guides entry when the page is genuinely a new top-level
topic with no existing parent.

---

## Prose external links use anonymous `` `text <url>`__ ``, not named `` `text <url>`_ ``

A single-trailing-underscore RST hyperlink (`` `text <url>`_ ``) registers
`text` as a named target for the whole document. If the same link text
points at two different URLs anywhere in that document, Sphinx raises
"Duplicate explicit target name" — and Airflow's docs build treats warnings
as errors, so this fails the build outright. The double-underscore form
(`` `text <url>`__ ``) is anonymous and never collides.

Airflow provider docs default to the anonymous form for prose external
links — a scan of `common.ai`'s `index.rst` found 38 anonymous links against
7 named ones, and the named ones cluster in generated tables, not
hand-written prose. The canonical case where the collision actually bites:
two links in the same file, both labeled `asc`, pointing at different
download URLs (e.g. two different release artifacts' signature files).

Why: it's easy to default to the single-underscore form out of habit (it's
the more commonly seen RST hyperlink syntax), and it works fine right up
until the same link text is reused for a different URL somewhere else in the
document — common in release/download docs where multiple artifacts each get
an `asc` / `sha512` link.

How to apply: when writing prose external links in provider `.rst` docs,
default to `` `text <url>`__ `` (double underscore). Only reach for the named
form (`_`) when the link genuinely needs to be referenceable elsewhere in the
document — and even then, check the rest of the file for repeated link text
first.

---

## Provider docs never cite source line numbers — point at durable symbols instead

Don't write `file.py:123`-style references into provider docs prose
(`providers/<x>/docs/**.rst`). A repo-wide scan
(`grep -rnE "\.py:[0-9]+" providers/common/ai/docs/`) turns up zero
precedent for it — line numbers drift with every commit, so a citation like
this in an ASF-published doc goes stale almost immediately, and it will get
flagged in review.

To point at "where a limitation comes from" instead, use a durable symbol: a
parameter name (`` allowed_tables ``, `` allow_writes ``), a class reference
(`` :class:`~airflow.providers.common.ai.toolsets.hook.HookToolset` ``), or a
quoted docstring sentence. File:line references still belong in review
material, plans, or scratchpad notes for a reviewer to check against — they
just don't belong in the shipped `.rst`.

This is one of the few places where a plan's acceptance criteria and the
doc's actual writing convention pull in different directions: a plan step
that says "cite `file:line` for every limitation" is describing what a
*reviewer* needs to verify against, not what the `.rst` prose should contain.
If that conflict comes up, follow this convention for the doc itself and say
so explicitly in the report — don't silently drop the plan's line-number
requirement without flagging it.

---

## `exampleinclude` requires START/END markers already present in the target file

Some providers use `exampleinclude` instead of the standard Sphinx
`literalinclude` directive to pull in example code. `exampleinclude` requires
the target file to already have matching `[START x]` / `[END x]` markers —
copying a working `exampleinclude` from a sibling page without checking the
new target file for markers will fail `breeze build-docs` (a system-test
example file with no markers is a common miss). Confirm the markers exist in
the target file before wiring up the include, rather than assuming every
example file follows the pattern of the one you copied from.

---

## Passthrough-kwargs docs must name the kwargs that break the wrapper, not gloss them as "any"

When an operator/hook design forwards a dict argument straight through to an
underlying SDK call (a common Airflow pattern: `response_kwargs`,
`hook_params`, any `*_kwargs`), the docs must not describe it as "any keyword
argument the underlying API accepts can be set there."

Why: the underlying SDK frequently has kwargs that **change the return
type** of the call, and the operator's own code right after the call assumes
one specific shape. Setting that kwarg makes the operator crash on the very
next line. Case in point: the OpenAI Responses API's `stream=True` makes
`responses.create` return a `Stream[ResponseStreamEvent]`, which has neither
`.status` nor `.output_text` — and `OpenAIResponseOperator.execute` reads
both immediately after the call, so the operator raises `AttributeError`
(apache/airflow PR #72049).

How to apply:

- Narrow the claim to "most keyword arguments … with the exceptions noted
  below," and make that sentence point at an actual exceptions list below it.
- Give each kwarg that breaks the wrapper its own entry describing **how it
  fails** — don't just list it among the available options with no warning.
- Offer an alternative path where one exists (e.g. "need streaming? call the
  hook directly from a `@task`").
- To find the exceptions: read the underlying SDK's `create`/`call` method
  overloads to see how many return types are possible, then read the
  operator's `execute` to see which attributes of the return value it reads.
  Any kwarg whose return shape falls outside what `execute` reads is one of
  the exceptions.

---

## A path a doc tells the reader to take must actually be reachable from that task

Before writing "take X and feed it into Y," go back and check the
implementation: does X actually leave the task it's produced in?

Judgment: a value that only appears in `self.log.*` calls is not reachable
downstream — it isn't in the return value, isn't pushed to XCom, and the
reader's only way to retrieve it is manually reading logs. A doc that tells
the reader to build on that value is describing a path that doesn't exist.

Case study: `OpenAIResponseOperator`'s docs originally said "use
`background=True` only when you plan to poll for completion or cancel the
response through `OpenAIHook` directly" — but `execute` only `return`s
`response.output_text`, and `response.id` (the value needed for
polling/cancelling) appears exclusively in `self.log.warning`/`self.log.info`
calls. Without the id, `get_response`/`cancel_response` can't be called at
all. Fix: rewrote it plainly as "don't set `background=True` on this
operator; for a background response, call `OpenAIHook.create_response`
directly from a `@task`" (apache/airflow PR #72049).

How to apply: for every "use A to feed B" sentence in a doc, grep the
implementation for where A actually goes. Only a `return` value or an XCom
push counts as reachable — a log call doesn't, no matter how prominent.

---

## When a doc asks the reader to check something, say how to find it

Reachability (above) asks whether the value gets out of the task; this one asks whether the reader
can **locate** the thing. A troubleshooting section or an error message that says "check the
file" or "inspect X" must also say where X is. For example, when the file name is a hash the
reader cannot guess, name the log line or warning and the field that carries its path (case:
apache/airflow #76381 — the durable journal's `path` field).

How to apply: for each "check X" in a troubleshooting section or error message, ask "how does the
reader know where X is?"; if the answer is not on the page, ask for the locating method (log field
name, path rule, command).

---

## Check `template_fields` before demoing XCom chaining into an operator argument

Before writing a doc example or example Dag that feeds an upstream XCom into
a downstream operator's argument, confirm that argument is actually listed
in that operator's `template_fields`. If it isn't, `` "{{ ti.xcom_pull(...) }}" ``
never gets rendered — it's sent to the external API as a literal Jinja
string. The example looks fine on the page and only reveals itself as
broken when someone actually runs it.

`XComArg` / `task.output` don't route around this — their resolution is also
gated on template rendering, so a non-template field breaks the same way
regardless of which XCom-reference syntax the example uses.

Case study: `OpenAIResponseOperator`'s `template_fields` was only
`("input_text",)`; a reviewer-requested `previous_response_id` chaining
example couldn't be made to work until `response_kwargs` was added to
`template_fields` (apache/airflow PR #72151).

Safety note: Airflow's templater only runs Jinja on **`str` leaf nodes**
(`task-sdk/src/airflow/sdk/definitions/_internal/templater.py:218-281`), so
adding a kwargs dict to `template_fields` doesn't accidentally template
list/dict/object values inside it — `PythonOperator.op_kwargs` is existing
precedent for this pattern.

How to apply: `grep -n "template_fields" <operator file>` before demoing any
XCom-into-argument example. If the target field needs to be added to
`template_fields` to make the example true, also add a test that calls
`operator.render_template_fields({...})` (no `dag_maker`/DB needed — see the
pattern in `providers/amazon/tests/unit/amazon/aws/operators/test_glue.py:1348`),
and run a mutation canary: remove the field from `template_fields` and
confirm the new test actually goes red.

---

## Provider docs describing vendor usage/cost fields link out for pricing, never restate it

When a provider doc or operator docstring describes a usage/cost field
returned by a vendor SDK, only state what's verifiable from the installed
SDK itself: field paths, nesting depth, whether one field is a subset of
another. Don't restate pricing semantics (rates, discounts) — link to the
vendor's own pricing/usage guide instead.

Two reasons: there's usually no primary source for the rate inside the
SDK's own docstrings, so any rate written into Airflow's docs is
unverifiable at review time; and vendor pricing changes without Airflow's
docs changing with it, so a restated rate silently rots. A reviewer's own
pricing claim in a review comment doesn't count as a primary source either
— either find a first-party source or link out.

Keep the verifiable half of a sentence (a subset/superset relationship
between two fields, if the docstring can actually support it) and cut the
pricing half, replacing it with "see `<vendor>`'s `<topic>` guide" plus a
link; match the link's domain to whichever vendor domain this file's other
links already use.

Case study: apache/airflow#72151, the openai provider's `cached_tokens`
field — the field's docstring said it billed at a discounted rate, which
isn't something the SDK's `Usage` model itself asserts.

---

## Cross-provider contributing docs must not present one provider's hand-built setup as built-in behaviour

`contributing-docs/` is the authoritative guide for **every** provider author. When describing
where a `provider.yaml` field "shows up", the test is not "is this true for my provider" but "is
it true for a second provider that hasn't done anything yet".

Case (apache/airflow #72939): while adding a `toolsets.external-services` field, the section went
through three drafts, each blocked in review for claiming more than was true:

1. "intended to be surfaced as a table on the registry's provider version page" — the registry
   side had no wiring (`ProviderContract` has no toolsets field; the connection-type wiring lives
   in `dev/registry/extract_metadata.py` and `extract_versions.py`, toolsets has no counterpart).
2. "is **not yet** surfaced" — in English "not yet" promises it is coming; with no issue or
   schedule that is an invented commitment. Same family: `today`, `currently`, `for now`.
3. "Both lists are rendered as tables on the provider's own Sphinx docs page" — true for one
   provider only: that page was that provider's hand-written `supported_services.rst`, and
   `providers_extensions.py` merely registers a directive in `setup()`; nothing scans
   `provider.yaml` to generate pages.

Verify before asserting "this field is shown in X" — run each separately (not one merged
alternation):

- `grep -rn "<directive name>" --include='*.rst' .` — how many providers actually use it? One
  means it is not built-in behaviour.
- `find providers -name provider.yaml -exec grep -l "<field name>" {} \;` — how many fill it in?
- Read the generating code: is it **passively registered** (the provider must add the directive)
  or **actively scanning** (pages auto-generated)?

If only one provider uses it, present it as an **example**, not as behaviour: "a provider that
wants to show it must add its own docs page with the `provider-toolset-services` directive, the
way common.ai does in `<path>`". This is the same overgeneralization family as writing a
one-datapoint observation as a universal claim, but applied to repo documents that later
authors will copy.

---

## Shipped code and docs must not cite anything under the gitignored `files/` directory

The repo's `CLAUDE.md` tells agents to put generated artifacts (reviews, reports, scratch output)
under `files/`, and `/files` is gitignored — so those files never enter any commit or PR.
Parking a load-bearing argument there and pointing at it from a shipped file means the argument
is not written. It reads fine on the author's machine, so self-checks never notice; a reviewer who
clones finds the target missing and cannot check the claim.

Case (apache/airflow #72939): a test module's docstring and a helper's docstring each said
`see files/<topic>/label-sources.md (planning artefact, not shipped)` as the derivation for four
constants and for why a gateway is not excluded. `git log --all --diff-filter=A --
'*label-sources*'` returned nothing — it was never committed. Marking it "(not shipped)" does
not exempt it; honesty doesn't give the reader the file.

How to apply: before pointing from shipped code / a docstring / docs at any file, run
`git ls-files <path>`; empty output means a dead link. Inline the load-bearing facts next to the
thing they explain (comment above the constant, the function's docstring) instead of pointing out.
In that case the four constants already carried their derivation and guarding test names, so the
docstring only needed to point at "the comment above each constant". When inventorying leftover
references, grep each directory separately rather than one `-r` from the root. Writing a
deliverable to a file is still right — it is for people to read, not a source shipped files may
cite.

---

## Behaviour explanations keep one full version in the how-to; docstring and changelog carry a summary

Don't write the same behaviour explanation (e.g. a budget across attempts) in the docstring, the
how-to `.rst`, and the changelog. Keep the full version in the how-to with a dedicated anchor; the
docstring gets a 3–5 line summary plus a `:ref:`; the changelog note keeps only the behaviour
change and migration, about 8–12 lines. The changelog and user-facing `.rst` state only behaviour a user can see and how it differs from the previous release; they never name an internal helper ("a shared `dump_…` helper" is implementation detail), because helper names belong in the PR description or commit message (#74695). When trimming, inventory sentence by sentence first: a fact
that appears in only one place must not be cut, and qualifiers (e.g. "on every Airflow version")
stay. (apache/airflow #73706, where a maintainer wrote "Lot of repetition across files … Let's trim
it down.")

---

## A tutorial or example page doesn't explain why the old approach was not used

When rewriting a tutorial or example page, describe only what the example does. Do not add
a paragraph of the form "The example does not use X, because …" explaining why an earlier
approach doesn't work. The reader sees the rewritten page and never saw the old version, so
the aside is noise; and the same warning normally already lives on the authoritative page
for X (the page that documents X's restrictions), where it belongs. Put "why not X" only on
X's own page, and let the tutorial at most link forward to the recommended approach. Case
(apache/airflow, a common.ai self-hosted-models tutorial): after switching the example from
wrapping an HTTP hook in a generic hook toolset to a dedicated toolset, an added "does not
wrap `HttpHook.run` in `HookToolset`" paragraph was questioned ("is this needed?") and
removed on two separate branches, because the hook page's "Restricting the agent" section
and the OpenAI-agents page already carried the warning.

---

## Behaviour claims in docs: check every branch before writing them

A sentence of the form "when X happens the system does Y" in a user doc, a docstring or a
behaviour table is usually written from the author's main path. When the code dispatches to
several implementations (authentication methods, synchronous vs deferrable, backends), the
sentence often holds on only some of them and the others do the opposite. Four rules, for
both writing and reviewing:

1. **Write: list the branches first.** Find the dispatch point (the function that picks the
   implementation from configuration) and list each branch. For every branch answer "does
   this sentence hold here?" with a `file:line`. A branch you cannot answer for is not named;
   the sentence uses wording that does not name it. When the claim holds on only some
   branches, state which ones and add one sentence about what the rest do. Docs and the
   docstring usually carry the same claim, so change both. Example: a doc said that an
   unreachable token endpoint fails over to the backup connection, but the failover depends
   on a signal that the hook's own retry produces; the path that gets its token through a
   third-party credential library never goes through that retry, so there an unreachable
   endpoint fails the task. Reading the dispatch function showed the true scope was finer
   than the reviewer's suggested narrowing: one path the reviewer thought did not hold did,
   and within one login method the first half held and the second did not. Copying the
   suggested wording would have produced a second inaccurate sentence, so check a reviewer's
   proposed narrowing against the same branch list and, when it differs, say in the reply
   where (apache/airflow #76797).
   "When it fails, the record says X" is such a claim: check at which step the record is
   written and what the closing `except` catches. A failure before the write leaves no record,
   and `except Exception` misses `BaseException` subclasses (`AirflowTaskTimeout`,
   `AirflowTaskTerminated`, `TaskDeferred`), so write "when step N fails", not "when the task
   fails" (#79670).
2. **Review a behaviour table cell by cell.** Docs that describe "what happens after this
   operation" (for example what clearing a task does to its stored state and to an external
   job) get read as guarantees. For each cell ask "when is this not true?" and answer from
   the code: synchronous vs deferrable (a deferrable run may not write state, and its
   `on_kill` may cancel the external run so "the old run is still going" fails), a default
   parameter that rules the case out (a concurrency limit of one means no second run),
   a configuration switch that overrides the cell (a clear-on-success setting defeats a
   "keep" option), a parameter that acts first (cancel-previous-runs), and the version
   that introduced each behaviour (a hook that exists only from one minor version, a
   behaviour only some UI paths have). Ask for an "unless" clause or a version note, or
   narrow the table to the synchronous mode and add one line for the other mode. Phrase
   the comment as a question with the code path or parameter named: "Can this cell say
   that?" (apache/airflow #76968, raised by a maintainer on another author's PR).
3. **A multi-page rewrite: diff against the old text, then make the sibling pages
   agree.** When several pages carry the same structured paragraph and are rewritten
   together, diff the new text against the old and list the how-to that disappeared (a UI
   checkbox, a request parameter, a configuration name); a rewrite that leaves only the
   claim without the way to get it is a regression. When one page has a problem, grep the
   other pages for the same sentence, then read the implementation each of those pages
   describes and decide per page whether the sentence holds there. Name in the comment only
   the pages where it does not hold; do not ask for a change on a page whose implementation
   makes the sentence true (the same sentence can be false for one adapter or backend and
   correct for its siblings, apache/airflow #79237). Pages outside the PR's diff are evidence
   for the judgment only; do not ask the author to edit them. The general version of this rule is
   in sweep (a) of
   [`strict-review/references/pre-pr-sweeps.md`](https://github.com/Lee-W/maigo/blob/main/skills/strict-review/references/pre-pr-sweeps.md).
   Give wording fixes as a suggestion
   block the author can apply directly. This sits next to the previous section: that one keeps the full
   explanation in the how-to; this one keeps it from being lost in a rewrite
   (apache/airflow #76968). The same applies when a change makes a behaviour exist
   only on newer dependency versions (for example a harness feature from one minor
   release up): universal sentences elsewhere ("there is no X", "only Y is used")
   go stale together. Grep every tool or symbol name **separately** across the whole
   guide, the docstrings and the migration table, and rewrite each hit into a
   conditional ("from version N on …"); fixing the one paragraph that introduced the
   behaviour leaves the rest false (apache/airflow #77638, where three later
   "there is no `list_skills`" sentences survived the first fix).
4. **A safety or isolation claim names the setting it depends on and what happens without
   it.** For a sentence that says "safe", "isolated" or "re-validated", check that it states
   which setting or parameter makes it true and what the behaviour is when that is unset or
   turned off (for example, "the agent sees only one database" holds only when
   `allowed_tables` is set; `validate_sql=False` changes what the operator guarantees).
   Ask the author to write the setting name and the default-case behaviour into the
   sentence. A value derived by hashing parameters (an id computed from connection
   parameters, say) may be described only as keeping the value out of the log; do not let
   the text say it protects secret-like values, and point credentials to the connection
   (apache/airflow #78860, #78915).

---

## Reviewing docs and example snippets: walk them through as a fresh copy-paste

When reviewing a docs or example-Dag PR, run each snippet in your head in a clean
environment as the reader would: every variable has a visible source, every command can be
copied as written, and every version requirement is stated where the reader will see it.

- A fallback or migration snippet that uses a variable never defined in the snippet leaves
  the migration path broken; point the author back to the guide's own fallback.
- A command inside a literal block must not wrap onto two lines: after copying, the second
  line runs as a separate shell command. Use one line, or a literal block that keeps it
  whole.
- A change that needs a newer Airflow (an example rewritten as `async def`, say) must state
  the version requirement in every affected example, not in one of them. Check the files one
  by one.

Mark these as nits with the concrete fix (one line, or a literal block). Source: a docs and
example-Dag review, three separate comments on one PR (apache/airflow #77071).

---

## `.rst` docs spell-check rejects coined nouns — literals are exempt, autoapi-generated pages count too

Airflow runs a spell-check lint over `.rst` docs that rejects words not in
its dictionary. Coined verbal nouns and informal jargon fail: `poller`/
`pollers` (use `poll loop`/`polling loop`), `unrendered` (say "a Jinja
string that has not been rendered yet" / "before rendering"), and similarly
any `-er`/`-ers` coinage built from a verb, or an `un-`-prefixed participle
with no dictionary noun/adjective form.

**Check the gerund separately from the verb** — a sentence can pass on its
verb form and fail only on the `-ing` noun. `subsetting` failed while the
same sentence's `to subset the advertised tool list` passed with zero
complaints; the base verb passing is not evidence its gerund will too — the
dictionary carries them separately.

**The check only sees prose.** The same coined word written as a literal
token — double backticks, a `:class:` role, a code block — is exempt. When
a page names an attribute whose name is itself a coinage, only the bare
prose sentence fails; the fix is rewording that one sentence, not renaming
the code symbol or wrapping prose in backticks just to dodge the check
(case: `replayable` in `providers/common/ai/docs/choosing_a_toolset.rst` —
6 occurrences of the word, only 1 prose failure).

**It also fires on autoapi-generated `.rst`.** The check runs on
`providers/<p>/docs/_api/.../index.rst` too (gitignored, generated from
Python docstrings) — a coined word in a public docstring fails CI exactly
like one in hand-written docs. It does not fire on commit message bodies,
but it's worth applying the same discipline there for consistency; inline
`#` comments and test code are never built into docs at all.

**A provider override of a third-party public method needs its own
docstring.** When a provider subclass overrides a public method of a
third-party class (for example the `before_model_request` and `wrap_run`
hooks of a pydantic-ai capability), write a docstring on the override; a
`#` comment above it does not count. A method with no docstring inherits
the parent's through autoapi, so the third-party text lands in the
provider's `docs/_api/.../index.rst`. Markdown cross-references in that text
(a bracketed `` [`ModelRetry`] `` is Markdown, not an rst literal) are read
as misspelled words and fail the spell-check. Verify locally with
`breeze build-docs <provider>` (for example `breeze build-docs common.ai`);
the build runs the spell-check by default and `breeze` has no
spell-check-only flag. Case: apache/airflow #77638, where the override used a
`#` comment and the Build documentation job failed on two such names until the
comment became a docstring.

**Use American spellings.** The dictionary is American English, so British forms such as `recognisable` and
`recognises` fail the build; `recognizable` and `recognizes` pass (case: apache/airflow #78344).

**How to apply**: before committing docs changes, eyeball any
noun-of-the-week coinages and replace with plain phrases. If the lint fails
on a word, the fix is wording — don't add it to a custom dictionary unless
it's a genuine technical term that belongs there (rare). The same posture
applies to the user-facing parts of a PR body and commit message; reviewers
read those too. Distinct from the "A deliberate-typo test value can collide
with codespell's dictionary" entry in
[`python-aware/references/test-conventions.md`](https://github.com/Lee-W/maigo/blob/main/skills/python-aware/references/test-conventions.md) — that one is about `codespell` flagging a *deliberate*
misspelling in a `.py` test value, not a coined-but-intentional word in
`.rst` prose.

## Mermaid diagrams in Airflow docs: split message flow from branches, keep subgraph titles to one line, confirm the folder is Sphinx-built

Three rules for `.. mermaid::` diagrams in `.rst` docs. For checking that a diagram actually
rendered before a screenshot counts as evidence, see
[`verification-tooling.md`](https://github.com/Lee-W/maigo/blob/main/skills/airflow-aware/references/verification-tooling.md)
§6 item 7.

- **A sequence diagram draws message exchange only.** A single diagram that carries a `loop`
  plus two or more `alt`/`else` arms for mutually exclusive terminal outcomes reads as more
  complicated than the prose it replaces. "Who said what to whom" and "how many ways can this
  end" are different information: keep the sequence diagram for the former and express the
  termination branches as a separate flowchart with decision nodes. (A first draft of a
  human-in-the-loop page that combined them was reported back as "the workflow looks more
  complicated now"; splitting fixed it and a later page reused the split shape.)
- **A flowchart `subgraph` title stays on one line.** The subgraph box is sized by its inner
  nodes, not by its title; a title broken with `<br/>` has its extra lines covered or clipped
  by the nodes. Shorten the title, or move the explanation into the prose outside the
  subgraph. This never fails the build, so only a rendered screenshot can show it — an exit
  code 0 from the docs build proves nothing here.
- **Confirm the doc folder is actually Sphinx-built before adding the directive.**
  `contributing-docs/*.rst` is rendered by GitHub natively and is not built by Sphinx, so a
  Sphinx directive (mermaid included) doesn't apply — check for a `conf.py` and whether the
  folder is in the `breeze build-docs` list first.

## Status claims in provider docs: verify against a primary source and align every mention

Before writing or approving a claim about stability, release state, CI or support in a provider's docs, changelog or PR description:

1. **Stability and Experimental markers.** Grep the feature name separately in the stability page, the feature's own page, the changelog and the PR description (one grep per spelling; check each pattern against a known hit), and align all of them in the same PR. A feature marked Experimental while the stability table still lists it as stable is the typical miss. The same applies when adding an exception to an unconditional sentence ("unchanged", "model instance"): grep each phrasing separately across docs and docstrings and mark every hit "exception added" or "not affected".
2. **Release state** ("shipped in X", "not released before 1.0", "safe to remove before 1.0"). Check each symbol or alias with `git ls-remote --tags` and `git show <tag>:<path>`, not with memory or commit dates. Separate the module path from the package-level re-export. Put a changelog `.. note::` in a section that is not cut yet, and recheck its position after resolving a merge conflict. **Whether a version is published is decided by PyPI, not by a tag**: `curl https://pypi.org/pypi/<dist>/json` and read `releases` and each `upload_time` (e.g. `apache-airflow-providers-common-ai`). A tag proves the source exists; local tags may stop at an `rc3` while the final release is already on PyPI (#74695: tags ended at `1.0.0rc3`, `1.0.0` was already on PyPI). Don't pre-write a changelog section for an unreleased version number. A stable-listed alias or signature that has shipped is kept until the next major (see `code-style.md`, "Keep only connection-backed calls on the hook"). Write what you cannot verify as unconfirmed.
3. **Present-tense promises about CI, support or stability.** Each one must point at an existing mechanism (a CI job, a process, a file); otherwise soften it into a non-claim. For CI wording, read the workflow and the scripts it runs rather than earlier prose or the PR description, and do not treat "canary" as "scheduled".
4. **"Tested with" versions, and examples that follow the doc's own advice.** A tested version is a fact about the moment it was written; a later re-lock changes what CI runs.
   - (a) When a doc says "tested with <version>" or "observed with <version>", read the version `uv.lock` resolves for that package. If they differ, write both: the version first observed, and the version the lock and CI use now. Do not rewrite the old observation as the lock's version unless it was re-verified on the new one, and do not add a sentence such as "tested locally with <version>" that cannot be verified. (For the re-lock side see `verification-tooling.md`, "A re-lock from `main`'s lock re-resolves…".)
   - (b) For every sentence that tells users to do something ("limit the loop with the task's `execution_timeout`"), look at the examples in the same PR: if they do not do it, add it, otherwise readers who copy the example lose the protection the doc recommends.
   - (c) After changing an example, check that the way the doc includes it (line range, or START/END markers) still points at the right lines.
5. **Behaviour or a version that comes from another PR.** For every "version + behaviour" a docs PR describes (for example "Dag run clear also drops state (3.5+)"), find its source: check each PR the body links with `gh pr view` for its state and milestone, and compare against how `main`'s source and the core docs currently describe it. If the source PR is not merged, that is a must-fix: ask the author to wait for it, or drop the dependent clause. A docs PR has no code to test, so "describes behaviour that doesn't exist yet" is only caught by checking the source PR; it is most likely when one author splits two PRs. Case: #76968 stated a behaviour whose source PR #76806 was still OPEN, and the `resumable-tasks` page it linked to said the opposite. Do this in the exploration step whenever the PR mentions a version number or has a `related:` link.

Examples (apache/airflow #74694, #74695): a changelog line said "like every other toolset's" while three toolsets had no `tool_prefix`; another said "shipped in 0.10.0" while the tag showed the class in an earlier release; a plan promised "the changelog records the latest tested version" when no CI job tracked that.

## Provider docs that name a third-party class: check it against the provider's declared floor, with per-tag evidence

Scope: the diff adds or edits provider docs or an example that names a class, function or parameter of a third-party
package (for example telling users to distinguish two error kinds by exception class).

A provider declares a minimum version of each third-party package in its `pyproject.toml`, and that floor is usually far
older than what the development environment has installed. A symbol that exists in the local install can be missing, or
be a different class, at the floor.

1. Compare every named third-party symbol with the declared floor. If it only exists above the floor, the doc must say
   from which version it is available and what the user gets on older versions. One case: a page told users to tell two
   error kinds apart with a rule keyed on distinct exception classes, but at the declared floor both kinds were the same
   class, so the documented rule could not separate them.
2. Prove the version with release tags, not with memory or the locally installed version: read the package source at two
   adjacent tags (one without the symbol, one with it) and cite both.
3. If you cannot check the tags, write the claim as unverified rather than picking a version.

## Example outputs and measurements in docs come from a real run

Source: apache/airflow #76799 (four review comments on one provider docs page,
plus a fifth caught while fixing them).

- **Paste a real run verbatim.** An example output (tool return values,
  query results) is captured by running the code — for common.ai, a
  `FunctionModel` driving the toolset against a breeze database needs no LLM
  key — and pasted as printed. Don't hand-write it or reorder it. The code
  block in the docs and the code that was run must be the same text, and every
  parameter the prose mentions must appear in that block, otherwise a reader
  who copies it won't see the same result.
- **A measurement sentence says what was measured and on what** ("one query
  was issued" — on which database, on which major version of which library).
  Anything not actually run is stated as "read from the source", not as
  measured.
- **Don't pin a third-party package's minor or patch version** in prose; it
  is stale at the next release. Name the major version, or the behaviour.
  **Exception, for framework integration pages (`docs/frameworks/*.rst`) only:**
  when a sentence describes third-party behaviour that no test or version pin in
  the repo holds in place, write the observed versions ("observed on X and Y")
  and say the common.ai provider does not guarantee the behaviour; in review, ask for it
  as a nit or a question (apache/airflow #79237). Connection docs are not
  covered; "Connection docs stay actionable-only" above applies to them.
- **SQL and hook-API calls in an example need a source** — a line you can point
  to in the code, or a run that exercised them. A column name or method that
  merely looks right (a MySQL catalog column, in the case above) is the
  typical miss.
- **A published guide carries no "this was never run live" note.** Run the
  code against a real workspace first, then remove the note instead of
  leaving it as a disclaimer (apache/airflow #76797, where a maintainer asked
  for a real-workspace run and the author ran it and deleted the note). A
  sentence such as "tested with <version>" that cannot be verified is
  deleted rather than reworded. See also item 4 of "Status claims in provider
  docs" above (a verifiable tested version is written as both versions), and
  the rule against test-status statements in "When to use X vs Y" below.

## A doc sentence "do X and you get Y" states where Y does not hold; example output omits unstable values

When reviewing or writing docs, ask of every "does / will / can" sentence: when does this not hold? Add one sentence for the exception or the unsupported input; a docs author who writes only the happy path sends readers into the exception (case: a doc told readers to match a retry rule on one exception class while the code raised a different one, #76783; a conversion that did not cover `bytearray` / `memoryview`, #76861). If an example's output contains values that differ on every run (memory addresses, timestamps), omit them or say they vary, so readers don't take them as fixed output (#76877). This section is about stating exceptions; keeping several mentions in sync is in "Status claims in provider docs" above. After adding a sentence that points readers to a non-default policy or option, reread the paragraph: put "By default" on each statement that holds only for the default, and say what happens otherwise ("the scheduler holds ..." is false under `MinimumCount`, #77775).

## An "upstream task prepares, downstream task uses" example passes the same hook params the downstream operator builds its hook with

When a doc teaches preparing a hook in an upstream task (for example common.ai's `ensure_model_ready` loading an Ollama model first), the example's hook parameters must match what the downstream operator passes when it builds its hook: read the downstream operator's `llm_hook` (`operators/llm.py` and `operators/agent.py`), which passes `model_id` and `fallback_conn_ids`. An example that passes only `llm_conn_id` prepares the connection's default model while the downstream task, which sets `model_id`, runs another one, and the example still looks correct. Before writing, read the line where the downstream operator builds its hook and list the fields it passes; the example and its prose cover the fields that change the result, and say that the rest (such as `fallback_conn_ids`) are out of the example's scope or covered by an existing limitation entry. One data point (the common.ai readiness doc, apache/airflow #75369); don't extend it to other providers' docs.

## "When to use X vs Y" comparison docs

A comparison doc needs why (X's core value proposition), when (bullets mapped to concrete operator/API names with doc
links), a mirrored "use Y instead when…" list, and a one-line rule of thumb at the end. Find the *real* axis of difference
before writing the difference section — a surface feature comparison that both sides share equally hasn't found the axis yet
(e.g. two "agent" operators don't differ by whether they have tools/MCP if both do; they differ by where the loop executes and
who controls the tools).

### A new connection type that overlaps an existing general one

When a new connection type reuses an existing connection or adds a layer of capability on top
of it (for example `pydanticai_databricks` next to the general `pydanticai`), users need to know
how to choose. Case: apache/airflow #76797 — a single-PAT example showed something the general
connection already did, so the page did not show what the new type adds (token refresh for OAuth,
Azure, federation).

1. Add a short passage to the guide: which situations the general type is enough for (say which
   fields to fill in) and which need the new type.
2. Build the example around a situation only the new type serves, not the simplest credential.
3. In a summary table (such as common.ai's `model_providers.rst`), list both types in the same row
   with the difference, worded like the table's existing rows of the same kind.
4. Do not put test-status statements in the docs ("only unit-tested", "not run against a real
   environment") — in any wording. If the verification scope matters, put it in the PR description
   or in the reply to the reviewer, not in the docs.

## Section headers name the specific things compared; no internal-component words

Section headers/labels name the specific things being compared, not a generic count or umbrella ("Two styles of X" teaches
nothing — name the styles). Keep internal-component words (e.g. "scheduler") out of user-facing prose; phrase from the Dag
author's observable perspective.

## User docs under `airflow-core/docs/` never name internal ORM models or tables

Scope gate: read this section when the diff touches the user-facing `.rst` under `airflow-core/docs/`.

Do not mention internal ORM model or table names in user docs (for example `AssetPartitionDagRun` or
`PartitionedAssetKeyLog`): readers cannot see them and do not need to. Rewrite the sentence as behaviour the user can
observe (for example "all the segment events count toward the same downstream run").

- When the text names a class, confirm it is a public name (for example `airflow.sdk.WaitForAll`) and reuse the
  cross-reference form the same page already uses (`` :class:`~airflow.sdk.WaitForAll` ``).
- Every identifier in the docs must be findable in the code. A spelling such as `WAIT_FOR_ALL` that does not exist
  is replaced with the real class name.

Case: a categorical-rollup paragraph in `assets.rst` named an internal model and the non-existent `WAIT_FOR_ALL`; both
were caught in review and rewritten. Adjacent rule: the entry above keeps internal-component words out of headers.

## `providers/<x>/docs/index.rst`: hand-written prologue above, auto-generated block below

`providers/<x>/docs/index.rst` has a hand-written prologue followed by an auto-generated block (marked by an "AUTOMATICALLY
GENERATED" comment) that gets overwritten at release time. Reordering/placement feedback on this file is answered by editing
**above** the marker (usually a short lead-in sentence), never by moving content at or after it.

## A change in user-visible API semantics updates the public description in the same change

When a new parameter/flag changes user-visible API semantics (e.g. how a special character is interpreted in a query param),
the **public description / OpenAPI spec must be updated in the same change** as the code — not left describing the old
semantics. Regenerate the spec + client after editing.

## New `common.ai` framework adapter: enumerate every place the existing adapters are listed

Scope gate: applies when a diff adds a framework adapter under `providers/common/ai` (one modelled on the existing
Claude Agent SDK adapter).

Besides the adapter, its guide, example Dag and tests, many docs and code spots list *all* adapters. Missing one makes
the new adapter look like a non-peer. One such change shipped without two of these spots (the features page's prose
and table, and the toolsets page's bridge list); the implementer's own `git grep` missed them, and an independent
verifier found them by searching where the predecessor adapter appears on `main`.

Method: take the **predecessor adapter's name** (the most recently added one; at the time of writing, the Claude Agent SDK) and list every place it appears
(`git grep -n 'Claude Agent SDK' providers/common/ai`, plus its identifier forms such as `claude_agent_sdk` and
`claude-agent-sdk` across `providers/common/ai` and `shared/observability`), then add a parallel entry at each. Line
numbers drift, so always re-run the grep rather than trusting a list. The places found that way on `main`:

- `docs/features.rst`: the sentence listing adapters and the table row
- `docs/toolsets/index.rst`: the bridge list
- `docs/index.rst`: the extras table
- `docs/stability.rst`: the experimental row
- `docs/observability.rst`: the framework tag values
- `docs/frameworks/index.rst`: table rows, tested-versions row, the guidance bullets and the toctree
- `src/airflow/providers/common/ai/utils/tool_metrics.py`: the `Framework` `Literal`
- `shared/observability/.../metrics_template.yaml`: the framework tag documentation
- `pyproject.toml`: the extra and the dev dependency group; regenerate `uv.lock` with the repo-pinned uv

Verification: `breeze build-docs common.ai` (the dotted short name) succeeds with no unresolved reference in the log,
and the new link renders as an internal reference in the built HTML. Run prek by listing each file explicitly; the
`update-providers-build-files` hook needs Docker.

## New `common.ai` public API or format/operator: check each doc claim per variant, then sweep the family's overview docs

Scope gate: applies when a diff under `providers/common/ai` adds a public method, a format or an operator, and writes docs
or docstrings for it. The adapter case above is a special case of the second half.

**Check each doc claim against every variant.** Do not check only the main operator in the diff. For every statement the
docs or docstring make, confirm it holds for: a mapped task, each template field (are they all used as given?), a
sibling operator that does not have the method (for example `LLMBatchOperator`), and a non-task environment (a whole-file
script, a subclass that builds its own agent inside `execute()`). Case (apache/airflow #77073, a new public
`build_agent()`): a maintainer left 8 inline comments, every one of the shape "the docs say X, the behaviour is Y" (no such
method on a mapped task, template fields not all used as given, no such method on a sibling operator, a whole-file script
needing `PYTHONPATH`), and the author changed each. Evidence: the same shape recurred on two later PRs, so it is no longer a
single-PR data point.
- Add to the review rubric: "each claim in the docs holds for each variant above". Also check that the tests use
  `autospec=True` and actually compare the call made by `execute()`.
- A claim about masking, validation or security must not be wider than the implementation: check it sentence by sentence
  against the real backend and the real coverage. Case (#78764): the docs said inputs were validated beforehand, but the
  vector store's `from_params` does not connect. Case (#77758): a task printing `password=hunter2` is stored verbatim,
  so a reviewer asked to narrow the sentence, and the rst listed "the task's own log" as a source although no supported way
  to use it existed yet.

**After adding a format or operator, sweep the family's lists and overview pages.** Search the new name across
`providers/common/ai/docs/` and compare each place with where the existing members of the same family appear: parameter
tables, the zero-dependency list, the index, `rag_pipelines`, `durable_execution.rst`. List what is missing for the author.
Case (#78587, #78308): both were caught by this mechanical check, a new HTML format absent from the format list and a
`durable_execution.rst` that still mentioned only `AgentOperator`; the author added both. This differs from the first half:
that one checks whether a claim is true, this one checks whether an item is left off a list.

## Examples and pipelines with a fixed path or a shared store: substitute mapped, overlapping and back-to-back runs

When a doc example uses a fixed path, or replaces or deletes data in a shared store, walk it through three scenarios: the
N instances of a mapped expansion, two overlapping runs of the same Dag, and two consecutive runs on the same worker.
Confirm they do not interfere, and that the doc states the single-writer rule or shows a unique path. Ask three questions
when reading an example: what happens with N instances, with two runs at once, with two runs back to back on one worker.
If there is a fixed path or a "replace or delete shared data" step, ask for a unique path (built for example from the
context's `run_id`, `task_id` and `map_index`) or for an explicit single-writer statement.

Cases (two PRs, same reviewer): #78764, with `.partial(vector_store=...).expand(documents=...)` the shared store ends up
holding only the pages of the instance that ran last; #77758, a mapped instance or two runs on one Celery worker read each
other's logs. This overlaps with the previous section but is not the same: that one checks whether a documented claim is
true, this one checks that the example itself is safe under concurrency.
