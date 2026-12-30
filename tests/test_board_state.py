"""Tests for scripts.board_state — the Work Board state machine's single source of truth."""

from __future__ import annotations

import io
import itertools
import json
import os
import time
from datetime import datetime, timezone

import pytest

from scripts import board_state as bs

YOU = "octocat"


def _classify(item_type, gh_meta, prior_status):
    return bs.classify(item_type, gh_meta, prior_status, you=YOU)


# ---------------------------------------------------------------------------
# 🐛 issue — table rows from skills/work-board/references/classification.md (§2)
# ---------------------------------------------------------------------------


class TestClassifyIssue:
    def test_closed_state_wins_regardless_of_prior(self):
        result = _classify(bs.ItemType.ISSUE, {"state": "CLOSED"}, bs.BoardStatus.READY)
        assert result.status is bs.BoardStatus.CLOSED
        assert result.section is bs.Section.DONE
        assert result.rank is bs.Rank.P9

    @pytest.mark.parametrize("verdict", [bs.BoardStatus.DUP, bs.BoardStatus.CLOSE])
    def test_dup_and_close_verdicts_are_sticky_terminal(self, verdict):
        result = _classify(bs.ItemType.ISSUE, {"state": "OPEN"}, verdict)
        assert result.status is verdict
        assert result.section is bs.Section.DONE
        assert result.rank is bs.Rank.P9

    def test_no_prior_verdict_falls_to_pending_triage(self):
        result = _classify(bs.ItemType.ISSUE, {"state": "OPEN"}, None)
        assert result.status is bs.BoardStatus.PENDING_TRIAGE
        assert result.section is bs.Section.NEXT
        assert result.rank is bs.Rank.P6
        assert result.next_action == "/maigo:triage-issue <n>"

    def test_ready_with_no_assignee_stays_ready(self):
        gh_meta = {"state": "OPEN", "assignees": []}
        result = _classify(bs.ItemType.ISSUE, gh_meta, bs.BoardStatus.READY)
        assert result.status is bs.BoardStatus.READY
        assert result.section is bs.Section.NEXT
        assert result.rank is bs.Rank.P7
        assert result.next_action == "/maigo:take-issue <n>"

    def test_ready_with_you_assigned_stays_ready(self):
        gh_meta = {"state": "OPEN", "assignees": [{"login": YOU}]}
        result = _classify(bs.ItemType.ISSUE, gh_meta, bs.BoardStatus.READY)
        assert result.status is bs.BoardStatus.READY

    def test_in_progress_is_sticky_and_p5_rank(self):
        gh_meta = {"state": "OPEN"}
        result = _classify(bs.ItemType.ISSUE, gh_meta, bs.BoardStatus.IN_PROGRESS)
        assert result.status is bs.BoardStatus.IN_PROGRESS
        assert result.section is bs.Section.NEXT
        assert result.rank is bs.Rank.P5

    def test_new_activity_after_your_last_comment_is_new_reply(self):
        gh_meta = {
            "state": "OPEN",
            "assignees": [],
            "author": {"login": "carol"},
            "createdAt": "2026-01-01T00:00:00Z",
            "comments": [
                {"author": {"login": YOU}, "createdAt": "2026-01-02T00:00:00Z"},
                {"author": {"login": "carol"}, "createdAt": "2026-01-03T00:00:00Z"},
            ],
        }
        result = _classify(bs.ItemType.ISSUE, gh_meta, bs.BoardStatus.NEEDS_INFO)
        assert result.status is bs.BoardStatus.NEW_REPLY
        assert result.section is bs.Section.NEXT
        assert result.rank is bs.Rank.P2
        assert result.next_action == "/maigo:triage-issue <n>"

    def test_needs_info_when_your_comment_has_no_reply(self):
        gh_meta = {
            "state": "OPEN",
            "assignees": [],
            "author": {"login": "carol"},
            "createdAt": "2026-01-01T00:00:00Z",
            "comments": [
                {"author": {"login": YOU}, "createdAt": "2026-01-02T00:00:00Z"},
            ],
        }
        result = _classify(bs.ItemType.ISSUE, gh_meta, bs.BoardStatus.NEW_REPLY)
        assert result.status is bs.BoardStatus.NEEDS_INFO
        assert result.section is bs.Section.WAITING
        assert result.rank is bs.Rank.P8


# ---------------------------------------------------------------------------
# 🔀 你的 PR — recomputed purely from gh_meta each refresh, prior_status ignored
# ---------------------------------------------------------------------------


class TestClassifyOwnPr:
    def test_merged_at_wins(self):
        result = _classify(
            bs.ItemType.OWN_PR, {"mergedAt": "2026-01-01T00:00:00Z"}, None
        )
        assert result.status is bs.BoardStatus.MERGED
        assert result.section is bs.Section.DONE
        assert result.rank is bs.Rank.P9

    def test_merged_state_wins(self):
        result = _classify(bs.ItemType.OWN_PR, {"state": "MERGED"}, None)
        assert result.status is bs.BoardStatus.MERGED

    def test_closed_state(self):
        result = _classify(bs.ItemType.OWN_PR, {"state": "CLOSED"}, None)
        assert result.status is bs.BoardStatus.CLOSED

    def test_draft_is_wip(self):
        gh_meta = {"state": "OPEN", "isDraft": True}
        result = _classify(bs.ItemType.OWN_PR, gh_meta, None)
        assert result.status is bs.BoardStatus.WIP
        assert result.section is bs.Section.NEXT
        assert result.rank is bs.Rank.P5

    def test_conflicting_mergeable_is_blocked(self):
        gh_meta = {"state": "OPEN", "isDraft": False, "mergeable": "CONFLICTING"}
        result = _classify(bs.ItemType.OWN_PR, gh_meta, None)
        assert result.status is bs.BoardStatus.CONFLICT
        assert result.section is bs.Section.NEXT
        assert result.rank is bs.Rank.P1
        assert result.next_action == "/maigo:address-comments"

    def test_unknown_mergeable_does_not_false_positive_conflict(self):
        gh_meta = {
            "state": "OPEN",
            "isDraft": False,
            "mergeable": "UNKNOWN",
            "statusCheckRollup": [{"conclusion": "FAILURE"}],
        }
        result = _classify(bs.ItemType.OWN_PR, gh_meta, None)
        assert result.status is bs.BoardStatus.CI_RED
        assert result.rank is bs.Rank.P1

    def test_changes_requested_is_blocked(self):
        gh_meta = {
            "state": "OPEN",
            "isDraft": False,
            "mergeable": "MERGEABLE",
            "statusCheckRollup": [],
            "reviewDecision": "CHANGES_REQUESTED",
        }
        result = _classify(bs.ItemType.OWN_PR, gh_meta, None)
        assert result.status is bs.BoardStatus.CHANGES_REQUESTED
        assert result.rank is bs.Rank.P1
        assert result.next_action == "/maigo:address-comments"

    def test_new_comment_after_your_last_activity(self):
        gh_meta = {
            "state": "OPEN",
            "isDraft": False,
            "mergeable": "MERGEABLE",
            "statusCheckRollup": [],
            "author": {"login": YOU},
            "createdAt": "2026-01-01T00:00:00Z",
            "comments": [
                {"author": {"login": "carol"}, "createdAt": "2026-01-02T00:00:00Z"}
            ],
        }
        result = _classify(bs.ItemType.OWN_PR, gh_meta, None)
        assert result.status is bs.BoardStatus.NEW_COMMENT
        assert result.section is bs.Section.NEXT
        assert result.rank is bs.Rank.P2
        assert result.next_action == "/maigo:address-comments"

    def test_approved_and_ci_green_is_mergeable(self):
        gh_meta = {
            "state": "OPEN",
            "isDraft": False,
            "mergeable": "MERGEABLE",
            "statusCheckRollup": [{"conclusion": "SUCCESS"}],
            "reviewDecision": "APPROVED",
            "author": {"login": YOU},
            "createdAt": "2026-01-01T00:00:00Z",
        }
        result = _classify(bs.ItemType.OWN_PR, gh_meta, None)
        assert result.status is bs.BoardStatus.MERGEABLE
        assert result.section is bs.Section.NEXT
        assert result.rank is bs.Rank.P3

    def test_ci_pending(self):
        gh_meta = {
            "state": "OPEN",
            "isDraft": False,
            "mergeable": "MERGEABLE",
            "statusCheckRollup": [{"status": "IN_PROGRESS"}],
            "author": {"login": YOU},
            "createdAt": "2026-01-01T00:00:00Z",
        }
        result = _classify(bs.ItemType.OWN_PR, gh_meta, None)
        assert result.status is bs.BoardStatus.CI_PENDING
        assert result.section is bs.Section.WAITING
        assert result.rank is bs.Rank.P8

    def test_default_is_awaiting_review(self):
        gh_meta = {
            "state": "OPEN",
            "isDraft": False,
            "mergeable": "MERGEABLE",
            "statusCheckRollup": [],
            "author": {"login": YOU},
            "createdAt": "2026-01-01T00:00:00Z",
        }
        result = _classify(bs.ItemType.OWN_PR, gh_meta, None)
        assert result.status is bs.BoardStatus.AWAITING_REVIEW
        assert result.section is bs.Section.WAITING
        assert result.rank is bs.Rank.P8

    @pytest.mark.parametrize(
        ("rollup", "expected"),
        [
            pytest.param([{"state": "SUCCESS", "conclusion": None}], "green", id="ok"),
            pytest.param(
                [
                    {
                        "__typename": "StatusContext",
                        "state": "SUCCESS",
                        "conclusion": None,
                    }
                ],
                "green",
                id="ok-typename",
            ),
            pytest.param([{"state": "PENDING", "conclusion": None}], "pending", id="p"),
            pytest.param([{"state": "EXPECTED"}], "pending", id="expected"),
            pytest.param([{"state": "FAILURE", "conclusion": None}], "red", id="fail"),
            pytest.param([{"state": "ERROR"}], "red", id="error"),
            pytest.param(
                [
                    {"state": "SUCCESS", "conclusion": None},
                    {"__typename": "CheckRun", "status": "QUEUED", "conclusion": None},
                ],
                "pending",
                id="ok-context-queued-run",
            ),
            pytest.param(
                [
                    {"state": "SUCCESS", "conclusion": None},
                    {"status": "COMPLETED", "conclusion": "SUCCESS"},
                    {"status": "COMPLETED", "conclusion": "SKIPPED"},
                ],
                "green",
                id="ok-context-ok-runs",
            ),
        ],
    )
    def test_ci_status_status_context(self, rollup, expected):
        assert bs._ci_status(rollup) == expected

    def test_successful_status_context_is_awaiting_review_not_ci_pending(self):
        gh_meta = {
            "state": "OPEN",
            "isDraft": False,
            "mergeable": "MERGEABLE",
            "statusCheckRollup": [
                {"state": "SUCCESS", "conclusion": None},
                {"status": "COMPLETED", "conclusion": "SUCCESS"},
                {"status": "COMPLETED", "conclusion": "SKIPPED"},
            ],
            "author": {"login": YOU},
            "createdAt": "2026-01-01T00:00:00Z",
        }
        result = _classify(bs.ItemType.OWN_PR, gh_meta, None)
        assert result.status is bs.BoardStatus.AWAITING_REVIEW

    @staticmethod
    def _meta(author="carol", **extra):
        meta = {
            "state": "OPEN",
            "isDraft": False,
            "mergeable": "MERGEABLE",
            "statusCheckRollup": [],
            "createdAt": "2026-01-01T00:00:00Z",
        }
        if author is not None:
            meta["author"] = {"login": author}
        meta.update(extra)
        return meta

    def test_other_author_awaiting_review_is_taken_over(self):
        result = _classify(bs.ItemType.OWN_PR, self._meta(), None)
        assert result.status is bs.BoardStatus.TAKEN_OVER
        assert result.section is bs.Section.NEXT
        assert result.rank is bs.Rank.P5

    def test_other_author_ci_pending_is_taken_over(self):
        gh_meta = self._meta(
            statusCheckRollup=[{"status": "IN_PROGRESS"}],
            comments=[{"author": {"login": YOU}, "createdAt": "2026-01-02T00:00:00Z"}],
        )
        result = _classify(bs.ItemType.OWN_PR, gh_meta, None)
        assert result.status is bs.BoardStatus.TAKEN_OVER
        assert result.section is bs.Section.NEXT

    def test_other_author_ci_red_keeps_ci_red(self):
        gh_meta = self._meta(statusCheckRollup=[{"conclusion": "FAILURE"}])
        result = _classify(bs.ItemType.OWN_PR, gh_meta, None)
        assert result.status is bs.BoardStatus.CI_RED
        assert result.rank is bs.Rank.P1

    def test_missing_author_stays_awaiting_review(self):
        result = _classify(bs.ItemType.OWN_PR, self._meta(author=None), None)
        assert result.status is bs.BoardStatus.AWAITING_REVIEW
        assert result.section is bs.Section.WAITING

    def test_empty_you_stays_awaiting_review(self):
        result = bs.classify(bs.ItemType.OWN_PR, self._meta(), None, you="")
        assert result.status is bs.BoardStatus.AWAITING_REVIEW
        assert result.section is bs.Section.WAITING


