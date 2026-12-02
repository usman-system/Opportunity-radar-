from datetime import date, timedelta
import pytest
from starlette.testclient import TestClient
from src.app import app
from src.models import Opportunity
from src.store import init_db, insert_record

@pytest.fixture
def seeded_db(tmp_path, monkeypatch):
    db_file = str(tmp_path / "app_fixture.db")
    monkeypatch.setenv("OPPORTUNITY_RADAR_DB", db_file)
    conn = init_db(db_file)
    
    today = date.today()
    future_nasa_deadline = (today + timedelta(days=45)).isoformat()
    future_urc_deadline = (today + timedelta(days=30)).isoformat()
    past_erc_deadline = (today - timedelta(days=60)).isoformat()

    records = [
        Opportunity(
            id="nasa-2026",
            title="NASA International Space Apps Challenge 2026",
            canonical_url="https://example.org/nasa-portal",
            source_url="https://example.org/nasa-src",
            raw_content="NASA hackathon data challenge",
            deadline=future_nasa_deadline,
            lifecycle_status="open",
            review_status="approved",
            eligibility_status="unconfirmed",
        ),
        Opportunity(
            id="urc-2027",
            title="University Rover Challenge 2027",
            canonical_url="https://example.org/urc-portal",
            source_url="https://example.org/urc-src",
            raw_content="URC university robotics",
            deadline=future_urc_deadline,
            lifecycle_status="open",
            review_status="approved",
            eligibility_status="verified_eligible",
            eligibility_evidence="Open to undergraduate and graduate students worldwide.",
            evidence_url="https://example.org/urc-rules",
        ),
        Opportunity(
            id="erc-2026",
            title="European Rover Challenge 2026",
            canonical_url="https://example.org/erc-portal",
            source_url="https://example.org/erc-src",
            raw_content="ERC historical challenge",
            deadline=past_erc_deadline,
            lifecycle_status="closed",
            review_status="approved",
            eligibility_status="unconfirmed",
        ),
        Opportunity(
            id="esa-pending",
            title="ESA Fly Your Satellite! Programme",
            canonical_url="https://example.org/esa-portal",
            source_url="https://example.org/esa-src",
            raw_content="ESA educational satellites",
            deadline=None,
            lifecycle_status="unknown",
            review_status="pending_review",
            eligibility_status="unconfirmed",
        ),
        Opportunity(
            id="ansys-rejected",
            title="Ansys Student Aerospace Engineering Fellowship",
            canonical_url="https://example.org/ansys-portal",
            source_url="https://example.org/ansys-src",
            raw_content="Ansys simulation grant",
            deadline=None,
            lifecycle_status="unknown",
            review_status="rejected",
            eligibility_status="unconfirmed",
        ),
        Opportunity(
            id="rolling-approved",
            title="Approved Rolling Initiative",
            canonical_url="https://example.org/rolling-portal",
            source_url="https://example.org/rolling-src",
            raw_content="Continuous rolling applications",
            deadline=None,
            lifecycle_status="rolling",
            review_status="approved",
            eligibility_status="unconfirmed",
        ),
    ]
    for r in records:
        insert_record(conn, r)
    conn.close()
    return db_file

@pytest.fixture
def client(seeded_db):
    return TestClient(app)

def test_index_status_code(client):
    response = client.get("/")
    assert response.status_code == 200

def test_index_shows_only_approved_records(client):
    response = client.get("/")
    assert response.status_code == 200
    html = response.text
    # Approved records must be visible
    assert "NASA International Space Apps Challenge 2026" in html
    assert "University Rover Challenge 2027" in html
    assert "European Rover Challenge 2026" not in html
    assert "Approved Rolling Initiative" in html
    # Pending and rejected records must never appear
    assert "ESA Fly Your Satellite! Programme" not in html
    assert "Ansys Student Aerospace Engineering Fellowship" not in html

def test_index_marks_closed_opportunity_historical(client):
    response = client.get("/?include_closed=1")
    assert response.status_code == 200
    html = response.text
    assert "European Rover Challenge 2026" in html
    assert "Closed" in html
    assert "This opportunity is from a closed edition." in html

