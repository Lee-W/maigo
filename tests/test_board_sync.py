"""Tests for scripts.board_sync — reconcile, discovery, dd ledger and `[x]` semantics."""

from __future__ import annotations

import hashlib
import io
import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from scripts import board_refresh as refresh
from scripts import board_sync as sync
from scripts import review_report as report

REPO = "o/r"
YOU = "me"
NOW = datetime(2026, 10, 1, 12, 0, tzinfo=timezone.utc)
HEAD = "a" * 40


def url(n: int, kind: str = "pull", repo: str = REPO) -> str:
    return f"https://github.com/{repo}/{kind}/{n}"


def board_text(*items: str) -> str:
    body = "\n".join(items)
    return f"# Work Board — {REPO}\n> 最後刷新：x\n\n## 🎯 下一件（1）\n\n{body}\n"


def put_detail(root: Path, n: int, link: str | None = None, minutes_old: int = 60):
    path = root / ".maigo" / "i" / f"{n}.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"# 👀 待 review — T\n\n- 連結：{link or url(n)}\n")
    stamp = (NOW - timedelta(minutes=minutes_old)).timestamp()
    os.utime(path, (stamp, stamp))
    return path


def make_board(root: Path, *items: str, details: tuple[int, ...] = ()):
    maigo = root / ".maigo"
    maigo.mkdir(parents=True, exist_ok=True)
    (maigo / "board.md").write_text(board_text(*items))
    for n in details:
        put_detail(root, n)


def row(n: int, mark: str = " ", status: str = "待 review", extra: str = "") -> str:
    return f"{n}. [{mark}] 👀 {status} @carol{extra} i/{n}.md — Title {n}"


def state_dir(root: Path) -> Path:
    return root / ".maigo" / "_internal" / "board"


def ledger_events(root: Path) -> list[dict]:
    path = state_dir(root) / "dropped.jsonl"
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text().splitlines()]


def pr(n: int, *, author="carol", is_bot=False, updated="2026-09-30T00:00:00Z"):
    return {
        "url": url(n),
        "title": f"PR {n}",
        "author": {"login": author, "is_bot": is_bot},
        "repository": {"nameWithOwner": REPO},
        "updatedAt": updated,
        "isDraft": False,
    }


class FakeGh:
    def __init__(self, requested=(), reviewed=(), authored=(), timeline=None, fail=()):
        self.requested = list(requested)
        self.reviewed = list(reviewed)
        self.authored = list(authored)
        self.timeline = timeline or {}
        self.fail = set(fail)
        self.calls: list[list[str]] = []

    def __call__(self, cmd: list[str]) -> str:
        self.calls.append(cmd)
        assert cmd[0] == "gh"
        if cmd[1] == "search":
            if "user-review-requested:@me" in cmd:
                kind = "requested"
            elif "author:@me" in cmd:
                kind = "authored"
            else:
                kind = "reviewed"
            if kind in self.fail:
                raise RuntimeError("rate limited")
            assert cmd[cmd.index("--repo") + 1] == REPO
            assert "--state" in cmd and "open" in cmd
            return json.dumps(getattr(self, kind))
        number = int(cmd[2].split("/")[-2])
        if number in self.fail:
            raise RuntimeError("boom")
        return json.dumps(self.timeline.get(number, []))


@pytest.fixture
def gh(monkeypatch):
    fake = FakeGh()
    monkeypatch.setattr(sync, "run", fake)
    return fake


def plan(root: Path, **kwargs):
    kwargs.setdefault("now", NOW)
    return sync.plan_refresh(root, REPO, YOU, **kwargs)


def tree_hash(root: Path) -> dict[str, str]:
    return {
        str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(root.rglob("*"))
        if p.is_file()
    }


def publish_report(root: Path, n: int, head: str = HEAD):
    return report.publish(
        root, url(n), REPO, f"PR {n}", "## A\nx\n", head, "APPROVE", owner="others"
    )


# --- parse_board -------------------------------------------------------------


