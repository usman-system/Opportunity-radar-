import json
import re
import sqlite3
import bcrypt
import pytest
from starlette.testclient import TestClient

import src.store as store
from src.app import app
from src.auth import MAX_LOGIN_BODY_BYTES, login_rate_limiter
from src.models import Opportunity
from src.store import apply_review_decision, get_record, init_db, insert_record, update_review_status

TEST_ADMIN_USER = "usman_admin"
TEST_ADMIN_PASS = "CorrectHorseBatteryStaple!2026"
TEST_ADMIN_HASH = bcrypt.hashpw(
    TEST_ADMIN_PASS.encode("utf-8"), bcrypt.gensalt(rounds=4)
).decode("utf-8")


@pytest.fixture
def phase2_env(tmp_path, monkeypatch):
    db_file = str(tmp_path / "phase2.db")
    monkeypatch.setenv("OPPORTUNITY_RADAR_DB", db_file)
    monkeypatch.setenv("ADMIN_USERNAME", TEST_ADMIN_USER)
    monkeypatch.setenv("ADMIN_PASSWORD_HASH", TEST_ADMIN_HASH)
    monkeypatch.setenv("ENVIRONMENT", "development")
    login_rate_limiter.reset()

    conn = init_db(db_file)
    insert_record(conn, Opportunity(
        id="opp-pending",
        title="Pending Space Fellowship",
        canonical_url="https://example.org/pending",
        source_url="https://example.org/pending-src",
        raw_content="Pending details",
        deadline="2028-06-01",
        lifecycle_status="open",
        review_status="pending_review",
        eligibility_status="unconfirmed",
    ))
    conn.execute(
        "UPDATE opportunities SET review_signal = ? WHERE id = ?",
        ("changes_detected: deadline", "opp-pending"),
    )
    insert_record(conn, Opportunity(
        id="opp-approved",
        title="Approved Future Competition",
        canonical_url="https://example.org/approved",
        source_url="https://example.org/approved-src",
        raw_content="Approved details",
        deadline="2028-07-01",
        lifecycle_status="open",
        review_status="approved",
        eligibility_status="verified_eligible",
    ))
    insert_record(conn, Opportunity(
        id="opp-rejected",
        title="Rejected Program",
        canonical_url="https://example.org/rejected",
        source_url="https://example.org/rejected-src",
        raw_content="Rejected details",
        deadline="2028-08-01",
        lifecycle_status="open",
        review_status="rejected",
        eligibility_status="verified_ineligible",
    ))
    conn.commit()
    conn.close()
    yield db_file
    login_rate_limiter.reset()


def _login_and_get_csrf(client: TestClient) -> str:
    resp = client.post(
        "/login",
        data={"username": TEST_ADMIN_USER, "password": TEST_ADMIN_PASS},
        follow_redirects=False,
    )
    assert resp.status_code == 303
    page = client.get("/review")
    assert page.status_code == 200
    match = re.search(r'name="csrf_token"\s+value="([^"]+)"', page.text)
    assert match is not None
    return match.group(1)


def test_unauthenticated_review_get_redirects_and_post_rejects_without_db_mutation(phase2_env):
    client = TestClient(app)

    r_get = client.get("/review", follow_redirects=False)
    assert r_get.status_code == 303
    assert r_get.headers["location"] == "/login"

    r_post = client.post("/review/opp-pending", data={"decision": "approved"}, follow_redirects=False)
    assert r_post.status_code == 401

    conn = sqlite3.connect(phase2_env)
    row = get_record(conn, "opp-pending")
    audit_count = conn.execute("SELECT COUNT(*) FROM audit_log").fetchone()[0]
    conn.close()
    assert row["review_status"] == "pending_review"
    assert row["review_signal"] == "changes_detected: deadline"
    assert audit_count == 0


def test_review_post_requires_valid_csrf_token(phase2_env):
    client = TestClient(app)
    csrf_token = _login_and_get_csrf(client)
    assert len(csrf_token) >= 32

    missing = client.post("/review/opp-pending", data={"decision": "approved"}, follow_redirects=False)
    assert missing.status_code == 403

    forged = client.post(
        "/review/opp-pending",
        data={"decision": "approved", "csrf_token": "forged_csrf_value"},
        follow_redirects=False,
    )
    assert forged.status_code == 403

    conn = sqlite3.connect(phase2_env)
    row = get_record(conn, "opp-pending")
    audit_count = conn.execute("SELECT COUNT(*) FROM audit_log").fetchone()[0]
    conn.close()
    assert row["review_status"] == "pending_review"
    assert audit_count == 0


