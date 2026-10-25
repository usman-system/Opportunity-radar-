from datetime import datetime, date, timezone
from typing import Optional, Literal
from pydantic import BaseModel, Field

ReviewStatus = Literal["pending_review", "approved", "rejected"]
EligibilityStatus = Literal["verified_eligible", "verified_ineligible", "unknown"]

class OpportunityRecord(BaseModel):
    id: str = Field(description="Deterministic hash of the canonical URL")
    title: str
    source_url: str
    canonical_url: str
    raw_content: str
    deadline: Optional[date] = None
    eligibility_status: EligibilityStatus = "unknown"
    discovered_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc)
    )
    review_status: ReviewStatus = "pending_review"
