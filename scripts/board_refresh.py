#!/usr/bin/env python3
"""
`board_sync.py refresh`：零 token 的 Work Board 完整刷新（取代 `/maigo:board` 手動流程的
抓料、分類、渲染與寫回）。stdlib-only，由 `board_sync.main()` 以 function-level import 轉交。

- 不帶 `--apply` ＝預覽：整套流程照算（含 gh 抓料），但一個檔都不寫、不建 `_internal/`、
  不 append ledger、不寫 snapshot、**不 ack**（ack 只模擬）。輸出 board.md 的 unified diff。
- `--apply`：取得該 repo 狀態目錄 `_internal/board/` 下的刷新鎖後，依序 CAS 預檢 #1 → ack → 渲染 → CAS 預檢 #2 →
  備份 → 寫細節檔 → 寫自己 PR 的回覆草稿（移除 thread 已 resolved 且最後一則留言是你的那些節）→ 寫 board.md →
  刪老化細節檔 → 刪自己 PR 的描述更新草稿（title／body 已照草稿改完才刪）→ append ledger → 寫 snapshot。CAS 不一致（別人動過檔）→ exit 2，除了 ack 已寫的
  review.md 標記外不寫任何檔；寫細節檔／草稿／board 失敗 → 從備份還原、exit 3（`write_failed`）；
  board 已寫成功後 ledger／snapshot 失敗 → exit 3 但不還原（`post_write_failed`，重跑安全）。步驟與失敗語義見 `skills/work-board/SKILL.md` §3(b)。

渲染器（`render_line` / `render_board` / `render_detail_facts` / `split_detail`）是
`skills/work-board/references/format-spec.md` §1 / §1a 文法的程式鏡像，由 `tests/test_board_refresh.py`
的 round-trip 守著。外部指令一律走 `board_sync.run`（以 module attribute 存取，
測試只要 monkeypatch 那一個 seam）。

cwd 或 `--maigo-root` 在集中狀態目錄 `<state>/<owner>/<repo>`（或其子目錄）時，以系統暫存目錄合成
root（內含指向該目錄的 `.maigo` symlink），結束即清；不在狀態目錄或 checkout 留任何東西。

exit code：0 成功（含無變動）／預覽；1 前置條件拒絕；2 CAS 衝突或另一輪刷新持鎖；3 寫入階段失敗。
"""

from __future__ import annotations

import argparse
import contextlib
import difflib
import json
import os
import sys
import tempfile
from collections.abc import Iterator
from datetime import datetime, timezone
from pathlib import Path

# Support the standalone CLI and board_sync.py refresh from any cwd.
if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts import board_state, maigo_state, board_sync as sync
from scripts.board_types import Built, CAS_MESSAGE, Gathered, RefreshError, _URL_RE
from scripts.board_config import (
    LOAD_FILENAME as LOAD_FILENAME,
    load_load_templates,
    load_takeover,
    load_weights,
    parse_load_templates as parse_load_templates,
    parse_takeover as parse_takeover,
    parse_weights as parse_weights,
)
from scripts.board_render import (
    ACTION_SECTIONS,
    JUDGMENT_HEADING as JUDGMENT_HEADING,
    LINE_BUDGET as LINE_BUDGET,
    NEW_PRESERVED as NEW_PRESERVED,
    SECTIONS,
    SelfNotes as SelfNotes,
    author_token,
    collapse_blank_runs as collapse_blank_runs,
    count_learn_pending as count_learn_pending,
    extract_why_what as extract_why_what,
    find_self_notes as find_self_notes,
    format_closing_issues as format_closing_issues,
    is_listable_name as is_listable_name,
    render_board as render_board,
    render_detail_facts as render_detail_facts,
    render_line as render_line,
    render_row,
    scan_related_files as scan_related_files,
    sort_related_files as sort_related_files,
    split_detail as split_detail,
    strip_duplicate_verdict_note as strip_duplicate_verdict_note,
)
from scripts.board_fetch import (
    PR_FIELDS as PR_FIELDS,
    fetch_item as fetch_item,
    fetch_review_threads as fetch_review_threads,
    gather,
)
from scripts.board_build import (
    DONE_CAP,
    apply_takeover,
    build,
    run_acks,
    sort_rows as sort_rows,
)
from scripts.board_write import (
    BACKUP_KEEP as BACKUP_KEEP,
    LOCK_OWNER_NAME as LOCK_OWNER_NAME,
    _apply_refresh,
    _prune_backups as _prune_backups,
    _read_hash,
    apply_refresh as apply_refresh,
    refresh_lock,
)


