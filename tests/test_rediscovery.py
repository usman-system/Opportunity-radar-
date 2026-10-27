from datetime import datetime, timezone, timedelta
import pytest
from src.models import Opportunity
from src.store import init_db, insert_record, get_record, update_review_status
from src.review_cli import list_pending

@pytest.fixture
def conn(tmp_path):
    db_file = str(tmp_path / "test_rediscovery.db")
    return init_db(db_file)

def make_opp(idx=1, **kwargs):
    future_dt = datetime(2026, 11, 15, 12, 0, tzinfo=timezone.utc)
    now_dt = datetime(2026, 10, 27, 12, 0, tzinfo=timezone.utc)
    base = {
        "id": f"opp_{idx:016d}",
        "title": f"Opportunity {idx}",
        "source_url": f"https://example.com/opp/{idx}",
        "canonical_url": f"https://example.com/opp/{idx}",
        "raw_content": f"Original content for opportunity {idx}.",
        "deadline": future_dt,
        "eligibility_status": "unconfirmed",
        "eligibility_evidence": "Open to undergraduate students worldwide.",
        "evidence_url": f"https://example.com/opp/{idx}/rules",
        "uncertainty_reason": None,
        "last_verified_at": None,
        "discovered_at": now_dt,
        "review_status": "pending_review",
        "lifecycle_status": "active",
        "education_levels": ["undergraduate"],
        "participation_mode": "individual",
        "citizenship_requirement": "global",
        "eligible_countries": None,
        "participation_cost": "free",
        "compensation": "unpaid",
        "min_age": 18,
        "max_age": 25,
    }
    base.update(kwargs)
    return Opportunity(**base)

def test_idempotent_migration(tmp_path):
    db_file = str(tmp_path / "idempotent.db")
    conn1 = init_db(db_file)
    opp = make_opp(1)
    assert insert_record(conn1, opp) is True
    conn1.close()

    # Running init_db a second time must preserve existing data and columns
    conn2 = init_db(db_file)
    cursor = conn2.cursor()
    cursor.execute("PRAGMA table_info(opportunities)")
    cols = [r[1] for r in cursor.fetchall()]
    assert "review_signal" in cols
    assert "last_observed_at" in cols
    row = get_record(conn2, opp.id)
    assert row is not None
    assert row["title"] == "Opportunity 1"
    conn2.close()

def test_new_record_behavior(conn):
    opp = make_opp(1)
    assert insert_record(conn, opp) is True
    row = get_record(conn, opp.id)
    assert row["review_signal"] is None
    assert row["last_observed_at"] is None
    assert row["review_status"] == "pending_review"

def test_identical_rediscovery_and_whitespace(conn):
    opp1 = make_opp(1)
    assert insert_record(conn, opp1) is True

    # Rediscovery with harmless whitespace difference in raw_content
    opp1_dup = make_opp(1, raw_content="Original   content\nfor opportunity 1.")
    assert insert_record(conn, opp1_dup) is False

    row = get_record(conn, opp1.id)
    assert row["review_signal"] is None
    assert row["last_observed_at"] is not None
    assert row["raw_content"] == "Original content for opportunity 1."

def test_changed_deadline(conn):
    opp1 = make_opp(1)
    insert_record(conn, opp1)
    orig_deadline = get_record(conn, opp1.id)["deadline"]

    new_dt = datetime(2026, 12, 1, 12, 0, tzinfo=timezone.utc)
    opp1_mod = make_opp(1, deadline=new_dt)
    assert insert_record(conn, opp1_mod) is False

    row = get_record(conn, opp1.id)
    assert row["review_signal"] == "changes_detected: deadline"
    assert row["deadline"] == orig_deadline

def test_changed_eligibility_evidence(conn):
    opp1 = make_opp(1)
    insert_record(conn, opp1)

    opp1_mod = make_opp(1, eligibility_evidence="Open only to graduate students.")
    assert insert_record(conn, opp1_mod) is False

    row = get_record(conn, opp1.id)
    assert row["review_signal"] == "changes_detected: eligibility_evidence"
    assert row["eligibility_evidence"] == "Open to undergraduate students worldwide."

def test_changed_structured_eligibility(conn):
    opp1 = make_opp(1)
    insert_record(conn, opp1)

    opp1_mod = make_opp(
        1,
        education_levels=["graduate"],
        participation_cost="fee_required",
        min_age=21,
    )
    assert insert_record(conn, opp1_mod) is False

    row = get_record(conn, opp1.id)
    assert row["review_signal"] == "changes_detected: education_levels, min_age, participation_cost"
    assert row["participation_cost"] == "free"
    assert row["min_age"] == 18

def test_overrides_and_last_verified_preserved(conn):
    opp1 = make_opp(1)
    insert_record(conn, opp1)
    verified_ts = "2026-10-27T10:00:00Z"
    update_review_status(conn, opp1.id, "approved", verified_ts)

    opp1_mod = make_opp(1, title="Updated Upstream Title", compensation="paid_stipend")
    assert insert_record(conn, opp1_mod) is False

    row = get_record(conn, opp1.id)
    assert row["review_status"] == "approved"
    assert row["last_verified_at"] == verified_ts
    assert row["title"] == "Opportunity 1"
    assert row["compensation"] == "unpaid"
    assert row["review_signal"] == "changes_detected: compensation, title"

def test_signal_stability_and_non_erasure(conn, capsys):
    opp1 = make_opp(1)
    insert_record(conn, opp1)

    opp1_mod = make_opp(1, raw_content="Materially different content.")
    insert_record(conn, opp1_mod)
    row1 = get_record(conn, opp1.id)
    assert row1["review_signal"] == "changes_detected: raw_content"

    # Repeated identical changed candidate does not duplicate signal
    insert_record(conn, opp1_mod)
    row2 = get_record(conn, opp1.id)
    assert row2["review_signal"] == "changes_detected: raw_content"

    # Subsequent candidate matching stored record does NOT erase unresolved signal
    insert_record(conn, opp1)
    row3 = get_record(conn, opp1.id)
    assert row3["review_signal"] == "changes_detected: raw_content"

    # Verify CLI surfaces the review signal
    list_pending(conn)
    captured = capsys.readouterr().out
    assert "changes_detected: raw_content" in captured
