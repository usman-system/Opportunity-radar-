from datetime import datetime, date, timezone
from typing import Optional, Literal
from pydantic import BaseModel, Field

ReviewStatus = Literal["pending_review", "approved", "rejected"]
EligibilityStatus = Literal["verified_eligible", "verified_ineligible", "unconfirmed"]

class OpportunityRecord(BaseModel):
    id: str = Field(description="Deterministic 16-char hex hash of canonical URL")
    title: str
    source_url: str
    canonical_url: str
    raw_content: str
    deadline: Optional[date] = None
    
    # Evidence & Value Pillar Fields
    eligibility_status: EligibilityStatus = "unconfirmed"
    eligibility_evidence: Optional[str] = Field(
        default=None, 
        description="Exact quote from official rules verifying or qualifying eligibility"
    )
    evidence_url: Optional[str] = Field(
        default=None, 
        description="Direct link to official guidelines/rules document"
    )
    uncertainty_reason: Optional[str] = Field(
        default=None, 
        description="Reason if unconfirmed: e.g. prize restriction, visa constraint"
    )
    last_verified_at: Optional[date] = Field(
        default=None, 
        description="Freshness indicator: date official rules were last inspected"
    )
    
    discovered_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc)
    )
    review_status: ReviewStatus = "pending_review"
