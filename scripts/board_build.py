"""Classify gathered entries and plan board mutations."""

from __future__ import annotations

import re
from datetime import datetime, timedelta
from . import board_state, board_sync as sync, pr_update_draft, reply_draft
from .board_types import (
    BranchInfo,
    Built,
    Entry,
    Gathered,
    RefreshError,
    WeightRule,
    _SAME_REPO_DETAIL_RE,
    _URL_RE,
    _sha,
)
from .board_checkout import checkout_marker, previous_checkout, resolve_branch
from .board_config import load_command_for
from .board_render import (
    ACTION_SECTIONS,
    ERROR_NOTE_PREFIX,
    JUDGMENT_HEADING,
    NEW_PRESERVED,
    SECTIONS,
    UNREACHABLE,
    collapse_blank_runs,
    count_learn_pending,
    find_self_notes,
    format_local,
    render_board,
    render_detail_facts,
    scan_related_files,
    split_detail,
    strip_duplicate_verdict_note,
)


# ✅ retention: how long a closed row stays, by whose it is; learning-pending rows are
# exempt until LEARN_PENDING_LIMIT; the section keeps at most DONE_CAP of the rest.
AGE_LIMIT_REVIEW = timedelta(days=3)  # 👀: someone else's PR
AGE_LIMIT_OWN = timedelta(days=7)  # 🔀 / 🐛
LEARN_PENDING_LIMIT = timedelta(days=30)
LEARN_PENDING_WARN = timedelta(days=7)  # list rows expiring within this much
DONE_CAP = 10

_DETAIL_H1_RE = re.compile(r"^# \S+ (?P<status>.+?) — ")


def _epoch(value: str | None) -> float:
    if not value:
        return float("-inf")
    try:
        return board_state._parse_ts(value).timestamp()
    except ValueError:
        return float("-inf")


def compute_boost(row: dict, rules: list[WeightRule]) -> int:
    """Index of the first matching rule; no match sorts after every rule."""
    author = (row.get("author") or "").lower()
    title = row.get("title") or ""
    for index, rule in enumerate(rules):
        if rule.kind == "author":
            if author and author == rule.author:
                return index
        elif rule.pattern is not None and rule.pattern.search(title):
            return index
    return len(rules)


def sort_rows(
    section: str, rows: list[dict], rules: list[WeightRule] | None = None
) -> list[dict]:
    """🎯/👀: approved own PRs first, then rank asc, boost asc, updated_at asc. ⏳/✅: own
    rows (🔀/🐛) before 👀 rows, approved own PRs leading the own rows, then
    updated_at desc (no boost).

    Missing time = oldest. Boost only reorders within one rank; it never moves a row
    across ranks or sections. Being approved is the only key that goes across ranks.
    """

    def tiebreak(row: dict) -> tuple:
        return row.get("key") or ("", "", 0)

    if section in ACTION_SECTIONS:
        active = rules or []
        return sorted(
            rows,
            key=lambda r: (
                not _is_approved(r["type"], r["badges"]),
                r["rank"],
                compute_boost(r, active),
                _epoch(r.get("updated_at")),
                tiebreak(r),
            ),
        )
    return sorted(
        rows,
        key=lambda r: (
            r.get("type") == "👀",
            not _is_approved(r.get("type") or "", r.get("badges") or []),
            -_epoch(r.get("updated_at")),
            tiebreak(r),
        ),
    )


# --- classify and render (no writes) --------------------------------------------


