from src.models import Opportunity

def make_opportunity(**overrides):
    values = {
        "canonical_url": "https://example.org/opportunity",
        "title": "Engineering Challenge",
        "raw_content": "An engineering competition.",
        "source_url": "https://example.org",
    }
    values.update(overrides)
    return Opportunity(**values)

def test_new_record_defaults_to_pending_and_unknown():
    record = make_opportunity()
    assert record.review_status == "pending_review"
    assert record.lifecycle_status == "unknown"
    assert record.eligibility_status == "unconfirmed"

def test_verified_eligibility_requires_evidence_quote():
    record = make_opportunity(
        eligibility_status="verified_eligible",
        evidence_url="https://example.org/rules",
    )
    errors = record.validate_for_approval()
    assert any("evidence quote" in error for error in errors)

def test_verified_eligibility_requires_valid_evidence_url():
    record = make_opportunity(
        eligibility_status="verified_eligible",
        eligibility_evidence="Open to eligible international students.",
        evidence_url="not-a-url",
    )
    errors = record.validate_for_approval()
    assert any("evidence URL" in error for error in errors)

def test_verified_eligibility_with_evidence_passes_checks():
    record = make_opportunity(
        eligibility_status="verified_eligible",
        eligibility_evidence="Open to eligible international students.",
        evidence_url="https://example.org/rules",
        uncertainty_reason="Current application lifecycle has not yet been verified.",
    )
    assert record.validate_for_approval() == []

def test_unknown_lifecycle_without_uncertainty_reason_blocks_approval():
    record = make_opportunity(
        lifecycle_status="unknown",
        uncertainty_reason=None,
    )
    blockers = record.validate_for_approval()
    assert any("lifecycle status 'unknown'" in b.lower() and "uncertainty reason" in b.lower() for b in blockers)

def test_unconfirmed_record_can_pass_without_eligibility_evidence():
    record = make_opportunity(
        eligibility_status="unconfirmed",
        uncertainty_reason="Country restrictions need confirmation.",
    )
    assert record.validate_for_approval() == []

def test_invalid_canonical_url_blocks_approval():
    record = make_opportunity(canonical_url="javascript:alert(1)")
    errors = record.validate_for_approval()
    assert any("Canonical URL" in error for error in errors)

def test_invalid_deadline_blocks_approval():
    record = make_opportunity(deadline="not-a-date")
    errors = record.validate_for_approval()
    assert any("Deadline" in error for error in errors)