class TestParseBoard:
    def test_parses_all_three_sections_and_fields(self):
        text = (
            "# Work Board\n\n## 🎯 下一件（1）\n\n"
            "1. [x] 👀 APPROVE_WITH_NITS（merged 07-12） @bot[bot] 🧠💤🔖 i/9.md — A — B\n\n"
            "## ⏳ 等別人（1）\n\n- [ ] 🔀 等 review @me i/2.md — T2\n\n"
            "## ✅ 最近結案（1）\n\n- [x] 🐛 已放棄 @octocat i/3.md — T3\n"
        )
        parsed = sync.parse_board(text)
        assert parsed["errors"] == [] and not parsed["legacy"]
        first, second, third = parsed["lines"]
        assert first["checked"] and first["number"] == 1 and first["section"] == "🎯"
        assert first["status"] == "APPROVE_WITH_NITS"
        assert first["note"] == "（merged 07-12）" and first["author"] == "bot[bot]"
        assert first["badges"] == ["🧠", "💤", "🔖"] and first["title"] == "A — B"
        assert second["section"] == "⏳" and second["number"] is None
        assert third["status"] == "已放棄" and third["detail"] == "i/3.md"

    def test_longest_status_wins_and_spaced_statuses_parse(self):
        text = (
            "## 🎯 下一件\n"
            "1. [ ] 👀 ↩︎ 回你的球 @a i/1.md — x\n"
            "2. [ ] 👀 APPROVE @a i/2.md — x\n"
            "3. [ ] 🐛 抓不到 @a i/3.md — x\n"
        )
        statuses = [line["status"] for line in sync.parse_board(text)["lines"]]
        assert statuses == ["↩︎ 回你的球", "APPROVE", "抓不到"]

    @pytest.mark.parametrize(
        ("body", "status", "result", "action", "size"),
        [
            (
                "待送出 @a 💤 NEEDS_CHANGES +68/-1",
                "待送出",
                "NEEDS_CHANGES",
                None,
                "+68/-1",
            ),
            (
                "↩︎ 回你的球 @a 上次 APPROVE_WITH_NITS",
                "↩︎ 回你的球",
                "上次 APPROVE_WITH_NITS",
                None,
                None,
            ),
            ("待送出 @a →送出 +68/-1", "待送出", None, "送出", "+68/-1"),
            ("BLOCKED @a", "BLOCKED", None, None, None),
            ("待送出 @a BLOCKED", "待送出", "BLOCKED", None, None),
            ("有新 comment @a 已核准 +1/-1", "有新 comment", "已核准", None, "+1/-1"),
        ],
    )
    def test_result_column_is_read_back_without_confusing_status(
        self, body, status, result, action, size
    ):
        text = f"## 🎯 下一件\n1. [ ] 👀 {body} i/2120.md — t\n"
        parsed = sync.parse_board(text)
        assert parsed["errors"] == []
        line = parsed["lines"][0]
        assert (line["status"], line["result"], line["action"], line["size"]) == (
            status,
            result,
            action,
            size,
        )

    @pytest.mark.parametrize(
        ("body", "status", "badges", "action", "result", "size"),
        [
            ("WIP @me 👍", "WIP", ["👍"], None, None, None),
            ("CI 等待 @me 👍🧠💤", "CI 等待", ["👍", "🧠", "💤"], None, None, None),
            ("有衝突 @me 👍 →解衝突 +1/-2", "有衝突", ["👍"], "解衝突", None, "+1/-2"),
            (
                "有新 comment @me 👍 已核准",
                "有新 comment",
                ["👍"],
                None,
                "已核准",
                None,
            ),
        ],
    )
    def test_approved_badge_is_read_back(
        self, body, status, badges, action, result, size
    ):
        text = f"## 🎯 下一件\n1. [ ] 🔀 {body} — t i/2120.md\n"
        parsed = sync.parse_board(text)
        assert parsed["errors"] == []
        line = parsed["lines"][0]
        assert (
            line["status"],
            line["badges"],
            line["action"],
            line["result"],
            line["size"],
            line["detail"],
        ) == (status, badges, action, result, size, "i/2120.md")

    def test_legacy_note_line_still_parses(self):
        text = "## 🎯 下一件\n1. [ ] 👀 待送出（本地 NEEDS_CHANGES） @a →送出 +68/-1 i/2120.md — t\n"
        line = sync.parse_board(text)["lines"][0]
        assert line["note"] == "（本地 NEEDS_CHANGES）"
        assert line["status"] == "待送出" and line["result"] is None

    def test_missing_space_after_note_is_tolerated(self):
        text = "## 🎯 下一件\n1. [ ] 🔀 WIP（分支 x）@me🧠i/4.md — t\n"
        line = sync.parse_board(text)["lines"][0]
        assert line["note"] == "（分支 x）" and line["author"] == "me"
        assert line["badges"] == ["🧠"] and line["detail"] == "i/4.md"

    @pytest.mark.parametrize(
        "author", ["app/github-actions", "app/dependabot", "me", "bot[bot]"]
    )
    def test_author_handle_is_preserved_whole(self, author):
        text = (
            f"## 🎯 下一件\n- [ ] 👀 已看完 @{author} i/73822.md — [main] Upgrade CI\n"
        )
        parsed = sync.parse_board(text)
        assert parsed["errors"] == []
        line = parsed["lines"][0]
        assert line["author"] == author and line["detail"] == "i/73822.md"
        assert line["title"] == "[main] Upgrade CI"

    @pytest.mark.parametrize("author", ["app/github-actions", "me"])
    @pytest.mark.parametrize(
        ("action", "size", "ended"),
        [
            (None, None, None),
            ("審", "+12/-3", None),
            (None, "+1.2k/-340", None),
            ("解衝突", "+86/-12", None),
            (None, None, "11-14"),
        ],
    )
    def test_render_parse_render_round_trip_is_stable(
        self, author, action, size, ended
    ):
        def render(line):
            return refresh.render_line(
                number=None,
                checked=line["checked"],
                type="👀",
                status=line["status"],
                note=line["note"],
                author=line["author"],
                badges=line["badges"],
                detail=line["detail"],
                title=line["title"],
                action=line.get("action"),
                size=line.get("size"),
                ended=line.get("ended"),
            )

        first = render(
            {
                "checked": False,
                "status": "已看完",
                "note": None,
                "author": author,
                "badges": ["🧠"],
                "detail": "i/73822.md",
                "title": "Upgrade CI",
                "action": action,
                "size": size,
                "ended": ended,
            }
        )
        parsed = sync.parse_board(f"## 🎯 下一件\n{first}\n")
        assert parsed["errors"] == []
        assert (parsed["lines"][0]["action"], parsed["lines"][0]["size"]) == (
            action,
            size,
        )
        assert parsed["lines"][0]["ended"] == ended
        assert render(parsed["lines"][0]) == first

    @pytest.mark.parametrize(
        "bad,needle",
        [
            ("1. [ ] 👀 待 review @a i/1.md Title", "—"),
            ("1. [ ] 👀 NOT_A_STATUS @a i/1.md — t", "未知狀態詞"),
            ("1. [ ] 🚀 待 review @a i/1.md — t", "未知型別"),
            ("1. [ ] 👀 待 review @a — t", "缺細節檔路徑"),
        ],
    )
    def test_bad_lines_are_reported_not_skipped(self, bad, needle):
        parsed = sync.parse_board("## 🎯 下一件\n" + bad + "\n")
        assert parsed["lines"] == []
        assert len(parsed["errors"]) == 1 and needle in parsed["errors"][0]
        assert parsed["unparsed"][0]["raw"] == bad

    def test_missing_author_is_an_error_in_strict_mode(self):
        bad = "1. [ ] 👀 待 review i/1.md — t"
        parsed = sync.parse_board("## 🎯 下一件\n" + bad + "\n")
        assert parsed["lines"] == [] and parsed["warnings"] == []
        assert len(parsed["errors"]) == 1 and "缺 @作者" in parsed["errors"][0]
        assert parsed["unparsed"][0]["raw"] == bad

    def test_author_pending_note_is_a_warning_not_error(self):
        text = "## 🎯 下一件\n1. [ ] 👀 待 review（作者待補） i/1.md — t\n"
        parsed = sync.parse_board(text)
        assert parsed["errors"] == [] and len(parsed["warnings"]) == 1
        assert "作者待補" in parsed["warnings"][0]
        assert parsed["lines"][0]["author"] is None

    def test_allow_missing_author_downgrades_to_warning(self):
        text = "## 🎯 下一件\n1. [ ] 👀 待 review i/1.md — t\n"
        parsed = sync.parse_board(text, allow_missing_author=True)
        assert parsed["errors"] == [] and len(parsed["warnings"]) == 1
        assert parsed["lines"][0]["author"] is None

    def test_author_pending_needs_a_whole_note_segment(self):
        text = "## 🎯 下一件\n1. [ ] 👀 待 review（作者待補中） i/1.md — t\n"
        parsed = sync.parse_board(text)
        assert parsed["lines"] == [] and "缺 @作者" in parsed["errors"][0]
        merged = "## 🎯 下一件\n1. [ ] 👀 待 review（手寫；作者待補） i/1.md — t\n"
        assert sync.parse_board(merged)["errors"] == []

    def test_read_board_prints_no_warnings_in_lenient_mode(self, tmp_path, capsys):
        text = "## 🎯 下一件\n1. [ ] 👀 待 review i/1.md — t\n"
        sync._read_board(tmp_path, text, allow_missing_author=True)
        assert capsys.readouterr().err == ""
        pending = "## 🎯 下一件\n1. [ ] 👀 待 review（作者待補） i/1.md — t\n"
        sync._read_board(tmp_path, pending)
        assert "作者待補" in capsys.readouterr().err

    def test_old_section_heading_is_legacy(self):
        assert sync.parse_board("## 🎯 你的球\n- [ ] x\n")["legacy"] is True
        assert sync.parse_board("## 🎯 下一件\n### 已 review\n")["legacy"] is True

    def test_new_section_headings_parse(self):
        text = (
            "## 🎯 我的下一件（1）\n1. [ ] 🔀 WIP @me i/4.md — own\n\n"
            "## 👀 待我 review（1）\n1. [ ] 👀 待 review @a i/5.md — theirs\n"
        )
        parsed = sync.parse_board(text)
        assert parsed["legacy"] is False and parsed["errors"] == []
        assert [(row["section"], row["type"]) for row in parsed["lines"]] == [
            ("🎯", "🔀"),
            ("👀", "👀"),
        ]

    def test_old_next_heading_is_alias_not_legacy(self):
        parsed = sync.parse_board(
            "## 🎯 下一件（1）\n1. [ ] 👀 待 review @a i/5.md — t\n"
        )
        assert parsed["legacy"] is False and parsed["errors"] == []
        assert parsed["lines"][0]["section"] == "🎯"

    # --- 行尾路徑（新形）與舊形並存 ------------------------------------------

    @pytest.mark.parametrize(
        ("line", "title", "detail"),
        [
            (
                "1. [ ] 👀 待送出 @marcusalstrom 💤 NEEDS_CHANGES +68/-1 — fix(bump)!: only add version files i/1261.md",
                "fix(bump)!: only add version files",
                "i/1261.md",
            ),
            (
                "2. [x] 👀 ↩︎ 回你的球 @contributor 上次 APPROVE_WITH_NITS +1.2k/-340 — Avoid duplicate GitHub requests i/9301.md",
                "Avoid duplicate GitHub requests",
                "i/9301.md",
            ),
            (
                "3. [ ] 🔀 有新 comment @Lee-W 已核准 +12/-3 — Document plugin installation flow i/9202.md",
                "Document plugin installation flow",
                "i/9202.md",
            ),
            ("4. [ ] 👀 待送出 @a — i/1.md", "", "i/1.md"),
            ("5. [ ] 👀 待送出 @a — a — b i/1.md", "a — b", "i/1.md"),
            (
                "6. [ ] 👀 待送出 @a — bump i/9.md i/1261.md",
                "bump i/9.md",
                "i/1261.md",
            ),
            ("7. [ ] 👀 待送出 @a — 完成。 i/2.md", "完成。", "i/2.md"),
            ("8. [ ] 👀 待送出 @a — 🎉 i/2.md", "🎉", "i/2.md"),
        ],
    )
    def test_new_shape_reads_title_and_last_token_detail(self, line, title, detail):
        parsed = sync.parse_board("## 🎯 我的下一件\n" + line + "\n")
        assert parsed["errors"] == []
        assert parsed["lines"][0]["title"] == title
        assert parsed["lines"][0]["detail"] == detail

    def test_old_and_new_shapes_mix_in_one_board(self):
        parsed = sync.parse_board(
            "## 🎯 我的下一件\n"
            "1. [ ] 👀 待送出 @a i/1.md — old title\n"
            "2. [ ] 👀 待送出 @a — new title i/2.md\n"
        )
        assert parsed["errors"] == []
        assert [(x["title"], x["detail"]) for x in parsed["lines"]] == [
            ("old title", "i/1.md"),
            ("new title", "i/2.md"),
        ]

    def test_old_shape_with_path_in_title_keeps_old_reading(self):
        line = sync.parse_board(
            "## 🎯 我的下一件\n1. [ ] 👀 待送出 @a i/1.md — see i/9.md\n"
        )["lines"][0]
        assert (line["detail"], line["title"]) == ("i/1.md", "see i/9.md")

    @pytest.mark.parametrize(
        "bad",
        [
            "1. [ ] 👀 待送出 @a — only a title",
            "1. [ ] 👀 待送出 @a — title i/1.md extra",
            "1. [ ] 👀 待送出 @a — title `i/1.md`",
        ],
    )
    def test_new_shape_without_trailing_path_is_an_error(self, bad):
        parsed = sync.parse_board("## 🎯 我的下一件\n" + bad + "\n")
        assert len(parsed["errors"]) == 1 and "缺細節檔路徑" in parsed["errors"][0]

    @pytest.mark.parametrize(
        "bad",
        [
            "1. [ ] 👀 待送出 @a — 修正（測試）i/1.md",
            "1. [ ] 👀 待送出 @a — fix:i/1.md",
        ],
    )
    def test_path_glued_to_the_previous_character_says_a_space_is_needed(self, bad):
        parsed = sync.parse_board("## 🎯 我的下一件\n" + bad + "\n")
        assert len(parsed["errors"]) == 1
        assert (
            "半形空白" in parsed["errors"][0]
            and "缺細節檔路徑" not in parsed["errors"][0]
        )

    def test_trailing_whitespace_after_the_path_is_tolerated(self):
        parsed = sync.parse_board(
            "## 🎯 我的下一件\n1. [ ] 👀 待送出 @a — t i/1.md  \n"
        )
        assert parsed["errors"] == [] and parsed["lines"][0]["detail"] == "i/1.md"

    def test_hand_broken_old_line_reads_as_new_and_fails_the_resolve(self, tmp_path):
        # known ambiguity: head without detail + title ending in a path-looking token
        (tmp_path / ".maigo").mkdir()
        parsed = sync.parse_board(
            "## 🎯 我的下一件\n1. [ ] 👀 待送出 @a — fix i/notes.md\n"
        )
        assert parsed["lines"][0]["detail"] == "i/notes.md"
        errors = sync._resolve_lines(parsed, tmp_path / ".maigo", REPO)
        assert len(errors) == 1 and "i/notes.md" in errors[0]
        # numeric same-repo paths keep `detail_url`'s fallback, so `fix i/9.md` is NOT caught
        numeric = sync.parse_board(
            "## 🎯 我的下一件\n1. [ ] 👀 待送出 @a — fix i/9.md\n"
        )
        assert sync._resolve_lines(numeric, tmp_path / ".maigo", REPO) == []

    def test_malformed_line_keeps_the_trailing_path_as_its_detail(self):
        parsed = sync.parse_board("## 🎯 我的下一件\n1 [ ] broken — t i/7.md\n")
        assert parsed["unparsed"][0]["detail"] == "i/7.md"

    def test_subheading_under_new_section_is_legacy(self):
        assert sync.parse_board("## 👀 待我 review\n### 已 review\n")["legacy"] is True
        assert sync.parse_board("## 🎯 我的下一件\n### x\n")["legacy"] is True

    def test_plan_refuses_legacy_board(self, tmp_path, gh):
        (tmp_path / ".maigo").mkdir()
        (tmp_path / ".maigo" / "board.md").write_text("## 🎯 你的球\n")
        with pytest.raises(sync.BoardLegacyError):
            plan(tmp_path)
        assert (
            sync.main(
                ["plan", "--maigo-root", str(tmp_path), "--repo", REPO, "--you", YOU]
            )
            == 1
        )


