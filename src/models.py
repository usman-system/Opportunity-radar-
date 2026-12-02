import json
from dataclasses import dataclass, field
from datetime import date
from typing import Optional, List, Union, Literal
from urllib.parse import urlparse

ReviewStatus = Literal[
    "pending_review",
    "approved",
    "rejected",
]

REVIEW_STATUS_ALLOWED = {"pending_review", "approved", "rejected"}
REVIEW_DECISIONS_ALLOWED = {"approved", "rejected", "clear_signal"}

LifecycleStatus = Literal[
    "upcoming",
    "open",
    "closed",
    "rolling",
    "unknown",
]

EligibilityStatus = Literal[
    "unconfirmed",
    "verified_eligible",
    "verified_ineligible",
]

EDUCATION_LEVELS_ALLOWED = {
    "high_school",
    "undergraduate",
    "graduate",
    "postgraduate",
    "open_to_all",
}

PARTICIPATION_MODE_ALLOWED = {"individual", "team", "both", "unknown"}
CITIZENSHIP_REQ_ALLOWED = {"global", "us_citizen_only", "restricted_countries", "unknown"}
PARTICIPATION_COST_ALLOWED = {"free", "fee_required", "unknown"}
COMPENSATION_ALLOWED = {"paid_stipend", "unpaid", "unknown"}

def _is_valid_http_url(url: Optional[str]) -> bool:
    if not url or not isinstance(url, str):
        return False
    parsed = urlparse(url)
    return parsed.scheme in ("http", "https") and bool(parsed.netloc)

def _is_valid_iso_date(val: Optional[Union[str, date]]) -> bool:
    if not val:
        return False
    try:
        val_str = val.isoformat() if hasattr(val, "isoformat") else str(val)
        date.fromisoformat(val_str)
        return True
    except (ValueError, TypeError):
        return False

@dataclass
class Opportunity:
    canonical_url: str
    title: str
    raw_content: str
    source_url: str
    eligibility_status: EligibilityStatus = "unconfirmed"
    eligibility_evidence: Optional[str] = None
    evidence_url: Optional[str] = None
    uncertainty_reason: Optional[str] = None
    deadline: Optional[Union[str, date]] = None
    last_verified_at: Optional[Union[str, date]] = None
    review_status: ReviewStatus = "pending_review"
    lifecycle_status: LifecycleStatus = "unknown"
    id: Optional[str] = None
    discovered_at: Optional[Union[str, date]] = None

    # Step 9.1 Structured Eligibility Metadata (All with backward-compatible defaults)
    education_levels: Optional[List[str]] = None
    participation_mode: str = "unknown"
    citizenship_requirement: str = "unknown"
    eligible_countries: Optional[List[str]] = None
    participation_cost: str = "unknown"
    compensation: str = "unknown"
    min_age: Optional[int] = None
    max_age: Optional[int] = None
    review_signal: Optional[str] = None
    last_observed_at: Optional[str] = None

    def validate_structured_eligibility(self) -> list[str]:
        errors: list[str] = []
        if self.education_levels is not None:
            if not isinstance(self.education_levels, list):
                errors.append("education_levels must be a list of strings or None.")
            else:
                for lvl in self.education_levels:
                    if lvl not in EDUCATION_LEVELS_ALLOWED:
                        errors.append(f"Invalid education level '{lvl}'.")

        if self.participation_mode not in PARTICIPATION_MODE_ALLOWED:
            errors.append(f"Invalid participation_mode '{self.participation_mode}'.")

        if self.citizenship_requirement not in CITIZENSHIP_REQ_ALLOWED:
            errors.append(f"Invalid citizenship_requirement '{self.citizenship_requirement}'.")

        if self.citizenship_requirement == "restricted_countries":
            if not self.eligible_countries or len(self.eligible_countries) == 0:
                errors.append("citizenship_requirement 'restricted_countries' requires non-empty eligible_countries.")

        if self.eligible_countries is not None:
            if not isinstance(self.eligible_countries, list):
                errors.append("eligible_countries must be a list of strings or None.")
            elif self.citizenship_requirement != "restricted_countries" and len(self.eligible_countries) > 0:
                errors.append("eligible_countries should be None unless citizenship_requirement is 'restricted_countries'.")

        if self.participation_cost not in PARTICIPATION_COST_ALLOWED:
            errors.append(f"Invalid participation_cost '{self.participation_cost}'.")

        if self.compensation not in COMPENSATION_ALLOWED:
            errors.append(f"Invalid compensation '{self.compensation}'.")

        if self.min_age is not None:
            if not isinstance(self.min_age, int) or self.min_age < 0:
                errors.append("min_age must be an integer >= 0.")

        if self.max_age is not None:
            if not isinstance(self.max_age, int) or self.max_age < 0:
                errors.append("max_age must be an integer >= 0.")

        if self.min_age is not None and self.max_age is not None:
            if self.max_age < self.min_age:
                errors.append(f"max_age ({self.max_age}) cannot be less than min_age ({self.min_age}).")

        return errors

    def validate_for_approval(self, require_verified_date: bool = False) -> list[str]:
        blockers: list[str] = []
        if not self.title or not self.title.strip():
            blockers.append("Title cannot be empty.")
        if not _is_valid_http_url(self.canonical_url):
            blockers.append(f"Canonical URL '{self.canonical_url}' is not a valid HTTP/HTTPS URL.")
        if not _is_valid_http_url(self.source_url):
            blockers.append(f"Source URL '{self.source_url}' is not a valid HTTP/HTTPS URL.")

        if self.deadline is not None:
            if not _is_valid_iso_date(self.deadline):
                blockers.append("Deadline must be a valid ISO date (YYYY-MM-DD).")

        if self.eligibility_status == "verified_eligible":
            if not self.eligibility_evidence or not self.eligibility_evidence.strip():
                blockers.append("Verified eligibility requires an evidence quote.")
            if not _is_valid_http_url(self.evidence_url):
                blockers.append("Verified eligibility requires a valid evidence URL.")

        if self.lifecycle_status == "unknown":
            if not self.uncertainty_reason or not self.uncertainty_reason.strip():
                blockers.append("Lifecycle status 'unknown' requires an uncertainty reason documenting unresolved facts.")

        if require_verified_date:
            if not self.last_verified_at or not _is_valid_iso_date(self.last_verified_at):
                blockers.append("Approved record: last_verified_at is required and must be a valid ISO date.")

        if self.lifecycle_status == "open" and self.deadline and self.last_verified_at:
            if _is_valid_iso_date(self.deadline) and _is_valid_iso_date(self.last_verified_at):
                d_str = self.deadline.isoformat() if hasattr(self.deadline, "isoformat") else str(self.deadline)
                v_str = self.last_verified_at.isoformat() if hasattr(self.last_verified_at, "isoformat") else str(self.last_verified_at)
                d_date = date.fromisoformat(d_str)
                v_date = date.fromisoformat(v_str)
                if d_date < v_date:
                    blockers.append(f"Contradiction: Opportunity is open but deadline ({d_date}) is before verification date ({v_date}).")

        blockers.extend(self.validate_structured_eligibility())
        return blockers


OpportunityRecord = Opportunity


def _is_http_url(url: Optional[str]) -> bool:
    return _is_valid_http_url(url)