def apply_takeover(g: Gathered, takeover: dict[tuple, str]) -> list[str]:
    """Rewrite PR types in memory from the take-over list; returns warnings.

    Listed 👀 -> 🔀; a 🔀 whose author is not you and that left the list -> 👀.
    """
    warnings: list[str] = []
    live: set = set()
    excluded: set = set()
    unreachable: set = set()
    you = (g.you or "").lower()
    for entry in g.entries:
        key = entry.key
        listed = key is not None and key in takeover
        if entry.excluded:
            if key is not None and listed:
                excluded.add(key)
            continue
        if "gh_meta" not in entry.fetch:
            if key is not None and listed:
                unreachable.add(key)
            continue
        holder = entry.line if entry.line is not None else entry.fetch
        current = holder.get("type")
        if key is not None and listed:
            live.add(key)
            if current == "🐛":
                warnings.append(f"接棒清單的 {takeover[key]} 是 issue，略過")
            elif current == "👀":
                holder["type"] = "🔀"
        elif current == "🔀":
            author = (entry.fetch["gh_meta"].get("author") or {}).get("login") or ""
            if author and you and author.lower() != you:
                holder["type"] = "👀"
    for key, display in takeover.items():
        if key in live:
            continue
        if key in excluded:
            warnings.append(f"接棒清單的 {display} 已被 drop，清單不會讓它回來")
        elif key in unreachable:
            warnings.append(f"接棒清單的 {display} 這輪抓不到 gh 資料，本輪略過")
        else:
            warnings.append(
                f"接棒清單的 {display} 不在板上"
                f"（用 `/maigo:board {display}` 加入；已結案可從清單移除）"
            )
    return warnings


def run_acks(g: Gathered, *, dry_run: bool) -> list[dict]:
    items = []
    for entry in g.entries:
        line, plan_line = entry.line, entry.plan_line
        if (
            line is None
            or plan_line is None
            or entry.excluded
            or line["type"] != "👀"
            or plan_line["checkbox_change"] is None
            or "gh_meta" not in entry.fetch
        ):
            continue
        items.append(
            {
                "url": entry.url,
                "head": entry.fetch["gh_meta"].get("headRefOid") or "",
                "change": plan_line["checkbox_change"],
                "inferred": plan_line["inferred"],
                "reviewed_at": plan_line.get("reviewed_at"),
            }
        )
    if not items:
        return []
    return sync.ack_items(g.root, g.repo, g.you, items, dry_run=dry_run, now=g.now)


def _status_rank(status: str) -> int:
    try:
        return int(board_state._STATUS_META[board_state.BoardStatus(status)].rank)
    except ValueError:
        return int(board_state.Rank.P9)


def _is_approved(item_type: str, badges: list[str]) -> bool:
    """A row is an approved own PR exactly when it is a 🔀 carrying the badge."""
    return item_type == "🔀" and board_state.APPROVED_BADGE in badges


def _section_of(
    item_type: str, rank: int, approved: bool = False, status: str | None = None
) -> str:
    """Section glyph for a (type, rank) pair; same rule as `board_state.section_for`."""
    return board_state.section_for(
        board_state.Rank(rank), board_state.ItemType(item_type), approved, status
    ).value


def _row_from_line(entry: Entry, g: Gathered) -> dict:
    line = entry.line
    assert line is not None
    last_drop = (g.exclusions.get(entry.key) or {}).get("last_drop_at")
    badges = list(line["badges"])
    section = _section_of(
        line["type"],
        _status_rank(line["status"]),
        _is_approved(line["type"], badges),
        line["status"],
    )
    if section == "✅":
        badges = [b for b in badges if b != board_state.APPROVED_BADGE]
    return {
        "origin": entry.origin, "url": entry.url, "key": entry.key,
        "type": line["type"], "status": line["status"], "note": line["note"],
        "author": line["author"], "badges": badges,
        "action": line["action"], "result": line["result"], "size": line["size"],
        "ended": line["ended"] or _ended_label({"updatedAt": last_drop}),
        "branch": line["branch"], "checkout": line["checkout"],
        "detail": line["detail"], "title": line["title"], "checked": line["checked"],
        "section": section,
        "rank": _status_rank(line["status"]),
        "updated_at": last_drop, "mode": "keep", "gh_meta": None,
    }  # fmt: skip


def _is_error_note(note: str | None) -> bool:
    return bool(note and note.startswith(ERROR_NOTE_PREFIX))


def _prior_status(entry: Entry, g: Gathered) -> str | None:
    """Last good status. A row stuck at 抓不到 gets it back from the detail file's H1
    (a failed fetch never rewrites that file); unparseable -> None."""
    line = entry.line
    if line is None:
        return None
    if line["status"] != UNREACHABLE:
        return line["status"]
    data = g.details.get(line["detail"])
    if data is None:
        return None
    match = _DETAIL_H1_RE.match(data.decode("utf-8").split("\n", 1)[0])
    status = match["status"] if match else None
    if status in (None, UNREACHABLE):
        return None
    try:
        board_state.BoardStatus(status)
    except ValueError:
        return None
    return status