class TestDetailUrl:
    def test_reads_link_line_and_falls_back_for_numeric_ids(self, tmp_path):
        maigo = tmp_path / ".maigo"
        (maigo / "i").mkdir(parents=True)
        (maigo / "i" / "5.md").write_text("- 連結：https://github.com/x/y/pull/5\n")
        assert sync.detail_url(maigo, "i/5.md", REPO) == "https://github.com/x/y/pull/5"
        assert sync.detail_url(maigo, "i/6.md", REPO) == url(6)
        assert sync.detail_url(maigo, "i/6.md", REPO, "🐛") == url(6, "issues")
        assert sync.detail_url(maigo, "i/repo-6.md", REPO) is None

    @pytest.mark.parametrize(
        "written",
        [
            pytest.param("https://github.com/x/y/pull/5", id="bare"),
            pytest.param("<https://github.com/x/y/pull/5>", id="autolink"),
            pytest.param("<https://github.com/x/y/pull/5/>", id="autolink-slash"),
        ],
    )
    def test_bare_and_autolink_urls_read_back_the_same(self, tmp_path, written):
        maigo = tmp_path / ".maigo"
        (maigo / "i").mkdir(parents=True)
        (maigo / "i" / "repo-5.md").write_text(f"- 連結：{written}\n")
        assert (
            sync.detail_url(maigo, "i/repo-5.md", REPO)
            == "https://github.com/x/y/pull/5"
        )

    def test_resolve_lines_accepts_autolink_detail_for_non_numeric_name(self, tmp_path):
        maigo = tmp_path / ".maigo"
        (maigo / "i").mkdir(parents=True)
        (maigo / "i" / "repo-6.md").write_text(f"- 連結：<{url(6)}>\n")
        parsed = {"lines": [{"detail": "i/repo-6.md", "type": "👀", "line_no": 3}]}
        assert sync._resolve_lines(parsed, maigo, REPO) == []
        assert parsed["lines"][0]["url"] == url(6)

    def test_legacy_pr_line_accepts_autolink(self):
        for line in (f"**PR:** {url(6)}\n", f"**PR:** <{url(6)}>\n"):
            assert sync._LEGACY_PR_RE.search(line)[1] == url(6)


def test_ref_key_treats_pull_and_issues_alike_and_ignores_case():
    assert sync.ref_key("https://github.com/O/R/pull/3/") == sync.ref_key(
        "https://github.com/o/r/issues/3"
    )
    assert sync.ref_key("https://example.com/o/r/pull/3") is None


# --- ledger ------------------------------------------------------------------


class TestLedger:
    def test_fold_follows_event_order(self, tmp_path):
        ledger = tmp_path / "dropped.jsonl"
        sync.append_event(ledger, url(1), "drop", "dd", "2026-01-01T00:00:00+00:00")
        sync.append_event(ledger, url(1), "revive", "x", "2026-01-02T00:00:00+00:00")
        state, errors = sync.load_exclusions(ledger)
        assert errors == [] and not state[sync.ref_key(url(1))]["excluded"]
        sync.append_event(
            ledger, url(1, "issues"), "drop", "dd", "2026-01-03T00:00:00+00:00"
        )
        state, _ = sync.load_exclusions(ledger)
        entry = state[sync.ref_key(url(1))]
        assert entry["excluded"] and entry["last_drop_at"].startswith("2026-01-03")

    def test_bad_line_is_reported_and_rest_still_loads(self, tmp_path):
        ledger = tmp_path / "dropped.jsonl"
        sync.append_event(ledger, url(2), "drop", "dd", "2026-01-01T00:00:00+00:00")
        with open(ledger, "a") as stream:
            stream.write("{not json\n")
        sync.append_event(ledger, url(3), "drop", "dd", "2026-01-01T00:00:00+00:00")
        state, errors = sync.load_exclusions(ledger)
        assert len(errors) == 1 and "dropped.jsonl:2" in errors[0]
        assert sync.ref_key(url(2)) in state and sync.ref_key(url(3)) in state

    def test_append_creates_missing_directory(self, tmp_path):
        ledger = tmp_path / "a" / "b" / "dropped.jsonl"
        sync.append_event(ledger, url(1), "drop", "dd", NOW.isoformat())
        assert ledger.exists()


# --- checkbox changes --------------------------------------------------------


class TestCheckboxChanges:
    K1, K2 = sync.ref_key(url(1)), sync.ref_key(url(2))

    def test_with_snapshot_both_directions(self):
        snap = {url(1): {"checked": False}, url(2): {"checked": True}}
        out = sync.checkbox_changes([(self.K1, True), (self.K2, False)], snap)
        assert out[self.K1] == {"change": "checked", "inferred": False}
        assert out[self.K2] == {"change": "unchecked", "inferred": False}

    def test_unchanged_is_none(self):
        snap = {url(1): {"checked": True}}
        assert sync.checkbox_changes([(self.K1, True)], snap)[self.K1]["change"] is None

    @pytest.mark.parametrize("snap", [None, {}, {url(9): {"checked": True}}])
    def test_without_snapshot_entry_falls_back_to_inference(self, snap):
        out = sync.checkbox_changes([(self.K1, True), (self.K2, False)], snap)
        assert out[self.K1] == {"change": "checked", "inferred": True}
        assert out[self.K2] == {"change": None, "inferred": False}


# --- discovery ---------------------------------------------------------------


class TestDiscover:
    def test_merges_overlapping_results_with_flags(self, gh):
        gh.requested = [pr(1), pr(2, author="bot", is_bot=True)]
        gh.reviewed = [pr(2, author="bot", is_bot=True), pr(3)]
        gh.authored = [pr(4, author="me")]
        found, errors = sync.discover(REPO, YOU)
        assert errors == []
        assert (
            found[sync.ref_key(url(1))]["requested"]
            and not found[sync.ref_key(url(1))]["reviewed"]
        )
        both = found[sync.ref_key(url(2))]
        assert both["requested"] and both["reviewed"] and both["is_bot"]
        assert found[sync.ref_key(url(3))]["reviewed"]
        own = found[sync.ref_key(url(4))]
        assert own["authored"] and not own["requested"] and not own["reviewed"]
        assert {c[-1] for c in gh.calls} == {
            "user-review-requested:@me",
            "-author:@me",
            "author:@me",
        }

    def test_authored_search_finds_own_drafts_as_own_type(self, gh):
        gh.authored = [{**pr(4, author="me"), "isDraft": True}]
        found, errors = sync.discover(REPO, YOU)
        assert errors == []
        own = found[sync.ref_key(url(4))]
        assert own["isDraft"] and own["type_hint"] == "🔀" and own["authored"]

    def test_authored_search_failure_is_an_error_not_a_crash(self, gh):
        gh.fail = {"authored"}
        gh.requested = [pr(1)]
        found, errors = sync.discover(REPO, YOU)
        assert any("authored" in e for e in errors)
        assert sync.ref_key(url(1)) in found

    def test_own_pr_gets_review_pr_type_hint_flipped_to_own(self, gh):
        gh.requested = [pr(1, author="Me"), pr(2)]
        found, _ = sync.discover(REPO, YOU)
        assert found[sync.ref_key(url(1))]["type_hint"] == "🔀"
        assert found[sync.ref_key(url(2))]["type_hint"] == "👀"

    def test_result_count_equal_to_limit_warns_of_truncation(self, gh, monkeypatch):
        monkeypatch.setattr(sync, "SEARCH_LIMIT", 2)
        gh.requested = [pr(1), pr(2)]
        _, errors = sync.discover(REPO, YOU)
        assert any("可能截斷" in e for e in errors)

    def test_search_failure_is_an_error_not_a_crash(self, gh):
        gh.fail = {"requested"}
        gh.reviewed = [pr(3)]
        found, errors = sync.discover(REPO, YOU)
        assert any("requested" in e for e in errors) and sync.ref_key(url(3)) in found


