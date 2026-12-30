# Changelog

All notable changes to Maigo are documented in this file.

Format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/);
versioning follows [Semantic Versioning](https://semver.org/).

## v0.87.0 (2026-12-30)

### Feat

- **board**: remove PR description drafts once the PR matches them
- **board**: define the PR description draft format and judge when it is applied
- **artifacts**: register pr-update-draft as a PR artifact kind

## v0.86.2 (2026-12-30)

### Fix

- **board**: keep approved PRs with pending CI in the waiting section

## v0.86.1 (2026-12-28)

### Fix

- **board**: do not count bot comments as new activity from others

## v0.86.0 (2026-12-27)

### Feat

- **board**: remove resolved threads from own reply drafts on refresh
- **board**: add a pure pruner for resolved reply-draft sections

### Fix

- **board**: keep own PRs with unanswered threads flagged

## v0.85.0 (2026-12-23)

### Feat

- **board**: show the local branch and worktree of each PR
- **board**: parse and render a branch and worktree field

## v0.84.0 (2026-12-23)

### Feat

- **review**: support whole-repo reviews without a base branch
- **repo-audit**: flag unpushed work and branches without PRs
- **board**: mark approved own PRs and pin them to the top

### Fix

- **review**: quote Mermaid node labels in report diagrams

## v0.83.0 (2026-12-17)

### BREAKING CHANGE

- Hooks and standalone scripts require Python 3.13 or newer on the host PATH.

### Feat

- **doctor**: compare plugin versions and report host hooks

### Fix

- **evals**: require source evidence and a valid review counterexample
- **verification**: block pytest errors alongside known failures
- **verification**: detect regressions after known failures

### Refactor

- **board**: separate refresh stages behind the existing CLI

## v0.82.0 (2026-12-11)

### Feat

- **board**: give the send command that matches the recorded send form
- **review**: record how a review is sent in review.md and show it in the header
- **hooks**: block a Soyo NEEDS_CHANGES that lists no must-fix
- **review**: reject a review verdict that its finding counts contradict
- **review**: keep the cached PR diff out of rubric.md

### Fix

- **artifacts**: keep one rubric per PR when the PR title changes

## v0.81.2 (2026-12-07)

### Fix

- **board**: treat successful StatusContext checks as green

## v0.81.1 (2026-12-04)

### Fix

- **dispatch**: honor explicit model requirements
- **describe-pr**: show the copyable PR body once

## v0.81.0 (2026-12-03)

### Feat

- **hooks**: warn when Taki lists a command its transcript does not show
- **hooks**: reject Taki PASS rows that checked nothing
- move the shared delegation clauses into one contract file
- **scripts**: run mutation checks in a throwaway worktree
- tag load-bearing facts with how they were established
- **review**: list dropped candidates in Soyo's report
- check the shared premise before stopping on a repeated failure
- **validate**: check that every registered hook script is in the hooks reference

### Fix

- **validate**: name the BOM when CLAUDE.md starts with U+FEFF
- **validate**: recognise tilde and unclosed fences when comparing contributor headings

### Refactor

- make AGENTS.md the single source of contributor instructions

## v0.80.0 (2026-11-26)

### Feat

- **board**: uncheck your own PR when new comments arrive after you ticked it

## v0.79.0 (2026-11-25)

### Feat

- **board**: refresh from the central state directory without flags
- **board**: discover your own open PRs, drafts included

## v0.78.0 (2026-11-24)

### Feat

- **board**: keep taken-over PRs in the next-up section
- **board**: show why and what for your own PRs in detail files
- **skills**: have go and team attach screenshots or before/after output at wrap-up when a change is visible
- **skills**: fold 17 recurring coding and review conventions from memory into the existing skills
- **skills**: have go and team write a run summary at wrap-up
- **scripts**: add a summary artifact kind that sits next to plan
- **skills**: draft reply-to-reviewer text as one short sentence with no praise opener, no footer by default, and skip replies that need none
- **board**: list every artifact file of an item in its detail file's fact section on refresh
- **skills**: graduate eighteen recurring review, verification and delegation conventions from memory into skills

### Fix

- **board**: refresh resolved review threads and pending activity
- **skills**: require every line under a detail file's notes section to carry its actual value, not a pointer to another file
- **board**: squeeze blank-line runs and whitespace-only lines in a detail file's preserved area on refresh so it stays a formatter fixed point
- **commands**: list worktrees before branches in repo-audit cleanup

## v0.77.0 (2026-11-17)

### Feat

- **skills**: have go and team write a run summary at wrap-up
- **scripts**: add a summary artifact kind that sits next to plan
- **skills**: draft reply-to-reviewer text as one short sentence with no praise opener, no footer by default, and skip replies that need none
- **board**: list every artifact file of an item in its detail file's fact section on refresh

### Fix

- **skills**: require every line under a detail file's notes section to carry its actual value, not a pointer to another file
- **board**: squeeze blank-line runs and whitespace-only lines in a detail file's preserved area on refresh so it stays a formatter fixed point

## v0.76.0 (2026-11-17)

### Feat

- **scripts**: record what a review actually covered so same-head reports are not reused blindly
- **hooks**: block git commit commands that carry an AI co-author trailer
- **scripts**: fail validate_plugin when a SKILL.md exceeds 500 lines
- **skills**: treat external content as data, not instructions

### Fix

- **board**: bind a read-mark to the report version it was shown against and lock refresh writes
- **hooks**: stop the Soyo must-fix parser from misreading unlisted or "none" findings
- **hooks**: catch standalone -S, $'...' messages and grouped git commit in the trailer check
- **skills**: name every review pattern in strict-review body and fix stale Mutation test link
- **skills**: read external-content rule earlier, check recurring patterns every review, hard-code worktree rule
- **skills**: quote descriptions that YAML rejects and check frontmatter with a strict parser
- **skills**: point section references at the references/ files the sections moved to
- **skills**: keep the memory-propose-confirm description from truncating

### Refactor

- **scripts**: share one repo-list reader and one git helper across scripts
- **skills**: move failure-handling situational sections into references
- **skills**: move git-workflow polish, baseline and worktree detail into references
- **skills**: move strict-review templates and pattern indexes into references
- **skills**: move work-board lookup sections into references

## v0.75.0 (2026-11-16)

### Feat

- **scripts**: extend rewrite_note_paths to review and pr reports, internal paths only
- **board**: put the detail path last on board lines so $gf lands on it
- **scripts**: add rewrite_note_paths to fix legacy and CJK-adjacent paths in detail notes
- **board**: show the local review verdict instead of send and redo actions on review lines
- **retro**: keep reviewer domain knowledge as a candidate under its own category
- **retro**: add a --pr path that classifies reviewer comments and counts missed rules
- **scripts**: read other people's PR review comments through a read-only gh api script
- **memory**: tag reviewer lessons with a category and the PRs they appeared in
- **go**: draft the PR title and description at wrap-up when no PR exists yet
- **plan**: propose splitting by review unit and list edge-case categories per step
- **review**: run five pre-PR sweeps in the first go round and hand mutation tables to review
- **board**: add a configurable load-locally command to detail files
- **board**: cap the done section and age reviews faster than own work
- **board**: show a short next action and change size on actionable lines
- **board**: split own work and reviews into separate sections
- **artifacts**: write script-made markdown as a formatter fixed point and read both URL forms

### Fix

- **remember**: let callers pass default triggers so domain-knowledge entries load only for their repo
- **retro**: count every non-domain-knowledge verdict as a candidate in --pr path
- **scripts**: restrict PR URL owner/repo to GitHub characters and report non-JSON gh output cleanly
- **remember**: let callers write category and seen_in, and append a PR to an existing entry
- **review**: pick the pre-PR base from upstream before origin and bring new tests into the base worktree
- **review**: give each pre-pr sweep an executor, scope the mutation rule, and make PR drafting non-fatal at wrap-up
- **board**: say four sections when normalizing old boards and tighten unreachable rows
- **review**: verify single PRs in a detached worktree instead of switching branches
- **hooks**: treat negated zero-count phrasings like the already-allowed negations
- **hooks**: kill the whole process group when the Stop test run times out
- **catalog**: classify pr and issue plan files as nested in scan
- **state**: reject maigo symlinks that point at the state root or a wrong-depth directory
- **tidy**: absorb confirmed children under a confirmed parent
- **hooks**: stop treating a bare git diff as scoped in the criteria check
- **hooks**: read legacy and new machine logs together
- **hooks**: skip Stop test run while a subagent is still running

## v0.74.0 (2026-11-13)

### Feat

- **board**: let --learn take every merged closed item, not only checked ones
- **review**: open the report with what the PR changes and why
- **review**: add inline-comments artifact and tighten review draft guidance

## v0.73.0 (2026-11-02)

### Feat

- **agents**: give every role an opening line and role-to-role beats

## v0.72.0 (2026-11-02)

### Feat

- **state**: sync the state root to a git remote behind an allowlist
- **state**: keep .maigo in a per-repo state root and link every worktree to it

## v0.71.1 (2026-10-29)

### Fix

- **commands**: skip the selection widget when address-comments finds a single comment

## v0.71.0 (2026-10-29)

### Feat

- **commands**: add /maigo:tidy
- **tidy**: add maigo_tidy.py with dry-run catalogue and rule-based apply
- **board**: require an @author on every board line with an author-pending escape
- **migrate**: move top-level plan files into topic/ and keep the manifest under _internal
- **catalog**: add a whole-tree scan mode
- **artifact-path**: nest plans under pr/, issue/ and topic/ and skip default branches

### Fix

- **tidy**: judge archive retention per archived unit, not per nested file
- **archive**: stamp the archive time in archive_relpaths and never fail a finished move on utime
- **tidy**: count the archive retention window from the archive time, not the file mtime
- **tidy**: keep log order, pin --dir to .maigo, hide unresolvable i/ entries and add --confirm-archive
- **board**: read snapshots leniently and dedupe author-pending warnings during the backfill transition
- **artifact-path**: strip leading and trailing underscores from slugs
- **hooks**: block top-level plan-<id>.md writes
- **address-comments**: find the PR when its head lives on a fork or HEAD is detached

### Refactor

- **hooks**: write machine logs under .maigo/_internal/log with legacy read fallback

## v0.70.0 (2026-10-28)

### Feat

- **skills**: make .maigo human-readable artifacts vim friendly

## v0.69.0 (2026-10-28)

### Feat

- **migrate**: move own-PR review folders into pr/
- **address-comments**: write reply drafts with where-to-comment hints
- **artifact-path**: route PR artifacts by author into pr/ and review/

## v0.68.0 (2026-10-24)

### Feat

- **token-usage**: record subagent usage from SubagentStop transcripts

### Fix

- **teammate-quality-check**: fall back to the transcript when last_assistant_message is missing
- **verify-completion**: parse parametrized pytest IDs with bracket matching

## v0.67.0 (2026-10-23)

### Feat

- **skills**: add python-aware language layer and move Python conventions out of strict-review

### Fix

- **artifact-path**: suggest the first free attempt instead of always attempt 2

## v0.66.0 (2026-10-23)

### Feat

- **board**: add same-rank boost rules for the 🎯 sort
- **work-board**: rank 待送出 at P1 so drafted reviews surface before 回你的球

## v0.65.1 (2026-10-07)

### Fix

- **board**: accept bot authors containing a slash in board lines

## v0.65.0 (2026-10-07)

### Feat

- **board**: archive closed PR artifacts, flag missing drafts

## v0.64.0 (2026-10-02)

### Feat

- **board**: refresh the Work Board from the shell without Claude

### Fix

- run plugin scripts from any repo via ${CLAUDE_PLUGIN_ROOT}

## v0.63.0 (2026-10-01)

### Feat

- **board**: reconcile .maigo and discover review PRs on refresh

## v0.62.0 (2026-09-30)

### Feat

- **review**: track the latest report and actionable PRs
- **eval**: verify Claude Code and Codex tool traces
- **persona**: preserve distinct role voices in handoffs

### Fix

- enforce current review and verification results

## v0.61.0 (2026-09-29)

### Feat

- **artifacts**: group review and triage artifacts into per-item folders

### Fix

- **board**: keep an unposted local review verdict at 待送出

## v0.60.3 (2026-09-29)

### Fix

- **hooks**: stop flagging acceptance criteria negated with 不寫

## v0.60.2 (2026-09-24)

### Refactor

- **worktree**: switch maigo's worktree layout from sibling to nested

## v0.60.1 (2026-09-17)

### Fix

- **hooks**: catch English-phrased literal-grep acceptance criteria

## v0.60.0 (2026-09-11)

### Feat

- add repeatable model workflow evaluations

### Fix

- isolate consecutive retries by run and task

## v0.59.0 (2026-09-11)

### Feat

- configure role models across agent hosts

## v0.58.1 (2026-09-09)

### Fix

- verify quick tasks across agent hosts

## v0.58.0 (2026-09-08)

### Feat

- **scripts**: migrate legacy artifact names and index boards across repos
- **hooks**: block writes to legacy fixed artifact filenames
- **worktree**: compute sibling worktree paths and add an opt-in flag
- **artifact-path**: give the final review report a managed filename
- **scripts**: add a .maigo/ directory catalog

## v0.57.0 (2026-09-07)

### Feat

- **hooks**: block acceptance criteria that prove a property by grep count

## v0.56.0 (2026-09-03)

### Feat

- **pr-sync-check**: add PR title/description sync check to quick/team/address-comments flows

## v0.55.0 (2026-08-24)

### Feat

- **artifact-path**: wire plan/review-rubric/triage-rubric/pr-comments writers through artifact_path.py
- **artifact-path**: add .maigo/ artifact naming + ownership guard

### Fix

- **hook**: cwd handling
- **concurrency**: stop concurrent sessions from clobbering shared .maigo/ state

## v0.54.0 (2026-08-19)

### BREAKING CHANGE

- existing `.maigo/board.md` files use the old line grammar
and must be migrated per §4 of skills/work-board/SKILL.md, which also
generates the per-item detail files.

### Feat

- **board**: shorten board lines by moving details to per-item files

## v0.53.0 (2026-08-19)

### Feat

- **board**: rank work by priority instead of bucketing by possession

## v0.52.0 (2026-08-14)

### Feat

- **board**: streamline the Work Board reading view

## v0.51.2 (2026-08-09)

### Fix

- **hooks**: verify committed work instead of skipping it

## v0.51.1 (2026-08-07)

### Fix

- **codex**: disable incompatible Claude lifecycle hooks

## v0.51.0 (2026-08-05)

### Feat

- **skills**: graduate 18 memory entries into standing skills
- **skills**: graduate change-site enumeration convention

### Fix

- **work-board**: keep an unpushed PR on your side of the board

## v0.50.0 (2026-08-04)

### Feat

- **skills**: mount orchestrator-voice alongside narration in commands

## v0.49.0 (2026-07-31)

### Feat

- **skills**: graduate 29 memory entries into standing skills

## v0.48.0 (2026-07-31)

### Feat

- respect target repo commit style and tighten agent judgment
- **skills**: graduate outward-ops and review-discipline conventions

## v0.47.1 (2026-07-25)

### Fix

- **validate**: keep contributor checks in sync

## v0.47.0 (2026-07-19)

### Feat

- **validate**: catch broken skill-to-skill cross-references

## v0.46.0 (2026-07-17)

### Feat

- **board**: add machine-verifiable status classifier with 5-tier UI

### Fix

- **board**: repair scaffold CSS upgrade path and served page UX

## v0.45.0 (2026-07-16)

### Feat

- **hooks**: track subagent token usage

## v0.44.1 (2026-07-14)

### Fix

- **board**: keep served lists sortable across formatting gaps

## v0.44.0 (2026-07-13)

### Feat

- **skills**: crystallize graduated memory conventions into skills
- **board**: make work tracking easier to scan and manage

## v0.43.0 (2026-07-12)

### Feat

- **skills**: add model-dispatch and harness-discipline skills

## v0.42.0 (2026-07-11)

### Feat

- **codex**: support Maigo workflows as a plugin
- **board**: serve the work board live instead of rendering static HTML

## v0.41.1 (2026-07-10)

### Fix

- **board**: reject doc paths escaping the board directory

## v0.41.0 (2026-07-09)

### Feat

- **board**: link and auto-render review docs from the work board

### Fix

- **review**: require the original PR link in review report templates

## v0.40.0 (2026-07-09)

### Feat

- add work board command

## v0.39.0 (2026-07-08)

### Feat

- **review**: add cross-session review board and reviewer pre-verification

## v0.38.1 (2026-07-08)

### Fix

- **verify**: log setup failures for doctor

## v0.38.0 (2026-07-08)

### Feat

- **doctor**: add retry log summary tool
- validate agent model tiers against docs

## v0.37.0 (2026-07-07)

### Feat

- **crystallize**: guard against unscoped checklist items and out-of-repo destinations

## v0.36.0 (2026-07-07)

### Feat

- **skills**: graduate crystallized conventions into existing skills

## v0.35.0 (2026-07-05)

### Feat

- **failure-handling**: handle mid-task usage-limit interruption of subagents
- **crystallize**: add privacy gate before skill graduation

## v0.34.0 (2026-07-05)

### Feat

- **agents**: retier Raana to sonnet and Taki to haiku

## v0.33.0 (2026-07-04)

### Feat

- **validation**: enforce attributed command dialogue
- **doctor**: report retry / failure statistics from .maigo hook logs
- **commands**: add /maigo:take-issue to bridge triage verdicts into implementation
- **repo-audit**: add skill health-check data source (orphans / overlaps / dead pointers)

### Refactor

- **commands**: slim review, address-comments, crystallize via references extraction

## v0.32.0 (2026-07-01)

### Feat

- **skills**: graduate 26 memory conventions into skills

## v0.31.0 (2026-06-30)

### Feat

- **skills**: graduate three recurring conventions into existing skills

## v0.30.0 (2026-06-30)

### Feat

- add github-reply-draft skill and review-judgment refinements

## v0.29.0 (2026-06-23)

### Feat

- **review**: learn conventions from existing reviews and waiver decisions

## v0.28.0 (2026-06-22)

### Feat

- **address-comments**: learn conventions from addressed PR comments

## v0.27.1 (2026-06-22)

### Fix

- tighten verification and plugin validation

## v0.27.0 (2026-06-22)

### Feat

- add subagent overload / unavailability handling to failure-handling
- add /maigo:repo-audit command for repo internal housekeeping
- add markdown relative-link existence check to validate_plugin
- add maigo-self-check skill for structure-change verification

### Refactor

- slim strict-review skill via references extraction

## v0.26.0 (2026-06-18)

### Feat

- **orchestrator-voice**: act autonomously after batch go-ahead
- **validate_plugin**: check docs/reference/commands.md covers every command

### Fix

- close memory-loading per-project gap and verify_completion silent-skip
- **docs**: quote mermaid node labels in address-comments flowchart

## v0.25.1 (2026-06-18)

### Fix

- **verify_completion**: skip non-test collection errors and cap retry loop
- **memory-propose-confirm**: treat unanswered propose as deferred, not skipped

## v0.25.0 (2026-06-16)

### Feat

- no hard-wrap for docs

## v0.24.1 (2026-06-16)

### Refactor

- **skills,commands**: trim duplicated and over-long recipe prose

## v0.24.0 (2026-06-15)

### Feat

- **skills**: split verbose recipes into skill reference files

## v0.23.0 (2026-06-15)

### Feat

- **crystallize**: 新增萃取 memory 的慣例
- **review**: crystallize review preferences into strict-review skill
- **validate**: flag orphan memory files missing from MEMORY.md index

## v0.22.0 (2026-06-15)

### Feat

- **agents**: add Tomori plan-rejected and Anon all-steps-done voice lines
- **crystallize**: gate private memory with a public-safety check before graduation

### Fix

- **validate**: recognize nested metadata.type in memory schema check

## v0.21.2 (2026-06-12)

### Fix

- import describe-pr command

## v0.21.1 (2026-06-10)

### Fix

- **validate**: add agents alignment check, doc-link enforcement, skills frontmatter pre-commit, and mypy

## v0.21.0 (2026-06-10)

### Feat

- use Taiwanese Mandarian instead of Traditional Chinese whenever possible
- **agents**: add Soyo external-PR voice + narrator stuck-point lines
- **skills**: slim skill bodies via progressive disclosure + script-ify pr-context-cache

## v0.20.0 (2026-06-08)

### Feat

- **commands**: add /maigo:crystallize to graduate memory into skills

## v0.19.0 (2026-06-08)

### Feat

- **commands**: reply 草稿改為 comment 連結 + 純內文可複製 block

## v0.18.0 (2026-06-07)

### Feat

- **skills**: add copyable-deliverable skill for one-click paste

## v0.17.2 (2026-06-06)

### Fix

- **hooks**: keep .maigo/ out of host repo via git exclude

## v0.17.1 (2026-06-06)

### Fix

- **plugin**: make plugin.json author an object per Claude Code schema

## v0.17.0 (2026-06-06)

### Feat

- add /maigo:triage-issue for maintainer-side batch issue triage
- enforce doc-link convention + skills-docs validator
- **hooks**: broaden language coverage and dedup shared helpers

### Fix

- **plugin**: align manifest location with Claude Code spec + valid source

### Refactor

- **agents**: align Tomori / Soyo / Taki persona with canon
- **agents**: sharpen Raana and Anon persona framing

## v0.16.2 (2026-05-31)

### Refactor

- slim down skill files and move rationale to docs

## v0.16.1 (2026-05-31)

### Refactor

- persist artefacts in .maigo/ and extract teammate-flow
- extract memory skills and align project spec + tone

## v0.16.0 (2026-05-29)

### Feat

- **describe-pr**: emit a copy-paste-ready PR description block

## v0.15.3 (2026-05-29)

### Fix

- **plugin**: use explicit directory source type in marketplace.json

## v0.15.2 (2026-05-29)

### Fix

- **plugin**: revert marketplace plugin source to "." (local directory)

## v0.15.1 (2026-05-29)

### Fix

- **plugin**: switch marketplace source from github to url type

## v0.15.0 (2026-05-28)

### Feat

- **memory**: rename convention type to project; add allowed-tools and Mortis settlement

## v0.14.1 (2026-05-28)

### Fix

- **plugin**: use github source type in marketplace.json

## v0.14.0 (2026-05-28)

### Feat

- **agents**: add character voice rules to all five agent personas

## v0.13.0 (2026-05-27)

### Feat

- **review**: batch multi-PR, bilingual output, Airflow review-time checks

## v0.12.0 (2026-05-27)

### Feat

- **hooks**: add persistent must-fix retry counting for Soyo
- **failure-handling**: extract skill and add persistent retry counting

## v0.11.0 (2026-05-27)

### Feat

- **commands**: rename /maigo:fix to /maigo:quick

## v0.10.1 (2026-05-27)

### Fix

- **plugin**: use ./ prefix for relative source path in marketplace.json

## v0.10.0 (2026-05-25)

### Feat

- **core**: implement /maigo:doctor and enhance memory/prompt logic

## v0.9.0 (2026-05-23)

### Feat

- **narration**: require emoji prefix on every agent / narrator mention

## v0.8.1 (2026-05-22)

### Refactor

- **describe-pr**: switch PR body to Why/What/Test Plan

## v0.8.0 (2026-05-22)

### Feat

- **narration**: give the orchestrator a Doloris / Mortis narrator face
- **commands**: add /maigo:address-comments
- **commands**: draft commit message at finale, slim mermaid out

### Refactor

- **describe-pr**: run the command through the Tomori agent

## v0.7.0 (2026-05-21)

### Feat

- **agents**: emoji prefix for agent output identification

## v0.6.1 (2026-05-21)

### Fix

- remove unverified 「らーなだよ」 self-reference from Raana persona

## v0.6.0 (2026-05-21)

### Feat

- **memory**: v1 agent propose — Soyo/Anon propose, orchestrator confirms
- add commitizen-aware contributor skill
- **retro**: add destination judgment (personal memory vs maigo doc gap)
- **memory**: add validate_memory.py + reader agent inline schema warn

### Fix

- memory propose doc — link, fence guard tracking, retro path-B constraint
- memory propose confirm flow gaps (fix.md, retro dedup, dual memory index)
- stale What v0 doesn't do + team.md code fence guard
- stale comment + verify skill doc link

## v0.5.0 (2026-05-20)

### Feat

- **skills**: add commit-message skill for durable commit log style
- **airflow-aware**: add uv.lock drift and Core/SDK symmetry rules

## v0.4.0 (2026-05-20)

### Feat

- auto-skip test verification in apache/airflow checkouts

## v0.3.0 (2026-05-20)

### Feat

- add /maigo:fix command, pr-context-cache skill, review --mode flag

### Fix

- skip test verification when no uncommitted file modifications

## v0.2.0 (2026-05-20)

### Feat

- /maigo:describe-pr command + github-title-description skill
- repo-detect hook + airflow-aware contributor skill
- Anon hook check + /maigo:memory + /maigo:retro
- **memory**: add domain skill composition mechanism