def _unreachable_row(entry: Entry, g: Gathered) -> dict:
    note = f"{ERROR_NOTE_PREFIX}{entry.fetch['error']}）"
    if entry.line is not None:
        row = _row_from_line(entry, g)
        if row["note"] and not _is_error_note(row["note"]):
            note = row["note"]  # keep the hand-written / command-written note
        row.update(
            error=entry.fetch["error"], status=UNREACHABLE, note=note, action=None,
            result=None,
            section=_section_of(row["type"], 0, _is_approved(row["type"], row["badges"])),
            rank=0,
            updated_at=None, mode="keep",
        )  # fmt: skip
        return row
    detail = board_state.detail_path(entry.url, g.repo) or ""
    hint = (entry.addition or {}).get("type_hint")
    kind_issue = "/issues/" in entry.url
    item_type = hint or ("🐛" if kind_issue else "👀")
    return {
        "origin": entry.origin, "url": entry.url, "key": entry.key,
        "type": item_type, "status": UNREACHABLE,
        "note": note, "author": "", "badges": [], "detail": detail,
        "action": None, "result": None, "size": None, "ended": None,
        "branch": None, "checkout": None,
        "title": sync._short_ref(entry.url), "checked": False,
        "section": _section_of(item_type, 0),
        "rank": 0, "updated_at": None, "mode": "new-unreachable", "gh_meta": None,
        "error": entry.fetch["error"],
    }  # fmt: skip


def _ended_label(meta: dict) -> str | None:
    """`MM-DD` (local time) of when a closed item ended; None when unknown."""
    ended = meta.get("mergedAt") or meta.get("closedAt") or meta.get("updatedAt")
    if not ended:
        return None
    try:
        return board_state._parse_ts(ended).astimezone().strftime("%m-%d")
    except ValueError:
        return None


def _branch_info(
    g: Gathered, item_type: str, detail: str, meta: dict
) -> BranchInfo | None:
    old = g.details.get(detail)
    previous: tuple[str | None, str | None] = (None, None)
    if old is not None:
        facts = old.decode("utf-8").split(f"\n{JUDGMENT_HEADING}", 1)[0]
        previous = previous_checkout(facts)
    return resolve_branch(
        meta.get("headRefName"),
        meta.get("baseRefName"),
        own=item_type == "🔀",
        same_repo=bool(_SAME_REPO_DETAIL_RE.match(detail)),
        refs=g.local_refs,
        previous=previous,
    )


def _ended_at(row: dict) -> str | None:
    meta = row.get("gh_meta")
    if meta is None:
        return row.get("updated_at")  # excluded: ledger last_drop_at
    return meta.get("mergedAt") or meta.get("closedAt") or meta.get("updatedAt")


def _plan_reply_drafts(
    g: Gathered, rows: list[dict]
) -> tuple[list[dict], list[dict], list[dict]]:
    """Writes, removals and skips for the `pr/<id>/reply-draft.md` of each own PR."""
    writes: list[dict] = []
    removals: list[dict] = []
    skips: list[dict] = []
    for row in rows:
        if row["type"] != "🔀" or row["mode"] in ("keep", "new-unreachable"):
            continue
        threads = (row.get("gh_meta") or {}).get("reviewThreads")
        match = _URL_RE.match(row["url"])
        ident = board_state.github_ref(row["url"], g.repo)
        if not isinstance(threads, list) or not match or not ident:
            continue
        rel = f"pr/{ident}/reply-draft.md"
        path = g.root / ".maigo" / rel
        unusable = {"path": rel, "label": None}
        if not path.exists() and not path.is_symlink():
            continue
        # `.maigo` itself may be a symlink to the state dir; nothing below it may be.
        if path.resolve() != (g.root / ".maigo").resolve() / rel:
            skips.append({**unusable, "reason": "是 symlink，或在 symlink 目錄裡"})
            continue
        try:
            old = path.read_bytes()
            text = old.decode("utf-8")
        except (OSError, UnicodeDecodeError) as error:
            skips.append({**unusable, "reason": f"讀不到：{error}"})
            continue
        result = reply_draft.prune(
            text, match["owner"], match["repo"], match["number"], threads, g.you
        )
        if result.skipped:
            skips.append({**unusable, "reason": result.skipped})
        skips += [
            {"path": rel, "label": k.label, "reason": k.reason} for k in result.kept
        ]
        if result.text == text:
            continue
        writes.append(
            {"path": rel, "create": False, "text": result.text, "old_hash": _sha(old)}
        )
        removals.append(
            {
                "url": row["url"],
                "path": rel,
                "labels": [s.label for s in result.removed],
                "rows": result.removed_rows,
            }
        )
    return writes, removals, skips


