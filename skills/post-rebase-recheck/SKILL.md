---
name: post-rebase-recheck
description: This skill should be used when, after rebasing your own branch or PR onto a newer base with the patch unchanged (every commit `=` in `git range-diff`), you are about to push or declare it ready, to re-run the repo's full checks because the new base may have added checks or callers that the unchanged patch now fails.
---

<!-- mkdocs-include-start -->

# Post-Rebase Recheck

**Owner Agent**: — (orchestrator 直跑)
**Consumers**: any step that rebases an own branch; referenced from repo-aware skills such as [`airflow-aware`](https://github.com/Lee-W/maigo/blob/main/skills/airflow-aware/references/delivery.md).

## Why this skill exists

A `git range-diff` where every commit is `=` proves only that the patch did not change. It does not prove the patch still passes on the new base. The base may have gained a check (a new hook, a stricter type rule) that the unchanged patch violates, or a new caller or test file that uses something the patch changed (a newly required parameter or prop). Both fail in CI after the push, and neither shows in the diff.

Case (apache/airflow #71392, #71393): after a rebase the patches were byte-identical, yet one PR failed a hook the base had added since, and the other added a required prop that a test file added to the base later did not pass.

## Rule

After any rebase onto a newer base, before pushing or saying the work is ready:

1. Do not treat an all-`=` `range-diff` as a pass. A rebase-only re-review still runs the verification step in full.
2. Re-run the repo's **full** check set against the new base (every hook, type checker and relevant test suite for the files the PR touches), not only the checks that were relevant before the rebase.
3. If the patch adds a required parameter, field or prop, search the **new base** for every caller or user of it, including files that did not exist when the patch was written.
4. `prek run --from-ref` stashes unstaged changes and checks HEAD (see `airflow-aware`), so an uncommitted fix is not covered; list those files explicitly.

Repo-specific commands (which hook set, which type checker, which front-end checks) belong in the repo-aware skill. For apache/airflow see [`airflow-aware`'s `references/delivery.md`](https://github.com/Lee-W/maigo/blob/main/skills/airflow-aware/references/delivery.md), "A rebase with an unchanged patch still needs the full checks re-run".
