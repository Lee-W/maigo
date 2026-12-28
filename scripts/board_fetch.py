"""Gather GitHub data and read the local board snapshot."""

from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from . import board_state, board_sync as sync
from .board_types import Entry, Gathered, RefreshError, _SHORT_REF_RE, _URL_RE, _sha
from .board_render import sanitize_error, split_detail
from .board_checkout import load_local_refs


PR_FIELDS = (
    "title,state,isDraft,mergedAt,closedAt,mergeable,reviewDecision,createdAt,"
    "updatedAt,headRefOid,headRefName,baseRefName,commits,reviews,comments,author,"
    "statusCheckRollup,additions,deletions,body,closingIssuesReferences"
)
ISSUE_FIELDS = (
    "title,state,stateReason,closedAt,assignees,author,comments,createdAt,"
    "updatedAt,labels,closedByPullRequestsReferences"
)

# --- fetch ---------------------------------------------------------------------


# GitHub's review-thread resolution lives in GraphQL, outside `gh pr view`.
_THREAD_QUERY = """query($owner:String!,$repo:String!,$number:Int!,$endCursor:String) {
  repository(owner:$owner,name:$repo) { pullRequest(number:$number) {
    comments(last:100) { nodes { author { __typename login } } }
    reviews(last:100) { nodes { author { __typename login } } }
    reviewThreads(first:100,after:$endCursor) {
      pageInfo { hasNextPage endCursor }
      nodes { id isResolved comments(first:100) {
        commentPage: pageInfo { hasNextPage endCursor }
        nodes { author { __typename login } createdAt url pullRequestReview { id } }
      } }
    }
  } }
}"""
_THREAD_COMMENTS_QUERY = """query($id:ID!,$endCursor:String) {
  node(id:$id) { ... on PullRequestReviewThread {
    comments(first:100,after:$endCursor) {
      pageInfo { hasNextPage endCursor }
      nodes { author { __typename login } createdAt url pullRequestReview { id } }
    }
  } }
}"""
# `gh issue view` reports only logins; the account type needs GraphQL.
_ISSUE_AUTHORS_QUERY = """query($owner:String!,$repo:String!,$number:Int!) {
  repository(owner:$owner,name:$repo) { issue(number:$number) {
    comments(last:100) { nodes { author { __typename login } } }
  } }
}"""


def fetch_review_threads(
    owner: str, repo: str, number: str, actors: list[dict] | None = None
) -> list[dict]:
    """
    Fetch every thread and comment; never classify a partial response as resolved.

    `actors`, when given, collects the nodes that carry an author type.
    """
    pages = json.loads(
        sync.run(
            [
                "gh",
                "api",
                "graphql",
                "--paginate",
                "--slurp",
                "-f",
                f"query={_THREAD_QUERY}",
                "-f",
                f"owner={owner}",
                "-f",
                f"repo={repo}",
                "-F",
                f"number={number}",
            ]
        )
    )
    if not isinstance(pages, list) or not pages:
        raise ValueError("review threads: missing response pages")
    threads = []
    for page in pages:
        if page.get("errors"):
            raise ValueError(f"review threads: {page['errors']}")
        pull_request = page["data"]["repository"]["pullRequest"]
        if actors is not None:
            for key in ("comments", "reviews"):
                actors.extend((pull_request.get(key) or {}).get("nodes") or [])
        connection = pull_request["reviewThreads"]
        for thread in connection["nodes"]:
            if not isinstance(thread["isResolved"], bool):
                raise ValueError("review threads: missing resolution state")
            comments = thread["comments"]
            nodes = list(comments["nodes"])
            if comments["commentPage"]["hasNextPage"]:
                extra = json.loads(
                    sync.run(
                        [
                            "gh",
                            "api",
                            "graphql",
                            "--paginate",
                            "--slurp",
                            "-f",
                            f"query={_THREAD_COMMENTS_QUERY}",
                            "-f",
                            f"id={thread['id']}",
                            "-f",
                            f"endCursor={comments['commentPage']['endCursor']}",
                        ]
                    )
                )
                if not isinstance(extra, list) or not extra:
                    raise ValueError("review comments: missing response pages")
                for comment_page in extra:
                    if comment_page.get("errors"):
                        raise ValueError(f"review comments: {comment_page['errors']}")
                    nodes.extend(comment_page["data"]["node"]["comments"]["nodes"])
            threads.append({**thread, "comments": nodes})
            if actors is not None:
                actors.extend(nodes)
    return threads


