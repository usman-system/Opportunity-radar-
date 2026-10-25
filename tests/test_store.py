import sqlite3
from src.models import OpportunityRecord
from src.store import init_db, insert_record, get_record

def test_insert_and_persist_record(tmp_path):
    db_file = tmp_path / "test_opportunities.db"
    
    # 1. Initialize production database schema
    conn = init_db(str(db_file))
    
    sample = OpportunityRecord(
        id="test_hash_001",
        title="NASA Deep Space Food Challenge",
        source_url="https://example.com/challenge?utm_source=feed",
        canonical_url="https://example.com/challenge",
        raw_content="Call for innovative food production systems for deep space missions."
    )

    # 2. Check default states
    assert sample.review_status == "pending_review"
    assert sample.eligibility_status == "unknown"
    assert sample.discovered_at.tzinfo is not None

    # 3. Write and close
    inserted = insert_record(conn, sample)
    assert inserted is True
    conn.close()

    # 4. Reopen from disk to prove persistence
    reopened_conn = sqlite3.connect(str(db_file))
    row = get_record(reopened_conn, "test_hash_001")
    reopened_conn.close()

    assert row is not None
    assert row["title"] == "NASA Deep Space Food Challenge"
    assert row["canonical_url"] == "https://example.com/challenge"
    assert row["review_status"] == "pending_review"
