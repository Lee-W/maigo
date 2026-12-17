# Status reporting: scope and required vs optional

Loaded on demand by `skills/harness-discipline/SKILL.md` (Scope discipline). Applies when you answer "where are we"
or "what is left" during work on a ticket.

## Answer for the current ticket only

In a ticket's working context, a question such as "which branches are there" or "what is not done" is about that
ticket: its branches, commits, PRs and open items. When the scope is unclear, default to the current ticket and do not
inventory every branch or worktree in the repo.

**Why**: one answer listed all 13 branches in the repo, and the user replied that they had meant this ticket only.

## List only what the ticket requires as remaining work

Before reporting "not done yet", check each item against the ticket's completion condition ("Done when") one by one.
Only items the condition really requires go in the to-do list. Optional follow-ups (an upstream issue, extra
hardening) go in a separate paragraph that says why each is not required.

**Why**: an upstream issue was listed as remaining work on a ticket whose "Done when" only asks for one when the
harness has to change, and the fix did not need that; the user had to ask why it was needed.

## Long tasks: no incremental updates, every report stands alone

During a long task (several subagents, several PRs or work items), do not send a "one more result came back" update
each time a result arrives, and do not write sentences that point at an earlier message ("the list above still needs
your pick"). A message the user has not read gives an increment nothing to add to.

- Until the user replies, assume they have not read the earlier messages.
- Absorb mid-task subagent reports internally; do not relay them one by one.
- When a decision is needed from the user, or the whole batch reaches a stopping point, send one complete status:
  every item's state, what was done, and what awaits a decision, written from the start without relying on any earlier
  message.
- When you are blocked and need the user's input, you may report early; write that report as the complete version too.

**Why**: a batch of 10 PRs got a separate increment message after each subagent returned (seven or eight in all), and
the user said increments are meaningless to them unless they have read what came before.