# ---------------------------------------------------------------------------
# 👀 在審的 PR — rebuilt table
# ---------------------------------------------------------------------------


def _review(
    state="APPROVED",
    login="kaxil",
    association="MEMBER",
    at="2026-09-02T00:00:00Z",
    **kw,
):
    return {
        "author": {"login": login},
        "authorAssociation": association,
        "state": state,
        "submittedAt": at,
        **kw,
    }


def _own_meta(*reviews, **kw):
    return {
        "state": "OPEN",
        "author": {"login": "me"},
        "reviewDecision": "",
        "reviews": list(reviews),
        **kw,
    }


def _own_approved(meta) -> bool:
    return bs.own_pr_approved(bs.ItemType.OWN_PR, bs.BoardStatus.AWAITING_REVIEW, meta)


class TestOwnPrApproved:
    @pytest.mark.parametrize("association", ["MEMBER", "OWNER", "COLLABORATOR"])
    def test_member_approval_counts_when_review_decision_is_empty(self, association):
        meta = _own_meta(_review(association=association))
        plain = bs.classify(bs.ItemType.OWN_PR, _own_meta(), None, you="me")
        result = bs.classify(bs.ItemType.OWN_PR, meta, None, you="me")
        assert _own_approved(meta) is True
        assert result.section is bs.Section.NEXT
        assert (result.status, result.rank) == (plain.status, plain.rank)
        assert plain.section is bs.Section.WAITING

    @pytest.mark.parametrize("association", ["CONTRIBUTOR", "NONE", None])
    def test_approval_without_write_access_does_not_count(self, association):
        review = _review(association=association)
        if association is None:
            del review["authorAssociation"]
        assert _own_approved(_own_meta(review)) is False

    def test_same_reviewer_changes_requested_after_approval_revokes_it(self):
        meta = _own_meta(
            _review(),
            _review("CHANGES_REQUESTED", at="2026-09-03T00:00:00Z"),
        )
        assert _own_approved(meta) is False

    def test_dismissed_review_does_not_count(self):
        assert _own_approved(_own_meta(_review("DISMISSED"))) is False

    def test_comment_after_approval_keeps_it(self):
        meta = _own_meta(
            _review(), _review("COMMENTED", at="2026-09-03T00:00:00Z")
        )  # fmt: skip
        assert _own_approved(meta) is True

    def test_approval_on_an_old_head_still_counts(self):
        meta = _own_meta(_review(commit={"oid": "a" * 40}), headRefOid="b" * 40)
        assert _own_approved(meta) is True

    @pytest.mark.parametrize("newest_listed_first", [True, False])
    @pytest.mark.parametrize(
        ("newest", "oldest", "expected"),
        [
            ("APPROVED", "CHANGES_REQUESTED", True),
            ("CHANGES_REQUESTED", "APPROVED", False),
        ],
    )
    def test_latest_review_wins_regardless_of_list_order(
        self, newest, oldest, expected, newest_listed_first
    ):
        # as strings the +08:00 stamp sorts later, as instants it is an hour earlier
        reviews = [
            _review(newest, at="2026-09-03T01:00:00Z"),
            _review(oldest, at="2026-09-03T08:00:00+08:00"),
        ]
        if not newest_listed_first:
            reviews.reverse()
        assert _own_approved(_own_meta(*reviews)) is expected

    def test_another_reviewers_change_request_blocks_the_mark(self):
        meta = _own_meta(_review(), _review("CHANGES_REQUESTED", login="dave"))
        assert _own_approved(meta) is False

    def test_review_without_author_is_skipped(self):
        meta = _own_meta({**_review("CHANGES_REQUESTED"), "author": None}, _review())
        assert _own_approved(meta) is True

    @pytest.mark.parametrize("reviews", [[], None])
    def test_review_decision_overrides_reviews(self, reviews):
        approved = _own_meta(reviewDecision="APPROVED", reviews=reviews)
        blocked = _own_meta(_review(), reviewDecision="CHANGES_REQUESTED")
        assert _own_approved(approved) is True
        assert _own_approved(blocked) is False

    @pytest.mark.parametrize(
        ("meta", "status"),
        [
            ({}, "等 review"),
            ({"reviewDecision": "APPROVED"}, "可合併"),
            ({"mergeable": "CONFLICTING"}, "有衝突"),
            ({"statusCheckRollup": [{"conclusion": "FAILURE"}]}, "CI 紅"),
            ({"isDraft": True}, "WIP"),
            ({"author": {"login": "someone"}}, "接棒"),
        ],
    )
    def test_approved_waiting_statuses_move_to_next(self, meta, status):
        (result,) = bs.evaluate_items(
            [{"type": "🔀", "gh_meta": _own_meta(_review(), **meta)}],
            you="me",
            repo="o/r",
            maigo_root="",
            now=datetime(2026, 9, 4, tzinfo=timezone.utc),
        )
        assert (result["status"], result["section"]) == (status, "🎯")
        assert result["badges"] == ["👍"]

    @pytest.mark.parametrize("decision", ["", "APPROVED"])
    def test_approved_ci_pending_stays_waiting(self, decision):
        meta = _own_meta(
            _review(),
            reviewDecision=decision,
            statusCheckRollup=[{"status": "IN_PROGRESS"}],
        )
        (result,) = bs.evaluate_items(
            [{"type": "🔀", "gh_meta": meta}],
            you="me",
            repo="o/r",
            maigo_root="",
            now=datetime(2026, 9, 4, tzinfo=timezone.utc),
        )
        assert (result["status"], result["section"]) == ("CI 等待", "⏳")
        assert result["badges"] == ["👍"]

    @pytest.mark.parametrize(
        ("item_type", "meta"),
        [
            ("👀", {"author": {"login": "carol"}}),
            ("🐛", {}),
            ("🔀", {"state": "MERGED"}),
            ("🔀", {"state": "CLOSED"}),
        ],
    )
    def test_approval_ignored_for_review_prs_issues_and_closed(self, item_type, meta):
        def evaluate(gh_meta):
            (result,) = bs.evaluate_items(
                [{"type": item_type, "gh_meta": gh_meta}],
                you="me",
                repo="o/r",
                maigo_root="",
                now=datetime(2026, 9, 4, tzinfo=timezone.utc),
            )
            return result["section"], result["badges"]

        section, badges = evaluate(_own_meta(_review(), **meta))
        assert "👍" not in badges
        assert section == evaluate(_own_meta(**meta))[0]


class TestClassifyReviewPr:
    def test_merged(self):
        result = _classify(
            bs.ItemType.REVIEW_PR, {"mergedAt": "2026-01-01T00:00:00Z"}, None
        )
        assert result.status is bs.BoardStatus.MERGED

    def test_closed(self):
        result = _classify(bs.ItemType.REVIEW_PR, {"state": "CLOSED"}, None)
        assert result.status is bs.BoardStatus.CLOSED

    def test_others_draft_is_waiting(self):
        gh_meta = {"state": "OPEN", "isDraft": True}
        result = _classify(bs.ItemType.REVIEW_PR, gh_meta, None)
        assert result.status is bs.BoardStatus.OTHERS_DRAFT
        assert result.section is bs.Section.WAITING
        assert result.rank is bs.Rank.P8

    def test_never_reviewed_is_pending_review(self):
        gh_meta = {
            "state": "OPEN",
            "isDraft": False,
            "author": {"login": "carol"},
            "createdAt": "2026-01-01T00:00:00Z",
            "reviews": [],
            "comments": [],
        }
        result = _classify(bs.ItemType.REVIEW_PR, gh_meta, None)
        assert result.status is bs.BoardStatus.PENDING_REVIEW
        assert result.section is bs.Section.REVIEW
        assert result.rank is bs.Rank.P4
        assert result.next_action == "/maigo:review <n>"

    def test_author_activity_after_your_review_is_ball_back(self):
        gh_meta = {
            "state": "OPEN",
            "isDraft": False,
            "author": {"login": "carol"},
            "createdAt": "2026-01-01T00:00:00Z",
            "reviews": [
                {"author": {"login": YOU}, "submittedAt": "2026-01-02T00:00:00Z"}
            ],
            "comments": [
                {"author": {"login": "carol"}, "createdAt": "2026-01-03T00:00:00Z"}
            ],
        }
        result = _classify(bs.ItemType.REVIEW_PR, gh_meta, bs.BoardStatus.BLOCKED)
        assert result.status is bs.BoardStatus.BALL_BACK
        assert result.section is bs.Section.REVIEW
        assert result.rank is bs.Rank.P2
        assert result.next_action == "/maigo:review <n>"

    @pytest.mark.parametrize(
        "verdict",
        [
            bs.BoardStatus.BLOCKED,
            bs.BoardStatus.NEEDS_CHANGES,
            bs.BoardStatus.APPROVE_WITH_NITS,
            bs.BoardStatus.APPROVE,
        ],
    )
    def test_verdict_retained_when_no_new_author_activity(self, verdict):
        gh_meta = {
            "state": "OPEN",
            "isDraft": False,
            "author": {"login": "carol"},
            "createdAt": "2026-01-01T00:00:00Z",
            "reviews": [
                {"author": {"login": YOU}, "submittedAt": "2026-01-02T00:00:00Z"}
            ],
            "comments": [],
        }
        result = _classify(bs.ItemType.REVIEW_PR, gh_meta, verdict)
        assert result.status is verdict
        assert result.section is bs.Section.WAITING
        assert result.rank is bs.Rank.P8

    def test_unposted_verdict_when_review_not_posted(self):
        """Prior 是 active verdict，但 `reviews` 裡沒有你貼出的項目 → 待送出（P1）。"""
        gh_meta = {
            "state": "OPEN",
            "isDraft": False,
            "author": {"login": "carol"},
            "createdAt": "2026-01-01T00:00:00Z",
            "reviews": [],
            "comments": [],
        }
        result = _classify(bs.ItemType.REVIEW_PR, gh_meta, bs.BoardStatus.APPROVE)
        assert result.status is bs.BoardStatus.UNPOSTED_VERDICT
        assert result.section is bs.Section.REVIEW
        assert result.rank is bs.Rank.P1
        assert (
            result.next_action
            == "gh pr review <n> --comment --body-file <review-draft>"
        )

    def test_unposted_verdict_not_triggered_when_review_already_posted(self):
        """反向 case：`reviews` 裡已有你貼出的項目 → 不判 待送出，維持原 verdict。"""
        gh_meta = {
            "state": "OPEN",
            "isDraft": False,
            "author": {"login": "carol"},
            "createdAt": "2026-01-01T00:00:00Z",
            "reviews": [
                {"author": {"login": YOU}, "submittedAt": "2026-01-02T00:00:00Z"}
            ],
            "comments": [],
        }
        result = _classify(bs.ItemType.REVIEW_PR, gh_meta, bs.BoardStatus.APPROVE)
        assert result.status is bs.BoardStatus.APPROVE


