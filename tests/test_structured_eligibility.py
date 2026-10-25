import sqlite3
from datetime import date
import pytest
from src.models import Opportunity
from src.store import init_db, insert_record, get_record, row_to_opportunity

def make_opp(**overrides) -> Opportunity:
    defaults = {
        "id": "test_opp_9_1",
        "title": "NASA Robotics Challenge",
        "canonical_url": "https://example.org/nasa-robotics",
        "source_url": "https://example.org",
        "raw_content": "Official announcement text.",
        "discovered_at": "2026-10-25T12:00:00Z",
        "deadline": "2026-12-01",
        "lifecycle_status": "open",
        "eligibility_status": "verified_eligible",
        "eligibility_evidence": "Open to all undergraduate students.",
        "evidence_url": "https://example.org/rules",
        "uncertainty_reason": None,
        "review_status": "approved",
        "last_verified_at": "2026-10-25",
        "education_levels": ["undergraduate"],
        "participation_mode": "team",
        "citizenship_requirement": "global",
        "eligible_countries": None,
        "participation_cost": "free",
        "compensation": "unpaid",
        "min_age": 18,
        "max_age": 30,
    }
    defaults.update(overrides)
    return Opportunity(**defaults)

def test_fresh_database_has_all_new_columns(tmp_path):
    db_file = str(tmp_path / "fresh.db")
    conn = init_db(db_file)
    cur = conn.cursor()
    cur.execute("PRAGMA table_info(opportunities);")
    cols = {row[1] for row in cur.fetchall()}
    conn.close()

    expected = {
        "education_levels", "participation_mode", "citizenship_requirement",
        "eligible_countries", "participation_cost", "compensation",
        "min_age", "max_age"
    }
    assert expected.issubset(cols)

def test_legacy_database_migration_preserves_existing_records(tmp_path):
    db_file = str(tmp_path / "legacy.db")
    conn = sqlite3.connect(db_file)
    # Simulate legacy table without Stage 9 columns
    conn.execute("""
        CREATE TABLE opportunities (
            id TEXT PRIMARY KEY,
            title TEXT NOT NULL,
            source_url TEXT NOT NULL,
            canonical_url TEXT UNIQUE NOT NULL,
            raw_content TEXT NOT NULL,
            deadline TEXT,
            eligibility_status TEXT NOT NULL,
            eligibility_evidence TEXT,
            evidence_url TEXT,
            uncertainty_reason TEXT,
            last_verified_at TEXT,
            discovered_at TEXT NOT NULL,
            review_status TEXT NOT NULL,
            lifecycle_status TEXT NOT NULL DEFAULT 'unknown'
        );
    """)
    conn.execute("""
        INSERT INTO opportunities VALUES (
            'legacy_1', 'Legacy DB Challenge', 'https://example.org',
            'https://example.org/legacy', 'Content', '2026-12-31',
            'verified_eligible', 'Verified note', 'https://example.org/rules',
            NULL, '2026-10-20', '2026-10-20T00:00:00Z', 'approved', 'open'
        );
    """)
    conn.commit()
    conn.close()

    # Run migration
    migrated_conn = init_db(db_file)
    cur = migrated_conn.cursor()
    cur.execute("SELECT id, review_status, participation_mode, education_levels, min_age FROM opportunities WHERE id = 'legacy_1'")
    row = cur.fetchone()
    migrated_conn.close()

    assert row[0] == "legacy_1"
    assert row[1] == "approved"
    assert row[2] == "unknown"  # non-destructive default
    assert row[3] is None       # nullable default
    assert row[4] is None

def test_idempotent_migration(tmp_path):
    db_file = str(tmp_path / "idempotent.db")
    c1 = init_db(db_file)
    c1.close()
    # Repeated calls should execute cleanly
    c2 = init_db(db_file)
    c2.close()

def test_round_trip_persistence(tmp_path):
    db_file = str(tmp_path / "round_trip.db")
    conn = init_db(db_file)
    opp = make_opp(
        education_levels=["high_school", "undergraduate"],
        participation_mode="both",
        citizenship_requirement="restricted_countries",
        eligible_countries=["US", "CA", "GB"],
        participation_cost="fee_required",
        compensation="paid_stipend",
        min_age=16,
        max_age=25
    )
    assert insert_record(conn, opp)

    row = get_record(conn, opp.id)
    loaded = row_to_opportunity(row)
    conn.close()

    assert loaded.education_levels == ["high_school", "undergraduate"]
    assert loaded.participation_mode == "both"
    assert loaded.citizenship_requirement == "restricted_countries"
    assert loaded.eligible_countries == ["US", "CA", "GB"]
    assert loaded.participation_cost == "fee_required"
    assert loaded.compensation == "paid_stipend"
    assert loaded.min_age == 16
    assert loaded.max_age == 25

def test_validation_invalid_education_level():
    opp = make_opp(education_levels=["kindergarten"])
    errors = opp.validate_structured_eligibility()
    assert any("Invalid education level" in e for e in errors)

def test_validation_restricted_countries_requires_non_empty_list():
    opp_missing = make_opp(citizenship_requirement="restricted_countries", eligible_countries=None)
    assert any("requires non-empty eligible_countries" in e for e in opp_missing.validate_structured_eligibility())

    opp_empty = make_opp(citizenship_requirement="restricted_countries", eligible_countries=[])
    assert any("requires non-empty eligible_countries" in e for e in opp_empty.validate_structured_eligibility())

def test_validation_invalid_age_bounds():
    opp_neg = make_opp(min_age=-5)
    assert any("min_age must be an integer >= 0" in e for e in opp_neg.validate_structured_eligibility())

    opp_inverted = make_opp(min_age=25, max_age=18)
    assert any("max_age (18) cannot be less than min_age (25)" in e for e in opp_inverted.validate_structured_eligibility())