def test_index_omits_missing_deadlines_without_fabrication(client):
    response = client.get("/")
    assert response.status_code == 200
    html = response.text
    assert "Approved Rolling Initiative" in html
    assert "Rolling" in html
    assert "Deadline: None" not in html
    assert "Deadline: TBD" not in html
    assert "Deadline: N/A" not in html

def test_index_displays_evidence_box_when_available(client):
    response = client.get("/")
    assert response.status_code == 200
    html = response.text
    assert "Open to undergraduate and graduate students worldwide." in html
    assert "View Official Rulebook" in html

def test_index_keyword_search_filters_results(client):
    response = client.get("/?q=Space")
    assert response.status_code == 200
    html = response.text
    assert "NASA International Space Apps Challenge 2026" in html
    assert "European Rover Challenge 2026" not in html

def test_index_eligibility_filter(client):
    response = client.get("/?status=verified_eligible")
    assert response.status_code == 200
    html = response.text
    assert "University Rover Challenge 2027" in html
    assert "NASA International Space Apps Challenge 2026" not in html

import sqlite3


def test_public_presentation_all_eight_fields_rendered(client, seeded_db):
    """Ensure all eight eligibility metadata fields render correctly when populated."""
    conn = sqlite3.connect(seeded_db)
    cursor = conn.cursor()
    cursor.execute("""
        INSERT INTO opportunities (
            id, title, raw_content, canonical_url, source_url, discovered_at, review_status, eligibility_status,
            education_levels, participation_mode, citizenship_requirement, eligible_countries,
            participation_cost, compensation, min_age, max_age
        ) VALUES (
            'opp-pop-1', 'Populated Challenge', 'Content', 'https://example.com/pop', 'https://example.com/pop-src', '2026-10-25 12:00:00', 'approved', 'verified_eligible',
            '["undergraduate", "graduate"]', 'individual', 'restricted_countries', '["US", "CA"]',
            'free', 'paid_stipend', 18, 30
        )
    """)
    conn.commit()
    conn.close()

    response = client.get("/")
    assert response.status_code == 200
    html = response.text

    assert "Populated Challenge" in html
    assert "Undergraduate, Graduate" in html
    assert "Individual" in html
    assert "Restricted Countries" in html
    assert "US, CA" in html
    assert "Free" in html
    assert "Paid Stipend" in html
    assert "18" in html
    assert "30" in html
    assert '["undergraduate"' not in html
    assert '["US"' not in html


def test_public_presentation_fallbacks_and_missing_values(client, seeded_db):
    """Ensure missing values render as 'Not specified' and 'unknown' renders as 'Unknown'."""
    conn = sqlite3.connect(seeded_db)
    cursor = conn.cursor()
    cursor.execute("""
        INSERT INTO opportunities (
            id, title, raw_content, canonical_url, source_url, discovered_at, review_status, eligibility_status,
            education_levels, participation_mode, citizenship_requirement, eligible_countries,
            participation_cost, compensation, min_age, max_age
        ) VALUES (
            'opp-empty-1', 'Empty Challenge', 'Content', 'https://example.com/empty', 'https://example.com/empty-src', '2026-10-25 12:00:00', 'approved', 'verified_eligible',
            NULL, 'unknown', 'unknown', NULL, 'unknown', 'unknown', NULL, NULL
        )
    """)
    conn.commit()
    conn.close()

    response = client.get("/")
    assert response.status_code == 200
    html = response.text

    assert "Empty Challenge" in html
    assert "Not specified" in html
    assert "Unknown" in html
    assert "Open to all countries" not in html
    assert "Unrestricted" not in html


