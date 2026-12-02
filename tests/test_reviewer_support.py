from datetime import date, timedelta
import pytest
from src.models import Opportunity
from src.monitoring import FreshnessPolicy
from src.reviewer_support import build_review_summary
from src.store import init_db, insert_record
from src.review_cli import main as review_cli_main

def make_test_opp(**overrides) -> Opportunity:
    today = date(2026, 10, 25)
    defaults = {
        "canonical_url": "https://example.org/quantum",
        "title": "Quantum Computing Challenge 2026",
        "raw_content": "Official rules and entry details.",
        "source_url": "https://example.org",
        "eligibility_status": "unconfirmed",
        "eligibility_evidence": None,
        "evidence_url": None,
        "uncertainty_reason": None,
        "deadline": (today + timedelta(days=25)).isoformat(),
        "last_verified_at": today.isoformat(),
        "review_status": "pending_review",
        "lifecycle_status": "open",
        "id": "opp_rev_1",
        "discovered_at": "2026-10-20T12:00:00Z",
    }
    defaults.update(overrides)
    return Opportunity(**defaults)

def test_blocked_readiness_on_invalid_canonical_url():
    today = date(2026, 10, 25)
    opp = make_test_opp(canonical_url="javascript:alert(1)")
    summary = build_review_summary(opp, today)
    assert summary.readiness == "BLOCKED"
    assert any("Canonical URL" in b.message for b in summary.blockers)

def test_blocked_readiness_on_open_expired_deadline():
    today = date(2026, 10, 25)
    opp = make_test_opp(
        deadline=(today - timedelta(days=2)).isoformat(),
        lifecycle_status="open"
    )
    summary = build_review_summary(opp, today)
    assert summary.readiness == "BLOCKED"
    assert any("Contradiction" in b.message for b in summary.blockers)

def test_review_required_on_stale_record():
    today = date(2026, 10, 25)
    opp = make_test_opp(
        last_verified_at=(today - timedelta(days=12)).isoformat(),
        lifecycle_status="open"
    )
    summary = build_review_summary(opp, today, FreshnessPolicy(open_threshold_days=7))
    assert summary.readiness == "REVIEW REQUIRED"
    assert any(w.code == "stale_verification" for w in summary.warnings)

def test_ready_for_decision_when_clean():
    today = date(2026, 10, 25)
    opp = make_test_opp(
        last_verified_at=today.isoformat(),
        deadline=(today + timedelta(days=30)).isoformat(),
        lifecycle_status="open"
    )
    summary = build_review_summary(opp, today)
    assert summary.readiness == "READY FOR DECISION"
    assert len(summary.blockers) == 0
    assert len(summary.warnings) == 0

def test_summary_does_not_mutate_record():
    today = date(2026, 10, 25)
    opp = make_test_opp(review_status="pending_review", lifecycle_status="unknown")
    build_review_summary(opp, today)
    assert opp.review_status == "pending_review"
    assert opp.lifecycle_status == "unknown"

def test_cli_show_renders_summary(tmp_path, capsys):
    db_file = str(tmp_path / "cli_summary.db")
    conn = init_db(db_file)
    today = date.today()
    opp = make_test_opp(
        deadline=(today + timedelta(days=25)).isoformat(),
        last_verified_at=today.isoformat(),
    )
    insert_record(conn, opp)
    conn.close()

    exit_code = review_cli_main(["--db", db_file, "show", opp.id])
    assert exit_code == 0
    out = capsys.readouterr().out
    assert "REVIEWER DECISION SUPPORT" in out
    assert "Readiness: READY FOR DECISION" in out
    assert "Recommended Actions:" in out
