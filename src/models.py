from dataclasses import dataclass
from typing import Optional, Union
from datetime import datetime

@dataclass
class Opportunity:
    canonical_url: str
    title: str
    raw_content: str
    source_url: str
    eligibility_status: str = "unconfirmed"
    eligibility_evidence: Optional[str] = None
    evidence_url: Optional[str] = None
    uncertainty_reason: Optional[str] = None
    deadline: Optional[Union[str, datetime]] = None
    last_verified_at: Optional[Union[str, datetime]] = None
    review_status: str = "pending_review"
    id: Optional[str] = None
    discovered_at: Optional[Union[str, datetime]] = None

OpportunityRecord = Opportunity
