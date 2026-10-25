import pytest
from starlette.testclient import TestClient
from src.app import app
from src.models import Opportunity
from src.store import init_db, insert_record
from src.review_cli import main as cli_main

@pytest.fixture
def hardening_db(tmp_path, monkeypatch):
    db_file = str(tmp_path / "hardening.db")
    monkeypatch.setenv("OPPORTUNITY_RADAR_DB", db_file)
    conn = init_db(db_file)
    
    record = Opportunity(
        id="valid-pending-1",
        title="Hardening Test Challenge",
        canonical_url="https://example.org/test",
        source_url="https://example.org/test-src",
        raw_content="Hardening raw content with % symbol and quotes '",
        deadline=None,
        lifecycle_status="unknown",
        review_status="pending_review",
        eligibility_status="unconfirmed",
    )
    insert_record(conn, record)
    conn.close()
    return db_file

def test_sql_injection_attempt_in_search_query_safe(hardening_db):
    client = TestClient(app)
    # Attempt typical SQL injection syntax
    response = client.get("/?q=' OR '1'='1")
    assert response.status_code == 200
    # Pending record must still not be returned
    assert "Hardening Test Challenge" not in response.text

def test_wildcard_search_does_not_leak_pending_records(hardening_db):
    client = TestClient(app)
    response = client.get("/?q=%")
    assert response.status_code == 200
    assert "Hardening Test Challenge" not in response.text

def test_cli_rejects_nonexistent_record_id_without_crash(hardening_db, monkeypatch):
    monkeypatch.setattr("builtins.input", lambda prompt="": "APPROVE")
    exit_code = cli_main(["--db", hardening_db, "approve", "non-existent-uuid-1234"])
    assert exit_code != 0

def test_cli_failed_confirmation_aborts_without_mutation(hardening_db, monkeypatch):
    # Pass incorrect confirmation text
    monkeypatch.setattr("builtins.input", lambda prompt="": "yes")
    exit_code = cli_main(["--db", hardening_db, "approve", "valid-pending-1"])
    assert exit_code != 0
    
    # Assert database record remains pending_review
    conn = init_db(hardening_db)
    cur = conn.cursor()
    cur.execute("SELECT review_status FROM opportunities WHERE id = ?", ("valid-pending-1",))
    row = cur.fetchone()
    conn.close()
    assert row[0] == "pending_review"