class TestClassifyReviewPrLocalVerdictAt:
    """
    `local_verdict_at`（本地 review 報告產生時間）用來區分「這次本地審完還沒貼」
    與「幾個月前貼過舊 review、現在該重審」——2026-09-29 board 誤判實例：舊
    review 蓋掉了「待送出」訊號。
    """

    def test_stale_review_before_local_verdict_is_unposted(self):
        """(a) 你送過的唯一一筆 review 早於這次本地 verdict 產生時間 → 待送出。"""
        gh_meta = {
            "state": "OPEN",
            "isDraft": False,
            "author": {"login": "carol"},
            "createdAt": "2026-01-01T00:00:00Z",
            "reviews": [
                {"author": {"login": YOU}, "submittedAt": "2026-01-02T00:00:00Z"}
            ],
            "comments": [],
        }
        result = bs.classify(
            bs.ItemType.REVIEW_PR,
            gh_meta,
            bs.BoardStatus.APPROVE,
            you=YOU,
            local_verdict_at="2026-09-29T00:00:00Z",
        )
        assert result.status is bs.BoardStatus.UNPOSTED_VERDICT
        assert result.section is bs.Section.REVIEW
        assert result.rank is bs.Rank.P1

    def test_review_after_local_verdict_with_no_author_activity_keeps_verdict(self):
        """(b) review 晚於本地 verdict 產生時間，作者之後無活動 → 保留原 verdict。"""
        gh_meta = {
            "state": "OPEN",
            "isDraft": False,
            "author": {"login": "carol"},
            "createdAt": "2026-01-01T00:00:00Z",
            "reviews": [
                {"author": {"login": YOU}, "submittedAt": "2026-09-29T12:00:00Z"}
            ],
            "comments": [],
        }
        result = bs.classify(
            bs.ItemType.REVIEW_PR,
            gh_meta,
            bs.BoardStatus.APPROVE,
            you=YOU,
            local_verdict_at="2026-09-29T00:00:00Z",
        )
        assert result.status is bs.BoardStatus.APPROVE
        assert result.section is bs.Section.WAITING
        assert result.rank is bs.Rank.P8

    def test_review_after_local_verdict_with_author_activity_is_ball_back(self):
        """(c) review 晚於本地 verdict 產生時間，且之後作者有新活動 → 回你的球。"""
        gh_meta = {
            "state": "OPEN",
            "isDraft": False,
            "author": {"login": "carol"},
            "createdAt": "2026-01-01T00:00:00Z",
            "reviews": [
                {"author": {"login": YOU}, "submittedAt": "2026-09-29T12:00:00Z"}
            ],
            "comments": [
                {"author": {"login": "carol"}, "createdAt": "2026-09-29T13:00:00Z"}
            ],
        }
        result = bs.classify(
            bs.ItemType.REVIEW_PR,
            gh_meta,
            bs.BoardStatus.APPROVE,
            you=YOU,
            local_verdict_at="2026-09-29T00:00:00Z",
        )
        assert result.status is bs.BoardStatus.BALL_BACK
        assert result.section is bs.Section.REVIEW
        assert result.rank is bs.Rank.P2

    def test_missing_local_verdict_at_keeps_legacy_behavior(self):
        """(d) 欄位缺席（`None`）→ 行為與現行一致：任一貼過的 review 都算已送出。"""
        gh_meta = {
            "state": "OPEN",
            "isDraft": False,
            "author": {"login": "carol"},
            "createdAt": "2026-01-01T00:00:00Z",
            "reviews": [
                {"author": {"login": YOU}, "submittedAt": "2026-01-02T00:00:00Z"}
            ],
            "comments": [],
        }
        result = bs.classify(
            bs.ItemType.REVIEW_PR,
            gh_meta,
            bs.BoardStatus.APPROVE,
            you=YOU,
            local_verdict_at=None,
        )
        assert result.status is bs.BoardStatus.APPROVE


# ---------------------------------------------------------------------------
# Transition property test: classify() 輸出必須 ∈ ALLOWED_TRANSITIONS[prior]
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "change,expected",
    [
        ({}, bs.BoardStatus.REVIEWED),
        ({"headRefOid": "new-head"}, bs.BoardStatus.BALL_BACK),
        (
            {
                "comments": [
                    {"author": {"login": "carol"}, "createdAt": "2026-01-04T00:00:00Z"}
                ]
            },
            bs.BoardStatus.BALL_BACK,
        ),
        (
            {"commits": [{"committedDate": "2026-01-04T00:00:00Z"}]},
            bs.BoardStatus.BALL_BACK,
        ),
        (
            {
                "comments": [
                    {"author": {"login": YOU}, "createdAt": "2026-01-04T00:00:00Z"}
                ]
            },
            bs.BoardStatus.REVIEWED,
        ),
        ({"isDraft": True}, bs.BoardStatus.OTHERS_DRAFT),
        ({"state": "CLOSED"}, bs.BoardStatus.CLOSED),
        ({"state": "MERGED"}, bs.BoardStatus.MERGED),
    ],
)
def test_local_read_marker_waits_until_new_author_activity(change, expected):
    gh_meta = {
        "state": "OPEN",
        "headRefOid": "same-head",
        "author": {"login": "carol"},
        **change,
    }
    review = {
        "reviewed_at": "2026-01-02T00:00:00Z",
        "head_sha": "same-head",
        "acknowledged_at": "2026-01-03T00:00:00Z",
        "acknowledged_by": YOU,
    }
    result = bs.classify(
        bs.ItemType.REVIEW_PR, gh_meta, bs.BoardStatus.REVIEWED, YOU, review=review
    )
    assert result.status is expected


def test_someone_elses_acknowledgement_does_not_complete_your_review():
    review = {
        "reviewed_at": "2026-01-02T00:00:00Z",
        "acknowledged_at": "2026-01-03T00:00:00Z",
        "acknowledged_by": "someone-else",
    }
    result = bs.classify(
        bs.ItemType.REVIEW_PR, {"state": "OPEN"}, None, YOU, review=review
    )
    assert result.status is bs.BoardStatus.UNPOSTED_VERDICT


@pytest.mark.parametrize(
    "prior", [bs.BoardStatus.UNPOSTED_VERDICT, bs.BoardStatus.BALL_BACK, None]
)
def test_submitted_review_no_longer_sticks_in_action_queue(prior):
    gh_meta = {
        "reviews": [
            {
                "author": {"login": YOU},
                "state": "APPROVED",
                "submittedAt": "2026-01-03T00:00:00Z",
            }
        ]
    }
    result = bs.classify(bs.ItemType.REVIEW_PR, gh_meta, prior, YOU)
    assert result.section is bs.Section.WAITING


@pytest.mark.parametrize("state", ["PENDING", "DISMISSED"])
def test_unsubmitted_or_dismissed_review_does_not_count_as_posted(state):
    gh_meta = {
        "reviews": [
            {
                "author": {"login": YOU},
                "state": state,
                "submittedAt": "2026-01-03T00:00:00Z",
            }
        ]
    }
    result = bs.classify(bs.ItemType.REVIEW_PR, gh_meta, bs.BoardStatus.APPROVE, YOU)
    assert result.status is bs.BoardStatus.UNPOSTED_VERDICT


def test_review_view_filters_and_orders_mixed_board_without_losing_metadata(
    monkeypatch, capsys
):
    items = [
        {
            "type": "👀",
            "gh_meta": {"title": "First review", "author": {"login": "alice"}},
        },
        {"type": "🔀", "gh_meta": {"title": "My PR", "isDraft": True}},
        {"type": "👀", "gh_meta": {"title": "Closed", "state": "CLOSED"}},
        {"type": "👀", "gh_meta": {"title": "Draft", "isDraft": True}},
        {
            "type": "👀",
            "gh_meta": {"title": "Report ready"},
            "review": {"reviewed_at": "2026-01-01T00:00:00Z"},
        },
        {
            "type": "👀",
            "gh_meta": {"title": "New push", "headRefOid": "new"},
            "review": {"head_sha": "old"},
        },
    ]
    payload = json.dumps(items)
    monkeypatch.setattr("sys.stdin", io.StringIO(payload))
    assert bs.main(["--you", YOU, "--reviews"]) == 0
    filtered = json.loads(capsys.readouterr().out)
    assert [row["title"] for row in filtered] == [
        "Report ready",
        "New push",
        "First review",
    ]
    assert filtered[0]["last_reviewed_at"] == "2026-01-01T00:00:00Z"
    assert filtered[0]["review_time_source"] == "report"
    assert filtered[2]["author"] == "alice"
    monkeypatch.setattr("sys.stdin", io.StringIO(payload))
    assert bs.main(["--you", YOU]) == 0
    assert len(json.loads(capsys.readouterr().out)) == len(items)


_ISSUE_GH_META_SCENARIOS = [
    {"state": "CLOSED"},
    {"state": "OPEN", "assignees": []},
    {"state": "OPEN", "assignees": [{"login": YOU}]},
    {"state": "OPEN", "assignees": [{"login": "dave"}]},
    {
        "state": "OPEN",
        "assignees": [],
        "author": {"login": "carol"},
        "createdAt": "2026-01-01T00:00:00Z",
        "comments": [
            {"author": {"login": YOU}, "createdAt": "2026-01-02T00:00:00Z"},
            {"author": {"login": "carol"}, "createdAt": "2026-01-03T00:00:00Z"},
        ],
    },
    {
        "state": "OPEN",
        "assignees": [],
        "author": {"login": "carol"},
        "createdAt": "2026-01-01T00:00:00Z",
        "comments": [
            {"author": {"login": YOU}, "createdAt": "2026-01-02T00:00:00Z"},
        ],
    },
]
_ISSUE_PRIOR_CANDIDATES = [
    None,
    bs.BoardStatus.PENDING_TRIAGE,
    bs.BoardStatus.READY,
    bs.BoardStatus.IN_PROGRESS,
    bs.BoardStatus.NEEDS_INFO,
    bs.BoardStatus.NEW_REPLY,
    bs.BoardStatus.DUP,
    bs.BoardStatus.CLOSE,
    bs.BoardStatus.UNREACHABLE,
]

_OWN_PR_GH_META_SCENARIOS = [
    {"mergedAt": "2026-01-01T00:00:00Z"},
    {"state": "CLOSED"},
    {"state": "OPEN", "isDraft": True},
    {"state": "OPEN", "isDraft": False, "mergeable": "CONFLICTING"},
    {
        "state": "OPEN",
        "isDraft": False,
        "mergeable": "MERGEABLE",
        "statusCheckRollup": [{"conclusion": "FAILURE"}],
    },
    {
        "state": "OPEN",
        "isDraft": False,
        "mergeable": "MERGEABLE",
        "statusCheckRollup": [],
        "reviewDecision": "CHANGES_REQUESTED",
    },
    {
        "state": "OPEN",
        "isDraft": False,
        "mergeable": "MERGEABLE",
        "statusCheckRollup": [],
        "author": {"login": YOU},
        "createdAt": "2026-01-01T00:00:00Z",
        "comments": [
            {"author": {"login": "carol"}, "createdAt": "2026-01-02T00:00:00Z"}
        ],
    },
    {
        "state": "OPEN",
        "isDraft": False,
        "mergeable": "MERGEABLE",
        "statusCheckRollup": [{"conclusion": "SUCCESS"}],
        "reviewDecision": "APPROVED",
        "author": {"login": YOU},
        "createdAt": "2026-01-01T00:00:00Z",
    },
    {
        "state": "OPEN",
        "isDraft": False,
        "mergeable": "MERGEABLE",
        "statusCheckRollup": [{"status": "PENDING"}],
        "author": {"login": YOU},
        "createdAt": "2026-01-01T00:00:00Z",
    },
    {
        "state": "OPEN",
        "isDraft": False,
        "mergeable": "MERGEABLE",
        "statusCheckRollup": [],
        "author": {"login": YOU},
        "createdAt": "2026-01-01T00:00:00Z",
    },
    {
        "state": "OPEN",
        "isDraft": False,
        "mergeable": "MERGEABLE",
        "statusCheckRollup": [],
        "author": {"login": "carol"},
        "createdAt": "2026-01-01T00:00:00Z",
    },
]
_OWN_PR_PRIOR_CANDIDATES = [
    None,
    bs.BoardStatus.WIP,
    bs.BoardStatus.CONFLICT,
    bs.BoardStatus.CI_RED,
    bs.BoardStatus.CHANGES_REQUESTED,
    bs.BoardStatus.NEW_COMMENT,
    bs.BoardStatus.MERGEABLE,
    bs.BoardStatus.CI_PENDING,
    bs.BoardStatus.AWAITING_REVIEW,
    bs.BoardStatus.TAKEN_OVER,
    bs.BoardStatus.UNREACHABLE,
]

