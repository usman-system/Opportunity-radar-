import sqlite3
import pytest
from src.models import Opportunity
from src.store import init_db, insert_record, get_record, list_records_by_status, update_review_status

def test_insert_and_persist_record_with_evidence(tmp_path):
    db_file = str(tmp_path / "test.db")
    conn = init_db(db_file)
    sample = Opportunity(
        id="test-1",
        title="Test Challenge",
        source_url="https://example.com/source",
        canonical_url="https://example.com/canonical",
        raw_content="Content",
        deadline="2026-11-15",
        eligibility_status="verified_eligible",
        eligibility_evidence="Evidence",
        evidence_url="https://example.com/evidence",
        uncertainty_reason=None,
        last_verified_at="2026-10-25",
        discovered_at="2026-10-25T00:00:00Z",
        review_status="pending_review",
        lifecycle_status="open",
    )
    assert insert_record(conn, sample) is True
    rec = get_record(conn, "test-1")
    assert rec is not None
    assert rec["title"] == "Test Challenge"
    assert rec["lifecycle_status"] == "open"
    conn.close()

def test_duplicate_rejection(tmp_path):
    db_file = str(tmp_path / "test.db")
    conn = init_db(db_file)
    sample1 = Opportunity(
        id="test-1",
        title="Test 1",
        source_url="https://example.com",
        canonical_url="https://example.com/same",
        raw_content="Content",
        eligibility_status="unconfirmed",
    )
    sample2 = Opportunity(
        id="test-2",
        title="Test 2",
        source_url="https://example.com",
        canonical_url="https://example.com/same",
        raw_content="Content",
        eligibility_status="unconfirmed",
    )
    assert insert_record(conn, sample1) is True
    assert insert_record(conn, sample2) is False
    conn.close()

def test_seed_ingestion_and_review_workflow(tmp_path):
    db_file = str(tmp_path / "test.db")
    conn = init_db(db_file)
    sample = Opportunity(
        id="test-review",
        title="Review Test",
        source_url="https://example.com",
        canonical_url="https://example.com/rev",
        raw_content="Content",
        eligibility_status="unconfirmed",
        review_status="pending_review",
    )
    insert_record(conn, sample)
    pending = list_records_by_status(conn, "pending_review")
    assert len(pending) == 1
    assert pending[0]["id"] == "test-review"
    
    assert update_review_status(conn, "test-review", "approved") is True
    assert len(list_records_by_status(conn, "pending_review")) == 0
    assert len(list_records_by_status(conn, "approved")) == 1
    conn.close()

def test_migration_adds_lifecycle_status_to_legacy_db(tmp_path):
    db_file = str(tmp_path / "legacy.db")
    # Simulate a legacy schema without lifecycle_status
    conn = sqlite3.connect(db_file)
    conn.execute("""
        CREATE TABLE opportunities (
            id TEXT PRIMARY KEY,
            title TEXT NOT NULL,
            source_url TEXT NOT NULL,
            canonical_url TEXT UNIQUE NOT NULL,
            raw_content TEXT NOT NULL,
            deadline TEXT,
            eligibility_status TEXT NOT NULL,
            eligibility_evidence TEXT,
            evidence_url TEXT,
            uncertainty_reason TEXT,
            last_verified_at TEXT,
            discovered_at TEXT NOT NULL,
            review_status TEXT NOT NULL
        );
    """)
    conn.commit()
    conn.close()

    # init_db should migrate and add lifecycle_status safely
    conn = init_db(db_file)
    cursor = conn.cursor()
    cursor.execute("PRAGMA table_info(opportunities);")
    cols = [r[1] for r in cursor.fetchall()]
    assert "lifecycle_status" in cols
    conn.close()
