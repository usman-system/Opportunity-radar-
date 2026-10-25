import pytest
from src.discovery import RawCandidate
from src.normalization import normalize_candidate, NormalizationError

def make_candidate(**overrides) -> RawCandidate:
    defaults = {
        "source_id": "nasa_space_apps",
        "source_url": "https://www.spaceappschallenge.org",
        "title": "NASA Space Apps 2026",
        "canonical_url": "https://www.spaceappschallenge.org/2026",
        "raw_content": "Raw challenge text",
        "discovered_at": "2026-10-25T12:00:00Z",
        "deadline": "2026-10-04",
        "lifecycle_status": "open",
        "eligibility_evidence": "Open to all students.",
        "evidence_url": "https://www.spaceappschallenge.org/2026",
        "uncertainty_reason": None,
    }
    defaults.update(overrides)
    return RawCandidate(**defaults)

def test_normalization_valid_candidate_maps_expected_fields():
    candidate = make_candidate()
    opp = normalize_candidate(candidate)

    assert opp.title == "NASA Space Apps 2026"
    assert opp.canonical_url == "https://www.spaceappschallenge.org/2026"
    assert opp.source_url == "https://www.spaceappschallenge.org"
    assert opp.raw_content == "Raw challenge text"
    assert opp.discovered_at == "2026-10-25T12:00:00Z"
    assert opp.deadline == "2026-10-04"
    assert opp.lifecycle_status == "open"
    assert opp.eligibility_evidence == "Open to all students."
    assert opp.evidence_url == "https://www.spaceappschallenge.org/2026"

    # Invariants
    assert opp.review_status == "pending_review"
    assert opp.eligibility_status == "unconfirmed"
    assert opp.id.startswith("opp_")

def test_normalization_rejects_empty_title_or_invalid_url():
    with pytest.raises(NormalizationError):
        normalize_candidate(make_candidate(title="   "))

    with pytest.raises(NormalizationError):
        normalize_candidate(make_candidate(canonical_url="not-a-valid-http-url"))

def test_normalization_missing_deadline_remains_none():
    candidate = make_candidate(deadline=None, uncertainty_reason=None)
    opp = normalize_candidate(candidate)
    assert opp.deadline is None
    assert opp.uncertainty_reason == "No explicit deadline provided in source evidence."

def test_normalization_missing_evidence_is_unconfirmed():
    candidate = make_candidate(eligibility_evidence=None, evidence_url=None)
    opp = normalize_candidate(candidate)
    assert opp.eligibility_status == "unconfirmed"
    assert opp.eligibility_evidence is None
    assert opp.evidence_url is None


def test_normalize_candidate_defaults_structured_eligibility():
    candidate = RawCandidate(
        source_id="nasa_space_apps",
        source_url="https://example.com/item",
        title="Test Default Fields",
        canonical_url="https://example.com/item",
        raw_content="Content",
        discovered_at="2026-10-25T12:00:00Z",
    )
    opp = normalize_candidate(candidate)
    assert opp.education_levels is None
    assert opp.participation_mode == "unknown"
    assert opp.citizenship_requirement == "unknown"
    assert opp.eligible_countries is None
    assert opp.participation_cost == "unknown"
    assert opp.compensation == "unknown"
    assert opp.min_age is None
    assert opp.max_age is None
    assert opp.eligibility_status == "unconfirmed"
    assert opp.review_status == "pending_review"


def test_normalize_candidate_forwards_structured_fields():
    candidate = RawCandidate(
        source_id="nasa_space_apps",
        source_url="https://example.com/item",
        title="Test Explicit Fields",
        canonical_url="https://example.com/item",
        raw_content="Content",
        discovered_at="2026-10-25T12:00:00Z",
        education_levels=["undergraduate", "graduate"],
        participation_mode="team",
        citizenship_requirement="restricted_countries",
        eligible_countries=["US", "CA"],
        participation_cost="free",
        compensation="paid_stipend",
        min_age=18,
        max_age=30,
    )
    opp = normalize_candidate(candidate)
    assert opp.education_levels == ["undergraduate", "graduate"]
    assert opp.participation_mode == "team"
    assert opp.citizenship_requirement == "restricted_countries"
    assert opp.eligible_countries == ["US", "CA"]
    assert opp.participation_cost == "free"
    assert opp.compensation == "paid_stipend"
    assert opp.min_age == 18
    assert opp.max_age == 30
    # Invariant: structured metadata presence must NOT infer verified eligibility
    assert opp.eligibility_status == "unconfirmed"
    assert opp.review_status == "pending_review"
