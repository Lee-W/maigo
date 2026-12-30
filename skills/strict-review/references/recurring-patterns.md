# Strict Review — Recurring Must-Fix Patterns (Extended)

Loaded on demand by `skills/strict-review/SKILL.md` — **expanded rationale and recipes
for cross-cutting patterns that surface frequently enough to be named**.
Read this file when a pattern listed in the "Recurring must-fix patterns" section of
SKILL.md applies and you need the full reasoning or a worked example.

---

## Commit body is a contract — verify it matches the diff

A commit body that states a runtime behaviour ("X defaults to Y", "we now raise on Z",
"ordering is guaranteed") is a **contract** future bisect users will trust. When body prose
says "X happens", the diff must show X happening.

How to apply during review:

1. For each behavioral claim in the commit body (defaults, fallbacks, raise conditions,
   ordering, validation rules) grep / read the relevant code path to verify.
2. If code does not match: **must-fix**. Either implement the promised behaviour (Option A)
   or rewrite the commit body to describe what the code actually does (Option B). Do not
   accept "this is just docs".
3. Pre-release status does **not** downgrade this. Wire-format mutations are acceptable
   pre-release, but the commit body's promise about behaviour must still align with the diff.

---

## PR title/description is a contract — verify it matches the diff

A PR title or description that states a behavioural/scope claim ("adds X", "migrates Y to Z",
"still WIP, doesn't cover W" ) is a **contract** the reviewer trusts before opening the diff.
When the title/body says "X is done" or "the PR covers files A/B/C", the actual diff must show
that.

How to apply during review:

1. For each behavioural/scope claim in the PR title and description, check it against the
   actual diff — not against the plan or an earlier revision of the PR.