def fetch_issue_authors(owner: str, repo: str, number: str) -> list[dict]:
    """Comment authors with their account type; empty when GitHub cannot tell."""
    try:
        response = json.loads(
            sync.run(
                [
                    "gh",
                    "api",
                    "graphql",
                    "-f",
                    f"query={_ISSUE_AUTHORS_QUERY}",
                    "-f",
                    f"owner={owner}",
                    "-f",
                    f"repo={repo}",
                    "-F",
                    f"number={number}",
                ]
            )
        )
        return response["data"]["repository"]["issue"]["comments"]["nodes"]
    except (RuntimeError, OSError, ValueError, KeyError, TypeError):
        return []  # unknown type counts as a person


def mark_bot_authors(items: list[dict], actors: list[dict]) -> None:
    """Copy GitHub's `Bot` type onto the authors `gh ... view` returned by login only."""
    bots: set[str] = set()
    others: set[str] = set()
    for actor in actors:
        author = actor.get("author") or {}
        if login := author.get("login"):
            (bots if board_state.is_bot_activity(actor) else others).add(login)
    for item in items:
        author = item.get("author") or {}
        # A login reported both ways is ambiguous: keep treating it as a person.
        if author.get("login") in bots - others:
            author["__typename"] = "Bot"


def fetch_item(
    url: str,
    type_hint: str | None,
    *,
    you: str = "",
    keep_type: bool = False,
    kind_known: bool = True,
) -> dict:
    """gh metadata for one URL: `{"type","gh_meta","url"}` or `{"error"}`. All via `sync.run`."""
    match = _URL_RE.match(url.strip())
    if not match:
        return {"error": f"not a GitHub issue/PR URL: {url}"}
    owner, repo, number = match["owner"], match["repo"], match["number"]
    base = f"https://github.com/{owner}/{repo}"
    try:
        if keep_type:
            is_pr = type_hint != "🐛"
        elif match["kind"] == "pull":
            is_pr = True
        elif not kind_known:
            probe = sync.run(
                [
                    "gh",
                    "api",
                    f"repos/{owner}/{repo}/issues/{number}",
                    "--jq",
                    ".pull_request != null",
                ]  # fmt: skip
            )
            is_pr = probe.strip() == "true"
        else:
            is_pr = False
        if is_pr:
            canonical = f"{base}/pull/{number}"
            meta = json.loads(
                sync.run(["gh", "pr", "view", canonical, "--json", PR_FIELDS])
            )
            actors: list[dict] = []
            meta["reviewThreads"] = fetch_review_threads(owner, repo, number, actors)
            mark_bot_authors(
                (meta.get("comments") or []) + (meta.get("reviews") or []), actors
            )
            login = ((meta.get("author") or {}).get("login") or "").lower()
            if keep_type:
                item_type = type_hint or "👀"
            else:
                item_type = "🔀" if you and login == you.lower() else "👀"
        else:
            canonical = f"{base}/issues/{number}"
            meta = json.loads(
                sync.run(["gh", "issue", "view", canonical, "--json", ISSUE_FIELDS])
            )
            if comments := meta.get("comments"):
                mark_bot_authors(comments, fetch_issue_authors(owner, repo, number))
            item_type = type_hint if keep_type and type_hint else "🐛"
    except (RuntimeError, OSError) as error:
        return {"error": sanitize_error(str(error))}
    except (ValueError, KeyError, TypeError) as error:
        return {"error": sanitize_error(f"gh 輸出不完整或不是合法 JSON：{error}")}
    return {"type": item_type, "gh_meta": meta, "url": canonical}


# --- gather (reads and gh only) -------------------------------------------------


def normalize_targets(targets: list[str], repo: str) -> list[str]:
    urls: list[str] = []
    for target in targets:
        text = target.strip()
        if sync.ref_key(text):
            urls.append(text.rstrip("/"))
        elif text.isdigit():
            urls.append(f"https://github.com/{repo}/issues/{text}")
        elif _SHORT_REF_RE.match(text):
            m = _SHORT_REF_RE.match(text)
            assert m is not None
            urls.append(
                f"https://github.com/{m['owner']}/{m['repo']}/issues/{m['number']}"
            )
        else:
            raise RefreshError(1, f"--add：無法解析的 target：{target}")
    seen: set = set()
    unique = []
    for url in urls:
        key = sync.ref_key(url)
        if key not in seen:
            seen.add(key)
            unique.append(url)
    return unique


