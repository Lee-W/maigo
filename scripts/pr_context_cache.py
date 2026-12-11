#!/usr/bin/env python3
"""
Fetch-or-restore PR context for /maigo:review (skills/pr-context-cache).

First run fetches PR context (title / body / diff / CI status / linked issues /
inline review threads with resolution state / review summaries / conversation
comments) and caches it into a machine-readable section at the top of the
per-source rubric file — `.maigo/review/<id>/rubric.md` for someone else's PR,
`.maigo/pr/<id>/rubric.md` for your own PR (and for local branch / range
sources), resolved via `scripts/artifact_path.py` (single source of truth for
`.maigo/` artifact naming + ownership) unless `--rubric` overrides it. The PR
author is looked up with `scripts/pr_owner.py`. Re-runs with the same
local source and an unchanged diff restore the cache instead of re-fetching.
PR sources always refresh: CI and discussion can change without a new diff. A
pre-nested-layout flat file (`.maigo/review-rubric-<id>.md`) or the same
rubric in the other owner group (`pr/` ↔ `review/`) is read as a fallback when
the new path has no cache yet, but is never written to.

Review threads / review summaries / conversation comments are only fetched
for a `pr` source (branch / range diffs have no GitHub review thread to
attach to). Unresolved (`OPEN`) threads are marked distinctly in the
rendered output so a reviewer can spot outstanding maintainer feedback
before finalizing a verdict.

跑：`python3 scripts/pr_context_cache.py <source> [--rubric PATH] [--base BRANCH]`

source 可以是 GitHub PR URL / PR 編號（需要 gh CLI）、本地 branch 名、
或 commit range（如 `main..feature`）。省略 `--rubric` 時會呼叫
`artifact_path.resolve_for_write()` 依 source 算出這次要用的路徑。

stdout 第一行印 `cache_hit: true|false`，第二行 `rubric: <path>`，第三行
`diff: <path>`（完整 diff 另存在 rubric 同目錄的 `.cached-diff.patch`，不印本文），
其後是 cache 區段全文（含全部欄位，不含 diff）。本地 source 要 diff 檔存在才算 hit。若 `resolve_for_write()` 判定同識別碼已被
另一個主題占用（`status: conflict`；PR 有 URL 時改標題是 `same_source`、
沿用既有檔，所以只剩沒有 PR URL 的 branch／range 會撞到，罕見）→ 印 `status: conflict` /
`conflict_owner:` / `suggest:` 三行，**exit 3，不寫 cache**——caller 依
`skills/pr-context-cache/SKILL.md` 的 Fallback 段退回手動抓。
查不到 PR 作者（`pr_owner.py` 失敗）→ 印 `status: owner_unknown` 與指引，
**exit 4，不寫 cache**——caller 請使用者確認後以 `--rubric <path>` 指定（路徑用
`artifact_path.py --owner mine|others` 算）。
gh / git 失敗 → exit 1 + stderr 一行（caller 改走手動 fetch）。
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parent))
from artifact_path import CACHED_DIFF_NAME, resolve_for_write
from pr_owner import OwnerUnknownError, resolve_owner

CACHE_START = "<!-- pr-context-cache:start v1 -->"
CACHE_END = "<!-- pr-context-cache:end -->"
BODY_LINE_LIMIT = 500


def classify_source(source: str) -> str:
    """Return one of "pr" / "range" / "branch" for *source*."""
    if source.startswith(("http://", "https://")):
        return "pr"
    if re.fullmatch(r"#?\d+", source):
        return "pr"
    if ".." in source:
        return "range"
    return "branch"


def run(cmd: list[str], check: bool = True) -> str:
    """Run *cmd*, return stripped stdout. exit 1 with stderr note on failure."""
    result = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if check and result.returncode != 0:
        err = result.stderr.strip() or f"exit {result.returncode}"
        sys.stderr.write(f"pr_context_cache: `{' '.join(cmd)}` failed: {err}\n")
        sys.exit(1)
    return result.stdout.strip()


def truncate_lines(text: str, limit: int, suffix: str) -> str:
    """Return *text* capped at *limit* lines, appending *suffix* if cut."""
    lines = text.splitlines()
    if len(lines) <= limit:
        return text
    return "\n".join(lines[:limit]) + f"\n{suffix}"


def extract_linked_issues(*texts: str) -> list[str]:
    """Collect unique `#N` references from the given texts, in first-seen order."""
    seen: list[str] = []
    for text in texts:
        for ref in re.findall(r"#\d+", text):
            if ref not in seen:
                seen.append(ref)
    return seen


def repo_slug() -> str:
    """Return `owner/repo` for the current git remote, via gh. "" on failure."""
    return run(
        ["gh", "repo", "view", "--json", "nameWithOwner", "-q", ".nameWithOwner"],
        check=False,
    )


def fetch_review_threads(
    owner: str, name: str, number: str, *, hostname: str = "github.com"
) -> str:
    """Fetch inline review threads (resolution state + comments) via GraphQL."""
    if not owner or not name:
        return "n/a"
    query = (
        "query($owner:String!,$name:String!,$number:Int!){"
        "repository(owner:$owner,name:$name){pullRequest(number:$number){"
        "reviewThreads(first:100){nodes{isResolved path line "
        "comments(first:20){nodes{author{login} body}}}}}}}"
    )
    raw = run(
        [
            "gh",
            "api",
            "--hostname",
            hostname,
            "graphql",
            "-f",
            f"query={query}",
            "-F",
            f"owner={owner}",
            "-F",
            f"name={name}",
            "-F",
            f"number={number}",
        ],
        check=False,
    )
    if not raw:
        return "n/a"
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return "n/a"
    nodes = (
        data.get("data", {})
        .get("repository", {})
        .get("pullRequest", {})
        .get("reviewThreads", {})
        .get("nodes", [])
    )
    return render_review_threads(nodes)


def render_review_threads(nodes: list[dict]) -> str:
    """Render review-thread nodes, marking unresolved threads as `[OPEN]`."""
    if not nodes:
        return "n/a"
    lines: list[str] = []
    for node in nodes:
        status = "[OPEN]" if not node.get("isResolved") else "[RESOLVED]"
        location = f"{node.get('path', 'n/a')}:{node.get('line', 'n/a')}"
        lines.append(f"- **{status}** `{location}`")
        for comment in node.get("comments", {}).get("nodes", []):
            author = (comment.get("author") or {}).get("login", "n/a")
            body = (comment.get("body") or "").strip().splitlines()
            first_line = body[0] if body else ""
            lines.append(f"  - {author}: {first_line}")
    return "\n".join(lines) or "n/a"


def render_reviews(raw: str) -> str:
    """Render `gh pr view --json reviews` output as one line per review."""
    if not raw:
        return "n/a"
    try:
        reviews = json.loads(raw).get("reviews", [])
    except json.JSONDecodeError:
        return "n/a"
    if not reviews:
        return "n/a"
    lines = []
    for review in reviews:
        author = (review.get("author") or {}).get("login", "n/a")
        state = review.get("state", "n/a")
        body = (review.get("body") or "").strip().splitlines()
        first_line = body[0] if body else ""
        lines.append(f"- {author} **{state}**: {first_line}")
    return "\n".join(lines) or "n/a"


def render_comments(raw: str) -> str:
    """Render `gh pr view --json comments` output as one line per comment."""
    if not raw:
        return "n/a"
    try:
        comments = json.loads(raw).get("comments", [])
    except json.JSONDecodeError:
        return "n/a"
    if not comments:
        return "n/a"
    lines = []
    for comment in comments:
        author = (comment.get("author") or {}).get("login", "n/a")
        body = (comment.get("body") or "").strip().splitlines()
        first_line = body[0] if body else ""
        lines.append(f"- {author}: {first_line}")
    return "\n".join(lines) or "n/a"


def fetch_context(source: str, kind: str, base: str) -> dict[str, str]:
    """Fetch full context for *source*. Returns the field dict for render_cache."""
    pr_id = source.lstrip("#")
    if kind == "pr":
        raw_meta = run(
            [
                "gh",
                "pr",
                "view",
                pr_id,
                "--json",
                "url,title,body,number,headRefOid,additions,deletions,changedFiles,reviews,comments",
            ]
        )
        meta = json.loads(raw_meta)
        pr_url = meta["url"]
        parsed_url = urlsplit(pr_url)
        owner, name = parsed_url.path.strip("/").split("/")[:2]
        diff = run(["gh", "pr", "diff", pr_url])
        # gh pr checks exits nonzero while checks are pending / failing —
        # the output is still the summary we want.
        ci = run(["gh", "pr", "checks", pr_url], check=False) or "n/a"
        title = meta.get("title") or "n/a"
        body = meta.get("body") or ""
        number = str(meta["number"])
        log = ""
        diff_stat = (
            f"{meta['changedFiles']} files changed, "
            f"{meta['additions']} insertions(+), {meta['deletions']} deletions(-)"
        )
        review_threads = fetch_review_threads(
            owner, name, number, hostname=parsed_url.netloc
        )
        reviews = render_reviews(raw_meta)
        comments = render_comments(raw_meta)
    else:
        spec = source if kind == "range" else f"{base}...{source}"
        diff = run(["git", "diff", spec])
        log = run(["git", "log", "--oneline", spec], check=False)
        diff_stat = run(["git", "diff", "--stat", spec])
        title = "n/a"
        body = ""
        number = ci = "n/a"
        review_threads = reviews = comments = "n/a"

    issues = extract_linked_issues(body, log)
    return {
        "source": source,
        "fetched_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "pr_number": number,
        "head_sha": meta["headRefOid"] if kind == "pr" else "n/a",
        "title": title,
        "body": truncate_lines(body, BODY_LINE_LIMIT, "...[truncated]") or "n/a",
        "linked_issues": ", ".join(issues) or "n/a",
        "ci_status": ci,
        "diff_stat": diff_stat or "n/a",
        "review_threads": review_threads,
        "reviews": reviews,
        "comments": comments,
        "diff_sha": hashlib.sha256(diff.encode("utf-8")).hexdigest(),
        "diff": diff,
    }


def current_diff_sha(source: str, kind: str, base: str) -> str:
    """Compute sha256 of the current full diff for cache validation."""
    if kind == "pr":
        diff = run(["gh", "pr", "diff", source.lstrip("#")])
    elif kind == "range":
        diff = run(["git", "diff", source])
    else:
        diff = run(["git", "diff", f"{base}...{source}"])
    return hashlib.sha256(diff.encode("utf-8")).hexdigest()


def _autolink(source: str) -> str:
    """A URL source is written as `<URL>`; branch and range sources stay as-is."""
    return f"<{source}>" if source.startswith(("http://", "https://")) else source


def render_cache(f: dict[str, str]) -> str:
    """Render the machine-readable cache section from the field dict."""
    return (
        f"{CACHE_START}\n"
        "## PR Context (cached)\n"
        "\n"
        f"- **Source**: {_autolink(f['source'])}\n"
        f"- **Fetched at**: {f['fetched_at']}\n"
        f"- **PR number**: {f['pr_number']}\n"
        f"- **Title**: {f['title']}\n"
        f"- **Reviewed head**: {f['head_sha']}\n"
        f"- **Body**: {f['body']}\n"
        f"- **Linked issues**: {f['linked_issues']}\n"
        f"- **CI status**: {f['ci_status']}\n"
        f"- **Diff stat**: {f['diff_stat']}\n"
        f"- **Diff sha**: {f['diff_sha']}\n"
        f"- **Diff file**: {CACHED_DIFF_NAME}\n"
        "\n"
        "### Review threads (unresolved marked `[OPEN]`)\n"
        "\n"
        f"{f['review_threads']}\n"
        "\n"
        "### Review summaries\n"
        "\n"
        f"{f['reviews']}\n"
        "\n"
        "### Conversation comments\n"
        "\n"
        f"{f['comments']}\n"
        "\n"
        f"{CACHE_END}"
    )


def find_cache_section(rubric_text: str) -> str | None:
    """Return the existing cache section (markers included), or None."""
    start = rubric_text.find(CACHE_START)
    end = rubric_text.find(CACHE_END)
    if start == -1 or end == -1 or end < start:
        return None
    return rubric_text[start : end + len(CACHE_END)]


def parse_cached_field(section: str, field: str) -> str:
    """Extract a one-line `- **<field>**: value` from the cached section."""
    m = re.search(rf"^- \*\*{re.escape(field)}\*\*: (.*)$", section, re.MULTILINE)
    if not m:
        return ""
    value = m.group(1).strip()
    if re.fullmatch(r"<https?://[^<>\s]+>", value):
        return value[1:-1]
    return value


def write_diff(rubric_path: Path, diff: str) -> Path:
    """Write the full diff next to the rubric (`CACHED_DIFF_NAME`); return its path."""
    target = rubric_path.parent / CACHED_DIFF_NAME
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        mode="w",
        encoding="utf-8",
        dir=target.parent,
        prefix=".tmp-",
        delete=False,
    ) as stream:
        temporary = Path(stream.name)
        try:
            stream.write(diff)
            stream.close()
            # mkstemp creates 0600; match what a plain write_text (the rubric) gets
            umask = os.umask(0)
            os.umask(umask)
            temporary.chmod(0o666 & ~umask)
            temporary.replace(target)
        finally:
            temporary.unlink(missing_ok=True)
    return target


def write_cache(rubric_path: Path, section: str) -> None:
    """Create / prepend / replace the cache section in the rubric file."""
    if not rubric_path.exists():
        rubric_path.parent.mkdir(parents=True, exist_ok=True)
        rubric_path.write_text(section + "\n", encoding="utf-8")
        return
    text = rubric_path.read_text(encoding="utf-8")
    old = find_cache_section(text)
    if old is None:
        new_text = section + "\n\n" + text
    else:
        new_text = text.replace(old, section, 1)
    rubric_path.write_text(new_text, encoding="utf-8")


def _pr_url(source: str, home_repo: str) -> str | None:
    """
    Build a full GitHub PR URL for identifier resolution (level 1 of the chain).

    `source` may already be a URL, or a bare/`#`-prefixed PR number that only
    resolves against the current repo's remote (`home_repo`, from `repo_slug()`).
    """
    if source.startswith(("http://", "https://")):
        return source
    if home_repo:
        return f"https://github.com/{home_repo}/pull/{source.lstrip('#')}"
    return None


def _topic_hint(source: str, kind: str) -> str:
    """
    Best-effort topic mirroring the `# Review rubric: <PR title>` H1 Tomori
    will write, so a same-PR re-run resolves to `status: same_topic` instead
    of a false conflict.
    """
    if kind == "pr":
        title = run(
            ["gh", "pr", "view", source.lstrip("#"), "--json", "title", "-q", ".title"],
            check=False,
        )
        return f"Review rubric: {title or source}"
    return f"Review rubric: {source}"


def _resolve_rubric_path(
    source: str, kind: str
) -> tuple[Path | None, Path | None, Path | None]:
    """
    Resolve the rubric path via `artifact_path.resolve_for_write()`.

    Returns `(rubric_path, flat_fallback, other_group_fallback)` — the two
    fallbacks are the pre-nested-layout path (`.maigo/review-rubric-<id>.md`)
    and the same rubric in the other owner group (`pr/` ↔ `review/`) when they
    exist, for read-only cache recovery only; they are never written to.
    Prints the `status: conflict` lines and returns `(None, None, None)` on
    conflict — the caller must stop (exit 3), not pick a path or write cache
    itself.

    A `pr` source needs the PR author (`pr_owner.resolve_owner()`); when it
    cannot be determined this raises `OwnerUnknownError` and the caller stops
    (exit 4) rather than guessing. Local branch / range sources have no author
    and are treated as your own (`mine`).
    """
    home_repo = repo_slug()
    url = _pr_url(source, home_repo) if kind == "pr" else None
    if kind == "pr":
        if url is None:
            raise OwnerUnknownError("無法從 source 組出 PR URL")
        owner = resolve_owner(url)
    else:
        owner = "mine"
    resolution = resolve_for_write(
        "review-rubric",
        _topic_hint(source, kind),
        url=url,
        home_repo=home_repo,
        owner=owner,
    )
    if resolution.status == "conflict":
        print("status: conflict")
        print(f"conflict_owner: {resolution.existing_topic}")
        print(f"suggest: {resolution.suggested_path}")
        return None, None, None
    flat_fallback = Path(resolution.flat_path) if resolution.flat_path else None
    other_group = (
        Path(resolution.other_group_path) if resolution.other_group_path else None
    )
    return Path(resolution.path), flat_fallback, other_group


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", help="GitHub PR URL/number, branch, or commit range")
    parser.add_argument(
        "--rubric",
        default=None,
        help="rubric file path; omit to resolve via scripts/artifact_path.py",
    )
    parser.add_argument("--base", default="main", help="base branch for branch diffs")
    args = parser.parse_args(argv)

    kind = classify_source(args.source)

    rubric_path: Path | None
    flat_fallback: Path | None = None
    other_group: Path | None = None
    if args.rubric is not None:
        rubric_path = Path(args.rubric)
    else:
        try:
            rubric_path, flat_fallback, other_group = _resolve_rubric_path(
                args.source, kind
            )
        except OwnerUnknownError as error:
            print("status: owner_unknown")
            print(f"reason: {error}")
            print(
                "請向使用者確認 PR 是自己的還是別人的，再用 "
                "`artifact_path.py review-rubric --owner mine|others` 算出路徑，"
                "以 `--rubric <path>` 重跑。"
            )
            return 4
        if rubric_path is None:
            return 3

    cached = None
    read_from_flat_fallback = False
    if rubric_path.exists():
        cached = find_cache_section(rubric_path.read_text(encoding="utf-8"))
    else:
        # 另一組與扁平舊檔只讀，永遠不寫——順序：另一組 → 扁平；命中時把 cache
        # 段抄進新路徑（下方 write_cache(rubric_path, cached)），舊檔本身不動。
        for fallback in (other_group, flat_fallback):
            if fallback is not None and fallback.exists():
                cached = find_cache_section(fallback.read_text(encoding="utf-8"))
                read_from_flat_fallback = True
                break

    # Diff identity cannot establish freshness of PR metadata. Refresh the full
    # PR snapshot every time, fetching its diff only once. Local sources retain
    # their existing diff cache and read-only flat-path fallback.
    # The full diff lives in `CACHED_DIFF_NAME` next to the rubric, so a hit also
    # needs that file; a fallback copy (other group / flat) never has one → miss.
    diff_path = rubric_path.parent / CACHED_DIFF_NAME
    if (
        kind != "pr"
        and cached
        and not read_from_flat_fallback
        and diff_path.exists()
        and parse_cached_field(cached, "Source") == args.source
    ):
        sha_now = current_diff_sha(args.source, kind, args.base)
        if parse_cached_field(cached, "Diff sha") == sha_now:
            print("cache_hit: true")
            print(f"rubric: {rubric_path}")
            print(f"diff: {diff_path}")
            print(cached)
            return 0

    fields = fetch_context(args.source, kind, args.base)
    section = render_cache(fields)
    write_diff(rubric_path, fields["diff"])
    write_cache(rubric_path, section)
    print("cache_hit: false")
    print(f"rubric: {rubric_path}")
    print(f"diff: {diff_path}")
    print(section)
    return 0


if __name__ == "__main__":
    sys.exit(main())