2. If the claim no longer matches (work described as done isn't, files described as in-scope
   were pulled out, a "draft" label lingers on a finished PR): flag it. **Must-fix** when the
   mismatch would mislead a reviewer's judgment of what to check (e.g. description claims full
   coverage but a code path is untouched); **nit** when the drift is cosmetic (stale wording that
   doesn't change what the reviewer needs to look at).
3. Don't accept "the description is just an early draft" as a reason to skip this — an
   unrefreshed description after several rounds of review-driven changes is exactly the failure
   mode this pattern targets.

---

## Underscore-private exception that consumers must `isinstance`-check is de-facto public API

When a module defines private exception classes (`_FooError`, `_BarError`) and a consumer
must `isinstance`-check one of them to distinguish failure modes, that one exception is
**already public API** — the underscore is a lie.

Two-step signal to watch for:

1. Multiple exception types exist behind a common wrapper (e.g., `_PollFailure(exc)`).
2. A consumer must inspect `.exc` and branch on its concrete type.

How to apply: the exception whose `isinstance` result drives consumer behaviour must be
renamed (drop the underscore) and added to `__all__`. Siblings that consumers never branch
on by type — only generic catch or re-raise — can stay underscore-private. Selective
promotion is the discipline; do not broadcast the whole hierarchy.

> Concrete case studies for this pattern (Airflow incidents) live in
> `skills/airflow-aware/references/review-checks.md` — read them when reviewing an
> Airflow diff and a worked example helps.

---

## New public symbol must export at the same surface as its siblings

When a diff introduces a new public Enum / class / type intended for user-facing
call sites (e.g., a kwarg value type), it must be reachable from the same
top-level import surface as the sibling symbol whose kwarg consumes it. If
`Foo` is reachable via `from pkg import Foo`, a new `Bar` used as
`direction=Bar.FORWARD` on `Foo` must also be reachable via `from pkg import Bar`
— not from a deeper internal path.

How to apply during review (checklist item 4 — convention conformance):

1. Identify the sibling symbol(s) — typically the class whose kwarg/parameter
   consumes the new symbol.
2. Grep how the sibling is exported (`__all__`, top-level re-import,
   lazy-import / `TYPE_CHECKING` table).
3. Verify the new symbol matches the sibling on every export surface. Missing
   entries → **must-fix**, not nit. A docstring example using a deep-path
   import is part of the same gap — it confirms the symbol isn't reachable
   from the surface a user expects.

Asymmetric import depth signals an oversight, not a deliberate design choice —
users typing the new kwarg instinctively reach for the same import root they
already use for the surrounding class.

---

## Concurrent PR 根本修法優先

發現另一個 concurrent PR 在 SDK/library 層修同一問題的根本（例如改用 SDK 提供的 credential
類別，取代手動 URL path 拼接），而當前 PR 只在 test / workaround 層修症狀時——在 comment
裡肯定當前解法「not wrong」，但明確指向 SDK 層的根本修法，說明後者 ready 後當前 PR 會被
supersede。傾向推薦架構層解法而非繞路補丁。

---

## Naming review: enumerate new defs mechanically, don't eyeball the diff

Before judging item 4's naming sub-check, mechanically list every new `def` /
method / inner (nested) function in the diff against a merge-base baseline
(`git diff <base>...HEAD` or `git merge-base` — see
[`change-site-enumeration`](https://github.com/Lee-W/maigo/blob/main/skills/change-site-enumeration/SKILL.md)
for the general enumerate-don't-eyeball discipline), then judge each name
one by one. Reading the diff by eye reliably misses **nested/inner test
helpers** — they're indented, small, and easy to skim past as "just part of
the test body" rather than a named symbol that needs its own naming
judgment.

Case: a nested test helper named `next_step` slipped through three
consecutive review rounds untouched — none of them caught the naming defect
because none of them produced an explicit list of new `def`s to check
against. Only enumerating mechanically (grepping `^\s*def ` on the new lines
and going through the resulting list one entry at a time) surfaced it.

Predicates belong in the list too: a predicate takes an `is_` / `has_` name and must not raise, so check both when it appears in the enumeration.

How to apply: run a `def`/`async def` extraction over the diff's added lines
(not the whole file — unchanged names aren't this review's business), list
every match including nested ones, and attach the judgment list to the
review output so the enumeration itself is auditable, not just the
conclusion.

## Refactor PRs: a removed `order_by` / filter / limit needs the author's explanation, asked as a question

In a refactor diff, scan the **removed** lines for ordering, filtering and
limiting clauses (`order_by`, `.where(...)`, `limit`) as well as the added
ones. A refactor is supposed to preserve behaviour, so a deleted `order_by`
that the description and commit body never mention cannot be assumed
irrelevant: result order, which rows get picked and how many are fetched may
all have depended on it. The author has to account for it.

Also check every variable, parameter or attribute whose **content changed type
in the refactor but kept its old name** (for example a name that used to hold
an id and now holds a SQL clause). State plainly what the name no longer
matches ("this holds a clause, not an id"); this one is a direct statement,
not a question. The "Naming review" section above (enumerate the new defs
mechanically) covers new definitions only, so it does not catch these
renamed-in-content cases.

Send the finding as a **question, not a verdict**: "why do we remove X?" asks
the author to explain without presuming a defect, and it is the form an
experienced maintainer used on apache/airflow #69849 (two short comments, one
on a misleading name and one on a dropped `order_by`). Do not mark such an item
NEEDS_CHANGES on the removal alone; the answer decides whether it is a defect.

The same question form fits an **unreachable branch or a redundant optional
parameter**. When the local report concludes "the only production caller always
passes a value, so this branch is unreachable, and the parameter became
optional only to avoid editing existing tests", the comment that goes out is one
question, e.g. "When will `asset_id` be None?" (apache/airflow #74583), not the
conclusion. If there is a real caller, the author names it; if not, the author
reaches the conclusion themselves.

## Python diffs: grep added lines for local imports and bare mocks

Reviewers of a Python PR repeatedly flag two things by eye that a mechanical
pass catches: a function-local import that duplicates a top-of-file import, and
a bare `MagicMock()` where the repo says `spec` / `autospec`. Reading the diff
misses them for the same reason it misses nested helpers.

How to apply: run these two greps over the diff's added lines, then judge every hit.

```bash
# (i) indented added imports (leading whitespace excludes top-level `+import os`;
#     `+++ b/x.py` headers don't match because the char after the first `+` is `+`, not whitespace)
git diff <base>...HEAD -- '*.py' | grep -E '^\+[[:space:]]+(import |from [^ ]+ import )'
# (ii) bare mocks / patches (drop the `+++` file headers first)
git diff <base>...HEAD -- '*.py' | grep -E '^\+' | grep -v '^+++' | grep -E 'Mock\(\)|patch\('
```

`patch(..., autospec=True)` also matches (ii) and needs human reading; so does
`mock.patch(...)` carrying `spec`. Judge each hit against the target repo's CLAUDE.md
(Coding / Testing Standards) and `python-aware`: a local import is a finding except
the cases `python-aware`'s Coding rules (`skills/python-aware/SKILL.md`) allow, and
never to re-import a name already imported at top level; a bare mock is valid only
for a logger attribute (`instance._log = mock.MagicMock()`), per `python-aware`'s
test conventions. Attach the hit list to the review output so the enumeration is
auditable.

For mocks without `spec` / `autospec`, list every one in a single finding rather than adding more in
later rounds. Many of them can be must-fix; when the same PR has only one or two stragglers left,
put them inline marked non-blocking instead of escalating (one sample, apache/airflow #71349).

## Naming: name by what it is, not by its first caller's use case

Flag a name that encodes the calling context rather than the operation it
performs. Name a function/method/variable by what it **intrinsically does**,
not by the use case of its first/current caller.

Example: a helper named after a domain-specific use case (e.g. something
read as partition-specific) may in fact compute a generic operation (e.g.
"calendar day + timetable timezone → UTC instant") that only touched that
domain because its first caller happened to compare the result against a
domain value. An over-coupled name misleads the next reader, blocks reuse,
and pretends the abstraction is narrower than it actually is (it can also
provoke a wrong placement debate — "why does the base class have this
narrow concept?" — when the real issue is just the name).

How to apply: before accepting a name, ask "what does this compute,
independent of who calls it?" If the name only makes sense given one caller,
flag it for a rename to the general operation. Verb-first naming
(`resolve_`, `compute_`, `get_`, `build_`, `find_`, `extract_`) generally
reads better once decoupled from the specific caller.

## Naming: guard-then-hook pairs use two distinct verbs, not an underscore

Flag a new guard-then-hook (template-method) pair — a public entry point
plus a private override point it delegates to — that's named with the same
verb differing only by a leading underscore (`x` / `_x`), when the same file
already has an existing pair that uses two distinct verbs for the same
shape. The underscore-only idiom itself has legitimate Airflow precedent
(`get_dep_statuses` / `_get_dep_statuses`, `is_authorized_*`) — the problem
isn't the idiom, it's **two different naming conventions coexisting in one
file**. A neighboring pair that already reads "public = intent, private =
mechanism" via two distinct verbs sets the file's convention; an
underscore-only pair placed a few lines away forces the reader to jump to
the definition to figure out which one is the entry point.

How to apply: before naming a new guard-then-hook pair, check the same file
for an existing pairing convention and follow it. Without a precedent, name
the private hook after what it mechanically does, and name it distinctly
from any other private method operating on similar-but-different input in
the same class (don't let two private methods differ only by which value
they take). Keep the public name aligned with the external vocabulary it
serves (e.g. a wire-format field name it implements). If a file mixes both
idioms and needs collapsing, collapse the **whole set** at once — leaving
one pair unconverted just adds a third style to the file, which is worse
than the original inconsistency.

## State the rule, don't enumerate a set derivable from code

Flag a comment or docstring that lists "all the other X" or enumerates a
**set derivable from the code itself** (the types a handler covers, the
modules following some convention, the call sites of something) instead of
stating the underlying rule. Ask: will this list grow as the code grows? If
yes, any enumeration has exactly two fates — incomplete now, or wrong the
next time someone adds a member. Push for a rewrite that states the rule
itself (a rule doesn't go stale as the set grows).

**Signal to escalate, not add one more list member**: if the same shape of
defect — an incomplete enumeration — surfaces a second round after being
"fixed" by adding the missing member, that's the sign to change approach
entirely (state the mechanism, drop the list) rather than push for an
N+1th enumeration.

How to apply: when a diff's comment/docstring lists members of a
code-derived set, check whether the list's membership is decided by code
(not a manually-maintained allowlist) — if so, require the rewrite state the
rule rather than the members. Confirm the rewrite still carries the original
point (e.g. "intentionally" / "by design") the comment was meant to convey —
narrowing scope to avoid over-enumeration can silently drop the original
point along with it.

**Companion case: a check now enforces the invariant a comment enumerates by hand.** When a
lint hook / test / linter rule starts **enforcing** an invariant that a prose comment previously
described member by member (e.g. a comment listing which fields two sibling classes must keep in
sync), delete the manual enumeration once the check covers it. Keep only the part the check cannot
convey — typically *why* the constraint exists. The enumeration drifts from the enforcement over time
(the check gets updated, the comment doesn't); the check is the authoritative spec, so a comment
duplicating it is a maintenance liability, not a safety net.

## A list already owned by another section defers to it — no partial copy

When some other section already **owns** an enumerated list (rejected constructs, supported formats,
checked fields), every other place that would repeat it uses a cross-reference instead of copying
part of it. This is the documentation-side companion of the rule above: a partial copy is a
derived enumeration that drifts from its owner.

**Listing three items plus a "not exhaustive" disclaimer is half a fix, not a compromise.** The
disclaimer doesn't stop the copy from drifting from its owner — it just pushes the "this copy might
be stale" judgment onto the reader, who usually doesn't click through to check. Either defer the
whole list, or this section genuinely is the list's owner.

**The only exception is an item this same page already set up a forward reference to.** If the
preceding sentence already named two things and implied they behave the same way, deferring both
together leaves that sentence unresolved — keep the divergence written out. The test for keeping
something is "does removing it leave a dangling sentence," not "is this item more important than
the others."

Case: a guide page listed 3 of the 10 constructs a fail-closed check rejects, a few lines below a
cross-reference to the section that owns the full enumeration. A first pass changed the wording to
"here are four, this is not exhaustive, see the reference" — still a second partial copy. The fix
that actually resolved it dropped the list entirely except for the one divergence the preceding
sentence had already set up — removing it would have left that sentence dangling. Before deferring,
confirm the target section really covers every item being removed — deferring to a section that
doesn't actually cover the removed content deletes information instead of consolidating it.

## Subset assertions miss the orphan-key direction — require set equality

When one table registers all keys of X and one or more downstream tables each
consume a subset of it, the invariant "every key in X is consumed by *some*
downstream table" **cannot be expressed with a subset assertion**. A subset
assertion only guards one direction — that a downstream table doesn't contain
a key missing from the registry. The direction that actually causes incidents
is the other one: a key that's in the registry but consumed by **no**
downstream table gets silently skipped by every consumer, with no exception
and no stack trace — just a missing piece of output.

Case study (apache/airflow PR #70190, `dev/registry`): a flat registry table
listed all module-section keys; two disjoint downstream tables each consumed
part of it. The existing tests only asserted `for k in downstream: assert k
in flat_table` — the subset direction. The actual defect was a key present in
the flat table that neither downstream table consumed; two independent
extractors silently skipped it, and a `KeyError` guard further downstream
never fired because it only triggers for keys already inside a consuming
table. The fix (reviewer-specified shape):

```python
dedicated_path_exemptions = {"transfers", "task-decorators"}   # named, with a comment explaining the exemption
assert set(FLAT_LEVEL_SECTIONS) == (
    set(CLASS_LEVEL_SECTIONS) | set(DICT_SHAPED_CLASS_LEVEL_SECTIONS) | dedicated_path_exemptions
), "<message telling the reader which table to add the new key to>"
```

How to apply:

- Flag the shape `for k in SMALL: assert k in BIG`. Ask "does BIG have a key
  that SMALL doesn't cover — what happens to it?" If the answer is "silently
  skipped," require rewriting to a set-equality assertion.
- Exemptions must be a **named constant with a comment explaining why**, not
  written inline in the assertion — the exemption list is itself
  documentation.
- The assertion message should tell a future contributor which table to add
  a new key to, or under what condition it may join the exemption set.
- **Verification needs a mutation test**: remove a key from one of the
  downstream tables, confirm the new assertion goes red and names the orphan
  key, then restore it fully. Without the mutation, there's no way to tell
  "the assertion is effective" apart from "the assertion is a tautology that
  can never fail."

Enumeration discipline for "how many sites need this change" more generally
is the
[`change-site-enumeration`](https://github.com/Lee-W/maigo/blob/main/skills/change-site-enumeration/SKILL.md)
skill.

## Naming: a private helper's name must carry the domain noun

Flag a private helper name built from an adjective/adverb pair with no
object — it forces the reader to guess the subject. A name like
`_warn_unreachable_once` drops *what* is unreachable; `_warn_unreachable_asset_partition`
carries the domain noun (asset partition) the helper actually acts on.

Push behavioral/implementation qualifiers like "once" / "deduplicated" into
the docstring rather than the name, and align the name with sibling methods
in the same class (e.g. match an established `_resolve_asset_partition_status`
phrasing pattern).

How to apply: when naming (or reviewing the name of) a private helper, ask
"what does it act *on*?" and put that noun in the name; check sibling
methods for the established noun phrasing and match it. Keep dedup /
idempotency / "once" notes for the docstring. This complements the "name by
what it is, not its use case" pattern above — that one warns against
coupling a name to its first caller; this one warns against dropping the
domain object and leaving only a behavioral qualifier.

---

## Concatenated generated files can drift after an EOF-fixer strips trailing blank lines

When a "generated" file is `cat`-concatenation of several source modules, and
the repo runs a pre-commit `end-of-file-fixer`, that hook strips the trailing
blank line from **every** source module (leaving each file with exactly one
trailing newline). If the split places a section's separator blank line at
the **end of the preceding module** rather than the start of the next one,
the hook silently removing that trailing line makes the concatenated result
drift from the source modules — the generated file and its sources no longer
match.

Why this is easy to miss: a drift-guard test that compares the **working
tree**'s generated file against `cat`-ing the sources can stay green even
after the drift happens, if the hook rewrites the source modules *after* the
test already ran once. The **committed** state can then be inconsistent
(committed generated file still has the old blank lines; committed sources
had theirs stripped) while nothing in a normal `git status` flags it — the
mismatch only surfaces via `git show <commit>:<path>` comparisons.

How to apply:

- When designing a "concatenate source modules into a generated file"
  pipeline, put each section's separator blank line at the **start of the
  next module**, not the end of the previous one — each module then ends
  with real content plus a single newline, which `end-of-file-fixer` leaves
  untouched, so concatenation still preserves the separator blank lines.
- Alternatively, accept normalization up front: design both the modules and
  the generated file to carry no trailing blank line at all, so the
  drift-guard test is stable either way.
- When verifying consistency, check the **committed (HEAD) state** too, not
  just the working tree: `git show HEAD:<generated>` compared against
  concatenating `git show HEAD:<module>` for each source. A working-tree-only
  test can pass while the committed state has already drifted.
- General rule: whenever a repo has an auto-fixing lint/format hook, any
  pipeline that derives one file from others must be designed to match that
  hook's normalization rules — otherwise the hook silently pulls the
  generated file and its sources apart after the fact.

---

## `codespell --write-changes` can mangle bold-split words

`codespell` run with `--write-changes` (a common pre-commit/prek setting)
edits files automatically. When markdown bold syntax splits a word in two —
e.g. an abbreviation styled as `**N**otification` — codespell only sees the
trailing fragment `otification`, misreads it as a typo for `notification`,
and "corrects" it by inserting the missing letter — producing
`**N**notification`.

Why this matters: an auto-fixing pre-commit hook doesn't just report errors,
it **silently rewrites content**. Always diff after such a hook runs; don't
assume "hook passed" means "content unchanged."

How to apply: add the mangled fragment to `[tool.codespell]`
`ignore-words-list` in `pyproject.toml` (e.g. `ignore-words-list =
'otification'`) so codespell treats that fragment as correct spelling. Or
stay alert around bold-split abbreviations in prose more generally. This is
a different failure mode from the concatenation drift above (spell-correction
mangling markup vs. EOF-stripping breaking concatenation) — both fall under
"auto-fix hooks silently rewrite files," but the fix is per-hook-specific.

---

## Text-processing regexes must be Unicode-aware, not ASCII-only

Regexes that process natural-language text (word-splitting, counting,
validating) should not use ASCII-only character classes like `[A-Za-z]`.

Why: an ASCII-only word-count regex written as `[0-9A-Za-z]+` silently
undercounts non-ASCII alphabetic text — French (`élève`), Cyrillic
(`Привет`), and any other non-ASCII Latin-alphabet text get miscounted or
dropped, because those characters simply don't match the class.

How to apply:

- Default to Unicode-aware constructs — `\w`, `[^\W_]` — instead of
  hand-rolled ASCII ranges, for any word-splitting/counting/validation over
  natural-language text.
- Test with non-English samples (accented Latin, Cyrillic, etc.), not only
  English sentences — an English-only test suite cannot catch this class of
  bug.
- The same review pass should also check adjacent user-tunable numeric
  settings (e.g. a configurable reading-speed value): validate for legality
  (positive, finite) and raise a clear error rather than silently producing
  a degenerate result.

---

## Inline a helper function used at exactly one call site

A top-level (or module-level) function referenced from exactly one call site
is a pure indirection with no reuse or testability benefit — inline it (a
lambda as a default value, or the expression expanded at the call site)
instead of keeping a separately-named function around.

Case study: apache/airflow `providers/common/ai/.../policies/retry.py`'s
`_mask_secrets(value)` was a module-level function referenced only once, as
the default for `__init__`'s `redactor` parameter. Inlined to
`redactor: Callable[[str], str] | None = lambda message: cast("str", redact(message))`
directly at the parameter default.

How to apply: when a top-level function has exactly one caller, ask whether it
can be inlined. If the original function carries an explanatory comment
(non-obvious reasoning, not a restatement of the next line), that comment
must move with it, not disappear along with the function definition — check
this specifically during review; a comment silently dropped during an inline
is a defect, not an incidental side effect of tidying up.

---

## Normalize separators by collapsing to one space, never stripping them

When doing "keyword ↔ free text" substring matching, normalizing separators by
**deleting** them outright manufactures substrings that never existed in the
original text.

Case study: apache/airflow PR #70498 (`registry/src/_data/providerKeywordMatch.js`).
Stripping `[-_\s]` entirely turned `"Microsoft Power BI"` into
`"microsoftpowerbi"` (contains `"ftp"`) and `"microsoft-psrp"` into
`"microsoftpsrp"` (also contains `"ftp"`) — both false-matched the
`orchestration` category's `'ftp'` keyword. Collapsing to a **single space**
(`.replace(/[-_\s]+/g, ' ')`) fixes it while `"pydantic-ai"` / `"pydantic ai"`
remain equivalent.

Second half of the same lesson: bidirectional substring matching
(`a.includes(b) || b.includes(a)`) is safe when both sides are slugs, but
becomes dangerous once one side turns into free text — a short name gets
swallowed whole by a long keyword (e.g. 3–4 character integration names like
`"Tpt"`, `"Ttu"`, `"YDB"`, `"Bteq"`). Widening one side's input source means
removing the reverse half of the check too.

Why: both failure modes produce **silent misclassification** — no crash, no
stack trace, just a few extra or missing matches that are hard to notice by
eye.

How to apply: before changing any substring-match normalization or matching
direction, snapshot the full before/after output (dump to a file, `diff`,
require exit 0 — restart the process for each dump if the runtime caches
modules). Zero diff is what makes it safe to ship.

---

## Don't alias imports unless a module-qualified reference is genuinely impossible

Don't write `from x import Y as Z`. Reach for `import module` +
`module.Y` first, and grep the repo for how the same library is already
imported before deciding otherwise.

Case study: `from sqlalchemy.exc import TimeoutError as SATimeoutError` was
rejected on sight. An alias invents a name that exists nowhere else in the
codebase or in the library's own docs — in that case `from sqlalchemy import exc`
+ `exc.OperationalError` was already the established form elsewhere in the
same repo. A reviewer-facing name collision is not a good enough reason to
coin a new identifier.

How to apply: when a symbol would collide with a builtin or another import,
import the module and qualify the reference instead of aliasing the symbol.
Only alias when a module-qualified reference is genuinely impossible, and say
why. This is about *unnecessary* new aliases — an alias already established
in the surrounding code stays as-is; match the file, don't crusade. The Python
import-placement conventions (top-level vs `TYPE_CHECKING` vs lazy, and the
monkeypatch trap this alias rule causes) are also covered in
[`skills/python-aware/references/code-style.md`](https://github.com/Lee-W/maigo/blob/main/skills/python-aware/references/code-style.md).

---

## Enumerate each independent why before deleting a stale comment block

A comment block that accumulated over several revisions usually bundles more
than one independent rationale. When asked to refresh or delete a stale
comment, treating the whole block as a single rationale is the failure mode:
"this rationale is already documented at the source of truth" is often true
for **one** of the whys in the block, not all of them — deleting the whole
paragraph then silently drops the others, leaving a bare `if`/guard with no
stated reason. No test, ruff, or mypy check catches a missing why; it only
surfaces in read-back.

Case study: apache/airflow #71072 — a stale comment above
`if len(pending_apdrs) >= self._max_partition_dag_runs_per_loop:` was
deleted wholesale on the grounds that its rationale already lived next to the
code it described. True for one of the two whys bundled in the paragraph;
the other vanished with it.

How to apply during review: before accepting a deletion or rewrite of a
multi-sentence comment block, list each distinct why it carries as a
separate item, and judge each one on its own:

- still true and not documented elsewhere → keep it, or move it next to the
  code it explains
- the mechanism it describes changed but the underlying question still
  stands → rewrite it around the new mechanism, don't drop it
- genuinely duplicated elsewhere → demand the specific `file:line` that
  carries it before letting this copy go

Anything that survives as a bare conditional/branch with no stated reason is
the signal a why got dropped silently. The "comment sparingly, don't repeat
a rationale in several places" convention argues against duplicating a why
— it does not license deleting one that has no other home.

---

## Log/audit/error messages state what happened, not why it might change later

Don't add clauses to a log/audit/error message that pre-justify a design
decision or speculate about future changes. Describe current, factual
behavior only.

Case study: a log/audit message read "This cap is a hardcoded scheduler
safety limit, not a configurable setting; the remaining backlog will be
evaluated over subsequent ticks." The middle clause was cut. Editorializing
about *why* a limitation exists, or pre-empting a future feature request
("not configurable *yet*"), commits the message to a claim the code doesn't
actually make ("this will never be configurable") and reads as defensive
justification rather than information the reader — an operator reading the
audit trail — actually needs.

How to apply: when drafting or reviewing a log/audit/error message, cut any
clause explaining *why* a limitation exists or *what might change later* —
keep only *what happened*. This is YAGNI applied to message text, not just to
code structure; it applies equally to log messages, not only to code comments
(see the "forward-looking code comments" check in
[`skills/airflow-aware/references/review-checks.md`](https://github.com/Lee-W/maigo/blob/main/skills/airflow-aware/references/review-checks.md)
§10.9 for the code-comment counterpart).

## Removing an exclusivity word can leave a bigger absolute claim behind

When fixing an overclaim, deleting an exclusivity/comparison word (`unlike
every other route here`, `the one that…`, `only X does…`) doesn't
automatically narrow the claim — that word was often the sentence's *only*
scope limiter. Once it's gone, the remaining scope noun gets reinterpreted
according to the document's existing register, and that new, wider scope is
often false.

How to apply: before deleting any exclusivity/comparison word, ask "what word
is defining this sentence's scope?" If the answer is that word itself,
deleting it requires adding an explicit scope anchor back in. Bind to the
smallest concrete subject (`this route` / `this backend` / `this toolset`),
not a collective noun that reads as the layer above it (`this provider`,
`this page`, `the library`). After the rewrite, re-read every other
occurrence of that scope noun in the same document — a mismatch in register
is itself a defect. See also the companion pattern below (same review round).

Case: removing `unlike every other route here` left "nothing in this
provider guarantees…" — but the other four occurrences of `this provider`
elsewhere in the document all referred to the entire provider package, so
the sentence now read as "nothing in the entire package guarantees a
connection will be used," when in fact three routes did guarantee it.

## Splitting a coordinated clause drops the fact that belonged to both halves

When you discover "A and B actually behave differently" and split what used
to be one coordinated sentence, the easiest thing to lose isn't the newly
written half — it's the fact that belonged to the **shared subject** and,
after the split, only travels with one of the two halves. The diff looks
completely normal, because no line was deleted; the fact simply never got
copied into the other half.

How to apply: when splitting a coordinated sentence, list every predicate
that belonged to the shared subject in the original sentence, and confirm it
appears once for each of A and B in the new structure (or explicitly state
that it only holds for one). Write "what's the same between the two" first,
then "where they diverge" — reversing that order tends to produce a
forward reference with no antecedent. Re-read the whole split passage once
and ask only: "can the reader tell where the divergence point is?" See also
the companion pattern above (same review round).

Case: the original sentence said two SQL commands both pass when a certain
setting is unset. Investigation found the two diverge **after** the setting
is applied, so the sentence was split to describe that — but only one half
kept "passes when unset"; the other half's copy of that fact went missing,
so the reader could no longer tell that the divergence point was "after the
setting is applied," which was the entire point of the passage. The same
round also caught a backward reference the split introduced (the antecedent
didn't appear until the following sentence).

## Widening a sentence's subject adopts the consequence clause that follows it

When you widen a subject from one concrete thing to "either / both / any of these" to cover an
omission, the consequence clause you did not retype is now part of your change. It was precise
for the old subject and is often wrong — even opposite — for the new one. The diff shows only the
wider subject; the false sentence lives in the unchanged tail, so a reviewer who reads only `+`
lines misses it. This is the mirror of "splitting a coordinated clause drops a fact" above:
splitting loses facts, merging manufactures false ones, and in both the faulty text is not in the
diff.

Case (apache/airflow #72936): "Ask for **an allowlist** against an open host policy and it
refuses rather than **granting nothing quietly**." "Granting nothing" is accurate for an
allowlist layered over an open policy. When a network-block option was added, the subject became
"Ask for **either**" with the tail untouched — but silently ignoring the block option means the
network is fully open, i.e. granting *everything*. The implementer's first pass classified the
sentence as "existing text, protected by the plan" and never read it.

How to apply: after widening a subject, quantifier or list, read the complete sentence once per
old and new member ("Ask for allow list → consequence", "Ask for block option → consequence");
every reading must hold. If not, rewrite the consequence to be neutral for both members (here:
"rather than silently leaving the sandbox less restricted than the spec asked for") instead of
splitting into two half-explained sentences. Pay special attention to consequence clauses, reason
clauses, and the contrast after "rather than / instead of / not".

## The replacement for an absolute claim is itself a new absolute claim

After a reviewer removes an overgeneralization, the rewrite often expresses its bound as a
**comparison against an unenumerated set** — `unlike … on the other toolsets`, `as the rest of
<library>`, `every other route here`. The fix becomes a fresh overgeneralization, and because it
reads modest (it has an "unlike", a contrast), the author rarely notices. Attention at that moment
is on the deleted sentence, not the new one.

Case (apache/airflow #72936): rewriting "It has no tool-level allow-list at all" produced two new
claims in the same sentence: (a) "unlike `allowed_methods` on the other toolsets" — after reading
all nine toolset files, only one provider-wide mechanism is required, named and non-empty; the
closest other one is *optional* (opposite of the implied contrast), and the rest have no analogue;
(b) "as the rest of PydanticAI" — every toolset in this provider inherits the same base, so the
baseline made a shared trait look unique to one class.

How to apply: any sentence with `the other …s`, `the rest of …`, `every …`, or `unlike …` — fix
or not — needs its set enumerated *before* it is written; an unqualified plural is the signal.
After writing a replacement, circle each collective word, list its members, and judge each one
(not by grepping a symbol name: equivalent mechanisms often have different names or opposite
polarity). If it does not hold, narrow the comparison to one **named, concrete** object instead
of softening with "in most cases". See also "Removing an exclusivity word" above.

## "Keep this verbatim" does not exempt a defect found later

A plan or acceptance criterion that says "sentence X must stay verbatim" protects something that
was **known to be true when it was written** (typically a predicate's correctness) — not the
characters. When review later finds a factual error in that very sentence, reading the clause as
a freeze makes people knowingly leave a false sentence and file it as a follow-up.

Case (apache/airflow #72936): the plan protected one bullet's predicate in
`choosing_a_toolset.rst` verbatim (so a correct truthiness predicate would not be broken). The
bullet's *consequence clause* was later found false. The reviewer's first round deferred it as
"plan says protected"; the orchestrator overrode that scope call, and on re-verification the
reviewer produced a sharper argument and agreed.

How to apply: ask "if the person who wrote the protection had known this defect, would they want
it kept?" If no, the protection does not apply, and usually only the small defective span needs
to change while the protected property is untouched. Also: when the same sentence has two copies,
fix both — fixing one recreates the very divergence a "wording must match" criterion exists to
prevent, and the next reviewer will re-raise the unfixed copy. Don't let the implementer decide
the scope (they will be conservative): the orchestrator overrides explicitly and sends the **scope
decision itself** back to the same reviewer for re-verification.

## Docs avoid counts that the paragraph itself invalidates

Before writing a concrete count into public docs (AGENTS.md, README, contributing guides), ask:
does the behaviour this paragraph encourages make the number stale immediately? The test is not
"will the number change" (all numbers do) but whether the paragraph and the number **contradict
each other** — the doc tells readers to do something that, once done, makes the same paragraph's
figures wrong. That is worse than no number: the next reader reasons from it as current fact.

Case (apache/airflow #71477): a reviewer asked for one sentence in `registry/AGENTS.md`: to get a
Guide link for another provider, change that provider's section heading, not the extractor. The
first draft stated "17 sections / 19 names in one provider, 3 in another, 1 in a third" plus "As
of this HEAD". The reviewer blocked it: the paragraph exists to make people edit headings, which
invalidates the counts, and "As of this HEAD" names no commit. The accepted text has no counts:
"`common/ai` follows the convention most thoroughly; a couple of other providers use the same
title shape for a config option name or a single decorator rather than a class."

How to apply: replace such counts with qualitative wording. Avoid unanchored time words (`As of
this HEAD`, `currently`) — name a version or write it timelessly. Before adding an example to a
section, look at what the section already exemplifies; repeating one is padding, so name the
differing shape generically. Put verified numbers in the PR review reply (the reviewer needs them
to judge), not in the document.

## Verify the fallback paths before writing an absolute claim in a comment

Before writing (or approving) an absolute exclusion such as "never" or "can ever reach" in a
comment or docstring, trace the call chain for a bypass: a `TypeError` fallback, an env-var
fallback, a default that kicks in when the primary path fails. A reviewer will refute the claim with
exactly that bypass.

Case: a hook falls back to default provider inference after a `TypeError`, so "credentials from the
connection can never reach provider X" was false. The accurate statement was that connection-configured
credentials cannot reach it, and only ambient credentials can.

How to apply: for each absolute word in the diff, name the fallback you checked; if you cannot, narrow the claim
to what the traced path guarantees. See also "The replacement for an absolute claim is itself a new
absolute claim".

## Code comments don't name branches or compare with the old implementation

A comment or docstring describes the constraints and reasons of the code as it is now. It does not say "as on main",
"same as the previous implementation" or "consistent with branch X": once merged, the comparison describes code that no
longer exists, and on a backport branch the branch name is wrong. That comparison belongs in the PR description or the
commit message.

How to apply: scan the diff's added comments for `main`, `previously`, `as before`, `used to`, and ask the author to
delete the phrase or rewrite it so it does not depend on the comparison. Keep version information only when it states a
compatibility constraint (how a given released version behaves).

Case (apache/airflow #76463): a reviewer flagged an "as on main" comment; after merge it would describe code that is
gone, and on `v3-4-test` it pointed at the wrong branch.

---

## Code comments cite only facts verifiable in the repo

A docstring or comment states what can be verified in the repo and what breaks if the code is
wrong. It must not cite an assistant memory-entry name or any note kept outside the repo; a reviewer
cannot open those and will read the citation as made up.

Case: a test docstring pointed at a note name that did not exist in the repo; the reviewer asked
for the actual consequence instead (for example "older versions render from the stored version
data, so a missing key leaves the card on non-latest pages empty").

How to apply: grep new comments for note-style identifiers (snake_case names with a `reference_` or
`feedback_` prefix, or any pointer to a memory entry) and replace each with the concrete
consequence.

---

## A changed call sequence: run the existing tests that mock that function, not only the PR's tests

When a PR adds, removes or reorders a call inside a function or command (for example one more `run_command` on the
success path), the tests that break are often *existing* tests that assert on the mock of that call — `call_args`,
`call_args_list`, `call_count`, `assert_called_once` — in a test file the PR did not touch. Running only the PR's own
or modified test files does not verify that surface (one review gave an approval on that basis; the PR's one extra
call turned two existing last-call assertions red in a test directory the diff never listed, and the matching CI job
was already red).

How to apply during review:

1. For each source file the diff changes, grep the test tree for test files that import or mock that module or
   function, and list them.
2. Run every listed file, not just the ones in the diff. A red there that disappears on the base version is the PR's
   responsibility.
3. When delegating the verification, write the same instruction into the brief: "for every source file the PR
   changes, find the tests that import or mock that module/function, list them, and run them", rather than "run the
   PR's tests". A test target that lives in a different sub-project than the source file (a `dev/` tool whose tests
   sit under another directory) is the case this catches.

## Guards must see what the consumer sees: precheck parsers, argument positions, node allowlists, mutation-locked conditions

Scope gate: applies when the diff adds or changes a protective check: a size or content check run before a library parses the input, or a safety rule over a parse tree (for example SQL parsed with `sqlglot`). A guard is worth only as much as its agreement with the code that actually reads the input. The four points below recur in the same family (apache/airflow #77475 and #77776).

1. **A precheck uses the consumer's parser and comparison rules.** When a check runs before handing input to a library,
   it must parse and compare the way that library does. Where the two read the same input differently, an input exists
   that the check calls safe and the library reads anyway. Case (#77475): a DOCX size check read `[Content_Types].xml`
   with the standard library's `ElementTree`, which expands entities, while python-docx's parser does not; an entity
   let `word/document.xml` be taken for non-XML and left out of the XML size cap. Switching to python-docx's own
   `parse_xml` removed it. The same PR had the same shape in case handling: python-docx matches `Override` and
   `Default` entries case-insensitively, so the check had to as well. The difference does not show up in ordinary tests,
   only with a deliberately built input. How to apply: list the parser, the case rules, the path normalization and the
   defaults on the check side and on the consumer side, compare item by item, ask for each difference "can I build an
   input the two judge differently?", and have the verifier run a minimal sample.
2. **Before a rule depends on which argument the parser reads, measure it per dialect and argument count.** Do not infer
   it from the common way a function is written. Case (#77776): two rounds of a date-part rule assumed the unit came
   from the first argument (the last for `trunc`) and checked only that position for a string. `sqlglot` takes the
   unit from another argument in the three-argument forms (`date_add('epoch', INTERVAL '1 day', timezone)`,
   `date_diff('day', x, day)`, the comma form of `extract`, Hive's `trunc`), so a bare column name still reached the
   date-part position. The reviewer found about 340 such spellings by brute force (function name x argument position x
   dialect, comparing the verdict for a known unit against an arbitrary name); the final rule did not depend on position:
   these functions are refused next to the restricted table, with one fixed shape accepted after confirming it by its
   raw token. How to apply: write an enumeration script that fills each function, each argument position and each
   dialect with a probe name and records which node it lands in; when it does not line up, switch to a position-free
   rule instead of patching a second position.
3. **A safety check over a syntax tree accepts a listed set of node types instead of patching read shapes one by
   one.** A protected value can be read through many node shapes, not only the ordinary column node; finding shapes
   and patching them always lags one behind. Case (#77776, a SQL toolset's allowed-columns rule): the check first
   followed only `exp.Column`, then DuckDB `#3` (a positional column), SQLite `'c'.'email'` (a dot over a literal), a
   table's column-alias list `AS t(x, y, id)`, an unaliased literal taken as an output name, and the date-part argument
   of `date_trunc(email, ...)` (a `Var`) each read a refused column, over six rounds before an allowlist converged.
   How to apply: when the restricted object is in scope, every node must be one of the listed types and a name may
   appear only in known positions; everything else is refused. Measure false refusals on a corpus of common queries and
   keep the corpus as a permanent test so later changes to the list show their cost. Split off a held-out part the
   author has not seen: after adding types for the refusals found, "0 false refusals" on the same corpus is built in,
   not measured.
4. **Each guard condition needs a test that goes red when it is removed.** Applies to normalization (a `.lower()`),
   an allowlist or an `if` branch. Case (#77475): three `.lower()` calls in a size-check function "would pass with
   them removed", and replacing the XML test with `if True` also kept the tests green; the added test locked only one
   of the `.lower()` calls, and a re-review that removed each of the other two still got 102 passed, with an
   end-to-end bypass (an `Override` written with an upper-case path left `document.xml` out of the cap). The general
   method of mutating one condition at a time is in the "Tests that stay green when the implementation is wrong"
   section of [`python-aware`'s test conventions](https://github.com/Lee-W/maigo/blob/main/skills/python-aware/references/test-conventions.md);
   this point is only the review flow: when reviewing a guard, list each condition mechanically and mark which have a
   matching test case, and put the ones without one under "needs a run to confirm". The verifier runs a positive
   control first (remove one condition that is known to have a test and confirm it goes red) before reading the other
   mutations, otherwise "all green" may only mean the mutation did not take effect. How serious a single missing test
   is depends on [`review-judgment.md` section 32](https://github.com/Lee-W/maigo/blob/main/skills/strict-review/references/review-judgment.md).

## Flag a call whose return value is discarded only to warm a cache

When a diff calls a function and throws the result away just for its side effect (for example calling
`self._get_inspector()` to warm a `cached_property` so the next call quietly reuses it), raise it. It makes
correctness depend on an unwritten implementation detail: the callee must be a `cached_property`, and the
next call must read the same cache. If the callee is overridden, it fails silently. Suggested change: use
the returned value directly. Case: apache/airflow #76783, `sql.py:551`. Single data point.
