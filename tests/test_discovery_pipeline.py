from datetime import date, timedelta
import pytest
from src.discovery import RawCandidate
from src.normalization import ingest_candidates
from src.store import init_db
from src.review_cli import main as cli_main

FUTURE_DEADLINE = (date.today() + timedelta(days=30)).isoformat()

@pytest.fixture
def isolated_db(tmp_path):
    db_path = str(tmp_path / "pipeline_test.db")
    conn = init_db(db_path)
    yield conn, db_path
    conn.close()

def make_candidate(url_suffix="1", **overrides) -> RawCandidate:
    defaults = {
        "source_id": "nasa_space_apps",
        "source_url": "https://www.spaceappschallenge.org",
        "title": f"NASA Challenge {url_suffix}",
        "canonical_url": f"https://www.spaceappschallenge.org/{url_suffix}",
        "raw_content": f"Challenge content {url_suffix}",
        "discovered_at": "2026-10-25T12:00:00Z",
        "deadline": FUTURE_DEADLINE,
        "lifecycle_status": "open",
        "eligibility_evidence": "Open globally",
        "evidence_url": f"https://www.spaceappschallenge.org/{url_suffix}",
        "uncertainty_reason": None,
    }
    defaults.update(overrides)
    return RawCandidate(**defaults)

def test_first_ingestion_inserts_as_pending_review(isolated_db):
    conn, _ = isolated_db
    candidate = make_candidate()

    results = ingest_candidates(conn, [candidate])
    assert len(results) == 1
    assert results[0].outcome == "inserted"

    cur = conn.cursor()
    cur.execute("SELECT review_status, eligibility_status, title FROM opportunities WHERE canonical_url = ?", (candidate.canonical_url,))
    row = cur.fetchone()
    assert row[0] == "pending_review"
    assert row[1] == "unconfirmed"
    assert row[2] == candidate.title

def test_rediscovery_safety_preserves_approved_status_and_fields(isolated_db, monkeypatch):
    conn, db_path = isolated_db
    original = make_candidate("persist-test", title="Original Title", deadline=FUTURE_DEADLINE)

    # Ingest candidate
    results = ingest_candidates(conn, [original])
    rec_id = results[0].record_id
    assert rec_id is not None

    # Human review: Approve the record
    monkeypatch.setattr("builtins.input", lambda prompt="": "APPROVE")
    assert cli_main(["--db", db_path, "approve", rec_id]) == 0

    # Rediscover with altered title, altered deadline, altered content
    rediscovered = make_candidate(
        "persist-test",
        title="Altered Untrusted Title",
        deadline=(date.today() + timedelta(days=60)).isoformat(),
        raw_content="Altered untrusted body",
    )
    rediscover_results = ingest_candidates(conn, [rediscovered])

    assert len(rediscover_results) == 1
    assert rediscover_results[0].outcome == "duplicate"

    # Assert database record was NOT mutated
    cur = conn.cursor()
    cur.execute(
        "SELECT title, deadline, raw_content, review_status FROM opportunities WHERE id = ?",
        (rec_id,),
    )
    row = cur.fetchone()
    assert row[0] == "Original Title"
    assert row[1] == FUTURE_DEADLINE
    assert row[2] == "Challenge content persist-test"
    assert row[3] == "approved"

def test_rediscovery_preserves_rejected_status(isolated_db, monkeypatch):
    conn, db_path = isolated_db
    candidate = make_candidate("reject-test")

    results = ingest_candidates(conn, [candidate])
    rec_id = results[0].record_id

    # Human review: Reject the record
    monkeypatch.setattr("builtins.input", lambda prompt="": "REJECT")
    assert cli_main(["--db", db_path, "reject", rec_id]) == 0

    # Rediscover
    rediscover_results = ingest_candidates(conn, [candidate])
    assert rediscover_results[0].outcome == "duplicate"

    cur = conn.cursor()
    cur.execute("SELECT review_status FROM opportunities WHERE id = ?", (rec_id,))
    assert cur.fetchone()[0] == "rejected"

def test_batch_failure_isolation_and_empty_batch(isolated_db):
    conn, _ = isolated_db

    # Empty batch
    assert ingest_candidates(conn, []) == []

    # Batch with 1 invalid candidate and 1 valid candidate
    invalid_candidate = make_candidate("bad", title="   ")
    valid_candidate = make_candidate("good")

    results = ingest_candidates(conn, [invalid_candidate, valid_candidate])
    assert len(results) == 2
    assert results[0].outcome == "rejected"
    assert "Title must not be empty" in (results[0].reason or "")
    assert results[1].outcome == "inserted"


def test_ingest_candidates_structured_roundtrip(tmp_path):
    from src.store import init_db, row_to_opportunity, get_record
    db_path = str(tmp_path / "test_pipeline_struct.db")
    conn = init_db(db_path)

    candidate = RawCandidate(
        source_id="nasa_space_apps",
        source_url="https://example.com/roundtrip",
        title="Roundtrip Test",
        canonical_url="https://example.com/roundtrip",
        raw_content="Content",
        discovered_at="2026-10-25T12:00:00Z",
        education_levels=["high_school"],
        participation_mode="individual",
        citizenship_requirement="global",
        eligible_countries=None,
        participation_cost="free",
        compensation="unpaid",
        min_age=14,
        max_age=18,
    )

    results = ingest_candidates(conn, [candidate])
    assert len(results) == 1
    assert results[0].outcome == "inserted"

    row = get_record(conn, results[0].record_id)
    assert row is not None
    loaded_opp = row_to_opportunity(dict(row))
    assert loaded_opp.education_levels == ["high_school"]
    assert loaded_opp.participation_mode == "individual"
    assert loaded_opp.citizenship_requirement == "global"
    assert loaded_opp.eligible_countries is None
    assert loaded_opp.participation_cost == "free"
    assert loaded_opp.compensation == "unpaid"
    assert loaded_opp.min_age == 14
    assert loaded_opp.max_age == 18
    assert loaded_opp.eligibility_status == "unconfirmed"
    assert loaded_opp.review_status == "pending_review"
    conn.close()