# --- re-request detection ----------------------------------------------------


class TestIsRerequested:
    @staticmethod
    def event(reviewer, at, kind="review_requested"):
        return {
            "event": kind,
            "created_at": at,
            "requested_reviewer": {"login": reviewer},
        }

    def test_event_before_drop_does_not_count(self):
        assert not sync.is_rerequested(
            [self.event(YOU, "2026-01-01T00:00:00Z")], YOU, "2026-01-02T00:00:00+00:00"
        )

    def test_event_after_drop_counts(self):
        assert sync.is_rerequested(
            [self.event("ME", "2026-01-03T00:00:00Z")], YOU, "2026-01-02T00:00:00+00:00"
        )

    def test_request_for_someone_else_does_not_count(self):
        assert not sync.is_rerequested(
            [self.event("other", "2026-01-03T00:00:00Z")],
            YOU,
            "2026-01-02T00:00:00+00:00",
        )

    def test_other_event_kinds_do_not_count(self):
        assert not sync.is_rerequested(
            [self.event(YOU, "2026-01-03T00:00:00Z", "review_request_removed")],
            YOU,
            "2026-01-02T00:00:00+00:00",
        )


# --- artifacts ---------------------------------------------------------------


class TestReconcileArtifacts:
    def test_maps_reliable_artifacts_and_flags_the_rest(self, tmp_path):
        publish_report(tmp_path, 11)
        foreign = "https://github.com/x/y/pull/50"
        report.publish(
            tmp_path,
            foreign,
            REPO,
            "Foreign",
            "## A\nx\n",
            HEAD,
            "APPROVE",
            owner="others",
        )
        maigo = tmp_path / ".maigo"
        (maigo / "review-42.md").write_text(
            f"# Review: Old\n\n**PR:** {url(42)}\nold\n"
        )
        (maigo / "review-43.md").write_text("# Review: no pr line\n")
        (maigo / "review" / "77").mkdir(parents=True)
        (maigo / "review" / "77" / "rubric.md").write_text("# Review rubric: x\n")
        (maigo / "issue" / "88").mkdir(parents=True)
        (maigo / "issue" / "88" / "rubric.md").write_text("# Triage rubric: x\n")
        (maigo / "plan-x.md").write_text("# Plan: x\n")
        (maigo / "plan.md").write_text("# Plan: y\n")
        (maigo / "notes.md").write_text("# loose\n")
        local = tmp_path / "local"
        report.publish(local, "feature/x", "", "Local", "## A\nx\n", HEAD, "APPROVE")
        local_review = next((local / ".maigo").rglob("review.md"))
        dest = maigo / "review" / "feature-x"
        dest.mkdir(parents=True)
        (dest / "review.md").write_text(local_review.read_text())
        (maigo / "review" / "other-5").mkdir()
        (maigo / "review" / "other-5" / "rubric.md").write_text("# r\n")

        candidates, unattributed, errors = sync.reconcile_artifacts(maigo, REPO)
        assert errors == []
        by_url = {c["url"]: c for c in candidates}
        assert by_url[url(11)]["artifact_source"] == "metadata"
        assert by_url[foreign]["artifact_source"] == "metadata"
        assert by_url[url(42)]["artifact_source"] == "legacy-pr"
        assert by_url[url(77)]["artifact_source"] == "derived"
        assert by_url[url(88, "issues")]["artifact_source"] == "derived"
        assert len(by_url) == 5
        skipped = {u["path"] for u in unattributed}
        assert {
            "plan-x.md",
            "plan.md",
            "notes.md",
            "review-43.md",
            "review/feature-x/review.md",
            "review/other-5/rubric.md",
        } <= skipped

    def test_pr_plan_is_own_artifact_not_unregistered(self, tmp_path):
        maigo = tmp_path / ".maigo"
        (maigo / "pr" / "12").mkdir(parents=True)
        (maigo / "pr" / "12" / "plan.md").write_text("# Plan: x\n")
        candidates, unattributed, errors = sync.reconcile_artifacts(maigo, REPO)
        assert errors == [] and candidates == []
        assert unattributed == [
            {
                "path": "pr/12/plan.md",
                "category": "nested",
                "reason": "自己的 PR 產物，不是 👀 候選",
            }
        ]

    def test_issue_plan_only_becomes_derived_candidate(self, tmp_path):
        maigo = tmp_path / ".maigo"
        (maigo / "issue" / "5").mkdir(parents=True)
        (maigo / "issue" / "5" / "plan.md").write_text("# Plan: x\n")
        candidates, unattributed, errors = sync.reconcile_artifacts(maigo, REPO)
        assert errors == [] and unattributed == []
        assert candidates == [
            {
                "url": url(5, "issues"),
                "artifact_source": "derived",
                "type_hint": "🐛",
            }
        ]

    def test_issue_plan_with_rubric_is_still_one_candidate(self, tmp_path):
        maigo = tmp_path / ".maigo"
        (maigo / "issue" / "5").mkdir(parents=True)
        (maigo / "issue" / "5" / "plan.md").write_text("# Plan: x\n")
        (maigo / "issue" / "5" / "rubric.md").write_text("# Triage rubric: x\n")
        candidates, unattributed, errors = sync.reconcile_artifacts(maigo, REPO)
        assert errors == [] and unattributed == []
        assert [c["url"] for c in candidates] == [url(5, "issues")]

    def test_own_pr_artifacts_are_not_review_candidates(self, tmp_path):
        own = report.publish(
            tmp_path, url(12), REPO, "Mine", "## A\nx\n", HEAD, "APPROVE", owner="mine"
        )
        assert "/pr/12/" in own["path"]
        candidates, unattributed, errors = sync.reconcile_artifacts(
            tmp_path / ".maigo", REPO
        )
        assert errors == []
        assert candidates == []
        assert [u["path"] for u in unattributed] == ["pr/12/review.md"]

    def test_internal_files_never_show_up(self, tmp_path):
        maigo = tmp_path / ".maigo"
        (maigo / "_internal" / "board").mkdir(parents=True)
        (maigo / "_internal" / "x.md").write_text("x")
        (maigo / "_internal" / "board" / "snapshot.json").write_text("{}")
        candidates, unattributed, _ = sync.reconcile_artifacts(maigo, REPO)
        assert candidates == [] and unattributed == []


# --- dd detection ------------------------------------------------------------


class TestDetectRemoved:
    def test_snapshot_minus_board_minus_excluded(self):
        snapshot = {
            url(1): {"detail": "i/1.md"},
            url(2): {"detail": "i/2.md"},
            url(3): {},
        }
        removed = sync.detect_removed(
            snapshot, {}, {sync.ref_key(url(2))}, {sync.ref_key(url(3))}
        )
        assert [r["url"] for r in removed] == [url(1)]

    def test_snapshot_entry_whose_detail_is_still_on_board_is_kept(self):
        snapshot = {url(1): {"detail": "i/1.md"}}
        assert sync.detect_removed(snapshot, {}, set(), set(), {"i/1.md"}) == []

    def test_orphan_is_a_removal_signal(self):
        orphans = {sync.ref_key(url(4)): {"url": url(4), "path": "i/4.md"}}
        removed = sync.detect_removed({}, orphans, set(), set())
        assert removed[0]["source"] == "orphan"


class TestPlanDeletion:
    def test_snapshot_signal_writes_dd_to_ledger(self, tmp_path, gh):
        make_board(tmp_path, row(1), row(2), details=(1, 2))
        sync.write_snapshot(tmp_path, REPO, NOW)
        make_board(tmp_path, row(1))
        result = plan(tmp_path, discovery=False)
        assert [r["url"] for r in result["removed"]] == [url(2)]
        events = ledger_events(tmp_path)
        assert events[0]["event"] == "drop" and events[0]["reason"] == "dd"
        second = plan(tmp_path, discovery=False)
        assert second["removed"] == []

    def test_orphan_detail_file_is_dd_on_first_run(self, tmp_path, gh):
        make_board(tmp_path, row(1), details=(1,))
        put_detail(tmp_path, 9, minutes_old=60)
        result = plan(tmp_path, discovery=False)
        assert result["first_run"] is True
        assert [r["url"] for r in result["removed"]] == [url(9)]
        assert result["removed"][0]["source"] == "orphan"
        assert result["excluded_detail_files"] == [{"path": "i/9.md", "url": url(9)}]

    def test_ten_minute_grace_period_for_fresh_orphans(self, tmp_path, gh):
        make_board(tmp_path, row(1), details=(1,))
        put_detail(tmp_path, 9, minutes_old=9)
        result = plan(tmp_path, discovery=False)
        assert result["removed"] == []
        assert result["pending_orphans"] == [{"path": "i/9.md"}]
        assert ledger_events(tmp_path) == []
        put_detail(tmp_path, 8, minutes_old=11)
        assert [r["url"] for r in plan(tmp_path, discovery=False)["removed"]] == [
            url(8)
        ]

    def test_unparseable_line_is_not_mistaken_for_a_deletion(self, tmp_path, gh):
        make_board(tmp_path, row(1), row(2), details=(1, 2))
        sync.write_snapshot(tmp_path, REPO, NOW)
        make_board(tmp_path, row(1), "2. [ ] 👀 待 review @carol i/2.md no separator")
        result = plan(tmp_path, discovery=False)
        assert result["removed"] == [] and result["errors"]