_REVIEW_PR_GH_META_SCENARIOS = [
    {"mergedAt": "2026-01-01T00:00:00Z"},
    {"state": "CLOSED"},
    {"state": "OPEN", "isDraft": True},
    {
        "state": "OPEN",
        "isDraft": False,
        "author": {"login": "carol"},
        "createdAt": "2026-01-01T00:00:00Z",
        "reviews": [],
        "comments": [],
    },
    {
        "state": "OPEN",
        "isDraft": False,
        "author": {"login": "carol"},
        "createdAt": "2026-01-01T00:00:00Z",
        "reviews": [{"author": {"login": YOU}, "submittedAt": "2026-01-02T00:00:00Z"}],
        "comments": [
            {"author": {"login": "carol"}, "createdAt": "2026-01-03T00:00:00Z"}
        ],
    },
    {
        "state": "OPEN",
        "isDraft": False,
        "author": {"login": "carol"},
        "createdAt": "2026-01-01T00:00:00Z",
        "reviews": [{"author": {"login": YOU}, "submittedAt": "2026-01-02T00:00:00Z"}],
        "comments": [],
    },
]
_REVIEW_PR_PRIOR_CANDIDATES = [
    None,
    bs.BoardStatus.PENDING_REVIEW,
    bs.BoardStatus.BALL_BACK,
    bs.BoardStatus.BLOCKED,
    bs.BoardStatus.NEEDS_CHANGES,
    bs.BoardStatus.APPROVE_WITH_NITS,
    bs.BoardStatus.APPROVE,
    bs.BoardStatus.UNREACHABLE,
    bs.BoardStatus.UNPOSTED_VERDICT,
    bs.BoardStatus.REVIEWED,
]

_TYPE_FIXTURES = [
    (bs.ItemType.ISSUE, _ISSUE_PRIOR_CANDIDATES, _ISSUE_GH_META_SCENARIOS),
    (bs.ItemType.OWN_PR, _OWN_PR_PRIOR_CANDIDATES, _OWN_PR_GH_META_SCENARIOS),
    (bs.ItemType.REVIEW_PR, _REVIEW_PR_PRIOR_CANDIDATES, _REVIEW_PR_GH_META_SCENARIOS),
]


class TestAllowedTransitionsProperty:
    @pytest.mark.parametrize(
        "item_type,prior,gh_meta",
        [
            (item_type, prior, gh_meta)
            for item_type, priors, scenarios in _TYPE_FIXTURES
            for prior, gh_meta in itertools.product(priors, scenarios)
        ],
    )
    def test_classify_output_is_within_allowed_transitions(
        self, item_type, prior, gh_meta
    ):
        """
        `classify()` 的輸出必須 ∈ `ALLOWED_TRANSITIONS[prior]`。

        本測試曾抓到 `ALLOWED_TRANSITIONS` 的兩個真實缺口——`NEW_REPLY` 缺
        `NEEDS_INFO` 出邊、review 的 active verdict priors 缺 `OTHERS_DRAFT`
        出邊（author 把已審過的 PR 改回 draft）——已在 `scripts/board_state.py`
        補上宣告，不是靠放寬這裡的斷言過關。
        """
        result = _classify(item_type, gh_meta, prior)
        allowed = bs.ALLOWED_TRANSITIONS[prior]
        assert result.status in allowed, (
            f"{item_type!r} prior={prior!r} gh_meta={gh_meta!r} "
            f"produced {result.status!r}, not in {allowed!r}"
        )


# ---------------------------------------------------------------------------
# rank / section totality
# ---------------------------------------------------------------------------


class TestRankTotality:
    def test_every_board_status_has_a_rank(self):
        for status in bs.BoardStatus:
            assert status in bs._STATUS_META
            assert isinstance(bs._STATUS_META[status].rank, bs.Rank)

    def test_section_for_is_total(self):
        for rank in bs.Rank:
            for item_type in bs.ItemType:
                assert bs.section_for(rank, item_type) in set(bs.Section)

    def test_review_items_in_action_ranks_land_in_review_section(self):
        for rank in range(bs.Rank.P0, bs.Rank.P7 + 1):
            assert (
                bs.section_for(bs.Rank(rank), bs.ItemType.REVIEW_PR)
                is bs.Section.REVIEW
            )

    def test_own_items_never_land_in_review_section(self):
        for rank in bs.Rank:
            for item_type in (bs.ItemType.OWN_PR, bs.ItemType.ISSUE):
                assert bs.section_for(rank, item_type) is not bs.Section.REVIEW

    def test_waiting_and_done_ranks_ignore_item_type(self):
        for item_type in bs.ItemType:
            assert bs.section_for(bs.Rank.P8, item_type) is bs.Section.WAITING
            assert bs.section_for(bs.Rank.P9, item_type) is bs.Section.DONE


class TestShortActionAndSize:
    def test_every_actionable_status_has_short_action(self):
        for status, meta in bs._STATUS_META.items():
            if meta.next_action is None:
                assert meta.short_action is None, status
                continue
            assert meta.short_action, status
            assert not any(c.isspace() for c in meta.short_action), status
            assert bs.display_width(meta.short_action) <= 6, status

    def test_display_width_counts_wide_chars_and_ignores_variation_selectors(self):
        assert bs.display_width("abc") == 3
        assert bs.display_width("解衝突") == 6
        assert bs.display_width("🔀") == 2
        assert bs.display_width("↩︎ 回你的球") == 1 + 1 + 8

    @pytest.mark.parametrize(
        ("additions", "deletions", "expected"),
        [
            (86, 12, "+86/-12"),
            (1210, 340, "+1.2k/-340"),
            (999, 1000, "+999/-1.0k"),
            (12345, 0, "+12.3k/-0"),
            (None, 3, None),
            (3, None, None),
        ],
    )
    def test_size_compacts_thousands(self, additions, deletions, expected):
        assert bs.format_size(additions, deletions) == expected

    def _evaluate(self, items, tmp_path=None, repo=""):
        return bs.evaluate_items(
            items,
            you=YOU,
            repo=repo,
            maigo_root=str(tmp_path) if tmp_path else "",
            now=datetime(2026, 11, 1, tzinfo=timezone.utc),
        )

    def test_evaluate_reports_size_for_prs_but_not_issues(self):
        pr = {
            "type": "👀",
            "gh_meta": {"state": "OPEN", "additions": 1210, "deletions": 340},
        }
        issue = {
            "type": "🐛",
            "gh_meta": {"state": "OPEN", "additions": 5, "deletions": 5},
        }
        pr_out, issue_out = self._evaluate([pr, issue])
        assert pr_out["size"] == "+1.2k/-340"
        assert pr_out["short_action"] == "審"
        assert issue_out["size"] is None

    def test_index_entry_carries_action_and_size_only_in_action_sections(self):
        waiting = {
            "type": "🔀",
            "gh_meta": {
                "state": "OPEN",
                "additions": 7,
                "deletions": 1,
                "author": {"login": YOU},
            },
        }
        action = {
            "type": "👀",
            "gh_meta": {"state": "OPEN", "additions": 7, "deletions": 1},
        }
        waiting_out, action_out = self._evaluate([waiting, action])
        assert waiting_out["section"] == "⏳"
        assert "→" not in waiting_out["index_entry"]
        assert "+7/-1" not in waiting_out["index_entry"]
        assert action_out["index_entry"].startswith("👀 待 review +7/-1")
        assert "→" not in action_out["index_entry"]

    def _unposted(self, url):
        return {
            "type": "👀",
            "gh_meta": {
                "state": "OPEN",
                "reviews": [],
                "comments": [],
                "author": {"login": "other"},
            },
            "prior_status": "APPROVE",
            "url": url,
        }

    def test_unposted_without_draft_suggests_drafting(self, tmp_path):
        url = "https://github.com/apache/airflow/pull/58543"
        (out,) = self._evaluate([self._unposted(url)], tmp_path, "apache/airflow")
        assert out["status"] == "待送出"
        assert out["short_action"] == "起草"
        # a hint written into a detail file under `.maigo/i/`: file-relative, not repo-root
        assert "../review/58543/draft.md" in out["next_action"]
        assert ".maigo/" not in out["next_action"]
        draft = tmp_path / ".maigo" / "review" / "58543" / "draft.md"
        draft.parent.mkdir(parents=True)
        draft.write_text("body\n")
        (out,) = self._evaluate([self._unposted(url)], tmp_path, "apache/airflow")
        # the shell command stays repo-root relative (it is pasted at the repo root)
        assert "--body-file .maigo/review/58543/draft.md" in out["next_action"]
        assert "../review" not in out["next_action"]
        assert out["short_action"] == "送出"

    # --- 結果欄（review verdict 取代 →動作）---

    def _review_item(self, **extra):
        return {
            "type": "👀",
            "gh_meta": {
                "state": "OPEN",
                "additions": 68,
                "deletions": 1,
                "reviews": [],
                "comments": [],
                "author": {"login": "other"},
            },
            "prior_status": "APPROVE",
            "review": {"verdict": "NEEDS_CHANGES"},
            **extra,
        }

    def test_result_words_match_review_report_verdicts(self):
        from scripts import review_report

        assert bs.RESULT_VERDICTS == review_report.VERDICTS

    def test_result_words_do_not_collide_with_status_words_except_verdicts(self):
        statuses = {s.value for s in bs.BoardStatus}
        assert {bs.RESULT_APPROVED, bs.RESULT_CHANGES_REQUESTED} & statuses == set()

    def test_unposted_shows_verdict_instead_of_action(self):
        (out,) = self._evaluate([self._review_item()])
        assert out["status"] == "待送出"
        assert out["result"] == "NEEDS_CHANGES"
        assert out["short_action"] == "送出"
        assert out["shows_result"] is True
        assert "→" not in out["index_entry"]
        assert out["index_entry"] == "👀 待送出 @other NEEDS_CHANGES +68/-1 —"

    def test_ball_back_prefixes_last(self):
        item = self._review_item()
        item["gh_meta"].update(
            {
                "createdAt": "2026-01-01T00:00:00Z",
                "reviews": [
                    {"author": {"login": YOU}, "submittedAt": "2026-09-29T12:00:00Z"}
                ],
                "comments": [
                    {"author": {"login": "other"}, "createdAt": "2026-09-29T13:00:00Z"}
                ],
            }
        )
        item["local_verdict_at"] = "2026-09-29T00:00:00Z"
        (out,) = self._evaluate([item])
        assert out["status"] == "↩︎ 回你的球"
        assert out["result"] == "上次 NEEDS_CHANGES"
        assert "→" not in out["index_entry"]

    def test_no_report_shows_neither_result_nor_action(self):
        item = self._review_item()
        item["review"] = {}
        (out,) = self._evaluate([item])
        assert out["result"] is None
        assert out["shows_result"] is True
        assert out["index_entry"] == "👀 待送出 @other +68/-1 —"

    def test_own_pr_new_comment_shows_review_decision(self):
        assert (
            bs.result_label(
                bs.ItemType.OWN_PR,
                bs.BoardStatus.NEW_COMMENT,
                bs.Section.NEXT,
                {"reviewDecision": "APPROVED"},
                None,
            )
            == "已核准"
        )
        assert (
            bs.result_label(
                bs.ItemType.OWN_PR,
                bs.BoardStatus.NEW_COMMENT,
                bs.Section.NEXT,
                {"reviewDecision": "CHANGES_REQUESTED"},
                None,
            )
            == "要求修改"
        )
        for decision in ("REVIEW_REQUIRED", None, ""):
            assert (
                bs.result_label(
                    bs.ItemType.OWN_PR,
                    bs.BoardStatus.NEW_COMMENT,
                    bs.Section.NEXT,
                    {"reviewDecision": decision},
                    None,
                )
                is None
            )

    def test_own_pr_ci_red_keeps_action(self):
        item = {
            "type": "🔀",
            "gh_meta": {
                "state": "OPEN",
                "author": {"login": YOU},
                "additions": 1,
                "deletions": 1,
                "statusCheckRollup": [{"conclusion": "FAILURE"}],
            },
        }
        (out,) = self._evaluate([item])
        if out["status"] == "CI 紅":
            assert out["shows_result"] is False
            assert "→修CI" in out["index_entry"]


