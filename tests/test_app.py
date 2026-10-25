import sqlite3
import pytest
from fastapi.testclient import TestClient
from src.app import app
from src.models import Opportunity
from src.store import init_db, insert_record

@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    conn = init_db("opportunities.db")
    records = [
        Opportunity(
            canonical_url="https://example.org/nasa",
            title="NASA Space Challenge",
            raw_content="A space and engineering hackathon.",
            source_url="https://example.org/nasa",
            eligibility_status="verified_eligible",
            eligibility_evidence="Open to eligible international participants.",
            evidence_url="https://example.org/nasa/rules",
            deadline="2026-12-15",
            last_verified_at="2026-10-24",
            review_status="approved",
        ),
        Opportunity(
            canonical_url="https://example.org/rover",
            title="University Rover Challenge",
            raw_content="Build a rover for a Mars exploration simulation.",
            source_url="https://example.org/rover",
            eligibility_status="unconfirmed",
            eligibility_evidence="International eligibility requires confirmation.",
            uncertainty_reason="Check the official rules.",
            deadline="2026-11-01",
            last_verified_at="2026-10-24",
            review_status="approved",
        ),
        Opportunity(
            canonical_url="https://example.org/pending",
            title="Pending Space Competition",
            raw_content="This record has not been reviewed.",
            source_url="https://example.org/pending",
            eligibility_status="unconfirmed",
            review_status="pending_review",
        ),
        Opportunity(
            canonical_url="https://example.org/rejected",
            title="Rejected Competition",
            raw_content="This record was rejected.",
            source_url="https://example.org/rejected",
            eligibility_status="unconfirmed",
            review_status="rejected",
        ),
    ]
    for record in records:
        assert insert_record(conn, record)
    conn.close()
    with TestClient(app) as test_client:
        yield test_client

def test_homepage_returns_200(client):
    response = client.get("/")
    assert response.status_code == 200
    assert "Opportunity Radar" in response.text

def test_search_finds_title(client):
    response = client.get("/", params={"q": "NASA"})
    assert response.status_code == 200
    assert "NASA Space Challenge" in response.text
    assert "University Rover Challenge" not in response.text

def test_search_is_case_insensitive(client):
    response = client.get("/", params={"q": "nasa"})
    assert response.status_code == 200
    assert "NASA Space Challenge" in response.text

def test_search_matches_description(client):
    response = client.get("/", params={"q": "Mars exploration"})
    assert "University Rover Challenge" in response.text

def test_unmatched_search_shows_empty_state(client):
    response = client.get("/", params={"q": "no-such-opportunity-xyz"})
    assert response.status_code == 200
    assert "No opportunities currently found" in response.text

def test_verified_eligibility_filter(client):
    response = client.get("/", params={"status": "verified_eligible"})
    assert "NASA Space Challenge" in response.text
    assert "University Rover Challenge" not in response.text

def test_unconfirmed_filter(client):
    response = client.get("/", params={"status": "unconfirmed"})
    assert "University Rover Challenge" in response.text
    assert "NASA Space Challenge" not in response.text

def test_search_and_filter_can_be_combined(client):
    response = client.get(
        "/",
        params={"q": "rover", "status": "unconfirmed"},
    )
    assert "University Rover Challenge" in response.text
    assert "NASA Space Challenge" not in response.text

def test_pending_and_rejected_records_are_hidden(client):
    response = client.get("/")
    assert "Pending Space Competition" not in response.text
    assert "Rejected Competition" not in response.text

def test_all_filter_shows_all_approved_eligibility_states(client):
    response = client.get("/", params={"status": "all"})
    assert "NASA Space Challenge" in response.text
    assert "University Rover Challenge" in response.text
    assert "Pending Space Competition" not in response.text

def test_evidence_and_source_links_render(client):
    response = client.get("/", params={"q": "NASA"})
    assert "Open to eligible international participants." in response.text
    assert 'href="https://example.org/nasa/rules"' in response.text
    assert 'href="https://example.org/nasa"' in response.text

def test_untrusted_html_in_title_is_escaped(client):
    conn = init_db("opportunities.db")
    record = Opportunity(
        canonical_url="https://example.org/unsafe",
        title='<script>alert("x")</script>',
        raw_content="Safe description.",
        source_url="https://example.org/unsafe",
        eligibility_status="unconfirmed",
        review_status="approved",
    )
    assert insert_record(conn, record)
    conn.close()
    response = client.get("/", params={"q": "script"})
    assert response.status_code == 200
    assert '<script>alert("x")</script>' not in response.text
    assert "&lt;script&gt;" in response.text
