"""Parse board configuration and load-command templates."""

from __future__ import annotations

import re
from pathlib import Path
from . import board_sync as sync
from .board_types import (
    RefreshError,
    WeightRule,
    _SAME_REPO_DETAIL_RE,
    _SHORT_REF_RE,
    _URL_RE,
)


WEIGHTS_FILENAME = "board-weights.txt"
WEIGHT_PREFIXES = ("author", "title")
LOAD_FILENAME = "board-load.txt"
TAKEOVER_FILENAME = "board-takeover.txt"
# `board-load.txt` keys and the placeholders each one may use
LOAD_KEYS = {"pr": {"number"}, "branch": {"branch", "number"}}
_PLACEHOLDER_RE = re.compile(r"\{([^{}]*)\}")
_SAFE_BRANCH_RE = re.compile(r"[A-Za-z0-9_][A-Za-z0-9._/-]*")  # use fullmatch


def parse_weights(text: str, source: str) -> list[WeightRule]:
    """Parse one weights file; any bad line is a RefreshError(1) naming file:line."""
    rules: list[WeightRule] = []
    for number, raw in enumerate(text.splitlines(), start=1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        prefix, _, value = line.partition(":")
        value = value.strip()
        if (
            prefix not in WEIGHT_PREFIXES
            or not value
            or (prefix == "author" and any(c.isspace() for c in value))
        ):
            raise RefreshError(
                1,
                f"{source}:{number}: 無法解析加權規則 {line!r}"
                "（只接受 `author:<login>` 或 `title:<regex>`）",
            )
        if prefix == "author":
            rules.append(WeightRule("author", author=value.lower()))
            continue
        try:
            pattern = re.compile(value, re.IGNORECASE)
        except re.error as error:
            raise RefreshError(
                1, f"{source}:{number}: regex 編譯失敗 {value!r}（{error}）"
            ) from error
        rules.append(WeightRule("title", pattern=pattern))
    return rules


def load_weights(root: Path, explicit: Path | None = None) -> list[WeightRule]:
    """`--weights` reads only that file (must exist); else repo layer, then user layer.

    Both layers absent means no weighting. Repo-layer rules come first, so they win.
    """
    if explicit is not None:
        sources = [explicit.expanduser()]
    else:
        sources = [
            root / ".maigo" / WEIGHTS_FILENAME,
            Path("~/.config/maigo").expanduser() / WEIGHTS_FILENAME,
        ]
    rules: list[WeightRule] = []
    for path in sources:
        try:
            text = path.read_text(encoding="utf-8-sig")
        except FileNotFoundError:
            if explicit is not None:
                raise RefreshError(1, f"找不到加權檔 {path}") from None
            continue
        except (OSError, UnicodeDecodeError) as error:
            raise RefreshError(1, f"{path}: 無法讀取加權檔（{error}）") from error
        rules.extend(parse_weights(text, str(path)))
    return rules


def parse_takeover(text: str, source: str, repo: str) -> dict[tuple, str]:
    """Parse one `board-takeover.txt`: one PR per line, `ref` then optional `# note`.

    Returns `sync.ref_key` -> display `owner/repo#N`. A line starting with `#` is a
    comment unless what follows `#` is all digits (`#76991` is a PR ref).
    """
    found: dict[tuple, str] = {}
    for number, raw in enumerate(text.splitlines(), start=1):
        line = raw.strip()
        if not line:
            continue
        token, *tail = line.split(None, 1)
        rest = tail[0].strip() if tail else ""
        if token.startswith("#") and not token[1:].isdigit():
            continue
        display: str | None = None
        key: tuple | None = None
        digits = token[1:] if token.startswith("#") else token
        if digits.isdigit():
            if not digits.isdecimal():  # `²`: isdigit() but int() raises
                raise RefreshError(
                    1, f"{source}:{number}: 無法解析接棒清單 {raw.strip()!r}"
                )
            display = f"{repo}#{int(digits)}"
            key = sync.ref_key(f"https://github.com/{repo}/pull/{int(digits)}")
        elif (short := _SHORT_REF_RE.match(token)) is not None:
            display = f"{short['owner']}/{short['repo']}#{int(short['number'])}"
            key = sync.ref_key(
                f"https://github.com/{short['owner']}/{short['repo']}/pull/{short['number']}"
            )
        elif (url := sync._URL_RE.match(token)) is not None and url["kind"] == "pull":
            display = f"{url['owner']}/{url['repo']}#{int(url['number'])}"
            key = sync.ref_key(token)
        if key is None or display is None or (rest and not rest.startswith("#")):
            raise RefreshError(
                1,
                f"{source}:{number}: 無法解析接棒清單 {raw.strip()!r}"
                "（只接受 76991、#76991、owner/repo#76991 或 PR URL）",
            )
        found.setdefault(key, display)
    return found


def load_takeover(root: Path, repo: str) -> dict[tuple, str]:
    """Repo-layer `.maigo/board-takeover.txt` only; absent file means no take-overs."""
    path = root / ".maigo" / TAKEOVER_FILENAME
    try:
        text = path.read_text(encoding="utf-8-sig")
    except FileNotFoundError:
        return {}
    except (OSError, UnicodeDecodeError) as error:
        raise RefreshError(1, f"{path}: 無法讀取接棒清單（{error}）") from error
    return parse_takeover(text, str(path), repo)


def parse_load_templates(text: str, source: str) -> dict[str, str]:
    """Parse one `board-load.txt`: `pr:<template>` / `branch:<template>` per line.

    Unknown key, unknown placeholder or empty template is a RefreshError(1) naming
    file:line. Templates are only ever displayed, never executed by maigo.
    """
    templates: dict[str, str] = {}
    for number, raw in enumerate(text.splitlines(), start=1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        key, _, value = line.partition(":")
        value = value.strip()
        if key not in LOAD_KEYS or not value:
            raise RefreshError(
                1,
                f"{source}:{number}: 無法解析載入樣板 {line!r}"
                "（只接受 `pr:<樣板>` 或 `branch:<樣板>`，樣板不可為空）",
            )
        unknown = sorted(set(_PLACEHOLDER_RE.findall(value)) - LOAD_KEYS[key])
        if unknown:
            raise RefreshError(
                1,
                f"{source}:{number}: `{key}:` 樣板含未知佔位字 {unknown}"
                f"（可用：{sorted(LOAD_KEYS[key])}）",
            )
        templates[key] = value
    return templates


def load_load_templates(root: Path, user_dir: Path | None = None) -> dict[str, str]:
    """Merge the user layer under the repo layer, key by key (repo wins).

    Neither file present means no templates: maigo ships no default load command.
    """
    user_dir = (user_dir or Path("~/.config/maigo")).expanduser()
    merged: dict[str, str] = {}
    for path in (user_dir / LOAD_FILENAME, root / ".maigo" / LOAD_FILENAME):
        try:
            text = path.read_text(encoding="utf-8-sig")
        except FileNotFoundError:
            continue
        except (OSError, UnicodeDecodeError) as error:
            raise RefreshError(1, f"{path}: 無法讀取載入樣板檔（{error}）") from error
        merged.update(parse_load_templates(text, str(path)))
    return merged


def load_command_for(
    row: dict, templates: dict[str, str], warnings: list[str]
) -> str | None:
    """The `載入` command for one row, or None (nothing configured / not applicable).

    👀 uses `pr`; own 🔀 prefers `branch` (falls back to `pr`); issues, cross-repo rows
    and closed rows get none. An unsafe branch name omits the line and warns.
    """
    if not templates or row["section"] == "✅" or row["type"] == "🐛":
        return None
    if not _SAME_REPO_DETAIL_RE.match(row["detail"] or ""):
        return None
    match = _URL_RE.match(row["url"])
    if not match:
        return None
    number = match["number"]
    if row["type"] == "🔀" and "branch" in templates:
        branch = (row.get("gh_meta") or {}).get("headRefName")
        if branch:
            if not _SAFE_BRANCH_RE.fullmatch(branch) or ".." in branch:
                warnings.append(f"#{number} 的 branch 名含不安全字元，略過載入指令")
                return None
            return (
                templates["branch"]
                .replace("{branch}", branch)
                .replace("{number}", number)
            )
    if "pr" in templates:
        return templates["pr"].replace("{number}", number)
    return None
