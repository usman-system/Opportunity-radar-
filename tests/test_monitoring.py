import sqlite3
from datetime import date, timedelta
import pytest
from src.models import Opportunity
from src.monitoring import (
    FreshnessPolicy,
    evaluate_freshness,
    evaluate_lifecycle_consistency,
    evaluate_opportunity,
)
from src.store import init_db, insert_record
from src.monitor_cli import main as monitor_cli_main

def make_monitored_opp(**overrides) -> Opportunity:
    today = date(2026, 10, 25)
    defaults = {
        "canonical_url": "https://example.org/rover",
        "title": "Rover Challenge",
        "raw_content": "Official announcement text.",
        "source_url": "https://example.org",
        "eligibility_status": "unconfirmed",
        "eligibility_evidence": None,
        "evidence_url": None,
        "uncertainty_reason": None,
        "deadline": (today + timedelta(days=20)).isoformat(),
        "last_verified_at": today.isoformat(),
        "review_status": "approved",
        "lifecycle_status": "open",
        "id": "opp_mon1",
        "discovered_at": "2026-10-20T12:00:00Z",
    }
    defaults.update(overrides)
    return Opportunity(**defaults)

def test_freshness_threshold_boundaries():
    today = date(2026, 10, 25)
    policy = FreshnessPolicy(open_threshold_days=7)

    # Exactly 7 days: not stale
    opp_7d = make_monitored_opp(last_verified_at=(today - timedelta(days=7)).isoformat())
    findings = evaluate_freshness(opp_7d, today, policy)
    assert not any(f.code == "stale_verification" for f in findings)

    # 8 days: stale
    opp_8d = make_monitored_opp(last_verified_at=(today - timedelta(days=8)).isoformat())
    findings = evaluate_freshness(opp_8d, today, policy)
    assert any(f.code == "stale_verification" for f in findings)

def test_upcoming_and_rolling_thresholds():
    today = date(2026, 10, 25)
    policy = FreshnessPolicy(upcoming_threshold_days=14, rolling_threshold_days=30)

    # Upcoming: 14 days fresh, 15 days stale
    opp_up_fresh = make_monitored_opp(lifecycle_status="upcoming", last_verified_at=(today - timedelta(days=14)).isoformat())
    assert not evaluate_freshness(opp_up_fresh, today, policy)

    opp_up_stale = make_monitored_opp(lifecycle_status="upcoming", last_verified_at=(today - timedelta(days=15)).isoformat())
    assert any(f.code == "stale_verification" for f in evaluate_freshness(opp_up_stale, today, policy))

    # Rolling: 30 days fresh, 31 days stale
    opp_roll_stale = make_monitored_opp(lifecycle_status="rolling", last_verified_at=(today - timedelta(days=31)).isoformat())
    assert any(f.code == "stale_verification" for f in evaluate_freshness(opp_roll_stale, today, policy))

def test_closed_status_exempt_from_routine_stale():
    today = date(2026, 10, 25)
    opp_closed = make_monitored_opp(
        lifecycle_status="closed",
        last_verified_at=(today - timedelta(days=180)).isoformat(),
        deadline=(today - timedelta(days=200)).isoformat(),
    )
    findings = evaluate_opportunity(opp_closed, today)
    assert not any(f.code == "stale_verification" for f in findings)
    assert not any(f.code == "expired_deadline" for f in findings)

def test_missing_or_future_verification_date():
    today = date(2026, 10, 25)
    opp_missing = make_monitored_opp(last_verified_at=None)
    assert any(f.code == "missing_verification_date" for f in evaluate_freshness(opp_missing, today))

    opp_future = make_monitored_opp(last_verified_at=(today + timedelta(days=2)).isoformat())
    assert any(f.code == "future_verification_date" for f in evaluate_freshness(opp_future, today))

def test_expired_deadline_on_open_opportunity_warns_without_mutating():
    today = date(2026, 10, 25)
    opp = make_monitored_opp(lifecycle_status="open", deadline=(today - timedelta(days=1)).isoformat())
    findings = evaluate_lifecycle_consistency(opp, today)
    assert any(f.code == "expired_deadline" for f in findings)
    assert opp.lifecycle_status == "open"  # immutable in-memory

def test_monitor_cli_is_strictly_read_only(tmp_path, capsys):
    today = date.today()
    db_file = str(tmp_path / "mon_test.db")
    conn = init_db(db_file)
    opp = make_monitored_opp(last_verified_at=(today - timedelta(days=10)).isoformat())
    insert_record(conn, opp)
    conn.close()

    # Read state before
    conn = sqlite3.connect(db_file)
    before_dump = conn.execute("SELECT * FROM opportunities").fetchall()
    conn.close()

    # Run CLI
    exit_code = monitor_cli_main(["--db", db_file])
    assert exit_code == 0

    out = capsys.readouterr().out
    assert "stale_verification" in out

    # Read state after and verify exact equality
    conn = sqlite3.connect(db_file)
    after_dump = conn.execute("SELECT * FROM opportunities").fetchall()
    conn.close()

    assert before_dump == after_dump
