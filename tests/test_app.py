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
    
    records = [
        Opportunity(
            id="nasa-2026",
            title="NASA International Space Apps Challenge 2026",
            canonical_url="https://example.org/nasa-portal",
            source_url="https://example.org/nasa-src",
            raw_content="NASA hackathon data challenge",
            deadline="2026-11-15",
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
            deadline="2026-10-30",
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
            deadline="2026-03-15",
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
    assert "European Rover Challenge 2026" in html
    assert "Approved Rolling Initiative" in html
    # Pending and rejected records must never appear
    assert "ESA Fly Your Satellite! Programme" not in html
    assert "Ansys Student Aerospace Engineering Fellowship" not in html

def test_index_marks_closed_opportunity_historical(client):
    response = client.get("/")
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