class TestUnpostedVerdictRankOrder:
    def test_unposted_verdict_ranks_before_ball_back(self):
        meta = bs._STATUS_META
        assert (
            meta[bs.BoardStatus.UNPOSTED_VERDICT].rank
            < meta[bs.BoardStatus.BALL_BACK].rank
        )

    def test_unposted_verdict_is_p1_and_mergeable_stays_p3(self):
        meta = bs._STATUS_META
        assert meta[bs.BoardStatus.UNPOSTED_VERDICT].rank is bs.Rank.P1
        assert meta[bs.BoardStatus.MERGEABLE].rank is bs.Rank.P3


class TestNextActionForStatus:
    @pytest.mark.parametrize(
        ("status", "expected"),
        [
            # P9：結案，全部無 next_action
            pytest.param("closed", None, id="closed"),
            pytest.param("merged", None, id="merged"),
            pytest.param("DUP", None, id="dup"),
            pytest.param("CLOSE", None, id="close"),
            pytest.param("已放棄", None, id="archived"),
            # P0：抓不到
            pytest.param("抓不到", None, id="unreachable"),
            # P6：沒判過
            pytest.param("待 triage", "/maigo:triage-issue <n>", id="pending-triage"),
            # P7：可以開工
            pytest.param("READY", "/maigo:take-issue <n>", id="ready"),
            # P5：手上正在做
            pytest.param("IN_PROGRESS", None, id="in-progress"),
            pytest.param("WIP", None, id="wip"),
            # P2：球被打回
            pytest.param("有新回覆", "/maigo:triage-issue <n>", id="new-reply"),
            pytest.param("有新 comment", "/maigo:address-comments", id="new-comment"),
            pytest.param("↩︎ 回你的球", "/maigo:review <n>", id="ball-back"),
            # P8：等別人
            pytest.param("NEEDS_INFO", None, id="needs-info"),
            pytest.param("CI 等待", None, id="ci-pending"),
            pytest.param("等 review", None, id="awaiting-review"),
            pytest.param("他人草稿", None, id="others-draft"),
            pytest.param("BLOCKED", None, id="blocked"),
            pytest.param("NEEDS_CHANGES", None, id="needs-changes"),
            pytest.param("APPROVE_WITH_NITS", None, id="approve-with-nits"),
            pytest.param("APPROVE", None, id="approve"),
            # P1：卡住的，以及待送出
            pytest.param("有衝突", "/maigo:address-comments", id="conflict"),
            pytest.param("CI 紅", "gh pr checks <n>", id="ci-red"),
            pytest.param(
                "CHANGES_REQUESTED",
                "/maigo:address-comments",
                id="changes-requested",
            ),
            pytest.param(
                "待送出",
                "gh pr review <n> --comment --body-file <review-draft>",
                id="unposted-verdict",
            ),
            # P3：一步就結束
            pytest.param("可合併", "gh pr merge <n>", id="mergeable"),
            # P4：等你審
            pytest.param("待 review", "/maigo:review <n>", id="pending-review"),
            # 未知狀態詞
            pytest.param("這不是一個合法狀態詞", None, id="unknown"),
        ],
    )
    def test_returns_action_for_status(self, status, expected):
        assert bs.next_action_for_status(status) == expected

    def test_allowed_transitions_covers_every_status_and_none(self):
        assert set(bs.ALLOWED_TRANSITIONS) == set(bs.BoardStatus) | {None}

    def test_terminal_states_have_no_outbound_edges_besides_self(self):
        for status in (
            bs.BoardStatus.CLOSED,
            bs.BoardStatus.MERGED,
            bs.BoardStatus.ARCHIVED,
        ):
            assert bs.ALLOWED_TRANSITIONS[status] == frozenset({status})


# ---------------------------------------------------------------------------
# detail_path()
# ---------------------------------------------------------------------------


class TestDetailPath:
    def test_same_repo_pr_url_uses_bare_number(self):
        result = bs.detail_path(
            "https://github.com/Lee-W/maigo/pull/9201", home_repo="Lee-W/maigo"
        )
        assert result == "i/9201.md"

    def test_cross_repo_pr_url_prefixes_repo_name(self):
        result = bs.detail_path(
            "https://github.com/other-owner/other-repo/pull/42",
            home_repo="Lee-W/maigo",
        )
        assert result == "i/other-repo-42.md"

    def test_issues_url_is_recognized(self):
        result = bs.detail_path(
            "https://github.com/Lee-W/maigo/issues/9101", home_repo="Lee-W/maigo"
        )
        assert result == "i/9101.md"

    def test_no_home_repo_treats_everything_as_cross_repo(self):
        result = bs.detail_path("https://github.com/Lee-W/maigo/pull/9201")
        assert result == "i/maigo-9201.md"

    @pytest.mark.parametrize(
        "url",
        [
            "",
            "not a url",
            "https://example.com/Lee-W/maigo/pull/9201",
            "https://github.com/Lee-W/maigo",
            "https://github.com/Lee-W/maigo/commits/9201",
            "https://github.com/Lee-W/maigo/pull/not-a-number",
        ],
    )
    def test_unparseable_url_returns_none(self, url):
        assert bs.detail_path(url, home_repo="Lee-W/maigo") is None


# ---------------------------------------------------------------------------
# compute_badges()
# ---------------------------------------------------------------------------


class TestComputeBadges:
    def test_stale_badge_after_threshold(self):
        now = datetime(2026, 7, 17, tzinfo=timezone.utc)
        gh_meta = {"updatedAt": "2026-06-01T00:00:00Z"}
        assert bs.compute_badges(gh_meta, now) == ["💤"]

    def test_no_stale_badge_within_threshold(self):
        now = datetime(2026, 7, 17, tzinfo=timezone.utc)
        gh_meta = {"updatedAt": "2026-07-16T00:00:00Z"}
        assert bs.compute_badges(gh_meta, now) == []

    def test_custom_stale_days(self):
        now = datetime(2026, 7, 17, tzinfo=timezone.utc)
        gh_meta = {"updatedAt": "2026-07-10T00:00:00Z"}
        assert bs.compute_badges(gh_meta, now, stale_days=5) == ["💤"]
        assert bs.compute_badges(gh_meta, now, stale_days=14) == []

    def test_missing_updated_at_is_not_stale(self):
        now = datetime(2026, 7, 17, tzinfo=timezone.utc)
        assert bs.compute_badges({}, now) == []


# ---------------------------------------------------------------------------
# CLI (`main()`)
# ---------------------------------------------------------------------------


class TestMain:
    def test_round_trips_a_single_issue(self, monkeypatch, capsys):
        stdin_payload = json.dumps(
            [{"type": "🐛", "gh_meta": {"state": "OPEN"}, "prior_status": None}]
        )
        monkeypatch.setattr("sys.stdin", io.StringIO(stdin_payload))

        exit_code = bs.main(["--you", YOU])

        assert exit_code == 0
        out = json.loads(capsys.readouterr().out)
        assert out == [
            {
                "section": "🎯",
                "rank": 6,
                "status": "待 triage",
                "next_action": "/maigo:triage-issue <n>",
                "short_action": "triage",
                "result": None,
                "shows_result": False,
                "size": None,
                "badges": [],
                "detail_path": None,
                "title": "",
                "author": "",
                "last_reviewed_at": None,
                "review_time_source": None,
                "acknowledged_at": None,
                "needs_review": False,
                "index_entry": "🐛 待 triage →triage —",
            }
        ]

    def test_unknown_prior_status_normalizes_to_none(self, monkeypatch, capsys):
        stdin_payload = json.dumps(
            [
                {
                    "type": "🐛",
                    "gh_meta": {"state": "OPEN"},
                    "prior_status": "某個舊工具寫的殘留字",
                }
            ]
        )
        monkeypatch.setattr("sys.stdin", io.StringIO(stdin_payload))

        exit_code = bs.main(["--you", YOU])

        assert exit_code == 0
        out = json.loads(capsys.readouterr().out)
        assert out[0]["status"] == "待 triage"

    def test_invalid_json_exits_1(self, monkeypatch, capsys):
        monkeypatch.setattr("sys.stdin", io.StringIO("not json"))

        assert bs.main([]) == 1
        assert "JSON" in capsys.readouterr().err

    def test_non_list_json_exits_1(self, monkeypatch, capsys):
        monkeypatch.setattr("sys.stdin", io.StringIO(json.dumps({"a": 1})))

        assert bs.main([]) == 1
        assert "陣列" in capsys.readouterr().err

    def test_invalid_type_field_exits_1(self, monkeypatch, capsys):
        stdin_payload = json.dumps(
            [{"type": "❓", "gh_meta": {}, "prior_status": None}]
        )
        monkeypatch.setattr("sys.stdin", io.StringIO(stdin_payload))

        assert bs.main([]) == 1
        assert "type" in capsys.readouterr().err

    def test_empty_stdin_returns_empty_array(self, monkeypatch, capsys):
        monkeypatch.setattr("sys.stdin", io.StringIO(""))

        assert bs.main([]) == 0
        assert json.loads(capsys.readouterr().out) == []

    @staticmethod
    def _unposted_verdict_item(url):
        return {
            "type": "👀",
            "gh_meta": {
                "state": "OPEN",
                "isDraft": False,
                "author": {"login": "carol"},
                "createdAt": "2026-01-01T00:00:00Z",
                "reviews": [],
                "comments": [],
            },
            "prior_status": "APPROVE",
            "url": url,
        }

    def test_unposted_verdict_same_repo_fills_review_draft_path(
        self, monkeypatch, capsys
    ):
        # canary C 的紅燈斷言：`main()` 拿掉佔位字替換必須紅在這裡。
        stdin_payload = json.dumps(
            [
                self._unposted_verdict_item(
                    "https://github.com/apache/airflow/pull/58543"
                )
            ]
        )
        monkeypatch.setattr("sys.stdin", io.StringIO(stdin_payload))

        exit_code = bs.main(["--you", YOU, "--repo", "apache/airflow"])

        assert exit_code == 0
        out = json.loads(capsys.readouterr().out)
        assert out[0]["status"] == "待送出"
        assert out[0]["next_action"] == (
            "gh pr review <n> --comment --body-file .maigo/review/58543/draft.md"
        )

    def test_unposted_verdict_cross_repo_prefixes_repo_name(self, monkeypatch, capsys):
        stdin_payload = json.dumps(
            [
                self._unposted_verdict_item(
                    "https://github.com/apache/airflow/pull/58543"
                )
            ]
        )
        monkeypatch.setattr("sys.stdin", io.StringIO(stdin_payload))

        exit_code = bs.main(["--you", YOU])

        assert exit_code == 0
        out = json.loads(capsys.readouterr().out)
        assert out[0]["next_action"] == (
            "gh pr review <n> --comment --body-file .maigo/review/airflow-58543/draft.md"
        )

    def test_unposted_verdict_without_url_keeps_placeholder(self, monkeypatch, capsys):
        stdin_payload = json.dumps([self._unposted_verdict_item(None)])
        monkeypatch.setattr("sys.stdin", io.StringIO(stdin_payload))

        exit_code = bs.main(["--you", YOU])

        assert exit_code == 0
        out = json.loads(capsys.readouterr().out)
        assert out[0]["next_action"] == (
            "gh pr review <n> --comment --body-file <review-draft>"
        )

    def _run_with_root(self, monkeypatch, capsys, root):
        stdin_payload = json.dumps(
            [
                self._unposted_verdict_item(
                    "https://github.com/apache/airflow/pull/58543"
                )
            ]
        )
        monkeypatch.setattr("sys.stdin", io.StringIO(stdin_payload))
        args = ["--you", YOU, "--repo", "apache/airflow", "--maigo-root", str(root)]
        assert bs.main(args) == 0
        out = json.loads(capsys.readouterr().out)
        assert out[0]["status"] == "待送出"
        return out[0]["next_action"]

    def test_unposted_verdict_with_existing_draft_gives_gh_command(
        self, monkeypatch, capsys, tmp_path
    ):
        draft = tmp_path / ".maigo" / "review" / "58543" / "draft.md"
        draft.parent.mkdir(parents=True)
        draft.write_text("body\n")
        assert self._run_with_root(monkeypatch, capsys, tmp_path) == (
            "gh pr review <n> --comment --body-file .maigo/review/58543/draft.md"
        )

    def test_unposted_verdict_without_draft_asks_to_draft_first(
        self, monkeypatch, capsys, tmp_path
    ):
        assert self._run_with_root(monkeypatch, capsys, tmp_path) == (
            "尚無草稿：先起草 `../review/58543/draft.md`（`/maigo:review` §4.5 裁決 gate）"
        )