# --- driver ---------------------------------------------------------------------


def _now() -> datetime:
    return datetime.now(timezone.utc)


def run_refresh(
    root: Path,
    repo: str,
    you: str,
    *,
    apply: bool,
    add: list[str],
    max_new: int = sync.MAX_NEW_DEFAULT,
    discovery: bool = True,
    stale_days: int = board_state.STALE_DAYS_DEFAULT,
    jobs: int = 8,
    weights_file: Path | None = None,
    now: datetime | None = None,
    has_checkout: bool = True,
) -> dict:
    now = now or _now()
    rules = load_weights(root, weights_file)  # bad lines reject before any gh call
    load_templates = load_load_templates(root)
    takeover = load_takeover(root, repo)  # bad lines reject before any gh call
    g = gather(
        root, repo, you, now=now, add=add, max_new=max_new, discovery=discovery,
        stale_days=stale_days, jobs=jobs, has_checkout=has_checkout,
    )  # fmt: skip
    takeover_warnings = apply_takeover(g, takeover)  # before run_acks: no ack for 🔀
    with refresh_lock(root) if apply else contextlib.nullcontext():
        if (
            apply and _read_hash(g.board_path) != g.board_hash
        ):  # CAS #1: before any side effect
            raise RefreshError(2, CAS_MESSAGE.format(what="board.md"))
        ack_results = run_acks(g, dry_run=not apply)
        built = build(g, ack_results, rules, load_templates)
        summary = summarize(g, built)
        summary["warnings"] += takeover_warnings
        summary["applied"] = apply
        if not apply:
            diff = difflib.unified_diff(
                g.board_text.splitlines(keepends=True),
                built.board_text.splitlines(keepends=True),
                "board.md (current)",
                "board.md (refreshed)",
            )
            summary["diff"] = "".join(diff)
            return summary
        outcome = _apply_refresh(g, built)
        summary["backup"] = outcome["backup"]
        summary["reply_draft_backup"] = outcome["draft_backup"]
        summary["pr_update_draft_removals"] = outcome["pr_update_draft_removals"]
        summary["pr_update_draft_backup"] = outcome["pr_update_draft_backup"]
        summary["warnings"] += outcome["warnings"]
        return summary


def _draft_warning(skip: dict) -> str:
    what = f"保留 {skip['label']}" if skip["label"] else "整份未動"
    return f"回覆草稿 {skip['path']} {what}：{skip['reason']}"


def summarize(g: Gathered, built: Built) -> dict:
    sections = built.rows_by_section
    top = {
        section: [
            render_row(row, i, section)
            for i, row in enumerate(sections[section][:5], start=1)
        ]
        for section in ACTION_SECTIONS
    }
    return {
        "exit_reason": "ok",
        "board_path": str(g.board_path),
        "counts": {s: len(sections[s]) for s in SECTIONS},
        "learn_pending": built.learn_pending,
        "pending_reviews": built.pending_reviews,
        "top": top["🎯"],
        "top_review": top["👀"],
        "warnings": built.warnings
        + [_draft_warning(s) for s in built.draft_skips]
        + [
            f"PR 描述草稿 {s['path']} 保留：{s['reason']}"
            for s in built.update_draft_skips
            if s["state"] == "unreadable"
        ],
        "reply_draft_removals": built.draft_removals,
        "reply_draft_skips": built.draft_skips,
        "reply_draft_backup": None,
        # planned here; `--apply` replaces it with what was actually deleted
        "pr_update_draft_removals": [
            {"url": d["url"], "path": d["path"]} for d in built.update_draft_deletes
        ],
        "pr_update_draft_skips": built.update_draft_skips,
        "pr_update_draft_backup": None,
        "ack_results": [
            {k: v for k, v in r.items() if k != "simulated_review"}
            for r in built.ack_results
        ],
        "errors": g.plan["errors"],
        "removed": g.plan["removed"],
        "revived": g.plan["revived"],
        "overflow": g.plan["overflow"],
        "unattributed": g.plan["unattributed"],
        "pending_orphans": g.plan["pending_orphans"],
        "excluded_detail_files": g.plan["excluded_detail_files"],
        "detail_writes": [
            {"path": w["path"], "create": w["create"]} for w in built.detail_writes
        ],
        "detail_deletes": [d["path"] for d in built.detail_deletes],
        "ledger_events": built.ledger_events
        + [
            {"url": u, "event": "revive", "reason": "manual"}
            for u in built.manual_revive_urls
        ],
        "aged": built.aged,
        "capped": built.capped,
        "learn_expiring": built.learn_expiring,
        "closed_drops": [d["url"] for d in built.closed_drops],
        "backup": None,
    }


