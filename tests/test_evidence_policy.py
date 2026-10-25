import pytest
from datetime import date, timedelta
from src.models import Opportunity
from src.store import init_db, insert_record
from src.review_cli import main as cli_review_main

def make_opp(**overrides) -> Opportunity:
    defaults = {
        "id": "opp_test123",
        "title": "Robotics Challenge 2026",
        "canonical_url": "https://example.org/robotics",
        "source_url": "https://example.org",
        "raw_content": "Official announcement text for the challenge.",
        "discovered_at": "2026-10-25T12:00:00Z",
        "deadline": (date.today() + timedelta(days=30)).isoformat(),
        "lifecycle_status": "open",
        "eligibility_status": "unconfirmed",
        "eligibility_evidence": None,
        "evidence_url": None,
        "uncertainty_reason": None,
        "review_status": "pending_review",
        "last_verified_at": date.today().isoformat(),
    }
    defaults.update(overrides)
    return Opportunity(**defaults)

def test_missing_last_verified_at_blocks_approval():
    opp = make_opp(last_verified_at=None)
    errors = opp.validate_for_approval(require_verified_date=True)
    assert any("last_verified_at is required" in e for e in errors)

def test_verified_eligibility_without_quote_or_url_blocked():
    opp_no_quote = make_opp(eligibility_status="verified_eligible", eligibility_evidence=None, evidence_url="https://example.org/rules")
    assert any("requires an evidence quote" in e for e in opp_no_quote.validate_for_approval())

    opp_no_url = make_opp(eligibility_status="verified_eligible", eligibility_evidence="Valid quote", evidence_url=None)
    assert any("requires a valid evidence URL" in e for e in opp_no_url.validate_for_approval())

def test_unconfirmed_eligibility_is_not_blocked():
    opp = make_opp(eligibility_status="unconfirmed", eligibility_evidence=None, evidence_url=None)
    assert not any("eligibility" in e.lower() for e in opp.validate_for_approval(require_verified_date=True))

def test_open_with_past_deadline_contradiction_is_blocked():
    past_date = (date.today() - timedelta(days=5)).isoformat()
    opp = make_opp(deadline=past_date, lifecycle_status="open")
    errors = opp.validate_for_approval(require_verified_date=True)
    assert any("Contradiction" in e for e in errors)

def test_closed_historical_with_past_deadline_is_allowed():
    past_date = (date.today() - timedelta(days=40)).isoformat()
    opp = make_opp(deadline=past_date, lifecycle_status="closed", raw_content="Historical edition archive.")
    assert opp.validate_for_approval(require_verified_date=True) == []

def test_unknown_lifecycle_requires_uncertainty_reason():
    opp = make_opp(lifecycle_status="unknown", uncertainty_reason=None)
    errors = opp.validate_for_approval(require_verified_date=True)
    assert any("requires an uncertainty reason" in e for e in errors)

    opp_with_reason = make_opp(lifecycle_status="unknown", uncertainty_reason="No dates announced yet.")
    assert opp_with_reason.validate_for_approval() == []

def test_cli_approval_stamps_verification_date(tmp_path, monkeypatch):
    db_file = str(tmp_path / "review_test.db")
    conn = init_db(db_file)
    opp = make_opp(last_verified_at=None)
    insert_record(conn, opp)
    conn.close()

    monkeypatch.setattr("builtins.input", lambda prompt="": "APPROVE")
    exit_code = cli_review_main(["--db", db_file, "approve", opp.id])
    assert exit_code == 0

    conn = init_db(db_file)
    cur = conn.cursor()
    cur.execute("SELECT review_status, last_verified_at FROM opportunities WHERE id = ?", (opp.id,))
    row = cur.fetchone()
    conn.close()

    assert row[0] == "approved"
    assert row[1] == date.today().isoformat()