class TestUnpostedActionFollowsSendForm:
    """`待送出` 的指令依 review.md 記錄的送出形式產生（#77139／#78538／#76105 形狀）。"""

    URL = "https://github.com/apache/airflow/pull/58543"
    HEAD = "a" * 40
    DRAFT = ".maigo/review/58543/draft.md"

    def _setup(self, tmp_path, verdict, send_form, draft_text):
        from scripts import review_report

        review_report.publish(
            tmp_path,
            self.URL,
            "apache/airflow",
            "Fix it",
            "## Context\nA fix.\n",
            self.HEAD,
            verdict,
            owner="others",
        )
        if send_form:
            review_report.set_send_form(
                tmp_path,
                self.URL,
                "apache/airflow",
                self.HEAD,
                send_form,
                owner="others",
            )
        if draft_text is not None:
            draft = tmp_path / self.DRAFT
            draft.parent.mkdir(parents=True, exist_ok=True)
            draft.write_text(draft_text)

    def _evaluate(self, item, root):
        [out] = bs.evaluate_items(
            [item],
            you=YOU,
            repo="apache/airflow",
            maigo_root=str(root) if root else "",
            now=datetime(2026, 11, 1, tzinfo=timezone.utc),
        )
        return out

    def _item(self, **extra):
        return {
            "type": "👀",
            "gh_meta": {
                "state": "OPEN",
                "isDraft": False,
                "author": {"login": "carol"},
                "createdAt": "2026-01-01T00:00:00Z",
                "headRefOid": self.HEAD,
                "reviews": [],
                "comments": [],
            },
            "prior_status": "APPROVE",
            "url": self.URL,
            **extra,
        }

    def _action(self, tmp_path):
        out = self._evaluate(self._item(), tmp_path)
        assert out["status"] == "待送出"
        return out["next_action"]

    @pytest.mark.parametrize(
        ("verdict", "form", "flag"),
        [
            ("NEEDS_CHANGES", "approve", "--approve"),
            ("NEEDS_CHANGES", "comment", "--comment"),
            ("NEEDS_CHANGES", "request-changes", "--request-changes"),
            ("APPROVE_WITH_NITS", "approve", "--approve"),
        ],
    )
    def test_unposted_action_follows_send_form(self, tmp_path, verdict, form, flag):
        self._setup(tmp_path, verdict, form, "a few nits\n")
        assert self._action(tmp_path) == (
            f"gh pr review <n> {flag} --body-file {self.DRAFT}"
        )

    @pytest.mark.parametrize("draft_text", ["", "\n  \n"])
    def test_unposted_action_empty_draft_approve_has_no_body_file(
        self, tmp_path, draft_text
    ):
        self._setup(tmp_path, "APPROVE", "approve", draft_text)
        assert self._action(tmp_path) == "gh pr review <n> --approve"

    @pytest.mark.parametrize("form", ["comment", "request-changes"])
    def test_unposted_action_empty_draft_comment_is_a_hint(self, tmp_path, form):
        self._setup(tmp_path, "NEEDS_CHANGES", form, "")
        action = self._action(tmp_path)
        assert not action.startswith("gh pr review")
        assert action == (
            f"草稿內文是空的：{form} 需要內文，先補 `../review/58543/draft.md`"
        )

    @pytest.mark.parametrize("draft_text", ["body\n", ""])
    def test_unposted_action_without_send_form_is_unchanged(self, tmp_path, draft_text):
        self._setup(tmp_path, "NEEDS_CHANGES", None, draft_text)
        assert self._action(tmp_path) == (
            f"gh pr review <n> --comment --body-file {self.DRAFT}"
        )

    def test_unposted_action_send_form_without_root_assumes_a_body(self):
        out = self._evaluate(self._item(review={"send_form": "approve"}), None)
        assert out["next_action"] == (
            f"gh pr review <n> --approve --body-file {self.DRAFT}"
        )

    def test_missing_draft_still_asks_to_draft_first(self, tmp_path):
        self._setup(tmp_path, "NEEDS_CHANGES", "approve", None)
        assert self._action(tmp_path).startswith("尚無草稿：先起草")


# ---------------------------------------------------------------------------
# `--maigo-root` 自動算 local_verdict_at（end-to-end，走 main()/CLI）
# ---------------------------------------------------------------------------


class TestMainAutoLocalVerdictAt:
    @staticmethod
    def _stdin_item(url, submitted_at, prior_status="APPROVE", extra_comments=None):
        return {
            "type": "👀",
            "gh_meta": {
                "state": "OPEN",
                "isDraft": False,
                "author": {"login": "carol"},
                "createdAt": "2026-01-01T00:00:00Z",
                "reviews": [{"author": {"login": YOU}, "submittedAt": submitted_at}],
                "comments": extra_comments or [],
            },
            "prior_status": prior_status,
            "url": url,
        }

    def _write_review_with_mtime(self, root, ref, epoch_seconds):
        review_path = root / ".maigo" / "review" / ref / "review.md"
        review_path.parent.mkdir(parents=True, exist_ok=True)
        review_path.write_text("# review\n", encoding="utf-8")
        os.utime(review_path, (epoch_seconds, epoch_seconds))
        return review_path

    def test_same_repo_auto_detects_stale_review_as_unposted(
        self, tmp_path, monkeypatch, capsys
    ):
        """(i) 同 repo：review.md mtime 晚於你送出的唯一一筆 review → 待送出。"""
        mtime_epoch = datetime(2026, 9, 29, 0, 0, 0, tzinfo=timezone.utc).timestamp()
        self._write_review_with_mtime(tmp_path, "58543", mtime_epoch)

        item = self._stdin_item(
            "https://github.com/apache/airflow/pull/58543",
            submitted_at="2026-01-02T00:00:00Z",  # 遠早於 review.md mtime
        )
        monkeypatch.setattr("sys.stdin", io.StringIO(json.dumps([item])))

        exit_code = bs.main(
            [
                "--you",
                YOU,
                "--repo",
                "apache/airflow",
                "--maigo-root",
                str(tmp_path),
            ]
        )

        assert exit_code == 0
        out = json.loads(capsys.readouterr().out)
        assert out[0]["status"] == "待送出"

    def test_cross_repo_auto_detects_review_under_prefixed_dir(
        self, tmp_path, monkeypatch, capsys
    ):
        """(ii) 跨 repo：`<id>` 是 `<repo>-<n>`，review.md 要放在對應的前綴目錄。"""
        mtime_epoch = datetime(2026, 9, 29, 0, 0, 0, tzinfo=timezone.utc).timestamp()
        self._write_review_with_mtime(tmp_path, "airflow-58543", mtime_epoch)

        item = self._stdin_item(
            "https://github.com/apache/airflow/pull/58543",
            submitted_at="2026-01-02T00:00:00Z",
        )
        monkeypatch.setattr("sys.stdin", io.StringIO(json.dumps([item])))

        # 沒帶 --repo（或帶不同 repo）→ 跨 repo，<id> 應為 airflow-58543
        exit_code = bs.main(["--you", YOU, "--maigo-root", str(tmp_path)])

        assert exit_code == 0
        out = json.loads(capsys.readouterr().out)
        assert out[0]["status"] == "待送出"

    def test_explicit_local_verdict_at_overrides_auto_detection(
        self, tmp_path, monkeypatch, capsys
    ):
        """(iii) stdin 顯式 `local_verdict_at` 優先於自動算出的值。"""
        # review.md mtime 早於 review submittedAt → 自動算出的話會判定「已送出」。
        old_mtime_epoch = datetime(2026, 1, 1, 0, 0, 0, tzinfo=timezone.utc).timestamp()
        self._write_review_with_mtime(tmp_path, "58543", old_mtime_epoch)

        item = self._stdin_item(
            "https://github.com/apache/airflow/pull/58543",
            submitted_at="2026-01-02T00:00:00Z",
        )
        # 顯式欄位晚於 review submittedAt → 應蓋掉自動偵測，強制判「待送出」。
        item["local_verdict_at"] = "2026-09-29T00:00:00Z"
        monkeypatch.setattr("sys.stdin", io.StringIO(json.dumps([item])))

        exit_code = bs.main(
            [
                "--you",
                YOU,
                "--repo",
                "apache/airflow",
                "--maigo-root",
                str(tmp_path),
            ]
        )

        assert exit_code == 0
        out = json.loads(capsys.readouterr().out)
        assert out[0]["status"] == "待送出"

    def test_auto_detected_mtime_has_no_timezone_offset(
        self, tmp_path, monkeypatch, capsys
    ):
        """
        (iv) 時區 canary：mtime 對應的真實 UTC 時刻與「若誤用系統本地時區重新解讀該
        wall-clock、再被當成 UTC」兩種結果相差 8 小時，剛好跨過 review submittedAt
        這個判斷點——如果實作退化成 naive `datetime.fromtimestamp(mtime)`（沒帶
        `tz=timezone.utc`），這條測試會因為系統本地時區被設成 Asia/Taipei 而翻盤
        （偽 UTC 時刻變成 12:00，比 08:00 的 review 還晚，判成「待送出」）；正確實作
        用 `tz=timezone.utc` 直接換算，不受系統本地時區影響，結果穩定為「已送出」。
        """
        original_tz = os.environ.get("TZ")
        os.environ["TZ"] = "Asia/Taipei"
        time.tzset()
        try:
            true_utc = datetime(2026, 9, 29, 4, 0, 0, tzinfo=timezone.utc)
            self._write_review_with_mtime(tmp_path, "58543", true_utc.timestamp())

            item = self._stdin_item(
                "https://github.com/apache/airflow/pull/58543",
                submitted_at="2026-09-29T08:00:00Z",
            )
            monkeypatch.setattr("sys.stdin", io.StringIO(json.dumps([item])))

            exit_code = bs.main(
                [
                    "--you",
                    YOU,
                    "--repo",
                    "apache/airflow",
                    "--maigo-root",
                    str(tmp_path),
                ]
            )

            assert exit_code == 0
            out = json.loads(capsys.readouterr().out)
            # 正確：local_verdict_at == 2026-09-29T04:00:00+00:00，
            # submittedAt (08:00Z) >= local_verdict_at → 已送出 → 保留 prior verdict。
            assert out[0]["status"] == "APPROVE"
        finally:
            if original_tz is None:
                os.environ.pop("TZ", None)
            else:
                os.environ["TZ"] = original_tz
            time.tzset()


