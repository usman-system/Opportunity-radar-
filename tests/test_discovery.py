import pytest
from src.discovery import (
    RawCandidate,
    SourceDefinition,
    DiscoveryError,
    SOURCE_REGISTRY,
    validate_raw_candidate,
    utc_now_iso,
)

def make_valid_candidate(**overrides) -> RawCandidate:
    defaults = {
        "source_id": "nasa_space_apps",
        "source_url": "https://www.spaceappschallenge.org",
        "title": "NASA Space Apps Challenge 2026",
        "canonical_url": "https://www.spaceappschallenge.org/2026",
        "raw_content": "Official global hackathon challenge details.",
        "discovered_at": utc_now_iso(),
        "deadline": "2026-10-04",
        "lifecycle_status": "open",
        "eligibility_evidence": "Open to all participants globally.",
        "evidence_url": "https://www.spaceappschallenge.org/rules",
        "uncertainty_reason": None,
    }
    defaults.update(overrides)
    return RawCandidate(**defaults)

def test_valid_candidate_passes_validation():
    candidate = make_valid_candidate()
    errors = validate_raw_candidate(candidate)
    assert errors == []

def test_empty_title_fails_validation():
    candidate = make_valid_candidate(title="   ")
    errors = validate_raw_candidate(candidate)
    assert any("Title must not be empty" in err for err in errors)

def test_malformed_urls_fail_validation():
    candidate = make_valid_candidate(
        source_url="ftp://invalid-source.org",
        canonical_url="javascript:alert(1)",
        evidence_url="not-a-valid-url",
    )
    errors = validate_raw_candidate(candidate)
    assert any("source_url must be a valid HTTP(S) URL" in err for err in errors)
    assert any("canonical_url must be a valid HTTP(S) URL" in err for err in errors)
    assert any("evidence_url must be a valid HTTP(S) URL" in err for err in errors)

def test_invalid_deadline_format_fails_validation():
    candidate = make_valid_candidate(deadline="October 4th, 2026")
    errors = validate_raw_candidate(candidate)
    assert any("deadline must follow ISO YYYY-MM-DD" in err for err in errors)

def test_invalid_calendar_date_fails_validation():
    candidate = make_valid_candidate(deadline="2026-02-31")
    errors = validate_raw_candidate(candidate)
    assert any("deadline date values are invalid" in err for err in errors)

def test_invalid_discovered_at_fails_validation():
    candidate = make_valid_candidate(discovered_at="not-a-timestamp")
    errors = validate_raw_candidate(candidate)
    assert any("discovered_at must be a valid ISO-8601" in err for err in errors)

def test_unregistered_source_id_fails_validation():
    candidate = make_valid_candidate(source_id="unregistered_blog_scraper")
    errors = validate_raw_candidate(candidate)
    assert any("not in the approved source registry" in err for err in errors)

def test_invalid_lifecycle_fails_validation():
    candidate = make_valid_candidate(lifecycle_status="pending_review")
    errors = validate_raw_candidate(candidate)
    assert any("lifecycle_status 'pending_review' is invalid" in err for err in errors)

def test_review_status_cannot_be_injected():
    # Attempting to supply review_status directly to RawCandidate must raise TypeError
    with pytest.raises(TypeError):
        RawCandidate(  # type: ignore
            source_id="nasa_space_apps",
            source_url="https://www.spaceappschallenge.org",
            title="Test Challenge",
            canonical_url="https://www.spaceappschallenge.org",
            raw_content="Content",
            discovered_at=utc_now_iso(),
            review_status="approved",
        )

def test_discovery_error_is_distinct_from_empty_results():
    # Ensures callers handle failed network/parsing independently from 0 results
    def mock_broken_adapter(source: SourceDefinition):
        raise DiscoveryError(f"HTTP 500 error fetching {source.source_url}")

    def mock_empty_adapter(source: SourceDefinition):
        return []

    nasa_source = SOURCE_REGISTRY["nasa_space_apps"]

    with pytest.raises(DiscoveryError) as exc_info:
        mock_broken_adapter(nasa_source)
    assert "HTTP 500" in str(exc_info.value)

    assert mock_empty_adapter(nasa_source) == []
