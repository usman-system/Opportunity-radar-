import sqlite3
import pytest
from src.models import Opportunity
from src.store import get_record, init_db, insert_record
from src.review_cli import main

@pytest.fixture
def db_path(tmp_path):
    path = tmp_path / "review_test.db"
    conn = init_db(str(path))
    conn.close()
    return str(path)

def add_record(db_path, **overrides):
    values = {
        "id": "test-opportunity-1",
        "title": "Student Engineering Challenge",
        "source_url": "https://example.org/challenge",
        "canonical_url": "https://example.org/challenge",
        "raw_content": "An engineering challenge for students.",
        "eligibility_status": "unconfirmed",
        "eligibility_evidence": None,
        "evidence_url": None,
        "uncertainty_reason": "Eligibility still needs checking.",
        "deadline": "2027-01-15",
        "last_verified_at": "2026-10-25",
        "review_status": "pending_review",
    }
    values.update(overrides)
    conn = init_db(db_path)
    try:
        record = Opportunity(**values)
        assert insert_record(conn, record)
    finally:
        conn.close()
    return values["id"]

def read_record(db_path, record_id):
    conn = init_db(db_path)
    try:
        return get_record(conn, record_id)
    finally:
        conn.close()

def test_list_shows_pending_record(db_path, capsys):
    add_record(db_path)
    assert main(["--db", db_path, "list"]) == 0
    output = capsys.readouterr().out
    assert "Student Engineering Challenge" in output
    assert "pending" in output.lower()

def test_show_displays_evidence_and_source(db_path, capsys):
    record_id = add_record(
        db_path,
        eligibility_evidence="Applicants must be enrolled students.",
        evidence_url="https://example.org/eligibility",
    )
    assert main(["--db", db_path, "show", record_id]) == 0
    output = capsys.readouterr().out
    assert "https://example.org/challenge" in output
    assert "https://example.org/eligibility" in output
    assert "Applicants must be enrolled students." in output

def test_approval_blocked_when_validation_fails(db_path, capsys, monkeypatch):
    record_id = add_record(db_path, title="   ")
    monkeypatch.setattr("builtins.input", lambda _: "APPROVE")
    assert main(["--db", db_path, "approve", record_id]) == 1
    output = capsys.readouterr().out
    assert "Approval blocked" in output
    assert read_record(db_path, record_id)["review_status"] == "pending_review"

def test_approval_requires_confirmation(db_path, capsys, monkeypatch):
    record_id = add_record(db_path)
    monkeypatch.setattr("builtins.input", lambda _: "no")
    assert main(["--db", db_path, "approve", record_id]) == 1
    assert "Cancelled" in capsys.readouterr().out
    assert read_record(db_path, record_id)["review_status"] == "pending_review"

def test_valid_approval_changes_status(db_path, capsys, monkeypatch):
    record_id = add_record(db_path)
    monkeypatch.setattr("builtins.input", lambda _: "APPROVE")
    assert main(["--db", db_path, "approve", record_id]) == 0
    assert "approved" in capsys.readouterr().out
    assert read_record(db_path, record_id)["review_status"] == "approved"

def test_rejection_preserves_record(db_path, capsys, monkeypatch):
    record_id = add_record(db_path)
    monkeypatch.setattr("builtins.input", lambda _: "REJECT")
    assert main(["--db", db_path, "reject", record_id]) == 0
    assert "rejected" in capsys.readouterr().out
    record = read_record(db_path, record_id)
    assert record is not None
    assert record["review_status"] == "rejected"

def test_unknown_id_returns_error(db_path, capsys):
    assert main(["--db", db_path, "show", "missing-id"]) == 1
    assert "not found" in capsys.readouterr().err

def test_already_reviewed_record_cannot_be_reviewed_again(
    db_path, capsys, monkeypatch
):
    record_id = add_record(db_path, review_status="approved")
    monkeypatch.setattr("builtins.input", lambda _: "REJECT")
    assert main(["--db", db_path, "reject", record_id]) == 1
    assert "only pending records" in capsys.readouterr().err
    assert read_record(db_path, record_id)["review_status"] == "approved"


def test_show_record_displays_formatted_structured_eligibility(db_path, capsys):
    record_id = add_record(
        db_path,
        title="NASA Fellowship",
        eligibility_evidence="Must be enrolled in college.",
        evidence_url="https://nasa.gov/fellowship",
    )
    with sqlite3.connect(db_path) as conn:
        conn.execute(
            """
            UPDATE opportunities
            SET education_levels = ?,
                participation_mode = ?,
                citizenship_requirement = ?,
                eligible_countries = ?,
                participation_cost = ?,
                compensation = ?,
                min_age = ?,
                max_age = ?
            WHERE id = ?
            """,
            (
                '["undergraduate", "graduate"]',
                "remote",
                "us_citizen_only",
                '["US"]',
                "free",
                "stipend",
                18,
                30,
                record_id,
            ),
        )
        conn.commit()

    assert main(["--db", db_path, "show", record_id]) == 0
    out = capsys.readouterr().out

    assert "Education levels:\n  undergraduate, graduate" in out
    assert "Participation mode:\n  Remote" in out
    assert "Citizenship req:\n  Us citizen only" in out
    assert "Eligible countries:\n  US" in out
    assert "Participation cost:\n  Free" in out
    assert "Compensation:\n  Stipend" in out
    assert "Min age:\n  18" in out
    assert "Max age:\n  30" in out
    assert "Eligibility evidence:\n  Must be enrolled in college." in out
    assert "Evidence URL:\n  https://nasa.gov/fellowship" in out
    assert "REVIEWER DECISION SUPPORT" in out


def test_show_record_displays_defaults_and_legacy_records(db_path, capsys):
    record_id = add_record(db_path, title="Legacy Rover Challenge")

    # Ingested default record where structured fields are None or 'unknown'
    assert main(["--db", db_path, "show", record_id]) == 0
    out = capsys.readouterr().out

    assert "Education levels:\n  Not specified" in out
    assert "Participation mode:\n  Unknown" in out
    assert "Citizenship req:\n  Unknown" in out
    assert "Eligible countries:\n  Not specified" in out
    assert "Participation cost:\n  Unknown" in out
    assert "Compensation:\n  Unknown" in out
    assert "Min age:\n  Not specified" in out
    assert "Max age:\n  Not specified" in out

    # Verify no state was altered
    record = read_record(db_path, record_id)
    assert record["review_status"] == "pending_review"
    assert record["eligibility_status"] == "unconfirmed"
