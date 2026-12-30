# commitizen: repo settings and maintainer rulings

Loaded on demand by [`skills/commitizen-aware/SKILL.md`](https://github.com/Lee-W/maigo/blob/main/skills/commitizen-aware/SKILL.md).
Read when reviewing a PR's description against its commit messages, or a PR that changes tag matching.

## 1. A squash merge takes its body from the commit messages

`commitizen-tools/commitizen` is set to `squash_merge_commit_message: COMMIT_MESSAGES` and
`squash_merge_commit_title: COMMIT_OR_PR_TITLE`; squash and rebase are allowed, merge commits are not (queried with
`gh api repos/commitizen-tools/commitizen` on 2026-12-28). So the text that enters history is the commit message, not the
PR description.

How to apply: don't use "this ends up in the commit history" as the reason for a gap in a PR description. Before citing
squash behaviour, query `squash_merge_commit_message` with `gh api repos/<owner>/<repo>`; the setting can change, and
other repos differ. A review once stated the opposite without checking and the user chose what to send on that basis.

## 2. A regex written in `legacy_tag_formats` is behaviour to keep

This is one maintainer ruling on undocumented behaviour (2026-12-28, reviewing #2167), not a written rule of the repo:
`docs/config/bump.md` says the legacy syntax is the same as `tag_format`, and no doc says a regex can be written there.
The other reading considered was "it is a fix".

The ruling: existing regex use in `legacy_tag_formats` (for example `$major.$minor.$patch$prerelease\+.*` from issue
#2015) is kept behaviour. A change that matches the format's literal text literally, so that such a setting stops
matching, is a regression.

Why: #2015 is a real user's configuration; PR #2089 (`Closes #2015`) is built on it, and a maintainer asked there for a
test with the same format; the repo's `AGENTS.md` asks for no breaking change unless explicitly requested.

How to apply: on a PR that changes `_format_regex` or `version_regexes` in `commitizen/tags.py`, or tag matching, check
that a legacy regex format still matches (a discriminating assertion: with the legacy format above,
`is_version_tag("1.0.1rc0+gha")` is `True`). If it does not, that is a must-fix with two directions: keep the legacy
interpretation, or make it an explicit breaking change (docs and migration notes). The ruling covers the legacy format
only; matching `tag_format` literally is acceptable. The merge order of #2167 and #2089 was not decided at the time.