def test_review_decisions_approve_reject_and_clear_signal_audit_logged(phase2_env):
    client = TestClient(app)
    csrf_token = _login_and_get_csrf(client)

    # 1. clear_signal preserves review_status and logs audit entry
    r_clear = client.post(
        "/review/opp-pending",
        data={"decision": "clear_signal", "csrf_token": csrf_token},
        follow_redirects=False,
    )
    assert r_clear.status_code == 303

    conn = sqlite3.connect(phase2_env)
    row = get_record(conn, "opp-pending")
    assert row["review_status"] == "pending_review"
    assert row["review_signal"] is None

    # 2. approve updates review_status, sets last_verified_at, and logs audit entry
    r_approve = client.post(
        "/review/opp-pending",
        data={"decision": "approved", "csrf_token": csrf_token},
        follow_redirects=False,
    )
    assert r_approve.status_code == 303
    row = get_record(conn, "opp-pending")
    assert row["review_status"] == "approved"
    assert row["last_verified_at"] is not None

    # 3. reject updates review_status and logs audit entry
    r_reject = client.post(
        "/review/opp-pending",
        data={"decision": "rejected", "csrf_token": csrf_token},
        follow_redirects=False,
    )
    assert r_reject.status_code == 303
    row = get_record(conn, "opp-pending")
    assert row["review_status"] == "rejected"

    logs = conn.execute(
        "SELECT admin_user, action, opportunity_id, previous_state, resulting_state FROM audit_log ORDER BY id ASC"
    ).fetchall()
    conn.close()
    assert [l[1] for l in logs] == ["clear_signal", "approved", "rejected"]
    assert all(l[0] == TEST_ADMIN_USER and l[2] == "opp-pending" for l in logs)
    assert json.loads(logs[0][3])["review_signal"] == "changes_detected: deadline"
    assert json.loads(logs[0][4])["review_status"] == "pending_review"
    assert json.loads(logs[1][4])["review_status"] == "approved"
    assert json.loads(logs[2][4])["review_status"] == "rejected"


def test_invalid_decision_rejected_at_route_and_storage_layers(phase2_env):
    client = TestClient(app)
    csrf_token = _login_and_get_csrf(client)

    bad_resp = client.post(
        "/review/opp-pending",
        data={"decision": "pending_review", "csrf_token": csrf_token},
        follow_redirects=False,
    )
    assert bad_resp.status_code == 400

    conn = init_db(phase2_env)
    with pytest.raises(ValueError):
        update_review_status(conn, "opp-pending", "clear_signal")
    with pytest.raises(ValueError):
        apply_review_decision(conn, "opp-pending", "invalid_action", TEST_ADMIN_USER)
    audit_count = conn.execute("SELECT COUNT(*) FROM audit_log").fetchone()[0]
    conn.close()
    assert audit_count == 0


def test_review_post_enforces_8kb_body_limit(phase2_env):
    client = TestClient(app)
    csrf_token = _login_and_get_csrf(client)

    oversized = "a" * (MAX_LOGIN_BODY_BYTES + 128)
    resp = client.post(
        "/review/opp-pending",
        data={"decision": "approved", "csrf_token": csrf_token, "pad": oversized},
        follow_redirects=False,
    )
    assert resp.status_code == 413

    conn = sqlite3.connect(phase2_env)
    row = get_record(conn, "opp-pending")
    conn.close()
    assert row["review_status"] == "pending_review"


def test_public_homepage_remains_accessible_without_auth_and_hides_unapproved(phase2_env):
    client = TestClient(app)
    resp = client.get("/")
    assert resp.status_code == 200
    assert "Approved Future Competition" in resp.text
    assert "Pending Space Fellowship" not in resp.text
    assert "Rejected Program" not in resp.text


def test_atomic_rollback_when_audit_log_insertion_fails(phase2_env, monkeypatch):
    conn = init_db(phase2_env)

    # Case A: SQLite trigger failure aborts audit_log insert and rolls back opportunity update
    conn.execute("""
        CREATE TRIGGER block_audit_insert
        BEFORE INSERT ON audit_log
        BEGIN
            SELECT RAISE(ABORT, 'simulated_audit_failure');
        END;
    """)
    conn.commit()

    with pytest.raises(sqlite3.IntegrityError):
        apply_review_decision(conn, "opp-pending", "approved", TEST_ADMIN_USER)

    row = get_record(conn, "opp-pending")
    assert row["review_status"] == "pending_review"
    assert row["last_verified_at"] is None
    assert row["review_signal"] == "changes_detected: deadline"
    assert conn.execute("SELECT COUNT(*) FROM audit_log").fetchone()[0] == 0

    # Case B: Python exception during audit_log insert rolls back opportunity update
    conn.execute("DROP TRIGGER block_audit_insert;")
    conn.commit()

    def _boom(*args, **kwargs):
        raise RuntimeError("simulated_python_failure")

    monkeypatch.setattr(store, "record_audit_log", _boom)

    with pytest.raises(RuntimeError, match="simulated_python_failure"):
        apply_review_decision(conn, "opp-pending", "approved", TEST_ADMIN_USER)

    row2 = get_record(conn, "opp-pending")
    assert row2["review_status"] == "pending_review"
    assert row2["last_verified_at"] is None
    assert row2["review_signal"] == "changes_detected: deadline"
    assert conn.execute("SELECT COUNT(*) FROM audit_log").fetchone()[0] == 0
    conn.close()
