from dataclasses import dataclass
from datetime import date
from typing import Literal, Optional, Union
from urllib.parse import urlparse

EligibilityStatus = Literal[
    "verified_eligible",
    "verified_ineligible",
    "unconfirmed",
]

ReviewStatus = Literal[
    "pending_review",
    "approved",
    "rejected",
]

LifecycleStatus = Literal[
    "upcoming",
    "open",
    "closed",
    "rolling",
    "unknown",
]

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

    def validate_for_approval(self) -> list[str]:
        """Return validation errors; an empty list means checks passed."""
        errors = []
        if not self.title.strip():
            errors.append("Title must not be empty.")
        if not self._is_http_url(self.canonical_url):
            errors.append("Canonical URL must be a valid HTTP(S) URL.")
        if not self._is_http_url(self.source_url):
            errors.append("Source URL must be a valid HTTP(S) URL.")
        if self.eligibility_status == "verified_eligible":
            if not self.eligibility_evidence or not self.eligibility_evidence.strip():
                errors.append(
                    "Verified eligibility requires an evidence quote."
                )
            if not self._is_http_url(self.evidence_url):
                errors.append(
                    "Verified eligibility requires a valid evidence URL."
                )
        if self.deadline is not None:
            deadline_str = self.deadline.isoformat() if hasattr(self.deadline, "isoformat") else str(self.deadline)
            try:
                date.fromisoformat(deadline_str)
            except ValueError:
                errors.append("Deadline must use YYYY-MM-DD format.")
        if self.last_verified_at is not None:
            verified_str = self.last_verified_at.isoformat() if hasattr(self.last_verified_at, "isoformat") else str(self.last_verified_at)
            try:
                date.fromisoformat(verified_str)
            except ValueError:
                errors.append(
                    "Last verified date must use YYYY-MM-DD format."
                )
        return errors

    @staticmethod
    def _is_http_url(value: Optional[str]) -> bool:
        if not value:
            return False
        try:
            parsed = urlparse(value)
            return (
                parsed.scheme in ("http", "https")
                and bool(parsed.hostname)
                and " " not in value
            )
        except ValueError:
            return False

OpportunityRecord = Opportunity