def test_public_presentation_malformed_json_resilience(client, seeded_db):
    """Ensure malformed JSON strings in list columns fail safely without an HTTP 500."""
    conn = sqlite3.connect(seeded_db)
    cursor = conn.cursor()
    cursor.execute("""
        INSERT INTO opportunities (
            id, title, raw_content, canonical_url, source_url, discovered_at, review_status, eligibility_status,
            education_levels, eligible_countries
        ) VALUES (
            'opp-malformed-1', 'Malformed Challenge', 'Content', 'https://example.com/malformed', 'https://example.com/malformed-src', '2026-10-25 12:00:00', 'approved', 'verified_eligible',
            '{bad json}', '{corrupt country}'
        )
    """)
    conn.commit()
    conn.close()

    response = client.get("/")
    assert response.status_code == 200
    html = response.text
    assert "Malformed Challenge" in html
    assert "Not specified" in html


def test_public_presentation_strictly_approved_only(client, seeded_db):
    """Ensure non-approved records (pending_review, rejected) are never exposed via cards or query params."""
    resp = client.get("/")
    assert resp.status_code == 200
    assert "ESA Fly Your Satellite! Programme" not in resp.text
    assert "Ansys Student Aerospace Engineering Fellowship" not in resp.text

    resp_q = client.get("/?q=Satellite")
    assert resp_q.status_code == 200
    assert "ESA Fly Your Satellite! Programme" not in resp_q.text

    resp_s = client.get("/?status=unconfirmed")
    assert resp_s.status_code == 200
    assert "ESA Fly Your Satellite! Programme" not in resp_s.text
    assert "Ansys Student Aerospace Engineering Fellowship" not in resp_s.text


def test_public_presentation_preserves_database_immutability(client, seeded_db):
    """Verify that public route rendering is strictly read-only and never mutates rows."""
    conn = sqlite3.connect(seeded_db)
    cursor = conn.cursor()
    cursor.execute("""
        INSERT INTO opportunities (
            id, title, raw_content, canonical_url, source_url, discovered_at, review_status, eligibility_status,
            education_levels, participation_mode
        ) VALUES (
            'opp-immut-1', 'Immutable Opp', 'Content', 'https://example.com/immut', 'https://example.com/immut-src', '2026-10-25 12:00:00', 'approved', 'verified_eligible',
            '["undergraduate"]', 'unknown'
        )
    """)
    conn.commit()
    conn.close()

    response = client.get("/")
    assert response.status_code == 200

    conn = sqlite3.connect(seeded_db)
    cursor = conn.cursor()
    cursor.execute("SELECT education_levels, participation_mode FROM opportunities WHERE id = 'opp-immut-1'")
    row = cursor.fetchone()
    conn.close()

    assert row[0] == '["undergraduate"]'
    assert row[1] == 'unknown'


def test_filtering_education_level_strict(client, seeded_db):
    """Ensure education filter matches listed levels or open_to_all, excluding unknown."""
    conn = sqlite3.connect(seeded_db)
    cursor = conn.cursor()
    cursor.execute("""
        INSERT INTO opportunities (
            id, title, raw_content, canonical_url, source_url, discovered_at, review_status, eligibility_status,
            education_levels
        ) VALUES (
            'opp-ed-undergrad', 'Undergrad Only Space Opp', 'Content', 'https://example.com/ed1', 'https://example.com/src1', '2026-10-25 12:00:00', 'approved', 'verified_eligible',
            '["undergraduate"]'
        ), (
            'opp-ed-open', 'Open For All Space Opp', 'Content', 'https://example.com/ed2', 'https://example.com/src2', '2026-10-25 12:00:00', 'approved', 'verified_eligible',
            '["open_to_all"]'
        ), (
            'opp-ed-grad', 'Grad Only Opp', 'Content', 'https://example.com/ed3', 'https://example.com/src3', '2026-10-25 12:00:00', 'approved', 'verified_eligible',
            '["graduate"]'
        ), (
            'opp-ed-unknown', 'Unknown Education Opp', 'Content', 'https://example.com/ed4', 'https://example.com/src4', '2026-10-25 12:00:00', 'approved', 'verified_eligible',
            NULL
        )
    """)
    conn.commit()
    conn.close()

    resp = client.get("/?education=undergraduate")
    assert resp.status_code == 200
    assert "Undergrad Only Space Opp" in resp.text
    assert "Open For All Space Opp" in resp.text
    assert "Grad Only Opp" not in resp.text
    assert "Unknown Education Opp" not in resp.text


