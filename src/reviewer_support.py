from dataclasses import dataclass, field
from datetime import date
from typing import List, Optional
from src.models import Opportunity
from src.monitoring import (
    FreshnessPolicy,
    MonitoringFinding,
    evaluate_opportunity,
)

@dataclass(frozen=True)
class ReviewerItem:
    code: str
    message: str
    action: str

@dataclass(frozen=True)
class ReviewSummary:
    opportunity_id: str
    title: str
    review_status: str
    readiness: str  # "BLOCKED" | "REVIEW REQUIRED" | "READY FOR DECISION"
    blockers: List[ReviewerItem] = field(default_factory=list)
    warnings: List[ReviewerItem] = field(default_factory=list)
    information: List[ReviewerItem] = field(default_factory=list)
    recommended_actions: List[str] = field(default_factory=list)

def build_review_summary(
    opportunity: Opportunity,
    today: date,
    policy: FreshnessPolicy = FreshnessPolicy(),
) -> ReviewSummary:
    """
    Constructs a deterministic, read-only decision-support summary.
    Does not mutate the opportunity or the database.
    """
    blocker_items: List[ReviewerItem] = []
    warning_items: List[ReviewerItem] = []
    info_items: List[ReviewerItem] = []
    actions: List[str] = []

    # 1. Evaluate Canonical Approval Blockers
    # Note: simulate verification stamping at evaluation time so we test what WOULD block approval
    simulated_opp = Opportunity(
        id=opportunity.id,
        title=opportunity.title,
        canonical_url=opportunity.canonical_url,
        source_url=opportunity.source_url,
        raw_content=opportunity.raw_content,
        discovered_at=opportunity.discovered_at,
        deadline=opportunity.deadline,
        lifecycle_status=opportunity.lifecycle_status,
        eligibility_status=opportunity.eligibility_status,
        eligibility_evidence=opportunity.eligibility_evidence,
        evidence_url=opportunity.evidence_url,
        uncertainty_reason=opportunity.uncertainty_reason,
        review_status=opportunity.review_status,
        last_verified_at=opportunity.last_verified_at or today.isoformat(),
    )
    model_errors = simulated_opp.validate_for_approval(require_verified_date=True)

    for err in model_errors:
        item = ReviewerItem(
            code="approval_blocker",
            message=err,
            action="Resolve validation error before approving.",
        )
        blocker_items.append(item)
        if item.action not in actions:
            actions.append(item.action)

    # 2. Evaluate Monitoring Findings (Freshness & Lifecycle)
    mon_findings: List[MonitoringFinding] = evaluate_opportunity(opportunity, today, policy)

    for mf in mon_findings:
        item = ReviewerItem(
            code=mf.code,
            message=mf.message,
            action=mf.recommended_action,
        )
        if mf.severity == "warning":
            warning_items.append(item)
            if item.action not in actions:
                actions.append(item.action)
        elif mf.severity == "info":
            info_items.append(item)
            if item.action not in actions:
                actions.append(item.action)

    # 3. Determine Advisory Readiness
    if blocker_items:
        readiness = "BLOCKED"
    elif warning_items:
        readiness = "REVIEW REQUIRED"
    else:
        readiness = "READY FOR DECISION"

    if not actions:
        actions.append("Review complete. Record is ready for human approval or rejection.")

    return ReviewSummary(
        opportunity_id=opportunity.id,
        title=opportunity.title,
        review_status=opportunity.review_status,
        readiness=readiness,
        blockers=blocker_items,
        warnings=warning_items,
        information=info_items,
        recommended_actions=actions,
    )