def format_summary(summary: dict) -> str:
    out: list[str] = []
    if summary["applied"]:
        out.append(f"已寫回 {summary['board_path']}")
    else:
        out.append("預覽（未寫任何檔；加 --apply 才會寫回）")
    pending = summary["pending_reviews"]
    if pending:
        out.append(f"\n👀 現在要看的 PR（{len(pending)}）")
        for p in pending:
            who = f" @{p['author']}" if p["author"] else ""
            when = p["last_reviewed_at"] or "尚未 review"
            out.append(f"- {p['title']}{who} ｜ {p['status']} ｜ 最後 review：{when}")
    else:
        out.append("\n目前沒有待看的 PR。")
    out.append("\n🎯 我的下一件（前 5 行）")
    out.extend(summary["top"] or ["（空）"])
    out.append("\n👀 待我 review（前 5 行）")
    out.extend(summary["top_review"] or ["（空）"])
    c = summary["counts"]
    out.append(
        f"\n🎯 {c['🎯']} ｜ 👀 {c['👀']} ｜ ⏳ {c['⏳']} ｜ ✅ {c['✅']}"
        f" ｜ {summary['board_path']}"
    )
    if summary["overflow"]:
        out.append(f"\noverflow（{len(summary['overflow'])}，下次刷新接著補）")
        for o in summary["overflow"]:
            out.append(
                f"- {o.get('title', o['url'])} {author_token(o.get('author'))} {o['url']}"
            )
    if summary["unattributed"]:
        out.append(f"\nunattributed（{len(summary['unattributed'])}）")
        for u in summary["unattributed"]:
            out.append(f"- [{u['category']}] {u['path']}")
    for warning in summary["warnings"]:
        out.append(f"⚠️ {warning}")
    for error in summary["errors"]:
        out.append(f"⚠️ {error}")
    if summary["pending_orphans"]:
        out.append(
            f"\npending_orphans（寬限期內，本輪未判）：{len(summary['pending_orphans'])}"
        )
    if summary["removed"]:
        out.append(
            f"\nremoved（判為 dd）：{', '.join(r['url'] for r in summary['removed'])}"
        )
    if summary["excluded_detail_files"]:
        out.append("\nexcluded_detail_files（等你確認是否刪除）")
        for f in summary["excluded_detail_files"]:
            out.append(f"- {f['path']}")
    if summary["detail_writes"] or summary["detail_deletes"]:
        out.append(
            f"\n細節檔：新增/更新 {len(summary['detail_writes'])}、刪除 {len(summary['detail_deletes'])}"
        )
    removals = summary["reply_draft_removals"]
    if removals:
        verb = "已移除" if summary["applied"] else "預定移除"
        out.append(f"\n回覆草稿{verb}已 resolved 的節（{len(removals)} 顆 PR）")
        for r in removals:
            rows = f"（對照表 {r['rows']} 列）" if r["rows"] else ""
            out.append(f"- {r['path']}：{'、'.join(r['labels'])}{rows}")
        if summary["reply_draft_backup"]:
            out.append(f"草稿備份：{summary['reply_draft_backup']}")
    updates = summary["pr_update_draft_removals"]
    if updates:
        verb = "已移除" if summary["applied"] else "預定移除"
        out.append(f"\n{verb}照做完的 PR 描述草稿（{len(updates)}）")
        out.extend(f"- {r['path']}" for r in updates)
        if summary["pr_update_draft_backup"]:
            out.append(f"草稿備份：{summary['pr_update_draft_backup']}")
    if not summary["applied"]:
        out.append(f"\n預定 ledger 事件：{len(summary['ledger_events'])} 筆")
        out.append("\n" + (summary.get("diff") or "（board.md 無變動）"))
    elif summary.get("backup"):
        out.append(f"\n備份：{summary['backup']}")
    if summary["capped"]:
        out.append(
            f"\n✅ 超過 {DONE_CAP} 行上限，本輪清掉 {len(summary['capped'])} 行（最舊的先走）"
        )
    if summary["learn_expiring"]:
        out.append(f"\n🧠 學習盤點將到期（{len(summary['learn_expiring'])}）")
        for e in summary["learn_expiring"]:
            n = _URL_RE.match(e["url"])
            ref = f"#{n['number']}" if n else e["url"]
            out.append(
                f"- {ref} {e['title']} ｜ 剩 {e['days_left']} 天（過期後照一般老化清掉）"
            )
    if summary["learn_pending"]:
        out.append(
            f"\n🧠 有 {summary['learn_pending']} 項你勾了還沒盤點 → /maigo:board --learn"
        )
    return "\n".join(out)


