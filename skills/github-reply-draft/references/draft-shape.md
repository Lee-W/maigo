# GitHub Reply Draft — Draft Shape Reference

Loaded on demand by [`SKILL.md`](https://github.com/Lee-W/maigo/blob/main/skills/github-reply-draft/SKILL.md)
when drafting review comments or replies. The conventions in `SKILL.md` cover tone, length and the optional footer;
this file covers the **shape** of a draft: what form each comment takes and which threads it must
cover.

---

## Use a GitHub `suggestion` block when the fix is concrete

When drafting an inline review comment, if the recommendation can be expressed as a concrete
replacement for the anchored line (or a few lines), write it as a ```` ```suggestion ```` block
followed by one short sentence of reason (e.g. "I think we need this to fix the CI"). Reserve prose
for comments that are questions or need design discussion.

Why: in a batch of apache/airflow reviews (#73991, #73984, #73957) the maintainer rewrote every
spot that had a concrete fix — a `type: ignore`, version wording, a docstring, a rename, a comment
— into a suggestion block; the drafts had described them in prose.

How to apply: before writing an inline comment, decide whether there are lines that can be
replaced outright. If yes, the block must contain the complete new content of the anchored lines,
with the reason in one line, in the maintainer's habitual register ("I think", "IIUC").

A suggestion block meant for one-click apply must already be formatter-clean: if the author applies
it and the repo's formatter then rewrites it, the static check goes red. Example: write
`if x := f():`, not `if (x := f()):`; ruff format removes the redundant parentheses, so
`ruff format --check` exits 1 on the applied suggestion (apache/airflow #76991). Check a Python block
before sending with `uvx ruff format --diff --stdin-filename <path> -` (feed the block on stdin; an
empty diff means clean; checked 2026-11-24 that it rewrites `if (x := f()):` to `if x := f():`).

---

## Each sentence reads on its own

The reader has not seen our discussion. The rule is item 6 of "Draft hygiene" in
[`review-templates.md`](https://github.com/Lee-W/maigo/blob/main/skills/strict-review/references/review-templates.md)
and applies to replies too.

---

## Mirror the reviewer's bullets one to one

When replying to a single reviewer comment that lists several points, the draft has the same
number of points, in the reviewer's order. Do not merge adjacent points to be concise. A first
draft that folded two test points into one (4 bullets for a reviewer's 5) drew "only 4 points
here?". Count the reviewer's points first, make the draft match, then tighten each point's wording. This is one of the "more than one sentence" cases in `SKILL.md`'s voice baseline: one short line per point, no extra explanation after them.

---

## List every thread; every thread with something to act on gets a pasteable reply

At the `/maigo:address-comments` Finale, the draft file lists **every numbered item still open** in
the triage list — including threads already replied to but unresolved, and threads the reviewer
pasted twice. A thread the reviewer has already resolved is not listed at all (step 6 re-fetches
thread state first); it is mentioned only in the one summary line. Listing is not pre-filtering:
the user still sees every open thread and decides.

**Every reviewer inline thread gets a pasteable reply** in a fenced `text` block, including a nit
that was simply done. A reviewer who gets no reply cannot tell whether the point was handled, so
the user should not have to write even the trivial ones.

**A done-as-asked point gets a very short reply**: usually one word to one short sentence
(`Removed.`, `Dropped it.`, `Updated.`, or one line saying what it became). No explanation, no
pleasantries beyond the openers and the closing `Thanks` allowed in "Replies on your own PR: short sentences, only what was done" below. The other conventions are unchanged: describe the change rather than citing a commit
SHA, cite only symbols that are committed, no footer, no `@`.

**A point that needs substance** keeps the normal wording and length rules: the reviewer asked a
question; the change differs from what they suggested; the point was deliberately not changed; the
work is deferred (follow-up PR, later).

**A suggestion outside this PR's scope, or a preventive change with no evidence behind it** (a
refactor across files, an index or optimisation nobody has seen being needed) is a point that needs
substance. This is a default for when there is no record of how this user usually answers such
suggestions; if their earlier replies show another habit, follow that instead. Draft one of two
answers: "agreed, I'll do it in a follow-up PR" (when the reviewer says a follow-up is fine, or the
change would touch code this PR leaves alone), or "there is no evidence this is a problem now; we
can add it if it shows up". Give the reason in the reply, and put the deliberate omission where the
next reader will see it, in a code comment or a docs line, so it does not read as an oversight. Do
not default to applying every suggestion.

Why: in one user's replies across two PRs (apache/airflow #76000, #71072) four cases went this way:
extracting a duplicated helper was deferred to a follow-up so the PR would not touch another
adapter; an index was held off until it proved to be a problem; duplicate audit rows written by
each scheduler under HA were accepted, with the comment rewritten to say the duplication is
intended; and a flag was kept with a docs note that its effect is unconfirmed, rather than
conceding the reviewer's doubt that it is needed. It keeps the PR narrow without ignoring the reviewer.

**No reply needed** is kept only for two cases: (a) a comment with nothing to act on and nothing to
answer (praise, plain agreement); (b) a thread the author has already replied to (do not draft a
duplicate reply; the entry notes "already replied to"). The entry keeps its heading, location and original-comment link, and its
reply line reads `不必回覆：無需處理` with no fenced block, so there is nothing to copy by mistake. If
the change was not actually run, every entry (including 不必回覆) still carries a `備註` line saying so.

Why: an earlier rule drafted long replies for every thread, including resolved ones (those are now
not listed); across one PR with 15 resolved threads the maintainer posted none of the 13 drafts, and
in general the posted replies were far shorter than the drafts or absent. The conclusion is that a
draft must be shorter, not that it can be skipped: a later rule skipped replies for done-as-asked
nits, and on a PR with 9 inline threads 8 had no draft, so the user wrote `removed`, `dropped it`
and `yes, missed this one. updated` by hand. Done-as-asked replies are therefore one word or one
short sentence.

How to apply: for case (b), an already-replied item that is still unresolved and needs nothing more,
write the `不必回覆` entry with a note of why ("already replied to"). For a
duplicated thread, give a short draft (e.g. pointing back to the main thread). In the
conversation's table, the 動作 column says `貼` or `不必回覆` per item.

---

## Replies on your own PR: short sentences, only what was done

For the user's replies to review threads on their own PR:

- Open with a standalone short word and a period (`Fixed.`). `Sure,` and `Sound good.` also work as
  openers, and a reply may end with `Thanks`.
- One sentence says one thing. Do not chain clauses with a colon or a semicolon; split them or drop
  them.
- A done-as-asked reply says only what was done: no examples (`such as ...`), no reason clause, no
  location clause, no "as you suggested" tail.
- Write counts as digits (`3`, `5`, not `three`, `five`). One sample.

A point that needs substance still gives what the next section asks for, each part as its own short
sentence.

How to apply: after drafting, scan for colons, semicolons and `such as`, then split or delete.

Basis: inferred from how the user rewrote drafts on apache/airflow #78608, #77588, #77775 and
#74488; the user did not state it as a rule.

---

## A reply to a substantive fix gives root cause, change and added test, then any remaining caveat

Sort each thread first. A mechanical fix gets the short reply ("Done."). A fix for a real
problem the reviewer found is the "write more" case in `SKILL.md`'s voice baseline, and it
has three parts, each one short:

1. **Root cause**: one sentence on the mechanism that made it wrong, not a retelling of the
   diff.
2. **The change**: what was changed.
3. **What was added**: the test or docs case that now pins it.

When the fix leaves a limitation, add a last paragraph that says so plainly: list what the
fix now handles and what it still does not, so the reviewer does not read the fix as
complete.

Why: the reply is the design record inside the thread. A reviewer can decide whether to
approve without rereading the diff, and is not led to think the fix is more complete than it
is (apache/airflow #76801).

How to apply: cite only symbols that are already committed, add no attribution footer to a
reply to a reviewer, and keep the caveat to what is actually still true after the change.

---

## Design-discussion replies pitch differentiation, not self-critique

When drafting a reply in a PR design discussion, focus on what the proposal would provide once
built and how it differs from the existing option (e.g. a vendor provider's operator) — not on what
the current version lacks or which existing thing it is a subset of. Example: a draft on
apache/airflow #74026 said the current version "is a subset of `AgentOperator`"; the maintainer
had it rewritten as the proposal's difference from the existing approach.

How to apply: internal analysis may discuss the current version's problems; the outward reply uses
a positive positioning such as a three-way comparison — where the loop runs, what it can touch.

---

## When the user brings their own draft to confirm, fix correctness only

If the user pastes a draft they wrote and asks "is this right?" or "give me a copyable version", treat it as a **confirmation**, not a rewrite. Change only three things: factual errors, typos, and points the draft never answers from the other side's question. List what changed. Keep the wording, paragraph order, bullet layout and tone as they wrote them.

Why: a user twice objected to "don't change my format so much" after the draft was rewritten wholesale in the assistant's style.

How to apply: decide first whether the user wants confirmation or a rewrite; if they did not say rewrite, it is confirmation. If the draft has hard line breaks mid-paragraph, point out that GitHub joins them while Slack does not. Wrap the returned text per [`copyable-deliverable`](https://github.com/Lee-W/maigo/blob/main/skills/copyable-deliverable/SKILL.md).

---

## Technical assessments to colleagues or the community stay conservative

When drafting an outward technical assessment (a reply to a colleague or a community thread — Slack, GitHub, mailing list):

- **No effort-size labels** ("medium effort", "doable in a week"). Describe which layers the change touches and how many kinds of change it needs.
- **Do not mention processes or artifacts not yet decided** (an AIP, a design doc, a roadmap) unless the user asks.
- **Do not decide for the asker whether it is worth doing.** State facts, the blast radius and the existing alternatives; the judgment stays with them.
- If asked whether the effort is proportionate to the problem, answer with the facts about the problem's size (is there an alternative today, which scenarios it covers), not "worth it" or "not worth it".

Why: once a label or a process name is in an outward reply it reads as a commitment the user must then own; in one thread the user corrected the draft three times on exactly these points.

How to apply: before handing the draft over, scan for effort labels, process names and value judgments, and rewrite each as a statement of fact.

---

## Outward replies: match the channel's length and keep to what the reader needs

Three channel-specific shapes for a reply the user will post under their own name.

- **A Slack reply is one sentence that answers what was asked.** Do not add test scope, limitations or details nobody asked about. Example: asked "how are you testing", the reply is a single line such as "I ran it with a PAT against an open-weight model on a hosted platform." Evidence: one Slack case.
- **A reply on a dev mailing list states a position, the reason, and any factual correction needed; that is all.** Questions such as "what should happen when evaluation fails" or "has this scenario been measured" are implementation-level and belong to PR review, not the mail. Before drafting, split the points into two piles: what the list should discuss (direction, whether it goes into a given release, design trade-offs) and what the PR should discuss (how one function handles one case). Only the first pile goes in the mail; the second can be offered separately as a draft of PR review comments if the user wants it. Give the short version first; points the user might want go in a separate list outside the draft for them to pick, rather than being put in and then cut. The user rewrites in their own voice, so the draft does not need to be complete, only factually right. A mail comparing two proposed approaches takes one paragraph per approach (position and reason) plus at most one sentence promising a closer look later. Evidence strength: one thread; the user did not state this as a rule, it is generalized from the edits that thread needed, so treat it as medium confidence.
- **A PR demo reply focuses on the Dag name, the tool calls actually made and the result.** Leave out login and environment details that do not change how the result is read. When what ran is a modified example Dag, say so briefly ("a demo based on ...") so a reviewer does not read it as the shipped example having been verified directly. Evidence: one demo reply for a new agent-runtime example, where what ran was a demo modified from the PR's new example. The same holds for any evidence comment answering "run real tests" or "add screenshots": keep the images and the results. Don't write "a local script, not part of this PR" (it tells the reviewer they cannot check it themselves and weakens the evidence), don't add "at <commit SHA>", and don't attach the raw `.txt` report — summarize the numbers briefly and give detail when asked. Drop descriptive detail that no attachment backs and you did not check item by item (for example a list of case kinds). Evidence: one screenshot reply where each of these was cut from the draft.

---

## A reply that points at an attachment is posted after the attachment

If a reply's text points at something the reviewer must find elsewhere — "attached runs", "see the screenshots below", "logs in the comment above", a gist — the thing it points at must already be on the PR when the reply is posted. Otherwise the reviewer reads a claim they cannot check.

How to apply, in the reply-draft file:

- In that section's 前置條件, write "先貼 <the section that carries the attachment>" and name the section.
- Write where the attachment is now: a path on this machine, or "on another machine" with its path there. If it is not on this machine, flag it in the 前置條件 column of the 在哪裡回 table too, so the user sees it before pasting anything.
- If the attachment may never be posted, drop the pointer from the reply text instead of keeping the prerequisite.

Evidence: one PR (apache/airflow#77776). Two replies saying "attached runs" were posted while the four real-database run records they referred to were still unposted and lived only on another machine.

---

## Replies that wait on the same prerequisite say it is the same one

When two or more replies wait on one thing that does not exist yet — the same upstream issue, the same follow-up PR, the same push — the draft file says once that it is one thing. Repeating "先開上游 issue、填上連結" in each section reads as one issue per reply.

How to apply, in the reply-draft file:

- In the header, write one line naming the shared prerequisite, the sections that wait on it, and where its draft is: "C1、C9 等同一個上游 issue（草稿在 `upstream-issue-draft.md`），開一個、兩則填同一個連結".
- In each section's 前置條件 and in the 在哪裡回 table, write "同一個" and name the other sections ("與 C1 同一個上游 issue").
- If the replies really wait on different things, name each one so they cannot be confused.

Evidence: one PR (apache/airflow#79481). Two replies each said to open an upstream issue first; the user had to ask whether they were the same issue.

---

## Claims in a reply reach only as far as the evidence does

A reply or PR description that goes to a reviewer states what was run and what happened. Keep every such claim inside the evidence that exists:

- **"Ran" is for a target whose run record contains that statement as it appears in the reply.** A statement covered only by a unit test is written as a test ("a test covers ..."). A statement that was rewritten before it was run says it was rewritten and how.
- **For a target that was never run (another database, another version), say only what the code allows** ("the toolset allows X"), not what the result is ("X is readable", "X is rejected").
- **A universal word ("always", "every", "all", "no longer") is kept only after checking that sentence against the code or the run record.** If the code covers fewer paths than the sentence, narrow the sentence. This is the same re-check as Convention 5 in `SKILL.md`, applied to the first draft instead of a carried-over one.

Put these three into the drafting delegation as acceptance criteria, and in the review delegation ask the reviewer to check each universal word and each "ran" target against the record. The independent review of the apache/airflow #77776 reply drafts found the same four mistakes in two rounds in a row: a unit-test-only query written as run, a database that was never run written as readable, a rewritten query written as the original, and "writes are always rejected" written wider than the code.

**The independent check is not optional.** Before a reply draft, a PR description draft or a squash
commit message draft goes to the user, dispatch an agent that took no part in drafting to check it
sentence by sentence against the final code and the diff: each behaviour statement against the code,
each named symbol against the diff, and the drafts against each other. A replacement sentence the
checker proposes can itself be too broad, so check it again after applying it, and send the revised
draft back to the same checker. In the report to the user, state "the drafter checked it" and "it
passed an independent check" separately. Case: apache/airflow #79578, #79670 and #79671 — all three
drafts failed the first round with 8 required changes, 2 of them sentences the checker had suggested,
after the drafter's own check had reported a full pass on all three.
