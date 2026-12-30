"""Serialize refresh writes, check snapshots and roll back failed writes."""

from __future__ import annotations

import contextlib
import json
import os
import shutil
import sys
from collections.abc import Iterator
from datetime import datetime, timezone
from pathlib import Path
from . import review_report, board_sync as sync
from .board_types import Built, CAS2_MESSAGE, Gathered, RefreshError, _sha


BACKUP_KEEP = 10

# --- apply (writes) -------------------------------------------------------------


def _read_hash(path: Path) -> str | None:
    try:
        return _sha(path.read_bytes())
    except FileNotFoundError:
        return None


def _new_stamp_dir(parent: Path, now: datetime) -> Path:
    """Create and return `<parent>/<UTC timestamp>[-n]`."""
    stamp = now.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    path = parent / stamp
    suffix = 1
    while path.exists():
        suffix += 1
        path = parent / f"{stamp}-{suffix}"
    path.mkdir(parents=True)
    return path


def _copy_into(directory: Path, maigo_dir: Path, rel: str) -> None:
    target = directory / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(maigo_dir / rel, target)


def _replace_from(src: Path, dst: Path) -> None:
    """Restore bytes with our own tmp+replace (must work even if atomic_write is broken)."""
    tmp = dst.with_name(f".{dst.name}.restore-{os.getpid()}")
    shutil.copyfile(src, tmp)
    os.replace(tmp, dst)


def _prune_backups(backup_root: Path, current: Path) -> None:
    """Keep the newest BACKUP_KEEP directories (by mtime); never remove *current*."""
    dirs = sorted(
        (p for p in backup_root.iterdir() if p.is_dir()),
        key=lambda p: (p.stat().st_mtime, p.name),
    )
    for old in dirs[:-BACKUP_KEEP]:
        if old != current:
            shutil.rmtree(old, ignore_errors=True)


LOCK_OWNER_NAME = "owner"


@contextlib.contextmanager
def refresh_lock(root: Path) -> Iterator[None]:
    """Keep the hash checks and every refresh side effect in one exclusive section."""
    lock = sync._state_dir(root) / ".refresh-write-lock"
    try:
        lock.parent.mkdir(parents=True, exist_ok=True)
    except OSError as error:
        raise RefreshError(3, f"無法建立刷新鎖目錄，尚未寫入：{error}") from error
    try:
        lock.mkdir()
    except FileExistsError as error:
        raise RefreshError(
            2, f"另一輪 board refresh 正在寫入{_lock_holder(lock)}；檢查 {lock} 後重跑",
            reason="refresh_locked",
        ) from error  # fmt: skip
    except OSError as error:
        raise RefreshError(3, f"無法取得刷新鎖，尚未寫入：{error}") from error
    owner = lock / LOCK_OWNER_NAME
    try:
        owner.write_text(f"{os.getpid()} {datetime.now(timezone.utc).isoformat()}\n")
    except OSError:
        pass  # owner info is advisory; the lock itself is already held
    try:
        yield
    finally:
        try:
            owner.unlink(missing_ok=True)
            lock.rmdir()
        except OSError as error:
            # Never mask the real result (or the original exception).
            print(
                f"warning: 無法移除刷新鎖 {lock}，請確認後手動刪除：{error}",
                file=sys.stderr,
            )


def _lock_holder(lock: Path) -> str:
    """` (pid N, 自 <ts>)` from the lock's owner file; empty when unreadable."""
    try:
        pid, stamp = (lock / LOCK_OWNER_NAME).read_text().split()
    except (OSError, ValueError):
        return ""
    return f"（pid {pid}，自 {stamp}）"


def apply_refresh(g: Gathered, built: Built) -> dict:
    """Apply a prepared refresh under the same lock as the CLI write path."""
    with refresh_lock(g.root):
        return _apply_refresh(g, built)