def test_filtering_country_and_global_citizenship(client, seeded_db):
    """Ensure country filter matches explicit list and global, but never missing country data."""
    conn = sqlite3.connect(seeded_db)
    cursor = conn.cursor()
    cursor.execute("""
        INSERT INTO opportunities (
            id, title, raw_content, canonical_url, source_url, discovered_at, review_status, eligibility_status,
            citizenship_requirement, eligible_countries
        ) VALUES (
            'opp-cntry-pk', 'Pakistan Space Contest', 'Content', 'https://example.com/c1', 'https://example.com/s1', '2026-10-25 12:00:00', 'approved', 'verified_eligible',
            'restricted_countries', '["PK", "US"]'
        ), (
            'opp-cntry-global', 'Global Rover Contest', 'Content', 'https://example.com/c2', 'https://example.com/s2', '2026-10-25 12:00:00', 'approved', 'verified_eligible',
            'global', NULL
        ), (
            'opp-cntry-uk', 'UK Only Fellowship', 'Content', 'https://example.com/c3', 'https://example.com/s3', '2026-10-25 12:00:00', 'approved', 'verified_eligible',
            'restricted_countries', '["GB"]'
        ), (
            'opp-cntry-missing', 'Missing Country Info Challenge', 'Content', 'https://example.com/c4', 'https://example.com/s4', '2026-10-25 12:00:00', 'approved', 'verified_eligible',
            'unknown', NULL
        )
    """)
    conn.commit()
    conn.close()

    resp = client.get("/?country=PK")
    assert resp.status_code == 200
    assert "Pakistan Space Contest" in resp.text
    assert "Global Rover Contest" in resp.text
    assert "UK Only Fellowship" not in resp.text
    assert "Missing Country Info Challenge" not in resp.text


def test_filtering_age_blank_param(client, seeded_db):
    """Regression test: browsers send age= for blank filters."""
    resp_no_age = client.get("/")
    assert resp_no_age.status_code == 200
    assert "No approved opportunities found" not in resp_no_age.text

    resp_blank_age = client.get("/?age=")
    assert resp_blank_age.status_code == 200
    assert resp_blank_age.text == resp_no_age.text

def test_filtering_age_bounds(client, seeded_db):
    """Ensure age filter strictly respects min_age and max_age boundaries."""
    conn = sqlite3.connect(seeded_db)
    cursor = conn.cursor()
    cursor.execute("""
        INSERT INTO opportunities (
            id, title, raw_content, canonical_url, source_url, discovered_at, review_status, eligibility_status,
            min_age, max_age
        ) VALUES (
            'opp-age-youth', 'Youth Space Camp', 'Content', 'https://example.com/a1', 'https://example.com/s1', '2026-10-25 12:00:00', 'approved', 'verified_eligible',
            14, 18
        ), (
            'opp-age-adult', 'Professional Mars Fellowship', 'Content', 'https://example.com/a2', 'https://example.com/s2', '2026-10-25 12:00:00', 'approved', 'verified_eligible',
            21, 35
        ), (
            'opp-age-all', 'All Ages Astronomy Hackathon', 'Content', 'https://example.com/a3', 'https://example.com/s3', '2026-10-25 12:00:00', 'approved', 'verified_eligible',
            NULL, NULL
        )
    """)
    conn.commit()
    conn.close()

    # Age 16 should match Youth and All Ages, but NOT Adult
    resp = client.get("/?age=16")
    assert resp.status_code == 200
    assert "Youth Space Camp" in resp.text
    assert "All Ages Astronomy Hackathon" in resp.text
    assert "Professional Mars Fellowship" not in resp.text

    # Age 25 should match Adult and All Ages, but NOT Youth
    resp2 = client.get("/?age=25")
    assert resp2.status_code == 200
    assert "Professional Mars Fellowship" in resp2.text
    assert "All Ages Astronomy Hackathon" in resp2.text
    assert "Youth Space Camp" not in resp2.text