# --- CLI defaults ---------------------------------------------------------------


def state_board_dir(path: Path) -> Path | None:
    """`<state>/<owner>/<repo>` containing a board.md when *path* is that dir or below it."""
    state = Path(os.path.realpath(maigo_state.get_state_root()))
    resolved = Path(os.path.realpath(path))
    if not resolved.is_relative_to(state):
        return None
    parts = resolved.relative_to(state).parts
    if len(parts) < 2:
        return None
    owner, repo = parts[0], parts[1]
    if owner == maigo_state.BACKUP_DIRNAME:
        return None
    if not (
        maigo_state._is_valid_segment(owner) and maigo_state._is_valid_segment(repo)
    ):
        return None
    candidate = state / owner / repo
    return candidate if (candidate / "board.md").is_file() else None


@contextlib.contextmanager
def _synthetic_root(board_dir: Path) -> Iterator[Path]:
    """A temp root whose `.maigo` points at *board_dir*; only the symlink is removed."""
    tmp = Path(tempfile.mkdtemp(prefix="maigo-board-root-"))
    try:
        (tmp / ".maigo").symlink_to(board_dir, target_is_directory=True)
        yield tmp
    finally:
        try:
            link = tmp / ".maigo"
            if link.is_symlink():
                link.unlink()
            tmp.rmdir()
        except OSError as error:
            print(f"warning: 無法移除暫存目錄 {tmp}：{error}", file=sys.stderr)


def _unalias(obj, alias: str, real: str):
    if isinstance(obj, str):
        return obj.replace(alias, real)
    if isinstance(obj, dict):
        return {key: _unalias(value, alias, real) for key, value in obj.items()}
    if isinstance(obj, list):
        return [_unalias(value, alias, real) for value in obj]
    return obj


def find_maigo_root(cwd: Path) -> Path:
    try:
        out = sync.run(["git", "-C", str(cwd), "worktree", "list", "--porcelain"])
    except (RuntimeError, OSError) as error:
        raise RefreshError(
            1, f"不在 git repo 裡，請指定 --maigo-root（{error}）"
        ) from error
    found = []
    seen_boards = set()
    for line in out.splitlines():
        if line.startswith("worktree "):
            path = Path(line[len("worktree ") :])
            board = path / ".maigo" / "board.md"
            if board.exists() and os.path.realpath(board) not in seen_boards:
                seen_boards.add(os.path.realpath(board))
                found.append(path)
    if not found:
        raise RefreshError(
            1,
            "找不到 board.md；不自動建立，請在 Claude 裡跑 `/maigo:board` 建立，或指定 --maigo-root",
        )
    if len(found) > 1:
        raise RefreshError(
            1,
            "找到多份 board.md，請用 --maigo-root 指定：\n"
            + "\n".join(f"- {p}" for p in found),
        )
    return found[0]


