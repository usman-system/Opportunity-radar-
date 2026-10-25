import sqlite3
from src.models import OpportunityRecord
from src.store import init_db, insert_record, get_record
from src.normalizer import normalize_url, generate_opportunity_id

def test_insert_and_persist_record(tmp_path):
    db_file = tmp_path / "test_opportunities.db"
    conn = init_db(str(db_file))
    
    sample = OpportunityRecord(
        id="test_hash_001",
        title="NASA Deep Space Food Challenge",
        source_url="https://example.com/challenge?utm_source=feed",
        canonical_url="https://example.com/challenge",
        raw_content="Call for innovative food production systems for deep space missions."
    )

    assert sample.review_status == "pending_review"
    assert sample.eligibility_status == "unknown"
    assert sample.discovered_at.tzinfo is not None

    inserted = insert_record(conn, sample)
    assert inserted is True
    conn.close()

    reopened_conn = sqlite3.connect(str(db_file))
    row = get_record(reopened_conn, "test_hash_001")
    reopened_conn.close()

    assert row is not None
    assert row["title"] == "NASA Deep Space Food Challenge"
    assert row["canonical_url"] == "https://example.com/challenge"
    assert row["review_status"] == "pending_review"

def test_prevent_duplicate_inserts(tmp_path):
    db_file = tmp_path / "test_duplicates.db"
    conn = init_db(str(db_file))

    raw_url_1 = "https://agency.gov/opportunity?id=42&utm_source=newsletter"
    raw_url_2 = "https://agency.gov/opportunity?utm_medium=social&id=42"

    canonical_1 = normalize_url(raw_url_1)
    canonical_2 = normalize_url(raw_url_2)

    assert canonical_1 == canonical_2
    assert canonical_1 == "https://agency.gov/opportunity?id=42"

    record_id = generate_opportunity_id(canonical_1)

    record_1 = OpportunityRecord(
        id=record_id,
        title="ESA Rocketry Challenge",
        source_url=raw_url_1,
        canonical_url=canonical_1,
        raw_content="Payload design competition."
    )

    record_2 = OpportunityRecord(
        id=record_id,
        title="ESA Rocketry Challenge (Updated Title)",
        source_url=raw_url_2,
        canonical_url=canonical_2,
        raw_content="Payload design competition."
    )

    first_insert = insert_record(conn, record_1)
    assert first_insert is True

    second_insert = insert_record(conn, record_2)
    assert second_insert is False

    cursor = conn.cursor()
    cursor.execute("SELECT COUNT(*) FROM opportunities;")
    total_count = cursor.fetchone()[0]
    assert total_count == 1

    conn.close()