def test_filtering_combines_multiple_dimensions_and_preserves_approval(client, seeded_db):
    """Ensure multiple filters combine deterministically and non-approved records remain unreachable."""
    conn = sqlite3.connect(seeded_db)
    cursor = conn.cursor()
    cursor.execute("""
        INSERT INTO opportunities (
            id, title, raw_content, canonical_url, source_url, discovered_at, review_status, eligibility_status,
            participation_cost, compensation, participation_mode
        ) VALUES (
            'opp-multi-approved', 'Target Multi Match', 'Content', 'https://example.com/m1', 'https://example.com/s1', '2026-10-25 12:00:00', 'approved', 'verified_eligible',
            'free', 'paid_stipend', 'individual'
        ), (
            'opp-multi-unapproved', 'Target Multi Match But Pending', 'Content', 'https://example.com/m2', 'https://example.com/s2', '2026-10-25 12:00:00', 'pending_review', 'verified_eligible',
            'free', 'paid_stipend', 'individual'
        ), (
            'opp-multi-cost-mismatch', 'Paid Fee Match', 'Content', 'https://example.com/m3', 'https://example.com/s3', '2026-10-25 12:00:00', 'approved', 'verified_eligible',
            'fee_required', 'paid_stipend', 'individual'
        )
    """)
    conn.commit()
    conn.close()

    resp = client.get("/?cost=free&compensation=paid_stipend&mode=individual")
    assert resp.status_code == 200
    assert "Target Multi Match" in resp.text
    assert "Target Multi Match But Pending" not in resp.text
    assert "Paid Fee Match" not in resp.text


def test_stage14_reviewer_workflow(client, seeded_db, monkeypatch):
    import re
    import sqlite3
    import bcrypt
    from src.auth import login_rate_limiter

    test_pass = "Stage14TestPassword!2026"
    test_hash = bcrypt.hashpw(test_pass.encode("utf-8"), bcrypt.gensalt(rounds=4)).decode("utf-8")
    monkeypatch.setenv("ADMIN_USERNAME", "stage14_admin")
    monkeypatch.setenv("ADMIN_PASSWORD_HASH", test_hash)
    monkeypatch.setenv("ENVIRONMENT", "development")
    login_rate_limiter.reset()

    login_resp = client.post(
        "/login",
        data={"username": "stage14_admin", "password": test_pass},
        follow_redirects=False,
    )
    assert login_resp.status_code == 303

    r1 = client.get("/review?status=pending_review")
    assert r1.status_code == 200
    assert "ESA Fly Your Satellite! Programme" in r1.text
    assert "NASA International Space Apps Challenge 2026" not in r1.text
    match = re.search(r'name="csrf_token"\s+value="([^"]+)"', r1.text)
    assert match is not None
    csrf_token = match.group(1)

    r2 = client.post(
        "/review/esa-pending",
        data={"decision": "approved", "csrf_token": csrf_token},
        follow_redirects=True,
    )
    assert r2.status_code == 200
    assert "ESA Fly Your Satellite! Programme" in client.get("/").text

    conn = sqlite3.connect(seeded_db)
    insert_record(conn, Opportunity(
        id="esa-redisc",
        title="ESA Fly Your Satellite! Programme",
        canonical_url="https://example.org/esa-portal",
        source_url="https://example.org/esa-src",
        raw_content="Updated content",
        deadline="2027-06-01",
        lifecycle_status="open",
        review_status="pending_review",
        eligibility_status="unconfirmed",
    ))
    row = conn.execute("SELECT review_status, last_verified_at, review_signal FROM opportunities WHERE id='esa-pending'").fetchone()
    conn.close()
    assert row[0] == "approved" and row[1] is not None and "changes_detected" in (row[2] or "")

    client.post(
        "/review/esa-pending",
        data={"decision": "clear_signal", "csrf_token": csrf_token},
    )
    conn2 = sqlite3.connect(seeded_db)
    sig = conn2.execute("SELECT review_signal FROM opportunities WHERE id='esa-pending'").fetchone()[0]
    conn2.close()
    assert sig is None
