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