# --- plan: discovery, exclusion, revival --------------------------------------


class TestPlanDiscovery:
    def test_additions_ordered_authored_requested_reviewed_artifact_then_by_age(
        self, tmp_path, gh
    ):
        make_board(tmp_path, row(1), details=(1,))
        publish_report(tmp_path, 30)
        gh.requested = [
            pr(1),
            pr(10, updated="2026-09-02T00:00:00Z"),
            pr(11, updated="2026-09-01T00:00:00Z"),
        ]
        gh.reviewed = [pr(20)]
        gh.authored = [pr(40, author="me", updated="2026-09-03T00:00:00Z")]
        result = plan(tmp_path)
        assert [a["url"] for a in result["additions"]] == [
            url(40),
            url(11),
            url(10),
            url(20),
            url(30),
        ]
        assert [a["source"] for a in result["additions"]] == [
            "authored", "requested", "requested", "reviewed", "artifact",
        ]  # fmt: skip

    def test_max_new_counts_authored_first(self, tmp_path, gh):
        make_board(tmp_path, row(1), details=(1,))
        gh.authored = [pr(40, author="me")]
        gh.requested = [pr(10)]
        gh.reviewed = [pr(20)]
        result = plan(tmp_path, max_new=2)
        assert [a["url"] for a in result["additions"]] == [url(40), url(10)]
        assert [a["url"] for a in result["overflow"]] == [url(20)]

    def test_excluded_own_pr_is_not_added_back_and_timeline_not_read(
        self, tmp_path, gh
    ):
        make_board(tmp_path, row(1), details=(1,))
        sync.append_event(
            state_dir(tmp_path) / "dropped.jsonl", url(5), "drop", "dd",
            "2026-09-30T00:00:00+00:00",
        )  # fmt: skip
        gh.authored = [pr(5, author="me")]
        result = plan(tmp_path)
        assert result["additions"] == [] and result["revived"] == []
        assert len(ledger_events(tmp_path)) == 1
        assert all(c[1] == "search" for c in gh.calls)

    def test_own_pr_never_revives_even_if_also_requested(self, tmp_path, gh):
        make_board(tmp_path, row(1), details=(1,))
        sync.append_event(
            state_dir(tmp_path) / "dropped.jsonl", url(5), "drop", "dd",
            "2026-09-30T00:00:00+00:00",
        )  # fmt: skip
        gh.authored = [pr(5, author="me")]
        gh.requested = [pr(5, author="me")]
        gh.timeline = {5: [TestIsRerequested.event(YOU, "2026-10-01T01:00:00Z")]}
        result = plan(tmp_path)
        assert result["additions"] == [] and result["revived"] == []
        assert ledger_events(tmp_path)[-1]["event"] == "drop"
        assert all(c[1] == "search" for c in gh.calls)

    def test_own_pr_already_on_board_is_not_added(self, tmp_path, gh):
        make_board(tmp_path, row(1), details=(1,))
        gh.authored = [pr(1, author="me")]
        assert plan(tmp_path)["additions"] == []

    def test_max_new_caps_and_overflow_keeps_priority_order(self, tmp_path, gh):
        make_board(tmp_path, row(1), details=(1,))
        gh.requested = [pr(10, updated="2026-09-01T00:00:00Z")]
        gh.reviewed = [pr(20), pr(21)]
        result = plan(tmp_path, max_new=2)
        assert [a["url"] for a in result["additions"]] == [url(10), url(20)]
        assert [a["url"] for a in result["overflow"]] == [url(21)]

    def test_no_discovery_skips_gh_but_still_reconciles_artifacts(self, tmp_path, gh):
        make_board(tmp_path, row(1), details=(1,))
        publish_report(tmp_path, 30)
        gh.authored = [pr(40, author="me")]
        result = plan(tmp_path, discovery=False)
        assert gh.calls == []
        assert [a["url"] for a in result["additions"]] == [url(30)]

    def test_items_already_on_board_are_not_added(self, tmp_path, gh):
        make_board(tmp_path, row(1), details=(1,))
        gh.requested = [pr(1)]
        assert plan(tmp_path)["additions"] == []

    def test_excluded_item_without_new_request_stays_excluded(self, tmp_path, gh):
        make_board(tmp_path, row(1), details=(1,))
        sync.append_event(
            state_dir(tmp_path) / "dropped.jsonl", url(5), "drop", "drop",
            "2026-09-30T00:00:00+00:00",
        )  # fmt: skip
        gh.requested = [pr(5)]
        gh.timeline = {5: [TestIsRerequested.event(YOU, "2026-09-29T00:00:00Z")]}
        result = plan(tmp_path)
        assert result["additions"] == [] and result["revived"] == []
        assert len(ledger_events(tmp_path)) == 1

    def test_newer_request_revives_and_re_adds(self, tmp_path, gh):
        make_board(tmp_path, row(1), details=(1,))
        sync.append_event(
            state_dir(tmp_path) / "dropped.jsonl", url(5), "drop", "drop",
            "2026-09-30T00:00:00+00:00",
        )  # fmt: skip
        gh.requested = [pr(5)]
        gh.timeline = {5: [TestIsRerequested.event(YOU, "2026-10-01T01:00:00Z")]}
        result = plan(tmp_path)
        assert [r["url"] for r in result["revived"]] == [url(5)]
        assert [a["url"] for a in result["additions"]] == [url(5)]
        assert ledger_events(tmp_path)[-1]["event"] == "revive"

    def test_timeline_failure_fails_closed(self, tmp_path, gh):
        make_board(tmp_path, row(1), details=(1,))
        sync.append_event(
            state_dir(tmp_path) / "dropped.jsonl", url(5), "drop", "drop",
            "2026-09-30T00:00:00+00:00",
        )  # fmt: skip
        gh.requested = [pr(5)]
        gh.fail = {5}
        result = plan(tmp_path)
        assert result["additions"] == [] and result["revived"] == []
        assert any("timeline" in e for e in result["errors"])

    def test_just_dd_item_is_not_resurrected_by_old_request(self, tmp_path, gh):
        make_board(tmp_path, row(1), row(2), details=(1, 2))
        sync.write_snapshot(tmp_path, REPO, NOW)
        make_board(tmp_path, row(1))
        gh.requested = [pr(2)]
        gh.timeline = {2: [TestIsRerequested.event(YOU, "2026-09-01T00:00:00Z")]}
        result = plan(tmp_path)
        assert [r["url"] for r in result["removed"]] == [url(2)]
        assert result["additions"] == []

    def test_excluded_artifact_is_not_added_back(self, tmp_path, gh):
        make_board(tmp_path, row(1), details=(1,))
        publish_report(tmp_path, 30)
        sync.append_event(
            state_dir(tmp_path) / "dropped.jsonl",
            url(30),
            "drop",
            "closed",
            NOW.isoformat(),
        )
        assert plan(tmp_path, discovery=False)["additions"] == []

    def test_lines_on_board_carry_excluded_and_checkbox_change(self, tmp_path, gh):
        make_board(tmp_path, row(1), row(2, "x", "已放棄"), details=(1, 2))
        sync.append_event(
            state_dir(tmp_path) / "dropped.jsonl",
            url(2),
            "drop",
            "drop",
            NOW.isoformat(),
        )
        result = plan(tmp_path, discovery=False)
        first, second = result["lines"]
        assert first["excluded"] is False and second["excluded"] is True
        assert second["checkbox_change"] == "checked" and second["inferred"] is True


# --- plan side effects ---------------------------------------------------------


