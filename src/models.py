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

    def validate_for_approval(self, require_verified_date: bool = False) -> list[str]:
        """
        Validates opportunity against Stage 8.1 evidence verification policy.
        Returns a list of blocking error messages.
        """
        from datetime import date
        errors = []

        # 1. Identity & URLs
        if not self.title or not self.title.strip():
            errors.append("Title must not be empty.")
        if not Opportunity._is_http_url(self.canonical_url):
            errors.append("Canonical URL must be a valid HTTP(S) URL.")
        if not Opportunity._is_http_url(self.source_url):
            errors.append("Source URL must be a valid HTTP(S) URL.")

        # 2. Eligibility Evidence
        if self.eligibility_status == "verified_eligible":
            if not self.eligibility_evidence or not self.eligibility_evidence.strip():
                errors.append("Verified eligibility requires an evidence quote.")
            if not Opportunity._is_http_url(self.evidence_url):
                errors.append("Verified eligibility requires a valid evidence URL.")

        # 3. Lifecycle Evidence
        if self.lifecycle_status in ("open", "upcoming", "closed", "rolling"):
            has_evidence = bool(
                (self.eligibility_evidence and self.eligibility_evidence.strip()) or
                (self.raw_content and self.raw_content.strip()) or
                Opportunity._is_http_url(self.evidence_url) or
                Opportunity._is_http_url(self.source_url)
            )
            if not has_evidence:
                errors.append(f"Lifecycle status '{self.lifecycle_status}' requires supporting source evidence.")
        elif self.lifecycle_status == "unknown":
            if not self.uncertainty_reason or not self.uncertainty_reason.strip():
                errors.append("Lifecycle status 'unknown' requires an uncertainty reason documenting unresolved facts.")

        # 4. Deadline Rules & Contradiction Detection
        if self.deadline is not None:
            deadline_str = self.deadline.isoformat() if hasattr(self.deadline, "isoformat") else str(self.deadline)
            try:
                d_date = date.fromisoformat(deadline_str)
            except ValueError:
                errors.append("Deadline must use YYYY-MM-DD format.")
                d_date = None

            # Contradiction: open opportunity with expired deadline relative to verification date
            if d_date and self.lifecycle_status == "open" and self.last_verified_at:
                try:
                    v_str = self.last_verified_at.isoformat() if hasattr(self.last_verified_at, "isoformat") else str(self.last_verified_at)
                    v_date = date.fromisoformat(v_str)
                    if d_date < v_date:
                        errors.append(f"Contradiction: Opportunity is marked 'open' but deadline ({deadline_str}) passed before last_verified_at ({v_str}).")
                except ValueError:
                    pass

        # 5. Verification Date Handling
        if require_verified_date and not self.last_verified_at:
            errors.append("last_verified_at is required at approval.")
        elif self.last_verified_at:
            verified_str = self.last_verified_at.isoformat() if hasattr(self.last_verified_at, "isoformat") else str(self.last_verified_at)
            try:
                date.fromisoformat(verified_str)
            except ValueError:
                errors.append("Last verified date must use YYYY-MM-DD format.")

        return errors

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