class TestCheckboxAfterRefresh:
    @pytest.mark.parametrize(
        "item_type", [bs.ItemType.ISSUE, bs.ItemType.OWN_PR, bs.ItemType.REVIEW_PR]
    )
    @pytest.mark.parametrize(
        "checked_now,acked,needs_review",
        list(itertools.product([False, True], repeat=3)),
    )
    def test_truth_table(self, item_type, checked_now, acked, needs_review):
        expected = (
            (acked or checked_now) and not needs_review
            if item_type is bs.ItemType.REVIEW_PR
            else checked_now
        )
        assert (
            bs.checkbox_after_refresh(item_type, checked_now, acked, needs_review)
            is expected
        )

    def test_ball_back_unchecks_review_even_if_checked(self):
        assert not bs.checkbox_after_refresh(bs.ItemType.REVIEW_PR, True, False, True)

    def test_reviewed_is_always_checked(self):
        assert bs.checkbox_after_refresh(bs.ItemType.REVIEW_PR, False, True, False)

    @pytest.mark.parametrize(
        "item_type,expected",
        [
            (bs.ItemType.OWN_PR, False),
            (bs.ItemType.ISSUE, True),
            (bs.ItemType.REVIEW_PR, True),
        ],
    )
    def test_reset_on_new_comment_only_clears_own_pr(self, item_type, expected):
        assert bs.checkbox_after_refresh(item_type, True, True, False, True) is expected


class TestShouldResetOwnPrCheckbox:
    NEWER = bs._parse_ts("2026-09-29T00:00:00Z")

    @pytest.mark.parametrize(
        "status,prior_checked,others,prior_at,written_at,expected",
        [
            (
                bs.BoardStatus.NEW_COMMENT,
                True,
                NEWER,
                "2026-09-25T00:00:00Z",
                None,
                True,
            ),
            (
                bs.BoardStatus.NEW_COMMENT,
                True,
                NEWER,
                None,
                "2026-09-20T00:00:00Z",
                True,
            ),
            (
                bs.BoardStatus.NEW_COMMENT,
                True,
                NEWER,
                "2026-09-30T00:00:00Z",
                None,
                False,
            ),
            (
                bs.BoardStatus.NEW_COMMENT,
                False,
                NEWER,
                "2026-09-25T00:00:00Z",
                None,
                False,
            ),
            (bs.BoardStatus.CI_RED, True, NEWER, "2026-09-25T00:00:00Z", None, False),
            (
                bs.BoardStatus.NEW_COMMENT,
                True,
                None,
                "2026-09-25T00:00:00Z",
                None,
                False,
            ),
            (bs.BoardStatus.NEW_COMMENT, True, NEWER, None, None, False),
        ],
    )
    def test_conditions(
        self, status, prior_checked, others, prior_at, written_at, expected
    ):
        assert (
            bs.should_reset_own_pr_checkbox(
                status,
                prior_checked,
                others,
                bs.resolve_checkbox_baseline(prior_at, written_at),
            )
            is expected
        )

    @pytest.mark.parametrize(
        "prior_at,written_at,expected",
        [
            ("2026-09-25T00:00:00Z", "2026-09-20T00:00:00Z", "2026-09-25"),
            (None, "2026-09-20T00:00:00Z", "2026-09-20"),
            ("not a time", "2026-09-20T00:00:00Z", "2026-09-20"),
            (123, "2026-09-20T00:00:00Z", "2026-09-20"),
            ("not a time", None, None),
            (None, None, None),
        ],
    )
    def test_baseline_prefers_stored_value_and_survives_garbage(
        self, prior_at, written_at, expected
    ):
        got = bs.resolve_checkbox_baseline(prior_at, written_at)
        assert (got.date().isoformat() if got else None) == expected

    def test_latest_others_activity_ignores_your_events(self):
        events = [
            ("me", "2026-09-30T00:00:00Z"),
            ("carol", "2026-09-10T00:00:00Z"),
            ("dave", "2026-09-12T00:00:00Z"),
        ]
        assert bs.latest_others_activity(events, "me") == bs._parse_ts(
            "2026-09-12T00:00:00Z"
        )
        assert bs.latest_others_activity([("me", "2026-09-30T00:00:00Z")], "me") is None


class TestMainCheckboxFields:
    URL = "https://github.com/o/r/pull/7"
    HEAD = "a" * 40

    def _write_report(self, root, **extra):
        record = {
            "version": 1,
            "source": self.URL,
            "head_sha": self.HEAD,
            "verdict": "APPROVE",
            "reviewed_at": "2026-01-02T00:00:00+00:00",
            **extra,
        }
        path = root / ".maigo" / "review" / "7" / "review.md"
        path.parent.mkdir(parents=True)
        path.write_text(f"<!-- maigo-review: {json.dumps(record)} -->\n")

    def _run(self, monkeypatch, capsys, root, head=None, **fields):
        item = {
            "type": "👀",
            "url": self.URL,
            "prior_status": None,
            "gh_meta": {
                "state": "OPEN",
                "author": {"login": "carol"},
                "createdAt": "2026-01-01T00:00:00Z",
                "headRefOid": head or self.HEAD,
            },
            **fields,
        }
        monkeypatch.setattr("sys.stdin", io.StringIO(json.dumps([item])))
        args = ["--you", YOU, "--repo", "o/r", "--maigo-root", str(root)]
        assert bs.main(args) == 0
        return json.loads(capsys.readouterr().out)[0]

    def test_ball_back_auto_unchecks(self, tmp_path, monkeypatch, capsys):
        self._write_report(tmp_path)
        row = self._run(monkeypatch, capsys, tmp_path, head="b" * 40, checked=True)
        assert row["status"] == "↩︎ 回你的球"
        assert row["checked"] is False

    def test_review_pr_item_ignores_report_under_pr_folder(
        self, tmp_path, monkeypatch, capsys
    ):
        self._write_report(tmp_path)
        review = tmp_path / ".maigo" / "review" / "7" / "review.md"
        review.rename(tmp_path / ".maigo" / "review" / "7" / "moved.md")
        own = tmp_path / ".maigo" / "pr" / "7" / "review.md"
        own.parent.mkdir(parents=True)
        own.write_text((review.parent / "moved.md").read_text())
        (review.parent / "moved.md").unlink()
        row = self._run(monkeypatch, capsys, tmp_path, checked=False)
        assert row["last_reviewed_at"] is None
        assert row["acked_current"] is False

    def test_acked_current_requires_matching_head(self, tmp_path, monkeypatch, capsys):
        self._write_report(
            tmp_path,
            acknowledged_by=YOU,
            acknowledged_at="2026-01-03T00:00:00+00:00",
        )
        same = self._run(monkeypatch, capsys, tmp_path, checked=False)
        assert same["acked_current"] is True and same["checked"] is True
        moved = self._run(monkeypatch, capsys, tmp_path, head="b" * 40, checked=False)
        assert moved["acked_current"] is False and moved["checked"] is False

    def test_learn_pending_skips_items_already_learned(
        self, tmp_path, monkeypatch, capsys
    ):
        self._write_report(tmp_path)
        fresh = self._run(
            monkeypatch,
            capsys,
            tmp_path,
            checked=True,
            checkbox_change="checked",
            prior_badges=[],
        )
        learned = self._run(
            monkeypatch,
            capsys,
            tmp_path,
            checked=True,
            checkbox_change="checked",
            prior_badges=["🧠"],
        )
        assert fresh["learn_pending"] is True
        assert learned["learn_pending"] is False

    def test_old_call_shape_has_no_new_fields(self, tmp_path, monkeypatch, capsys):
        self._write_report(tmp_path)
        row = self._run(monkeypatch, capsys, tmp_path)
        assert not {"checked", "learn_pending", "acked_current"} & row.keys()

    def test_checked_is_null_when_not_supplied_but_other_field_is(
        self, tmp_path, monkeypatch, capsys
    ):
        self._write_report(tmp_path)
        row = self._run(monkeypatch, capsys, tmp_path, prior_badges=[])
        assert row["checked"] is None


class TestEvaluateItemsReviewOverrides:
    URL = "https://github.com/o/r/pull/7"
    HEAD = "a" * 40

    def _item(self):
        return {
            "type": "👀",
            "url": self.URL,
            "prior_status": None,
            "checked": False,
            "gh_meta": {
                "state": "OPEN",
                "author": {"login": "carol"},
                "createdAt": "2026-01-01T00:00:00Z",
                "headRefOid": self.HEAD,
            },
        }

    def _record(self, **extra):
        return {
            "version": 1,
            "source": self.URL,
            "head_sha": self.HEAD,
            "verdict": "APPROVE",
            "reviewed_at": "2026-01-02T00:00:00+00:00",
            **extra,
        }

    def test_override_replaces_the_report_read_from_disk(self, tmp_path):
        now = datetime(2026, 2, 1, tzinfo=timezone.utc)
        kwargs = {"you": YOU, "repo": "o/r", "maigo_root": str(tmp_path), "now": now}
        # No report on disk: without an override the item is not acked.
        plain = bs.evaluate_items([self._item()], **kwargs)[0]
        assert plain["acked_current"] is False
        acked = self._record(
            acknowledged_by=YOU, acknowledged_at="2026-01-03T00:00:00+00:00"
        )
        item = {**self._item(), "prior_badges": []}
        result = bs.evaluate_items(
            [item], review_overrides={self.URL: acked}, **kwargs
        )[0]
        assert result["acked_current"] is True and result["checked"] is True
        unacked = bs.evaluate_items(
            [item], review_overrides={self.URL: self._record()}, **kwargs
        )[0]
        assert unacked["acked_current"] is False and unacked["checked"] is False

    def test_invalid_type_raises_value_error(self, tmp_path):
        with pytest.raises(ValueError, match="第 0 項"):
            bs.evaluate_items(
                [{"type": "?"}],
                you=YOU,
                repo="o/r",
                maigo_root="",
                now=datetime(2026, 2, 1, tzinfo=timezone.utc),
            )


class TestIndexEntryPathLast:
    def test_detail_closes_the_entry_after_the_title(self):
        entry = bs.index_entry(
            bs.ItemType.REVIEW_PR,
            bs.BoardStatus.PENDING_REVIEW,
            "i/1.md",
            "My  title",
            "carol",
        )
        assert entry == "👀 待 review @carol — My title i/1.md"

    def test_empty_title_leaves_only_the_path(self):
        entry = bs.index_entry(
            bs.ItemType.REVIEW_PR, bs.BoardStatus.PENDING_REVIEW, "i/1.md", "", ""
        )
        assert entry == "👀 待 review — i/1.md"


@pytest.mark.parametrize(
    "resolved,body,state,expected",
    [
        pytest.param(
            True, "", "COMMENTED", bs.BoardStatus.AWAITING_REVIEW, id="resolved-inline"
        ),
        pytest.param(
            False, "", "COMMENTED", bs.BoardStatus.NEW_COMMENT, id="unresolved-inline"
        ),
        pytest.param(
            True,
            "Please explain",
            "COMMENTED",
            bs.BoardStatus.NEW_COMMENT,
            id="review-body",
        ),
        pytest.param(
            True,
            "",
            "CHANGES_REQUESTED",
            bs.BoardStatus.CHANGES_REQUESTED,
            id="blocking-review",
        ),
    ],
)
def test_thread_resolution_does_not_clear_independent_review(
    resolved, body, state, expected
):
    meta = {
        "state": "OPEN",
        "author": {"login": YOU},
        "createdAt": "2026-09-01T00:00:00Z",
        "reviewDecision": "CHANGES_REQUESTED" if state == "CHANGES_REQUESTED" else "",
        "reviews": [
            {
                "id": "R1",
                "state": state,
                "body": body,
                "author": {"login": "other"},
                "submittedAt": "2026-09-02T00:00:00Z",
            }
        ],
        "reviewThreads": [
            {
                "isResolved": resolved,
                "comments": [
                    {
                        "author": {"login": "other"},
                        "createdAt": "2026-09-02T00:00:00Z",
                        "pullRequestReview": {"id": "R1"},
                    }
                ],
            }
        ],
    }
    assert (
        _classify(bs.ItemType.OWN_PR, meta, bs.BoardStatus.NEW_COMMENT).status
        is expected
    )


