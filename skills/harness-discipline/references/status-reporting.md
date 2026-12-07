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
