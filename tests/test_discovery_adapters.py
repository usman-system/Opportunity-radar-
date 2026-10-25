import json
from pathlib import Path
import pytest
from dataclasses import asdict
from src.discovery import SOURCE_REGISTRY, DiscoveryError, validate_raw_candidate
from src.adapters.nasa_space_apps import parse_candidates as parse_nasa
from src.adapters.university_rover_challenge import parse_candidates as parse_urc

FIXTURES_DIR = Path(__file__).parent / "fixtures" / "discovery"
DETERMINISTIC_TIMESTAMP = "2026-10-25T12:00:00Z"

def test_nasa_space_apps_adapter_matches_fixture():
    source = SOURCE_REGISTRY["nasa_space_apps"]
    raw_path = FIXTURES_DIR / "nasa_space_apps" / "index.json"
    expected_path = FIXTURES_DIR / "nasa_space_apps" / "expected_candidates.json"

    with open(raw_path) as f:
        raw_payload = f.read()
    with open(expected_path) as f:
        expected_data = json.load(f)

    candidates = parse_nasa(raw_payload, source, discovered_at=DETERMINISTIC_TIMESTAMP)
    assert len(candidates) == 2

    for candidate in candidates:
        errors = validate_raw_candidate(candidate)
        assert errors == []

    # Filter out newly added Stage 9.2 transport fields to match legacy expectations
    parsed_dicts = []
    for c in candidates:
        d = asdict(c)
        for key in ["education_levels", "participation_mode", "citizenship_requirement",
                    "eligible_countries", "participation_cost", "compensation", "min_age", "max_age"]:
            d.pop(key, None)
        parsed_dicts.append(d)
    assert parsed_dicts == expected_data

def test_urc_adapter_matches_fixture_and_resolves_relative_urls():
    source = SOURCE_REGISTRY["university_rover_challenge"]
    raw_path = FIXTURES_DIR / "university_rover_challenge" / "competition_page.html"
    expected_path = FIXTURES_DIR / "university_rover_challenge" / "expected_candidates.json"

    with open(raw_path) as f:
        raw_payload = f.read()
    with open(expected_path) as f:
        expected_data = json.load(f)

    candidates = parse_urc(raw_payload, source, discovered_at=DETERMINISTIC_TIMESTAMP)
    assert len(candidates) == 2

    # Verify relative URL resolution
    assert candidates[0].canonical_url == "https://urc.marssociety.org/competition-rules-2026"

    for candidate in candidates:
        errors = validate_raw_candidate(candidate)
        assert errors == []

    # Filter out newly added Stage 9.2 transport fields to match legacy expectations
    parsed_dicts = []
    for c in candidates:
        d = asdict(c)
        for key in ["education_levels", "participation_mode", "citizenship_requirement",
                    "eligible_countries", "participation_cost", "compensation", "min_age", "max_age"]:
            d.pop(key, None)
        parsed_dicts.append(d)
    assert parsed_dicts == expected_data

def test_nasa_adapter_malformed_json_raises_discovery_error():
    source = SOURCE_REGISTRY["nasa_space_apps"]
    with pytest.raises(DiscoveryError) as exc_info:
        parse_nasa("{broken json: 123", source, discovered_at=DETERMINISTIC_TIMESTAMP)
    assert "Malformed JSON" in str(exc_info.value)

def test_nasa_adapter_missing_events_key_raises_discovery_error():
    source = SOURCE_REGISTRY["nasa_space_apps"]
    with pytest.raises(DiscoveryError) as exc_info:
        parse_nasa('{"status": "ok"}', source, discovered_at=DETERMINISTIC_TIMESTAMP)
    assert "Missing required 'events' key" in str(exc_info.value)

def test_empty_valid_payloads_return_empty_list():
    nasa_source = SOURCE_REGISTRY["nasa_space_apps"]
    urc_source = SOURCE_REGISTRY["university_rover_challenge"]

    assert parse_nasa('{"events": []}', nasa_source, discovered_at=DETERMINISTIC_TIMESTAMP) == []
    assert parse_urc("<html><body></body></html>", urc_source, discovered_at=DETERMINISTIC_TIMESTAMP) == []

def test_offline_determinism():
    source = SOURCE_REGISTRY["nasa_space_apps"]
    payload = '{"events": [{"title": "Challenge A", "url": "https://example.org/a"}]}'
    c1 = parse_nasa(payload, source, discovered_at=DETERMINISTIC_TIMESTAMP)
    c2 = parse_nasa(payload, source, discovered_at=DETERMINISTIC_TIMESTAMP)
    assert c1 == c2


def test_adapters_e2e_integration_and_duplicate_preservation(tmp_path):
    from src.store import init_db, get_record, row_to_opportunity
    from src.normalization import normalize_candidate, ingest_candidates

    db_path = str(tmp_path / "test_adapters_e2e.db")
    conn = init_db(db_path)

    # 1. Test NASA Space Apps discovery -> normalization -> SQLite ingestion
    nasa_source = SOURCE_REGISTRY["nasa_space_apps"]
    with open(FIXTURES_DIR / "nasa_space_apps" / "index.json") as f:
        nasa_raw = f.read()
    nasa_candidates = parse_nasa(nasa_raw, nasa_source, discovered_at=DETERMINISTIC_TIMESTAMP)

    assert len(nasa_candidates) > 0
    # Verify structured eligibility defaults are retained on RawCandidate
    for c in nasa_candidates:
        assert c.education_levels is None
        assert c.participation_mode == "unknown"
        assert c.citizenship_requirement == "unknown"
        assert c.eligible_countries is None
        assert c.participation_cost == "unknown"
        assert c.compensation == "unknown"
        assert c.min_age is None
        assert c.max_age is None

    nasa_results = ingest_candidates(conn, nasa_candidates)
    assert all(r.outcome == "inserted" for r in nasa_results)

    # Verify stored record invariants
    first_record_id = nasa_results[0].record_id
    row = get_record(conn, first_record_id)
    opp = row_to_opportunity(dict(row))
    assert opp.eligibility_status == "unconfirmed"
    assert opp.review_status == "pending_review"
    assert opp.last_verified_at is None
    assert opp.education_levels is None
    assert opp.participation_mode == "unknown"

    # 2. Simulate a reviewer decision on this record
    conn.execute(
        "UPDATE opportunities SET review_status = ?, last_verified_at = ? WHERE id = ?",
        ("approved", "2026-10-25T15:00:00Z", first_record_id)
    )
    conn.commit()

    # 3. Test URC discovery -> normalization -> SQLite ingestion
    urc_source = SOURCE_REGISTRY["university_rover_challenge"]
    with open(FIXTURES_DIR / "university_rover_challenge" / "competition_page.html") as f:
        urc_raw = f.read()
    urc_candidates = parse_urc(urc_raw, urc_source, discovered_at=DETERMINISTIC_TIMESTAMP)

    assert len(urc_candidates) > 0
    for c in urc_candidates:
        assert c.education_levels is None
        assert c.participation_mode == "unknown"

    urc_results = ingest_candidates(conn, urc_candidates)
    assert any(r.outcome == "inserted" for r in urc_results)

    # 4. Invariant: Re-ingesting NASA candidates must register as duplicate and not overwrite reviewer state
    dup_results = ingest_candidates(conn, nasa_candidates)
    assert all(r.outcome == "duplicate" for r in dup_results)

    preserved_row = get_record(conn, first_record_id)
    assert preserved_row["review_status"] == "approved"
    assert preserved_row["last_verified_at"] == "2026-10-25T15:00:00Z"

    conn.close()
