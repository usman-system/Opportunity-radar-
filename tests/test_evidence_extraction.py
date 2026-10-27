"""tests/test_evidence_extraction.py

Stage 11B: Test suite for evidence-backed structured eligibility extraction.

Category A: Baseline tests (pass against current pass-through normalization).
Category B: Future contract tests (fail strictly due to unimplemented extraction).
"""

import pytest
from src.discovery import RawCandidate
from src.models import Opportunity
from src.normalization import normalize_candidate


def _make_candidate(
    raw_content: str,
    eligibility_evidence: str = "",
    evidence_url: str = "https://example.com/rules",
    deadline: str = "2026-12-31",
) -> RawCandidate:
    """Helper with valid source_id and deadline so deadline uncertainty does not mask eligibility tests."""
    return RawCandidate(
        source_id="nasa_space_apps",
        source_url="https://example.com/source",
        title="Test Opportunity",
        canonical_url="https://example.com/opp",
        raw_content=raw_content,
        discovered_at="2026-10-26T10:00:00Z",
        deadline=deadline,
        eligibility_evidence=eligibility_evidence,
        evidence_url=evidence_url,
    )


# =========================================================================
# CATEGORY A: BASELINE TESTS (Expected to PASS on current codebase)
# =========================================================================

def test_missing_evidence_preserves_strict_defaults():
    """When no eligibility evidence is present, all structured fields remain default."""
    candidate = _make_candidate(
        raw_content="General details about project timelines and mission scope.",
        eligibility_evidence="",
        evidence_url="",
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
    assert opp.uncertainty_reason is None
    assert opp.validate_structured_eligibility() == []


def test_unextracted_candidate_review_status_invariants():
    """Normalization must never auto-approve or auto-confirm eligibility."""
    candidate = _make_candidate(
        raw_content="Undergraduate students globally may enter for free.",
        eligibility_evidence="Undergraduate students globally may enter for free.",
    )
    opp = normalize_candidate(candidate)

    assert opp.review_status == "pending_review"
    assert opp.eligibility_status == "unconfirmed"
    assert opp.validate_structured_eligibility() == []


def test_model_validation_invariants_on_empty_defaults():
    """Default unextracted candidates pass validate_structured_eligibility cleanly."""
    candidate = _make_candidate(raw_content="Simple announcement text.")
    opp = normalize_candidate(candidate)
    errors = opp.validate_structured_eligibility()
    assert isinstance(errors, list)
    assert errors == []


# =========================================================================
# CATEGORY B: FUTURE EXTRACTION CONTRACT TESTS (Expected to FAIL in 11B)
# =========================================================================

def test_clean_positive_multi_field_extraction():
    """Explicit positive eligibility facts extract to strict vocabulary literals."""
    text = (
        "Open to undergraduate and graduate students globally. "
        "Teams of 3 to 5. Free entry. Participants receive a paid stipend."
    )
    candidate = _make_candidate(raw_content=text, eligibility_evidence=text)
    opp = normalize_candidate(candidate)

    assert sorted(opp.education_levels or []) == ["graduate", "undergraduate"]
    assert opp.citizenship_requirement == "global"
    assert opp.participation_mode == "team"
    assert opp.participation_cost == "free"
    assert opp.compensation == "paid_stipend"
    assert opp.validate_structured_eligibility() == []


def test_contradictory_global_eligibility():
    """Worldwide claim qualified by restricted-country policy must stay unknown with reason."""
    text = (
        "Applications are open worldwide, except applicants from countries "
        "subject to our restricted-country policy."
    )
    candidate = _make_candidate(raw_content=text, eligibility_evidence=text)
    opp = normalize_candidate(candidate)

    assert opp.citizenship_requirement == "unknown"
    assert opp.eligible_countries is None
    assert opp.uncertainty_reason is not None
    assert "restricted-country" in opp.uncertainty_reason.lower() or "policy" in opp.uncertainty_reason.lower()
    assert opp.validate_structured_eligibility() == []


def test_negation_and_scope_confusion():
    """Applicants need not be graduates; undergraduates may apply."""
    text = "Applicants need not be graduate students; undergraduate students may apply."
    candidate = _make_candidate(raw_content=text, eligibility_evidence=text)
    opp = normalize_candidate(candidate)

    assert opp.education_levels == ["undergraduate"]
    assert opp.validate_structured_eligibility() == []


def test_conditional_mode_preserves_distinction():
    """Competition teams vs public workshop individuals must not be merged into both."""
    text = (
        "Teams of three are eligible for the competition. "
        "Individual researchers may attend public workshops but cannot submit a competition entry."
    )
    candidate = _make_candidate(raw_content=text, eligibility_evidence=text)
    opp = normalize_candidate(candidate)

    assert opp.participation_mode in ("team", "unknown")
    assert opp.participation_mode != "both"
    if opp.participation_mode == "unknown":
        assert opp.uncertainty_reason is not None
        assert "workshop" in opp.uncertainty_reason.lower() or "mode" in opp.uncertainty_reason.lower()
    assert opp.validate_structured_eligibility() == []


def test_conflicting_age_bounds():
    """Contradictory age limits must remain None with an age-specific uncertainty reason."""
    text = (
        "Applicants must be at least 18 years old. "
        "Secondary guideline: Applicants must be under 18."
    )
    candidate = _make_candidate(raw_content=text, eligibility_evidence=text)
    opp = normalize_candidate(candidate)

    assert opp.min_age is None
    assert opp.max_age is None
    assert opp.uncertainty_reason is not None
    assert "age" in opp.uncertainty_reason.lower()
    assert opp.validate_structured_eligibility() == []


def test_cost_vs_compensation_positive_control():
    """Free participation must be distinguished from paid compensation."""
    text = "There is no application fee. Selected participants receive a stipend."
    candidate = _make_candidate(raw_content=text, eligibility_evidence=text)
    opp = normalize_candidate(candidate)

    assert opp.participation_cost == "free"
    assert opp.compensation == "paid_stipend"
    assert opp.validate_structured_eligibility() == []


def test_restricted_countries_without_country_list():
    """Restricted countries claim without country list must not violate schema invariant."""
    text = "Only citizens of eligible countries may apply."
    candidate = _make_candidate(raw_content=text, eligibility_evidence=text)
    opp = normalize_candidate(candidate)

    assert opp.citizenship_requirement == "unknown"
    assert opp.eligible_countries is None
    assert opp.uncertainty_reason is not None
    assert "countr" in opp.uncertainty_reason.lower() or "eligible" in opp.uncertainty_reason.lower()
    assert opp.validate_structured_eligibility() == []

def test_citizenship_negation():
    """This opportunity is not open worldwide must not extract global."""
    text = "This opportunity is not open worldwide."
    candidate = _make_candidate(raw_content=text, eligibility_evidence=text)
    opp = normalize_candidate(candidate)
    assert opp.citizenship_requirement == "unknown"

def test_age_extraction_semantics():
    """over 18 and under 25 extracts to 19 and 24."""
    text = "Applicants must be over 18 and under 25."
    candidate = _make_candidate(raw_content=text, eligibility_evidence=text)
    opp = normalize_candidate(candidate)
    assert opp.min_age == 19
    assert opp.max_age == 24

def test_compensation_conflation():
    """Salary and cash prize do not map to paid_stipend."""
    text = "Participants receive a salary of $50,000 and a cash prize."
    candidate = _make_candidate(raw_content=text, eligibility_evidence=text)
    opp = normalize_candidate(candidate)
    assert opp.compensation == "unknown"

def test_workshop_broadness():
    """Workshop exclusion does not erase clear competition mode."""
    text = "Teams of 4 may enter the competition. Individuals may attend the workshop but cannot submit an entry."
    candidate = _make_candidate(raw_content=text, eligibility_evidence=text)
    opp = normalize_candidate(candidate)
    assert opp.participation_mode == "team"

def test_cost_comp_negation():
    """Negated conditional statements must not falsely trigger unpaid or fee_required."""
    text = "There is no fee waiver. No financial compensation is provided."
    candidate = _make_candidate(raw_content=text, eligibility_evidence=text)
    opp = normalize_candidate(candidate)
    assert opp.compensation == "unpaid"
    assert opp.participation_cost == "unknown"  # No fee waiver != free

def test_independent_fields_preservation():
    """A conflict in age must not prevent extraction of education levels."""
    text = "Open to undergraduates. Age must be at least 18. Maximum age: under 18."
    candidate = _make_candidate(raw_content=text, eligibility_evidence=text)
    opp = normalize_candidate(candidate)
    assert opp.education_levels == ["undergraduate"]
    assert opp.min_age is None
    assert opp.max_age is None
    assert opp.uncertainty_reason is not None
    assert "age" in opp.uncertainty_reason.lower()