def _apply_refresh(g: Gathered, built: Built) -> dict:
    """Steps 8-14 of the side-effect order. Returns a summary; raises RefreshError."""
    root, maigo_dir = g.root, g.root / ".maigo"
    new_board = built.board_text
    board_changed = new_board != g.board_text
    file_writes = built.detail_writes + built.draft_writes  # drafts after details

    # 8. CAS #2
    if _read_hash(g.board_path) != g.board_hash:
        raise RefreshError(2, CAS2_MESSAGE.format(what="board.md"))
    for write in file_writes:
        current = _read_hash(maigo_dir / write["path"])
        if current != write["old_hash"]:
            raise RefreshError(2, CAS2_MESSAGE.format(what=write["path"]))
    for delete in built.detail_deletes:
        if _read_hash(maigo_dir / delete["path"]) != delete["hash"]:
            raise RefreshError(2, CAS2_MESSAGE.format(what=delete["path"]))
    for delete in built.update_draft_deletes:
        if _read_hash(maigo_dir / delete["path"]) != delete["hash"]:
            raise RefreshError(2, CAS2_MESSAGE.format(what=delete["path"]))

    # 9. backup
    backup_dir: Path | None = None
    draft_backup: Path | None = None
    to_backup = [w["path"] for w in file_writes if not w["create"]]
    to_backup += [d["path"] for d in built.detail_deletes]
    to_backup += [d["path"] for d in built.update_draft_deletes]
    if board_changed or to_backup:
        try:
            backup_dir = _new_stamp_dir(sync._state_dir(root) / "backup", g.now)
            if board_changed:
                shutil.copy2(g.board_path, backup_dir / "board.md")
            for rel in to_backup:
                _copy_into(backup_dir, maigo_dir, rel)
            # Removed draft text has no other source, so this copy is never pruned.
            drafts = built.draft_writes + built.update_draft_deletes
            if drafts:
                draft_backup = _new_stamp_dir(
                    sync._state_dir(root) / "draft-backup", g.now
                )
                for draft in drafts:
                    _copy_into(draft_backup, maigo_dir, draft["path"])
        except OSError as error:
            raise RefreshError(3, f"備份失敗，尚未動到正式檔：{error}") from error

    # 10-11. write details (new first), reply drafts, then the board
    created: list[Path] = []
    attempted: list[str] = []
    board_attempted = False
    ordered = [w for w in file_writes if w["create"]] + [
        w for w in file_writes if not w["create"]
    ]
    try:
        for write in ordered:
            path = maigo_dir / write["path"]
            path.parent.mkdir(parents=True, exist_ok=True)
            if write["create"]:
                created.append(path)
            else:
                attempted.append(write["path"])
            review_report.atomic_write(path, write["text"])
        if board_changed:
            board_attempted = True
            review_report.atomic_write(g.board_path, new_board)
    except Exception as error:  # noqa: BLE001 - any failure must roll back
        failures: list[str] = []
        for path in reversed(created):
            try:
                path.unlink(missing_ok=True)
            except OSError as inner:
                failures.append(f"{path}（{inner}）")
        assert backup_dir is not None or not (attempted or board_attempted)
        for rel in reversed(attempted):
            try:
                assert backup_dir is not None
                _replace_from(backup_dir / rel, maigo_dir / rel)
            except Exception as inner:  # noqa: BLE001
                failures.append(f"{maigo_dir / rel}（{inner}）")
        if board_attempted and backup_dir is not None:
            try:
                _replace_from(backup_dir / "board.md", g.board_path)
            except Exception as inner:  # noqa: BLE001
                failures.append(f"{g.board_path}（{inner}）")
        message = f"寫入失敗，已從備份還原：{error}"
        if failures:
            message = (
                f"寫入失敗，且部分檔案未能還原：{error}\n備份在 {backup_dir}；未還原："
                + "、".join(failures)
            )
        raise RefreshError(
            3, message, backup=str(backup_dir) if backup_dir else None
        ) from error

    if backup_dir is not None:
        with contextlib.suppress(OSError):
            _prune_backups(backup_dir.parent, backup_dir)

    # 12. delete aged detail files (warning only)
    warnings: list[str] = []
    for delete in built.detail_deletes:
        try:
            (maigo_dir / delete["path"]).unlink(missing_ok=True)
        except OSError as error:
            warnings.append(f"刪除 {delete['path']} 失敗：{error}")

    # Applied PR description drafts go last, once nothing can be rolled back.
    update_removals: list[dict] = []
    for delete in built.update_draft_deletes:
        path = maigo_dir / delete["path"]
        try:
            if _read_hash(path) != delete["hash"]:
                warnings.append(f"保留 {delete['path']}：刪除前內容變了或檔案已不在")
                continue
            path.unlink()
        except OSError as error:
            warnings.append(f"刪除 {delete['path']} 失敗：{error}")
            continue
        update_removals.append({"url": delete["url"], "path": delete["path"]})

    reply_backup = str(draft_backup) if draft_backup and built.draft_writes else None
    update_backup = (
        str(draft_backup) if draft_backup and built.update_draft_deletes else None
    )
    # Rerunning after a post-write failure finds the drafts already pruned, so the
    # failure itself has to say what was removed.
    removed_extra = {
        "reply_draft_removals": built.draft_removals,
        "reply_draft_backup": reply_backup,
        "pr_update_draft_removals": update_removals,
        "pr_update_draft_backup": update_backup,
    }
    removed_note = "".join(
        f"\n回覆草稿已移除 {r['path']}：{'、'.join(r['labels'])}"
        + (f"（對照表 {r['rows']} 列）" if r["rows"] else "")
        for r in built.draft_removals
    )
    removed_note += "".join(f"\nPR 描述草稿已移除 {r['path']}" for r in update_removals)
    if draft_backup:
        removed_note += f"\n草稿備份：{draft_backup}"

    # 13. ledger
    ledger = sync._state_dir(root) / sync.LEDGER_NAME
    pending_events = list(built.ledger_events)
    revive_manual = [
        {"url": u, "event": "revive", "reason": "manual", "at": g.now.isoformat()}
        for u in built.manual_revive_urls
    ]
    # dd / re-requested first, then manual revive, then aged / closed.
    ordered_events = (
        [e for e in pending_events if e["reason"] in ("dd", "re-requested")]
        + revive_manual
        + [e for e in pending_events if e["reason"] in ("aged", "closed")]
    )
    written = 0
    try:
        for event in ordered_events:
            sync.append_event(
                ledger, event["url"], event["event"], event["reason"], event["at"]
            )
            written += 1
    except OSError as error:
        left = ordered_events[written:]
        raise RefreshError(
            3,
            f"board 已是新版，但 ledger 有 {len(left)} 筆事件沒寫進去：{error}\n"
            + json.dumps(left, ensure_ascii=False)
            + removed_note
            + "".join(f"\n{w}" for w in warnings),
            reason="post_write_failed",
            backup=str(backup_dir) if backup_dir else None,
            **removed_extra,
        ) from error

    # 14. snapshot (re-reads the final board)
    previous_reviewed_at = {
        line["url"]: line.get("reviewed_at") for line in g.plan["lines"]
    }
    reviewed_at_overrides = {}
    for rows in built.rows_by_section.values():
        for row in rows:
            if row["type"] != "👀":
                continue
            record = row.get("r", {})
            # A pending check still belongs to the previously displayed report,
            # even when a failed ack is followed by classifying a newer report.
            if row["mode"] == "keep" or row["url"] in built.snapshot_overrides:
                reviewed_at_overrides[row["url"]] = previous_reviewed_at.get(row["url"])
            else:
                reviewed_at_overrides[row["url"]] = (
                    record.get("last_reviewed_at")
                    if record.get("review_time_source") == "report"
                    else None
                )
    others_activity_overrides = {
        row["url"]: row["others_activity_at"]
        for rows in built.rows_by_section.values()
        for row in rows
        if row["type"] == "🔀"
        and row["mode"] == "write"
        and "others_activity_at" in row
    }
    try:
        sync.write_snapshot(
            root, g.repo, g.now, checked_overrides=built.snapshot_overrides,
            reviewed_at_overrides=reviewed_at_overrides,
            others_activity_overrides=others_activity_overrides,
        )  # fmt: skip
    except (OSError, ValueError) as error:
        raise RefreshError(
            3, "\n".join(
                [f"board 已是新版，但 snapshot 沒寫成：{error}{removed_note}", *warnings]
            ),
            reason="post_write_failed",
            backup=str(backup_dir) if backup_dir else None,
            **removed_extra,
        ) from error  # fmt: skip
    return {
        "backup": str(backup_dir) if backup_dir else None,
        "draft_backup": reply_backup,
        "pr_update_draft_removals": update_removals,
        "pr_update_draft_backup": update_backup,
        "warnings": warnings,
        "ledger_events": ordered_events,
    }