class TestPlanSideEffects:
    def test_dry_run_changes_nothing_and_creates_no_internal_dir(self, tmp_path, gh):
        make_board(tmp_path, row(1), details=(1,))
        put_detail(tmp_path, 9)
        publish_report(tmp_path, 30)
        gh.requested = [pr(10)]
        before = tree_hash(tmp_path)
        result = plan(tmp_path, dry_run=True)
        assert result["removed"] and result["additions"]
        assert tree_hash(tmp_path) == before
        assert not (tmp_path / ".maigo" / "_internal").exists()

    def test_state_dir_is_created_on_demand(self, tmp_path, gh):
        make_board(tmp_path, row(1), details=(1,))
        put_detail(tmp_path, 9)
        plan(tmp_path, discovery=False)
        assert (state_dir(tmp_path) / "dropped.jsonl").exists()
        fresh = tmp_path / "other"
        assert sync.drop_urls(fresh, [url(3)], "drop", NOW)[0]["result"] == "dropped"
        assert (state_dir(fresh) / "dropped.jsonl").exists()
        make_board(fresh, row(1), details=(1,))
        sync.write_snapshot(fresh, REPO, NOW)
        assert (state_dir(fresh) / "snapshot.json").exists()

    def test_plan_never_rewrites_board_or_detail_files(self, tmp_path, gh):
        make_board(tmp_path, row(1), details=(1,))
        put_detail(tmp_path, 9)
        gh.requested = [pr(10)]
        before = {
            k: v
            for k, v in tree_hash(tmp_path).items()
            if k == ".maigo/board.md" or k.startswith(".maigo/i/")
        }
        plan(tmp_path)
        after = {
            k: v
            for k, v in tree_hash(tmp_path).items()
            if k == ".maigo/board.md" or k.startswith(".maigo/i/")
        }
        assert before == after

    def test_internal_markdown_is_not_unattributed(self, tmp_path, gh):
        make_board(tmp_path, row(1), details=(1,))
        (tmp_path / ".maigo" / "_internal").mkdir()
        (tmp_path / ".maigo" / "_internal" / "x.md").write_text("x")
        assert plan(tmp_path, discovery=False)["unattributed"] == []

    def test_snapshot_rereads_the_current_board_not_the_plan_copy(self, tmp_path, gh):
        make_board(tmp_path, row(1), row(2), details=(1, 2))
        plan(tmp_path, discovery=False)
        make_board(tmp_path, row(1, "x"), details=(1,))
        info = sync.write_snapshot(tmp_path, REPO, NOW)
        saved = json.loads((state_dir(tmp_path) / "snapshot.json").read_text())
        assert info["count"] == 1 and list(saved["items"]) == [url(1)]
        assert saved["items"][url(1)]["checked"] is True and saved["version"] == 1


def test_snapshot_keeps_lines_that_have_no_author_yet(tmp_path, gh):
    items = [row(n).replace(" @carol", "") for n in range(1, 37)]
    assert all("@" not in item for item in items)
    make_board(tmp_path, *items, details=tuple(range(1, 37)))
    info = sync.write_snapshot(tmp_path, REPO, NOW)
    assert info["count"] == 36 and info["errors"] == []


# --- ack -----------------------------------------------------------------------


class TestAck:
    def item(self, n=1, change="checked", inferred=False, head=HEAD):
        return {"url": url(n), "head": head, "change": change, "inferred": inferred}

    def ack(self, root, *items):
        payload = []
        for item in items:
            path = report.report_path(root, item["url"], REPO, "others")
            current = report.metadata(path.read_text()) if path.exists() else {}
            payload.append({"reviewed_at": current.get("reviewed_at"), **item})
        return [r["result"] for r in sync.ack_items(root, REPO, YOU, payload)]

    def test_checked_with_matching_report_acks(self, tmp_path):
        path = Path(publish_report(tmp_path, 1)["path"])
        assert self.ack(tmp_path, self.item()) == ["acked"]
        assert report.metadata(path.read_text())["acknowledged_by"] == YOU

    def test_inferred_with_head_already_acked_is_not_re_acked(self, tmp_path):
        path = Path(publish_report(tmp_path, 1)["path"])
        self.ack(tmp_path, self.item())
        before = path.read_text()
        assert self.ack(tmp_path, self.item(inferred=True)) == ["already_acked"]
        assert path.read_text() == before

    def test_explicit_check_re_acks_even_when_already_acked(self, tmp_path):
        path = Path(publish_report(tmp_path, 1)["path"])
        self.ack(tmp_path, self.item())
        first = report.metadata(path.read_text())["acknowledged_at"]
        assert self.ack(tmp_path, self.item(inferred=False)) == ["acked"]
        assert report.metadata(path.read_text())["acknowledged_at"] >= first

    def test_inferred_without_prior_ack_requires_confirmation(self, tmp_path):
        publish_report(tmp_path, 1)
        assert self.ack(tmp_path, self.item(inferred=True)) == ["report_changed"]

    def test_no_report(self, tmp_path):
        assert self.ack(tmp_path, self.item()) == ["no_report"]

    def test_head_changed_does_not_ack(self, tmp_path):
        path = Path(publish_report(tmp_path, 1)["path"])
        assert self.ack(tmp_path, self.item(head="b" * 40)) == ["head_changed"]
        assert "acknowledged_at" not in report.metadata(path.read_text())

    def test_unchecked_undoes_the_ack(self, tmp_path):
        path = Path(publish_report(tmp_path, 1)["path"])
        self.ack(tmp_path, self.item())
        assert self.ack(tmp_path, self.item(change="unchecked")) == ["unacked"]
        assert "acknowledged_at" not in report.metadata(path.read_text())

    @pytest.mark.parametrize("version", ["missing", "stale"])
    def test_unchecked_undoes_the_ack_without_a_matching_version(
        self, tmp_path, version
    ):
        path = Path(publish_report(tmp_path, 1)["path"])
        self.ack(tmp_path, self.item())
        assert "acknowledged_at" in report.metadata(path.read_text())
        payload = {**self.item(change="unchecked")}
        if version == "stale":
            payload["reviewed_at"] = "2000-01-01T00:00:00+00:00"
        [result] = sync.ack_items(tmp_path, REPO, YOU, [payload])
        assert result["result"] == "unacked"
        record = report.metadata(path.read_text())
        assert "acknowledged_at" not in record
        assert "acknowledged_by" not in record

    def test_busy_lock_is_reported_as_locked(self, tmp_path):
        path = Path(publish_report(tmp_path, 1)["path"])
        (path.parent / ".review-write-lock").mkdir()
        assert self.ack(tmp_path, self.item()) == ["locked"]

    def test_change_none_is_skipped(self, tmp_path):
        publish_report(tmp_path, 1)
        assert self.ack(tmp_path, self.item(change=None)) == ["skipped"]

    @pytest.mark.parametrize("snapshot_kind", ["missing", "legacy", "versioned"])
    def test_old_check_does_not_ack_a_republished_report(
        self, tmp_path, gh, snapshot_kind
    ):
        old = publish_report(tmp_path, 1)
        report.acknowledge(tmp_path, url(1), REPO, HEAD, YOU, owner="others")
        make_board(tmp_path, row(1), details=(1,))
        if snapshot_kind != "missing":
            sync.write_snapshot(tmp_path, REPO, NOW)
            if snapshot_kind == "legacy":
                snapshot_path = state_dir(tmp_path) / "snapshot.json"
                saved = json.loads(snapshot_path.read_text())
                saved["items"][url(1)].pop("reviewed_at", None)
                snapshot_path.write_text(json.dumps(saved))
        make_board(tmp_path, row(1, "x"), details=(1,))
        fresh = report.publish(
            tmp_path,
            url(1),
            REPO,
            "PR 1",
            "## Changed\nNew finding\n",
            HEAD,
            "NEEDS_CHANGES",
            owner="others",
        )
        assert fresh["reviewed_at"] != old["reviewed_at"]
        [line] = plan(tmp_path, discovery=False)["lines"]
        [result] = sync.ack_items(
            tmp_path,
            REPO,
            YOU,
            [
                {
                    "url": url(1),
                    "head": HEAD,
                    "change": line["checkbox_change"],
                    "inferred": line["inferred"],
                    "reviewed_at": line.get("reviewed_at"),
                }
            ],
        )
        assert result["result"] == "report_changed"
        assert "acknowledged_at" not in report.metadata(Path(fresh["path"]).read_text())

    def test_report_replaced_during_ack_is_not_marked_read(self, tmp_path, monkeypatch):
        published = publish_report(tmp_path, 1)
        original = sync.review_report.acknowledge

        def replace_then_ack(*args, **kwargs):
            report.publish(
                tmp_path,
                url(1),
                REPO,
                "PR 1",
                "## Changed\nNew finding\n",
                HEAD,
                "NEEDS_CHANGES",
                owner="others",
            )
            return original(*args, **kwargs)

        monkeypatch.setattr(sync.review_report, "acknowledge", replace_then_ack)
        [result] = sync.ack_items(
            tmp_path,
            REPO,
            YOU,
            [{**self.item(), "reviewed_at": published["reviewed_at"]}],
        )
        assert result["result"] == "report_changed"
        assert "Review changed" in result["message"]
        assert "acknowledged_at" not in report.metadata(
            Path(published["path"]).read_text()
        )

    def test_matching_displayed_report_can_be_acked(self, tmp_path, gh):
        published = publish_report(tmp_path, 1)
        make_board(tmp_path, row(1), details=(1,))
        sync.write_snapshot(tmp_path, REPO, NOW)
        make_board(tmp_path, row(1, "x"), details=(1,))
        [line] = plan(tmp_path, discovery=False)["lines"]
        assert line["reviewed_at"] == published["reviewed_at"]
        assert self.ack(
            tmp_path, {**self.item(), "reviewed_at": line["reviewed_at"]}
        ) == ["acked"]

    @pytest.mark.parametrize("version", [{}, {"reviewed_at": None}])
    def test_ack_without_report_generation_is_rejected(self, tmp_path, version):
        published = publish_report(tmp_path, 1)
        [result] = sync.ack_items(tmp_path, REPO, YOU, [{**self.item(), **version}])
        assert result["result"] == "report_changed"
        assert "acknowledged_at" not in report.metadata(
            Path(published["path"]).read_text()
        )


