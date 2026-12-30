# Git Workflow — Branch and PR Inventory

Taking stock of the user's own PRs and branches. Read this file only when doing an inventory, or when
reporting ticket status or suggesting next work.

## Sources

PRs, the ticket tracker, the Work Board, **and the user's branches without a PR** (local, worktrees,
remote).

- List them with `git for-each-ref --sort=-committerdate` plus `git ls-remote --heads <fork remote>`.
- Drop the branches that have a PR, then read the commits of the rest to map them to tickets (branch
  names rarely carry a ticket number).
- Never truncate the list with `head`.

## Matching a branch to a PR

- A PR found by `headRefName` may belong to someone else's fork: also query the author and
  `headRepositoryOwner`, and mark PRs that are not the user's.
- Local differing from remote does not mean "not pushed": it may be a rebase, the local copy may be the
  older one, or it was pushed to another fork. Before saying "not pushed", run
  `git range-diff <remote base>..<remote> <local base>..<local>` and compare committer dates; if there is
  a PR, compare its `headRefOid`. Force-pushing on the strength of commit counts can overwrite the newer
  version.

## Layout

Four groups, in this order:

1. PR + ticket
2. Branch only + ticket
3. PR without ticket
4. Branch only without ticket

- A ticketed item starts with `<ticket id> <ticket title>`, with its PRs or branches listed below. A
  divider sets off the two groups without tickets.
- Each PR is `<full title> <full URL>`, never only the number or a shortened title; notes (CI, ticket) go
  beside it. A PR already listed this way in the same message may later be referred to by number.
- An item that has a PR does not show the branch name; an item without one shows it.