def resolve_repo(
    root: Path, explicit: str | None, *, allow_gh_fallback: bool = True
) -> str:
    header_repo = None
    with contextlib.suppress(OSError, UnicodeDecodeError):
        header_repo = sync.parse_header(
            (root / ".maigo" / "board.md").read_text(encoding="utf-8")
        )["repo"]
    if explicit:
        if header_repo and header_repo != explicit:
            raise RefreshError(
                1, f"--repo {explicit} 與 board header 的 {header_repo} 不一致"
            )
        return explicit
    if header_repo:
        return header_repo
    if not allow_gh_fallback:
        raise RefreshError(1, "從狀態目錄刷新時 board header 沒有 repo，請指定 --repo")
    previous = Path.cwd()
    try:
        os.chdir(root)
        return sync.run(
            ["gh", "repo", "view", "--json", "nameWithOwner", "-q", ".nameWithOwner"]
        )
    except (RuntimeError, OSError) as error:
        raise RefreshError(1, f"無法判斷 repo，請指定 --repo（{error}）") from error
    finally:
        os.chdir(previous)


def resolve_you(explicit: str | None) -> str:
    if explicit:
        return explicit
    try:
        login = sync.run(["gh", "api", "user", "--jq", ".login"])
    except (RuntimeError, OSError) as error:
        raise RefreshError(1, f"無法取得 gh 使用者，請指定 --you（{error}）") from error
    if not login:
        raise RefreshError(1, "gh api user 沒有回傳 login，請指定 --you")
    return login


def add_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--apply", action="store_true", help="寫回（預設只預覽）")
    parser.add_argument(
        "--add", action="extend", nargs="+", default=[], metavar="TARGET"
    )
    parser.add_argument("--maigo-root", type=Path)
    parser.add_argument("--repo")
    parser.add_argument("--you")
    parser.add_argument("--max-new", type=int, default=sync.MAX_NEW_DEFAULT)
    parser.add_argument("--no-discovery", action="store_true")
    parser.add_argument(
        "--stale-days", type=int, default=board_state.STALE_DAYS_DEFAULT
    )
    parser.add_argument("--jobs", type=int, default=8)
    parser.add_argument(
        "--weights",
        type=Path,
        help="同 rank 內加權檔（覆寫 repo 層與使用者層，只讀此檔）",
    )
    parser.add_argument("--json", action="store_true")


def cli(args: argparse.Namespace, *, now: datetime | None = None) -> int:
    board_dir = None
    if not (args.maigo_root and (args.maigo_root / ".maigo" / "board.md").exists()):
        board_dir = state_board_dir(args.maigo_root or Path.cwd())
    alias = real = ""
    with contextlib.ExitStack() as stack:
        try:
            if board_dir is not None:
                root = stack.enter_context(_synthetic_root(board_dir)).resolve()
                alias, real = str(root / ".maigo"), str(board_dir)
            else:
                root = (args.maigo_root or find_maigo_root(Path.cwd())).resolve()
            if args.apply:
                try:
                    maigo_state.check_maigo_link_trusted(root / ".maigo")
                except ValueError as error:
                    raise RefreshError(1, str(error)) from error
            repo = resolve_repo(root, args.repo, allow_gh_fallback=board_dir is None)
            you = resolve_you(args.you)
            summary = run_refresh(
                root, repo, you, apply=args.apply, add=args.add, max_new=args.max_new,
                discovery=not args.no_discovery, stale_days=args.stale_days,
                jobs=args.jobs, weights_file=args.weights, now=now,
                # the synthetic state-dir root has no checkout to ask
                has_checkout=board_dir is None,
            )  # fmt: skip
        except RefreshError as error:
            reason = (
                error.reason
                or {1: "rejected", 2: "cas_conflict", 3: "write_failed"}[error.code]
            )
            message = error.message
            extra = error.extra
            if board_dir is not None:
                message = _unalias(message, alias, real)
                extra = _unalias(extra, alias, real)
            print(f"board_refresh: {message}", file=sys.stderr)
            if args.json:
                payload = {"exit_reason": reason, "message": message, **extra}
                print(json.dumps(payload, ensure_ascii=False, indent=2))
            return error.code
        if board_dir is not None:
            summary = _unalias(summary, alias, real)
        if args.json:
            print(json.dumps(summary, ensure_ascii=False, indent=2))
        else:
            print(format_summary(summary))
        return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    add_arguments(parser)
    return cli(parser.parse_args(argv))


if __name__ == "__main__":
    sys.exit(main())