def test_snapshot_keeps_the_report_generation_actually_displayed(tmp_path):
    first = publish_report(tmp_path, 1)
    make_board(tmp_path, row(1), details=(1,))
    publish_report(tmp_path, 1)
    sync.write_snapshot(
        tmp_path, REPO, NOW, reviewed_at_overrides={url(1): first["reviewed_at"]}
    )
    saved = json.loads((state_dir(tmp_path) / "snapshot.json").read_text())
    assert saved["items"][url(1)]["reviewed_at"] == first["reviewed_at"]


# --- CLI -----------------------------------------------------------------------


class TestCli:
    common = ["--repo", REPO, "--you", YOU]

    def test_snapshot_cli_preserves_the_displayed_generation(self, tmp_path, capsys):
        published = publish_report(tmp_path, 1)
        make_board(tmp_path, row(1), details=(1,))
        publish_report(tmp_path, 1)
        versions = tmp_path / "versions.json"
        versions.write_text(json.dumps({url(1): published["reviewed_at"]}))
        assert (
            sync.main(
                [
                    "snapshot",
                    "--maigo-root",
                    str(tmp_path),
                    *self.common,
                    "--reviewed-at-file",
                    str(versions),
                ]
            )
            == 0
        )
        saved = json.loads((state_dir(tmp_path) / "snapshot.json").read_text())
        assert saved["items"][url(1)]["reviewed_at"] == published["reviewed_at"]

    @pytest.mark.parametrize(
        "spell", [lambda u: u + "/", lambda u: u.replace(REPO, REPO.upper())]
    )
    def test_snapshot_cli_matches_keys_by_canonical_ref(self, tmp_path, capsys, spell):
        published = publish_report(tmp_path, 1)
        make_board(tmp_path, row(1), details=(1,))
        publish_report(tmp_path, 1)
        versions = tmp_path / "versions.json"
        versions.write_text(json.dumps({spell(url(1)): published["reviewed_at"]}))
        args = ["snapshot", "--maigo-root", str(tmp_path), *self.common]
        assert sync.main([*args, "--reviewed-at-file", str(versions)]) == 0
        saved = json.loads((state_dir(tmp_path) / "snapshot.json").read_text())
        assert saved["items"][url(1)]["reviewed_at"] == published["reviewed_at"]
        assert "warning" not in capsys.readouterr().err

    def test_snapshot_cli_warns_on_keys_matching_no_review_row(self, tmp_path, capsys):
        published = publish_report(tmp_path, 1)
        make_board(tmp_path, row(1), details=(1,))
        versions = tmp_path / "versions.json"
        versions.write_text(
            json.dumps({url(1): published["reviewed_at"], url(9): None})
        )
        args = ["snapshot", "--maigo-root", str(tmp_path), *self.common]
        assert sync.main([*args, "--reviewed-at-file", str(versions)]) == 0
        assert url(9) in capsys.readouterr().err
        saved = json.loads((state_dir(tmp_path) / "snapshot.json").read_text())
        assert saved["items"][url(1)]["reviewed_at"] == published["reviewed_at"]

    @pytest.mark.parametrize("value", [[], {url(1): 3}, {url(1): "invalid"}])
    def test_snapshot_cli_rejects_invalid_generations(self, tmp_path, value):
        make_board(tmp_path, row(1), details=(1,))
        versions = tmp_path / "versions.json"
        versions.write_text(json.dumps(value))
        assert (
            sync.main(
                [
                    "snapshot",
                    "--maigo-root",
                    str(tmp_path),
                    *self.common,
                    "--reviewed-at-file",
                    str(versions),
                ]
            )
            == 1
        )
        assert not (state_dir(tmp_path) / "snapshot.json").exists()

    def test_plan_dry_run_prints_json(self, tmp_path, gh, capsys):
        make_board(tmp_path, row(1), details=(1,))
        args = ["plan", "--dry-run", "--no-discovery", "--maigo-root", str(tmp_path)]
        assert sync.main([*args, *self.common]) == 0
        out = json.loads(capsys.readouterr().out)
        assert out["dry_run"] is True and out["lines"][0]["url"] == url(1)

    def test_drop_ack_and_snapshot_subcommands(self, tmp_path, monkeypatch, capsys):
        root = ["--maigo-root", str(tmp_path), *self.common]
        assert sync.main(["drop", "--reason", "aged", url(4), *root]) == 0
        assert json.loads(capsys.readouterr().out)[0]["result"] == "dropped"
        assert ledger_events(tmp_path)[0]["reason"] == "aged"
        published = publish_report(tmp_path, 1)
        payload = json.dumps(
            [
                {
                    "url": url(1),
                    "head": HEAD,
                    "change": "checked",
                    "inferred": False,
                    "reviewed_at": published["reviewed_at"],
                }
            ]
        )
        monkeypatch.setattr("sys.stdin", io.StringIO(payload))
        assert sync.main(["ack", *root]) == 0
        assert json.loads(capsys.readouterr().out)[0]["result"] == "acked"
        make_board(tmp_path, row(1), details=(1,))
        assert sync.main(["snapshot", *root]) == 0
        assert json.loads(capsys.readouterr().out)["count"] == 1


class TestArchive:
    def put_review(self, root: Path, n: int) -> Path:
        path = root / ".maigo" / "review" / str(n)
        path.mkdir(parents=True, exist_ok=True)
        (path / "rubric.md").write_text("# Review rubric: x\n")
        return path

    def test_moves_review_dir_and_detail_file_under_archive(self, tmp_path):
        self.put_review(tmp_path, 7)
        put_detail(tmp_path, 7)
        result = sync.archive_urls(tmp_path, [url(7)], REPO)
        assert result == [
            {
                "url": url(7),
                "id": "7",
                "moved": ["review/7", "i/7.md"],
                "skipped": [],
                "missing": ["pr/7"],
            }
        ]
        archive = tmp_path / ".maigo" / "_archive"
        assert (
            archive / "review" / "7" / "rubric.md"
        ).read_text() == "# Review rubric: x\n"
        assert (archive / "i" / "7.md").is_file()
        assert not (tmp_path / ".maigo" / "review" / "7").exists()
        assert not (tmp_path / ".maigo" / "i" / "7.md").exists()

    def test_moves_own_pr_dir_under_archive(self, tmp_path):
        own = tmp_path / ".maigo" / "pr" / "7"
        own.mkdir(parents=True)
        (own / "reply-draft.md").write_text("# Reply drafts: x (#7)\n")
        result = sync.archive_urls(tmp_path, [url(7)], REPO)[0]
        assert result["moved"] == ["pr/7"]
        assert result["missing"] == ["review/7", "i/7.md"]
        assert (
            tmp_path / ".maigo" / "_archive" / "pr" / "7" / "reply-draft.md"
        ).is_file()
        assert not own.exists()

    def test_archive_relpaths_mirrors_any_group_and_never_overwrites(self, tmp_path):
        maigo = tmp_path / ".maigo"
        (maigo / "issue" / "3").mkdir(parents=True)
        (maigo / "issue" / "3" / "rubric.md").write_text("r\n")
        (maigo / "topic" / "t").mkdir(parents=True)
        (maigo / "topic" / "t" / "plan.md").write_text("p\n")
        (maigo / "_archive" / "topic" / "t").mkdir(parents=True)
        moved, skipped, missing = sync.archive_relpaths(
            tmp_path, ["issue/3", "topic/t", "pr/9"]
        )
        assert moved == ["issue/3"]
        assert skipped == [{"path": "topic/t", "reason": "destination exists"}]
        assert missing == ["pr/9"]
        assert (maigo / "_archive" / "issue" / "3" / "rubric.md").is_file()
        assert (maigo / "topic" / "t" / "plan.md").is_file()

    def test_pr_artifact_groups_cover_both_owner_folders(self):
        assert sync.PR_ARTIFACT_GROUPS == ("review", "pr")

    def test_existing_destination_is_never_overwritten(self, tmp_path):
        self.put_review(tmp_path, 7)
        put_detail(tmp_path, 7)
        kept = tmp_path / ".maigo" / "_archive" / "i" / "7.md"
        kept.parent.mkdir(parents=True)
        kept.write_text("older archive\n")
        result = sync.archive_urls(tmp_path, [url(7)], REPO)[0]
        assert result["moved"] == ["review/7"]
        assert result["skipped"] == [{"path": "i/7.md", "reason": "destination exists"}]
        assert kept.read_text() == "older archive\n"
        assert (tmp_path / ".maigo" / "i" / "7.md").is_file()

    def test_missing_sources_and_bad_urls_are_reported(self, tmp_path):
        foreign = "https://github.com/x/y/pull/3"
        result = sync.archive_urls(tmp_path, [url(8), "not-a-url", foreign], REPO)
        assert result[0] == {
            "url": url(8),
            "id": "8",
            "moved": [],
            "skipped": [],
            "missing": ["review/8", "pr/8", "i/8.md"],
        }
        assert result[1] == {
            "url": "not-a-url",
            "result": "error",
            "message": "不是 issue/PR URL",
        }
        assert result[2]["id"] == "y-3"
        assert not (tmp_path / ".maigo" / "_archive").exists()

    def test_internal_dir_is_untouched(self, tmp_path):
        internal = tmp_path / ".maigo" / "_internal" / "board"
        internal.mkdir(parents=True)
        (internal / "snapshot.json").write_text("{}")
        put_detail(tmp_path, 7)
        before = {k: v for k, v in tree_hash(tmp_path).items() if "_internal" in k}
        sync.archive_urls(tmp_path, [url(7)], REPO)
        after = {k: v for k, v in tree_hash(tmp_path).items() if "_internal" in k}
        assert before == after

    def test_plan_ignores_archived_items(self, tmp_path, gh):
        make_board(tmp_path, row(1), details=(1,))
        self.put_review(tmp_path, 9)
        put_detail(tmp_path, 9)
        before = plan(tmp_path, discovery=False, dry_run=True)
        assert [r["url"] for r in before["removed"]] == [url(9)]
        sync.archive_urls(tmp_path, [url(9)], REPO)
        after = plan(tmp_path, discovery=False, dry_run=True)
        assert after["removed"] == [] and after["errors"] == []
        assert url(9) not in [a["url"] for a in after["additions"]]

    def test_cli(self, tmp_path, capsys):
        put_detail(tmp_path, 7)
        args = ["archive", "--maigo-root", str(tmp_path), *TestCli.common, url(7)]
        assert sync.main(args) == 0
        assert json.loads(capsys.readouterr().out)[0]["moved"] == ["i/7.md"]


