import sqlite3
from datetime import date
from src.models import OpportunityRecord
from src.store import init_db, insert_record, get_record, list_records_by_status, update_review_status
from src.normalizer import normalize_url, generate_opportunity_id
from src.seed_data import get_seed_records
from src.ingest import run_ingestion

def test_insert_and_persist_record_with_evidence(tmp_path):
    db_file = tmp_path / "test_evidence.db"
    conn = init_db(str(db_file))
    
    sample = OpportunityRecord(
        id="hash_evidence_01",
        title="NASA Space Apps",
        source_url="https://spaceappschallenge.org?utm_source=twitter",
        canonical_url="https://spaceappschallenge.org",
        raw_content="Global space hackathon.",
        deadline=date(2026, 10, 5),
        eligibility_status="verified_eligible",
        eligibility_evidence="Global participation is open to individuals worldwide.",
        evidence_url="https://spaceappschallenge.org/rules",
        uncertainty_reason=None,
        last_verified_at=date(2026, 10, 24)
    )

    assert insert_record(conn, sample) is True
    conn.close()

    reopened = sqlite3.connect(str(db_file))
    row = get_record(reopened, "hash_evidence_01")
    reopened.close()

    assert row["eligibility_evidence"] == "Global participation is open to individuals worldwide."
    assert row["last_verified_at"] == "2026-10-24"
    assert row["review_status"] == "pending_review"

def test_duplicate_rejection(tmp_path):
    db_file = tmp_path / "test_dup.db"
    conn = init_db(str(db_file))

    raw_1 = "https://agency.gov/comp?utm_source=test"
    raw_2 = "https://agency.gov/comp"
    canon = normalize_url(raw_1)
    rec_id = generate_opportunity_id(canon)

    r1 = OpportunityRecord(id=rec_id, title="Test", source_url=raw_1, canonical_url=canon, raw_content="A")
    r2 = OpportunityRecord(id=rec_id, title="Test", source_url=raw_2, canonical_url=canon, raw_content="B")

    assert insert_record(conn, r1) is True
    assert insert_record(conn, r2) is False
    conn.close()

def test_seed_ingestion_and_review_workflow(tmp_path):
    db_file = str(tmp_path / "test_ingest.db")
    run_ingestion(db_file)

    conn = init_db(db_file)
    pending = list_records_by_status(conn, "pending_review")
    assert len(pending) == 5

    # Test approving an opportunity
    first_id = pending[0]["id"]
    assert update_review_status(conn, first_id, "approved") is True
    
    approved = list_records_by_status(conn, "approved")
    assert len(approved) == 1
    assert approved[0]["id"] == first_id

    remaining_pending = list_records_by_status(conn, "pending_review")
    assert len(remaining_pending) == 4
    conn.close()