def _plan_pr_update_drafts(
    g: Gathered, rows: list[dict]
) -> tuple[list[dict], list[dict]]:
    """Deletes and skips for the `pr/<id>/pr-update-draft.md` of each own PR."""
    deletes: list[dict] = []
    skips: list[dict] = []
    for row in rows:
        if row["type"] != "🔀" or row["mode"] in ("keep", "new-unreachable"):
            continue
        meta = row.get("gh_meta")
        match = _URL_RE.match(row["url"])
        ident = board_state.github_ref(row["url"], g.repo)
        if not meta or not match or not ident:
            continue
        rel = f"pr/{ident}/pr-update-draft.md"
        path = g.root / ".maigo" / rel
        skipped = {"path": rel, "state": "unreadable"}
        if not path.exists() and not path.is_symlink():
            continue
        # `.maigo` itself may be a symlink to the state dir; nothing below it may be.
        if path.resolve() != (g.root / ".maigo").resolve() / rel:
            skips.append({**skipped, "reason": "是 symlink，或在 symlink 目錄裡"})
            continue
        try:
            old = path.read_bytes()
            text = old.decode("utf-8")
        except (OSError, UnicodeDecodeError) as error:
            skips.append({**skipped, "reason": f"讀不到：{error}"})
            continue
        verdict = pr_update_draft.judge(
            text,
            ref=(match["owner"], match["repo"], match["number"]),
            title=meta.get("title"),
            body=meta.get("body"),
        )
        if verdict.state == "applied":
            deletes.append({"url": row["url"], "path": rel, "hash": _sha(old)})
        else:
            skips.append(
                {"path": rel, "state": verdict.state, "reason": verdict.reason}
            )
    return deletes, skips