class TestFailClosedDeletion:
    @pytest.mark.parametrize(
        "mangled",
        [
            "1. [] 👀 待 review @carol i/2.md — Title 2",
            "1. [ ] 👀 待 review @carol i/2.md — Title 2".replace("1. ", ""),
        ],
    )
    def test_mangled_line_with_detail_path_is_not_a_dd(self, tmp_path, gh, mangled):
        make_board(tmp_path, row(1), row(2), details=(1, 2))
        sync.write_snapshot(tmp_path, REPO, NOW)
        make_board(tmp_path, row(1), mangled)
        result = plan(tmp_path, discovery=False)
        assert result["removed"] == []
        assert result["errors"]
        assert ledger_events(tmp_path) == []

    @pytest.mark.parametrize("state", ["missing", "empty"])
    def test_missing_or_empty_board_does_not_mass_drop(self, tmp_path, gh, state):
        make_board(tmp_path, row(1), row(2), details=(1, 2))
        sync.write_snapshot(tmp_path, REPO, NOW)
        board = tmp_path / ".maigo" / "board.md"
        if state == "missing":
            board.unlink()
        else:
            board.write_text("")
        result = plan(tmp_path, discovery=False)
        assert result["removed"] == []
        assert any("略過 dd" in e for e in result["errors"])
        assert ledger_events(tmp_path) == []


class TestRevive:
    def test_drop_then_revive_clears_exclusion(self, tmp_path, gh):
        make_board(tmp_path, row(1), details=(1,))
        sync.drop_urls(tmp_path, [url(5)], "drop", NOW)
        assert plan(tmp_path, discovery=False)["lines"][0]["excluded"] is False
        out = sync.revive_urls(tmp_path, [url(5, "issues")], "manual", NOW)
        assert out[0]["result"] == "revived"
        state, _ = sync.load_exclusions(state_dir(tmp_path) / "dropped.jsonl")
        assert state[sync.ref_key(url(5))]["excluded"] is False
        make_board(tmp_path, row(5), details=(5,))
        assert plan(tmp_path, discovery=False)["lines"][0]["excluded"] is False

    def test_revive_of_non_excluded_writes_nothing(self, tmp_path):
        out = sync.revive_urls(tmp_path, [url(5)], "manual", NOW)
        assert out[0]["result"] == "not_excluded"
        assert ledger_events(tmp_path) == []

    def test_cli_revive(self, tmp_path, capsys):
        root = ["--maigo-root", str(tmp_path), "--repo", REPO, "--you", YOU]
        sync.drop_urls(tmp_path, [url(5)], "drop", NOW)
        assert sync.main(["revive", "--reason", "manual", url(5), *root]) == 0
        assert json.loads(capsys.readouterr().out)[0]["result"] == "revived"


def test_dd_is_dated_at_snapshot_so_a_request_before_refresh_revives(tmp_path, gh):
    make_board(tmp_path, row(1), row(2), details=(1, 2))
    sync.write_snapshot(tmp_path, REPO, NOW - timedelta(hours=2))
    make_board(tmp_path, row(1))
    gh.requested = [pr(2)]
    gh.timeline = {
        2: [TestIsRerequested.event(YOU, (NOW - timedelta(hours=1)).isoformat())]
    }
    result = plan(tmp_path)
    assert [r["url"] for r in result["removed"]] == [url(2)]
    assert [r["url"] for r in result["revived"]] == [url(2)]
    assert [a["url"] for a in result["additions"]] == [url(2)]


class TestBoardTextAndTimes:
    def test_board_text_takes_precedence_over_disk(self, tmp_path, gh):
        make_board(tmp_path, row(1), details=(1,))
        override = board_text(row(2))
        put_detail(tmp_path, 2)
        result = plan(tmp_path, discovery=False, board_text=override)
        assert [line["url"] for line in result["lines"]] == [url(2)]

    def test_parse_header_extracts_repo(self):
        assert sync.parse_header(board_text(row(1)))["repo"] == REPO
        assert sync.parse_header("# Work Board\n")["repo"] is None
        assert sync.parse_header("")["raw"] == ""

    def test_removed_carries_the_snapshot_time_and_revived_carries_now(
        self, tmp_path, gh
    ):
        make_board(tmp_path, row(1), row(2), details=(1, 2))
        written = NOW - timedelta(hours=2)
        sync.write_snapshot(tmp_path, REPO, written)
        make_board(tmp_path, row(1))
        gh.requested = [pr(2)]
        gh.timeline = {
            2: [TestIsRerequested.event(YOU, (NOW - timedelta(hours=1)).isoformat())]
        }
        result = plan(tmp_path)
        assert result["removed"][0]["at"] == written.isoformat()
        assert result["revived"][0]["at"] == NOW.isoformat()


class TestAckDryRun:
    def item(self, reviewed_at, change="checked"):
        return {
            "url": url(1),
            "head": HEAD,
            "change": change,
            "inferred": False,
            "reviewed_at": reviewed_at,
        }

    def test_dry_run_leaves_report_bytes_and_simulates_the_ack(self, tmp_path):
        published = publish_report(tmp_path, 1)
        path = Path(published["path"])
        before = path.read_bytes()
        [result] = sync.ack_items(
            tmp_path,
            REPO,
            YOU,
            [self.item(published["reviewed_at"])],
            dry_run=True,
            now=NOW,
        )
        assert path.read_bytes() == before
        assert result["result"] == "acked"
        simulated = result["simulated_review"]
        assert simulated["acknowledged_by"] == YOU
        assert simulated["acknowledged_at"] == NOW.isoformat()

    def test_dry_run_unack_simulates_removal(self, tmp_path):
        published = publish_report(tmp_path, 1)
        path = Path(published["path"])
        sync.ack_items(tmp_path, REPO, YOU, [self.item(published["reviewed_at"])])
        before = path.read_bytes()
        [result] = sync.ack_items(
            tmp_path,
            REPO,
            YOU,
            [self.item(published["reviewed_at"], "unchecked")],
            dry_run=True,
        )
        assert path.read_bytes() == before
        assert result["result"] == "unacked"
        assert "acknowledged_at" not in result["simulated_review"]


def _parse_own_line(field: str) -> dict:
    line = f"- [ ] 🔀 等 review @me{field} — Fix retry i/1.md"
    return sync.parse_board(f"## ⏳ 等別人（1）\n{line}\n")


@pytest.mark.parametrize(
    "field,branch,checkout",
    [
        (" 🌿fix-retry 📂", "fix-retry", "📂"),
        (" 🌿fix/retry 📂fix-retry", "fix/retry", "📂fix-retry"),
        (" 🌿fix-retry 無worktree", "fix-retry", "無worktree"),
        (" 🌿fix-retry 本機無", "fix-retry", "本機無"),
        (" 🌿fix-retry", "fix-retry", None),
    ],
)
def test_branch_field_parses_every_marker(field, branch, checkout):
    parsed = _parse_own_line(field)
    assert parsed["errors"] == []
    (line,) = parsed["lines"]
    assert (line["branch"], line["checkout"]) == (branch, checkout)
    assert (line["detail"], line["title"]) == ("i/1.md", "Fix retry")


def test_line_without_branch_field_parses_as_before():
    parsed = _parse_own_line(" 💤")
    assert parsed["errors"] == []
    (line,) = parsed["lines"]
    assert (line["branch"], line["checkout"]) == (None, None)
    assert (line["author"], line["badges"], line["detail"], line["title"]) == (
        "me",
        ["💤"],
        "i/1.md",
        "Fix retry",
    )


@pytest.mark.parametrize("field", [" 🌿x 亂寫", " 📂x", " 無worktree"])
def test_unknown_checkout_marker_is_an_error(field):
    parsed = _parse_own_line(field)
    assert parsed["lines"] == []
    assert len(parsed["errors"]) == 1