def gather(
    root: Path,
    repo: str,
    you: str,
    *,
    now: datetime,
    add: list[str],
    max_new: int,
    discovery: bool,
    stale_days: int,
    jobs: int,
    has_checkout: bool = True,
) -> Gathered:
    maigo_dir = root / ".maigo"
    board_path = maigo_dir / "board.md"
    try:
        raw = board_path.read_bytes()
    except FileNotFoundError:
        hint = (
            "只找到舊的 review-board.md；舊格式遷移請在 Claude 裡跑 `/maigo:board`"
            if (maigo_dir / "review-board.md").exists()
            else "找不到 board.md；不自動建立，請在 Claude 裡跑 `/maigo:board` 建立，或指定 --maigo-root"
        )
        raise RefreshError(1, hint) from None
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as error:
        raise RefreshError(1, f"board.md 不是合法 UTF-8：{error}") from error
    parsed = sync.parse_board(text, allow_missing_author=True)
    if parsed["legacy"]:
        raise RefreshError(
            1, "board.md 是舊版格式；refresh 不遷移，請在 Claude 裡跑 `/maigo:board`"
        )
    detail_root = (maigo_dir / "i").resolve()
    for line in parsed["lines"]:
        if not (maigo_dir / line["detail"]).resolve().is_relative_to(detail_root):
            raise RefreshError(
                1,
                f"board.md:{line['line_no']}: 細節檔路徑跑出 .maigo/i/：{line['detail']}",
            )
    errors = list(parsed["errors"]) + sync._resolve_lines(parsed, maigo_dir, repo)
    if errors:
        raise RefreshError(
            1,
            "board.md 有無法處理的行，未寫任何檔；請修正或在 Claude 裡跑 `/maigo:board`：\n"
            + "\n".join(errors),
        )

    details: dict[str, bytes | None] = {}
    for line in parsed["lines"]:
        path = maigo_dir / line["detail"]
        try:
            data = path.read_bytes()
        except FileNotFoundError:
            data = None
        details[line["detail"]] = data
    manual_urls = normalize_targets(add, repo)
    exclusions, _ = sync.load_exclusions(sync._state_dir(root) / sync.LEDGER_NAME)

    plan = sync.plan_refresh(
        root,
        repo,
        you,
        now=now,
        max_new=max_new,
        discovery=discovery,
        dry_run=True,
        board_text=text,
        allow_missing_author=True,
    )
    plan_lines = {p["line_no"]: p for p in plan["lines"]}

    entries: list[Entry] = []
    for line in parsed["lines"]:
        plan_line = plan_lines[line["line_no"]]
        entries.append(
            Entry(
                "line",
                line["url"],
                line=line,
                plan_line=plan_line,
                excluded=bool(plan_line["excluded"]),
            )  # fmt: skip
        )
    for entry in entries:  # an excluded row keeps its detail file untouched
        if entry.line is None:
            continue
        data = details.get(entry.line["detail"])
        if entry.excluded or data is None:
            continue
        try:
            split_detail(data.decode("utf-8"))
        except ValueError as error:
            raise RefreshError(1, f"{entry.line['detail']}：{error}") from error

    board_keys = {e.key for e in entries}
    for url in manual_urls:
        if sync.ref_key(url) in board_keys:
            continue  # already on the board: the normal refresh covers it
        entries.append(Entry("manual", url, addition={"source": "manual"}))
        board_keys.add(sync.ref_key(url))
    manual_keys = {sync.ref_key(u) for u in manual_urls}
    for addition in plan["additions"]:
        if sync.ref_key(addition["url"]) in manual_keys:
            continue
        entries.append(Entry("addition", addition["url"], addition=addition))

    def fetch_one(entry: Entry) -> dict:
        if entry.excluded:
            return {}
        if entry.origin == "line":
            assert entry.line is not None
            return fetch_item(entry.url, entry.line["type"], you=you, keep_type=True)
        assert entry.addition is not None
        uncertain = entry.origin == "manual" or (
            entry.addition.get("source") == "artifact"
            and entry.addition.get("artifact_source") == "derived"
        )
        return fetch_item(
            entry.url,
            None if uncertain else entry.addition.get("type_hint"),
            you=you,
            kind_known=not uncertain,
        )

    with ThreadPoolExecutor(max_workers=max(1, jobs)) as pool:
        for entry, result in zip(entries, pool.map(fetch_one, entries)):
            entry.fetch = result
            if "url" in result and entry.origin != "line":
                entry.url = result["url"]
    for entry in entries:  # new rows may land on a stray detail file: read it too
        if entry.origin == "line":
            continue
        rel = board_state.detail_path(entry.url, repo)
        if rel and rel not in details:
            try:
                details[rel] = (maigo_dir / rel).read_bytes()
            except FileNotFoundError:
                details[rel] = None
            stray = details[rel]
            if stray is not None:
                try:
                    split_detail(stray.decode("utf-8"))
                except ValueError as error:
                    raise RefreshError(1, f"{rel}：{error}") from error
    return Gathered(
        root, repo, you, now, stale_days, board_path, _sha(raw), text, plan,
        entries, details, exclusions, manual_urls,
        load_local_refs(root) if has_checkout else None,
    )  # fmt: skip