def build(
    g: Gathered,
    ack_results: list[dict],
    rules: list[WeightRule] | None = None,
    load_templates: dict[str, str] | None = None,
) -> Built:
    overrides = {
        r["url"]: r["simulated_review"] for r in ack_results if "simulated_review" in r
    }
    classify_entries = [e for e in g.entries if not e.excluded and "gh_meta" in e.fetch]
    items = []
    for entry in classify_entries:
        line = entry.line
        items.append(
            {
                "type": line["type"] if line else entry.fetch["type"],
                "gh_meta": entry.fetch["gh_meta"],
                "prior_status": _prior_status(entry, g) if line else None,
                "url": entry.url,
                "checked": line["checked"] if line else False,
                "checkbox_change": entry.plan_line["checkbox_change"]
                if entry.plan_line
                else None,
                "prior_badges": list(line["badges"]) if line else [],
                "title": line["title"] if line else "",
                "author": line["author"] if line else "",
                "prior_checked": entry.plan_line["snapshot_checked"]
                if entry.plan_line
                else False,
                "prior_others_activity_at": entry.plan_line["others_activity_at"]
                if entry.plan_line
                else None,
                "snapshot_written_at": g.plan.get("snapshot_written_at"),
            }
        )
    try:
        evaluated = board_state.evaluate_items(
            items,
            you=g.you,
            repo=g.repo,
            maigo_root=str(g.root),
            now=g.now,
            stale_days=g.stale_days,
            review_overrides=overrides,
        )
    except (ValueError, OSError) as error:
        raise RefreshError(1, f"分類失敗：{error}") from error
    by_entry = {id(e): r for e, r in zip(classify_entries, evaluated)}
    item_type_of = {id(e): i["type"] for e, i in zip(classify_entries, items)}

    # A checkbox change whose ack failed (locked/error) keeps the user's `[x]` so the
    # next round sees the change again instead of auto-unchecking it.
    unprocessed = {r["url"] for r in ack_results if r["result"] in ("locked", "error")}
    rows: list[dict] = []
    closed_drops: list[dict] = []
    branch_warnings: list[str] = []
    for entry in g.entries:
        if entry.excluded:
            rows.append(_row_from_line(entry, g))
            continue
        if "error" in entry.fetch:
            rows.append(_unreachable_row(entry, g))
            continue
        r = by_entry[id(entry)]
        line = entry.line
        if (
            entry.origin == "addition"
            and (entry.addition or {}).get("source") == "artifact"
            and r["status"] in ("merged", "closed")
        ):
            closed_drops.append({"url": entry.url, "event": "drop", "reason": "closed"})
            continue
        prior = set(line["badges"]) if line else set()
        badges = {b for b in "🧠🔖" if b in prior}
        if r.get("learn_pending") or (r.get("reset_checkbox") and "🧠" not in prior):
            badges.add("🔖")
        # derived from this round's gh data only, never carried over from the old line
        if board_state.APPROVED_BADGE in r["badges"]:
            badges.add(board_state.APPROVED_BADGE)
        if "💤" in r["badges"]:
            badges.add("💤")
        note = line["note"] if line else None
        if line and _is_error_note(note):
            note = None
        result = r["result"] if r["shows_result"] else None
        report_verdict = (result or "").removeprefix(board_state.RESULT_LAST_PREFIX)
        if r["shows_result"] and report_verdict in board_state.RESULT_VERDICTS:
            note = strip_duplicate_verdict_note(note, report_verdict)
        item_type = item_type_of[id(entry)]
        detail = line["detail"] if line else r["detail_path"]
        meta = entry.fetch["gh_meta"]
        info = None
        if item_type != "🐛" and r["section"] != "✅":
            info = _branch_info(g, item_type, detail, meta)
            head_ref = meta.get("headRefName")
            if (
                item_type == "🔀"
                and head_ref
                and not board_state.displayable_branch(head_ref)
            ):
                n = _URL_RE.match(entry.url)
                branch_warnings.append(
                    f"#{n['number'] if n else '?'} 的 branch 名含空白、反引號或不可列印字元，未顯示"
                )
        rows.append(
            {
                "origin": entry.origin, "url": entry.url, "key": entry.key,
                "type": item_type,
                "status": r["status"], "note": note, "author": r["author"],
                "badges": sorted(badges), "detail": detail,
                "branch": info.name if info else None,
                "checkout": checkout_marker(info) if info else None,
                "branch_info": info,
                "title": r["title"],
                "action": None if r["shows_result"] else r["short_action"],
                "result": result, "size": r["size"],
                "ended": _ended_label(entry.fetch["gh_meta"]),
                "checked": line["checked"]
                if line and entry.url in unprocessed
                else bool(r["checked"]),
                "section": r["section"], "rank": r["rank"],
                "updated_at": entry.fetch["gh_meta"].get("updatedAt"),
                "others_activity_at": r.get("others_activity_at"),
                "mode": "write", "gh_meta": entry.fetch["gh_meta"], "r": r,
            }
        )  # fmt: skip

    aged: list[dict] = []
    capped: list[dict] = []
    learn_expiring: list[dict] = []
    candidates: list[tuple[datetime, dict]] = []  # ✅ rows subject to the cap
    kept: list[dict] = []
    for row in rows:
        if row["section"] == "✅" and row["origin"] != "manual":
            ended = _ended_at(row)
            if ended:
                ended_at = board_state._parse_ts(ended)
                age = g.now - ended_at
                learn_pending = (row["checked"] or "🔖" in row["badges"]) and (
                    "🧠" not in row["badges"]
                )
                if learn_pending and age <= LEARN_PENDING_LIMIT:
                    left = LEARN_PENDING_LIMIT - age
                    if left <= LEARN_PENDING_WARN:
                        learn_expiring.append(
                            {"url": row["url"], "title": row["title"],
                             "days_left": left.days}
                        )  # fmt: skip
                    kept.append(row)  # exempt from both the age limit and the cap
                    continue
                limit = AGE_LIMIT_REVIEW if row["type"] == "👀" else AGE_LIMIT_OWN
                if age > limit:
                    aged.append(row)
                    continue
                candidates.append((ended_at, row))
                continue
        kept.append(row)
    candidates.sort(key=lambda c: (-c[0].timestamp(), c[1].get("key") or ("", "", 0)))
    kept.extend(row for _, row in candidates[:DONE_CAP])
    for _, row in candidates[DONE_CAP:]:
        aged.append(row)
        capped.append(row)

    rows_by_section = {
        s: sort_rows(s, [r for r in kept if r["section"] == s], rules) for s in SECTIONS
    }
    all_rows = [r for s in SECTIONS for r in rows_by_section[s]]
    text = render_board(
        repo=g.repo,
        refreshed_at_local=format_local(g.now),
        rows_by_section=rows_by_section,
        learn_pending_count=count_learn_pending(all_rows),
    )

    # Planned before the detail files so they never link to a draft about to go.
    update_deletes, update_skips = _plan_pr_update_drafts(g, all_rows)
    going = {d["path"] for d in update_deletes}

    load_warnings: list[str] = []
    detail_writes: list[dict] = []
    maigo_dir = g.root / ".maigo"
    for row in all_rows:
        if row["mode"] == "keep":
            continue
        rel = row["detail"]
        old = g.details.get(rel)
        ident = board_state.github_ref(row["url"], g.repo)
        related = scan_related_files(maigo_dir, ident) if ident else []
        related = [rel_file for rel_file in related if rel_file not in going]
        if row["mode"] == "new-unreachable":
            facts = render_detail_facts(
                type=row["type"], status=UNREACHABLE, title=row["title"],
                url=row["url"], additions=None, deletions=None, author=None,
                next_action=None, number=None, last_reviewed_at=None,
                review_time_source=None, acknowledged_at=None,
                related_files=related,
            )  # fmt: skip
        else:
            r, meta = row["r"], row["gh_meta"]
            match = _URL_RE.match(row["url"])
            facts = render_detail_facts(
                type=row["type"], status=row["status"], title=row["title"],
                url=row["url"], additions=meta.get("additions"),
                deletions=meta.get("deletions"), author=row["author"],
                next_action=r["next_action"],
                number=int(match["number"]) if match else None,
                last_reviewed_at=r["last_reviewed_at"],
                review_time_source=r["review_time_source"],
                acknowledged_at=r["acknowledged_at"],
                load_command=load_command_for(
                    row, load_templates or {}, load_warnings
                ),
                review_threads=meta.get("reviewThreads"),
                result=row.get("result") if row["type"] == "👀" else None,
                related_files=related,
                branch=row.get("branch_info"),
                pr_body=meta.get("body"),
                closing_issues=meta.get("closingIssuesReferences"),
                self_notes=(
                    find_self_notes(maigo_dir, ident, meta.get("headRefName"))
                    if row["type"] == "🔀"
                    else None
                ),
            )  # fmt: skip
        if old is None:
            preserved = NEW_PRESERVED
        else:
            try:
                _, preserved = split_detail(old.decode("utf-8"))
                preserved = collapse_blank_runs(preserved)
            except ValueError as error:
                raise RefreshError(1, f"{rel}：{error}") from error
        new_text = facts + preserved
        if old is not None and new_text.encode("utf-8") == old:
            continue
        detail_writes.append(
            {
                "path": rel, "create": old is None, "text": new_text,
                "old_hash": _sha(old) if old is not None else None,
            }
        )  # fmt: skip

    detail_deletes = []
    for row in aged:
        old = g.details.get(row["detail"])
        if old is not None:
            detail_deletes.append({"path": row["detail"], "hash": _sha(old)})

    at = g.now.isoformat()
    events: list[dict] = []
    for entry in g.plan["removed"]:
        events.append(
            {"url": entry["url"], "event": "drop", "reason": "dd", "at": entry["at"]}
        )
    for entry in g.plan["revived"]:
        events.append(
            {
                "url": entry["url"],
                "event": "revive",
                "reason": "re-requested",
                "at": entry["at"],
            }
        )
    just_dropped = {sync.ref_key(e["url"]) for e in g.plan["removed"]}
    manual_revive = [
        u
        for u in g.manual_urls
        if (g.exclusions.get(sync.ref_key(u)) or {}).get("excluded")
        or sync.ref_key(u) in just_dropped
    ]
    for row in aged:
        events.append({"url": row["url"], "event": "drop", "reason": "aged", "at": at})
    for drop in closed_drops:
        events.append({**drop, "at": at})

    warnings: list[str] = load_warnings + branch_warnings
    final_by_url = {r["url"]: r for r in all_rows}
    for result in ack_results:
        final = final_by_url.get(result["url"])
        if (
            result["result"] in ("no_report", "head_changed")
            and final
            and final.get("r", {}).get("needs_review")
        ):
            n = _URL_RE.match(final["url"])
            num = n["number"] if n else "?"
            warnings.append(
                f"#{num} 沒有本版 report／head 已變，未標記已看完；請先 /maigo:review {num}"
            )
        elif result["result"] == "report_changed":
            warnings.append(
                f"ack {result['url']}：報告已換版或尚未登記顯示版本，未標記已看完；請讀取本版後重新勾選"
            )
        elif result["result"] in ("locked", "error"):
            warnings.append(
                f"ack {result['url']}：{result['result']}（{result.get('message', '')}）"
            )
    # A checkbox change we could not process (fetch failed, ack locked/error) must
    # stay "changed" for the next round: snapshot the old state, not the new one.
    snapshot_overrides: dict[str, bool | None] = {}
    for entry in g.entries:
        plan_line = entry.plan_line
        if entry.line is None or plan_line is None or entry.excluded:
            continue
        change = plan_line["checkbox_change"]
        failed = "error" in entry.fetch
        if change is None or not (failed or entry.url in unprocessed):
            continue
        snapshot_overrides[entry.url] = (
            None if plan_line["inferred"] else change == "unchecked"
        )
        if failed:
            n = _URL_RE.match(entry.url)
            warnings.append(
                f"#{n['number'] if n else '?'} 的勾選變更還沒處理（抓不到），下次刷新會再處理"
            )
    for row in all_rows:
        if (row.get("r") or {}).get("reset_checkbox"):
            n = _URL_RE.match(row["url"])
            warnings.append(
                f"#{n['number'] if n else '?'} 有新 comment，已取消舊的勾選"
                + ("" if "🧠" in row["badges"] else "（補 🔖 待盤點）")
            )
    for row in all_rows:
        if row["status"] == UNREACHABLE and row["mode"] != "write":
            n = _URL_RE.match(row["url"])
            warnings.append(
                f"#{n['number'] if n else '?'} 抓不到：{row['error']}"
                if row.get("error")
                else f"#{n['number'] if n else '?'} 抓不到"
            )
    for row in all_rows:
        if not row.get("author"):
            n = _URL_RE.match(row["url"])
            warnings.append(f"#{n['number'] if n else '?'} {sync.AUTHOR_PENDING}")
    pending = []
    for row in all_rows:
        verdict = row.get("r")
        if verdict and verdict["needs_review"]:
            pending.append(
                {
                    "url": row["url"], "title": row["title"], "author": row["author"],
                    "status": row["status"], "last_reviewed_at": verdict["last_reviewed_at"],
                }
            )  # fmt: skip
    draft_writes, draft_removals, draft_skips = _plan_reply_drafts(g, all_rows)
    return Built(
        text, rows_by_section, detail_writes, detail_deletes, events, manual_revive,
        ack_results, warnings, pending, count_learn_pending(all_rows),
        [{"url": r["url"], "detail": r["detail"]} for r in aged], closed_drops,
        snapshot_overrides,
        [{"url": r["url"], "detail": r["detail"]} for r in capped], learn_expiring,
        draft_writes, draft_removals, draft_skips, update_deletes, update_skips,
    )  # fmt: skip
