from datetime import date, timedelta
import pytest
from starlette.testclient import TestClient
from src.app import app
from src.models import Opportunity
from src.store import init_db, insert_record
from src.review_cli import main as cli_main

def test_full_pipeline_seed_to_review_to_publication(tmp_path, monkeypatch):
    # 1. Setup isolated database
    db_path = str(tmp_path / "e2e_test.db")
    monkeypatch.setenv("OPPORTUNITY_RADAR_DB", db_path)
    
    conn = init_db(db_path)
    future_deadline = (date.today() + timedelta(days=30)).isoformat()
    opp_to_approve = Opportunity(
        id="e2e-approved",
        title="E2E Global Space Challenge",
        canonical_url="https://example.org/e2e-space",
        source_url="https://example.org/e2e-source",
        raw_content="Opportunity to be approved in review workflow",
        deadline=future_deadline,
        lifecycle_status="open",
        review_status="pending_review",
        eligibility_status="unconfirmed",
    )
    opp_to_reject = Opportunity(
        id="e2e-rejected",
        title="E2E Unverified Drone Program",
        canonical_url="https://example.org/e2e-drone",
        source_url="https://example.org/e2e-drone-source",
        raw_content="Opportunity to be rejected in review workflow",
        deadline=None,
        lifecycle_status="unknown",
        review_status="pending_review",
        eligibility_status="unconfirmed",
    )
    opp_to_stay_pending = Opportunity(
        id="e2e-pending",
        title="E2E Pending Workshop",
        canonical_url="https://example.org/e2e-pending",
        source_url="https://example.org/e2e-pending-source",
        raw_content="Opportunity staying in queue",
        deadline=None,
        lifecycle_status="unknown",
        review_status="pending_review",
        eligibility_status="unconfirmed",
    )
    
    insert_record(conn, opp_to_approve)
    insert_record(conn, opp_to_reject)
    insert_record(conn, opp_to_stay_pending)
    conn.close()

    client = TestClient(app)

    # 2. Before review: None of the records should appear on the public route
    resp = client.get("/")
    assert resp.status_code == 200
    assert "E2E Global Space Challenge" not in resp.text
    assert "E2E Unverified Drone Program" not in resp.text
    assert "E2E Pending Workshop" not in resp.text

    # 3. Execute review workflow via review_cli.main with typed confirmation guards
    monkeypatch.setattr("builtins.input", lambda prompt="": "APPROVE")
    ret_approve = cli_main(["--db", db_path, "approve", "e2e-approved"])
    assert ret_approve == 0

    monkeypatch.setattr("builtins.input", lambda prompt="": "REJECT")
    ret_reject = cli_main(["--db", db_path, "reject", "e2e-rejected"])
    assert ret_reject == 0

    # 4. After review: Verify public boundary
    resp_after = client.get("/")
    assert resp_after.status_code == 200
    html = resp_after.text
    assert "E2E Global Space Challenge" in html
    assert "Open" in html
    assert future_deadline in html
    assert "E2E Unverified Drone Program" not in html
    assert "E2E Pending Workshop" not in html

    # 5. Persistence across fresh connections: reopen DB and assert state
    conn_verify = init_db(db_path)
    cur = conn_verify.cursor()
    cur.execute("SELECT id, review_status FROM opportunities ORDER BY id")
    rows = dict(cur.fetchall())
    conn_verify.close()

    assert rows["e2e-approved"] == "approved"
    assert rows["e2e-rejected"] == "rejected"
    assert rows["e2e-pending"] == "pending_review"