@pytest.mark.parametrize(
    "replied_at,submitted_at,later_review_at,expected",
    [
        pytest.param(
            "2026-09-03", "2026-09-03", None, bs.BoardStatus.AWAITING_REVIEW, id="reply"
        ),
        pytest.param(
            "2026-09-03",
            None,
            None,
            bs.BoardStatus.AWAITING_REVIEW,
            id="thread-comment-only",
        ),
        pytest.param(
            "2026-09-01",
            "2026-09-03",
            None,
            bs.BoardStatus.AWAITING_REVIEW,
            id="draft-reply-submitted-later",
        ),
        pytest.param(
            "2026-09-03",
            "2026-09-03",
            "2026-09-04",
            bs.BoardStatus.NEW_COMMENT,
            id="review-after-reply",
        ),
    ],
)
def test_your_reply_in_resolved_thread_counts_as_your_activity(
    replied_at, submitted_at, later_review_at, expected
):
    def review(review_id, login, body, day):
        return {
            "id": review_id,
            "state": "COMMENTED",
            "body": body,
            "author": {"login": login},
            "submittedAt": f"{day}T00:00:00Z",
        }

    reviews = [review("R1", "other", "Please explain", "2026-09-02")]
    if submitted_at:
        reviews.append(review("R2", YOU, "", submitted_at))
    if later_review_at:
        reviews.append(review("R3", "other", "One more thing", later_review_at))
    meta = {
        "state": "OPEN",
        "author": {"login": YOU},
        "createdAt": "2026-09-01T00:00:00Z",
        "reviews": reviews,
        "reviewThreads": [
            {
                "isResolved": True,
                "comments": [
                    {
                        "author": {"login": YOU},
                        "createdAt": f"{replied_at}T00:00:00Z",
                        "pullRequestReview": {"id": "R2"},
                    }
                ],
            }
        ],
    }
    assert (
        _classify(bs.ItemType.OWN_PR, meta, bs.BoardStatus.NEW_COMMENT).status
        is expected
    )


@pytest.mark.parametrize(
    "author,open_repliers,resolved_reply,expected",
    [
        pytest.param(
            YOU, ["other"], True, bs.BoardStatus.NEW_COMMENT, id="unanswered-thread"
        ),
        pytest.param(
            YOU,
            ["other", YOU],
            True,
            bs.BoardStatus.AWAITING_REVIEW,
            id="answered-thread",
        ),
        pytest.param(
            YOU,
            ["other", YOU, "other"],
            True,
            bs.BoardStatus.NEW_COMMENT,
            id="follow-up-after-your-reply",
        ),
        pytest.param(
            "other",
            ["other"],
            False,
            bs.BoardStatus.TAKEN_OVER,
            id="untouched-takeover",
        ),
    ],
)
def test_unanswered_thread_outlasts_your_later_activity_elsewhere(
    author, open_repliers, resolved_reply, expected
):
    def thread(resolved, day, *logins):
        return {
            "isResolved": resolved,
            "comments": [
                {"author": {"login": login}, "createdAt": f"{day}T0{hour}:00:00Z"}
                for hour, login in enumerate(logins)
            ],
        }

    threads = [thread(False, "2026-09-02", *open_repliers)]
    if resolved_reply:
        threads.append(thread(True, "2026-09-03", YOU))
    meta = {
        "state": "OPEN",
        "author": {"login": author},
        "createdAt": "2026-09-01T00:00:00Z",
        "reviewThreads": threads,
    }
    assert (
        _classify(bs.ItemType.OWN_PR, meta, bs.BoardStatus.AWAITING_REVIEW).status
        is expected
    )


@pytest.mark.parametrize(
    "linker,body_link,later_comments,expected",
    [
        pytest.param(
            YOU,
            "#discussion_r11",
            [],
            bs.BoardStatus.AWAITING_REVIEW,
            id="linked-reply",
        ),
        pytest.param(
            YOU,
            "#discussion_r12",
            [],
            bs.BoardStatus.AWAITING_REVIEW,
            id="linked-reply-to-follow-up",
        ),
        pytest.param(YOU, "", [], bs.BoardStatus.NEW_COMMENT, id="unlinked-reply"),
        pytest.param(
            YOU,
            "#discussion_r11",
            [("thread", "other", "04"), ("top", YOU, "05")],
            bs.BoardStatus.NEW_COMMENT,
            id="follow-up-after-linked-reply",
        ),
        pytest.param(
            YOU,
            "#discussion_r123",
            [],
            bs.BoardStatus.NEW_COMMENT,
            id="longer-id-link",
        ),
        pytest.param(
            "other",
            "#discussion_r11",
            [("top", YOU, "04")],
            bs.BoardStatus.NEW_COMMENT,
            id="link-by-someone-else",
        ),
    ],
)
def test_top_level_reply_linking_a_thread_answers_it(
    linker, body_link, later_comments, expected
):
    def comment(login, day, **extra):
        return {
            "author": {"login": login},
            "createdAt": f"2026-09-{day}T00:00:00Z",
            **extra,
        }

    pr_url = "https://github.com/o/r/pull/1"
    thread_comments = [
        comment("other", "02", url=f"{pr_url}#discussion_r{number}")
        for number in (11, 12)
    ]
    top_level = [comment(linker, "03", body=f"Done, see {pr_url}{body_link}")]
    for place, login, day in later_comments:
        if place == "thread":
            thread_comments.append(comment(login, day))
        else:
            top_level.append(comment(login, day, body="Pushed"))
    meta = {
        "state": "OPEN",
        "author": {"login": YOU},
        "createdAt": "2026-09-01T00:00:00Z",
        "comments": top_level,
        "reviewThreads": [{"isResolved": False, "comments": thread_comments}],
    }
    assert (
        _classify(bs.ItemType.OWN_PR, meta, bs.BoardStatus.AWAITING_REVIEW).status
        is expected
    )


def _by(login, day, typename=None, **extra):
    author = {"login": login}
    if typename:
        author["__typename"] = typename
    return {"author": author, "createdAt": f"2026-09-{day}T00:00:00Z", **extra}


def _your_pr(**extra):
    return {
        "state": "OPEN",
        "author": {"login": YOU},
        "createdAt": "2026-09-01T00:00:00Z",
        **extra,
    }


@pytest.mark.parametrize(
    "typename,expected",
    [
        pytest.param("Bot", bs.BoardStatus.AWAITING_REVIEW, id="bot"),
        pytest.param("User", bs.BoardStatus.NEW_COMMENT, id="user"),
        pytest.param(None, bs.BoardStatus.NEW_COMMENT, id="unknown-type"),
    ],
)
@pytest.mark.parametrize("source", ["comment", "review"])
def test_later_activity_from_a_bot_is_not_a_new_comment(source, typename, expected):
    event = _by("sonarqubecloud", "02", typename)
    if source == "comment":
        meta = _your_pr(comments=[event])
    else:
        review = {**event, "state": "COMMENTED", "body": "Report"}
        meta = _your_pr(reviews=[review])
    assert (
        _classify(bs.ItemType.OWN_PR, meta, bs.BoardStatus.AWAITING_REVIEW).status
        is expected
    )


@pytest.mark.parametrize(
    "repliers,expected",
    [
        pytest.param(
            [("scanner", "Bot")], bs.BoardStatus.AWAITING_REVIEW, id="bot-only"
        ),
        pytest.param(
            [("other", "User"), ("scanner", "Bot")],
            bs.BoardStatus.NEW_COMMENT,
            id="bot-after-human",
        ),
        pytest.param(
            [("other", "User"), (YOU, "User"), ("scanner", "Bot")],
            bs.BoardStatus.AWAITING_REVIEW,
            id="bot-after-your-reply",
        ),
        pytest.param(
            [("scanner", None)], bs.BoardStatus.NEW_COMMENT, id="unknown-type"
        ),
    ],
)
def test_bot_comments_do_not_leave_a_thread_unanswered(repliers, expected):
    comments = [
        _by(login, f"0{day}", typename)
        for day, (login, typename) in enumerate(repliers, start=2)
    ]
    # A later comment of yours elsewhere, so only the thread rule can flag the PR.
    meta = _your_pr(
        comments=[_by(YOU, "09")],
        reviewThreads=[{"isResolved": False, "comments": comments}],
    )
    assert (
        _classify(bs.ItemType.OWN_PR, meta, bs.BoardStatus.AWAITING_REVIEW).status
        is expected
    )


def test_linked_reply_answers_a_thread_that_a_bot_commented_on_afterwards():
    link = "https://github.com/o/r/pull/1#discussion_r11"
    meta = _your_pr(
        comments=[_by(YOU, "03", body=f"Done, see {link}")],
        reviewThreads=[
            {
                "isResolved": False,
                "comments": [
                    _by("other", "02", "User", url=link),
                    _by("scanner", "04", "Bot"),
                ],
            }
        ],
    )
    assert (
        _classify(bs.ItemType.OWN_PR, meta, bs.BoardStatus.AWAITING_REVIEW).status
        is bs.BoardStatus.AWAITING_REVIEW
    )


@pytest.mark.parametrize(
    "typename,expected",
    [
        pytest.param("Bot", bs.BoardStatus.NEEDS_INFO, id="bot"),
        pytest.param("User", bs.BoardStatus.NEW_REPLY, id="user"),
        pytest.param(None, bs.BoardStatus.NEW_REPLY, id="unknown-type"),
    ],
)
def test_bot_comment_on_an_issue_is_not_a_new_reply(typename, expected):
    meta = {
        "state": "OPEN",
        "author": {"login": "reporter"},
        "createdAt": "2026-09-01T00:00:00Z",
        "comments": [_by(YOU, "02"), _by("triage", "03", typename)],
    }
    assert (
        _classify(bs.ItemType.ISSUE, meta, bs.BoardStatus.NEEDS_INFO).status is expected
    )


@pytest.mark.parametrize(
    "typename,checked",
    [pytest.param("Bot", True, id="bot"), pytest.param(None, False, id="unknown-type")],
)
@pytest.mark.parametrize("open_thread", [False, True])
def test_bot_comment_keeps_your_checkbox(open_thread, typename, checked):
    meta = _your_pr(comments=[_by("scanner", "05", typename)])
    if open_thread:
        # Keeps the status at `有新 comment` for a reason you already checked off.
        meta["reviewThreads"] = [
            {"isResolved": False, "comments": [_by("other", "02", "User")]}
        ]
    item = {
        "type": "🔀",
        "url": "https://github.com/o/r/pull/7",
        "gh_meta": meta,
        "checked": True,
        "prior_checked": True,
        "prior_others_activity_at": "2026-09-03T00:00:00Z",
    }
    result = bs.evaluate_items(
        [item],
        you=YOU,
        repo="o/r",
        maigo_root="",
        now=datetime(2026, 9, 10, tzinfo=timezone.utc),
    )[0]
    assert result["checked"] is checked


@pytest.mark.parametrize("untimed", ["thread-comment", "top-level-reply"])
def test_linked_reply_without_comparable_time_leaves_thread_unanswered(untimed):
    url = "https://github.com/o/r/pull/1#discussion_r11"
    thread_comment = {"author": {"login": "other"}, "url": url}
    reply = {"author": {"login": YOU}, "body": f"Done, see {url}"}
    if untimed != "thread-comment":
        thread_comment["createdAt"] = "2026-09-02T00:00:00Z"
    if untimed != "top-level-reply":
        reply["createdAt"] = "2026-09-03T00:00:00Z"
    meta = {
        "state": "OPEN",
        "author": {"login": YOU},
        "createdAt": "2026-09-01T00:00:00Z",
        "comments": [reply],
        "reviewThreads": [{"isResolved": False, "comments": [thread_comment]}],
    }
    assert (
        _classify(bs.ItemType.OWN_PR, meta, bs.BoardStatus.AWAITING_REVIEW).status
        is bs.BoardStatus.NEW_COMMENT
    )


def test_index_entry_carries_branch_for_live_own_pr():
    def item(kind, state="OPEN", **meta):
        gh_meta = {"state": state, "headRefName": "fix-retry", **meta}
        return {"type": kind, "gh_meta": gh_meta}

    own, review, merged, unprintable = bs.evaluate_items(
        [
            item("🔀"),
            item("👀"),
            item("🔀", state="MERGED"),
            item("🔀", headRefName="a b"),
        ],
        you=YOU,
        repo="",
        maigo_root="",
        now=datetime(2026, 10, 1, tzinfo=timezone.utc),
    )
    assert own["index_entry"].endswith(" 🌿fix-retry —")
    for other in (review, merged, unprintable):
        assert "🌿" not in other["index_entry"]
