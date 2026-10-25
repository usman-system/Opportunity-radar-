from dataclasses import dataclass
from datetime import date
from typing import Optional, List, Dict

@dataclass(frozen=True)
class FreshnessPolicy:
    open_threshold_days: int = 7
    upcoming_threshold_days: int = 14
    rolling_threshold_days: int = 30
    closed_threshold_days: Optional[int] = None

@dataclass(frozen=True)
class MonitoringFinding:
    code: str
    severity: str  # "warning" | "blocker" | "info"
    message: str
    recommended_action: str

def parse_iso_date(val: Optional[str]) -> Optional[date]:
    if not val:
        return None
    try:
        val_str = val.isoformat() if hasattr(val, "isoformat") else str(val)
        return date.fromisoformat(val_str)
    except (ValueError, TypeError):
        return None

def evaluate_freshness(
    opportunity,
    today: date,
    policy: FreshnessPolicy = FreshnessPolicy()
) -> List[MonitoringFinding]:
    """Pure evaluation of record verification recency."""
    findings = []
    v_date = parse_iso_date(opportunity.last_verified_at)

    if not v_date:
        findings.append(
            MonitoringFinding(
                code="missing_verification_date",
                severity="warning",
                message="Record lacks a valid last_verified_at date.",
                recommended_action="Re-verify source claims and stamp verification date."
            )
        )
        return findings

    if v_date > today:
        findings.append(
            MonitoringFinding(
                code="future_verification_date",
                severity="warning",
                message=f"Verification date {v_date.isoformat()} is in the future relative to {today.isoformat()}.",
                recommended_action="Correct the verification date."
            )
        )
        return findings

    age_days = (today - v_date).days
    threshold = None
    status = opportunity.lifecycle_status

    if status == "open":
        threshold = policy.open_threshold_days
    elif status == "upcoming":
        threshold = policy.upcoming_threshold_days
    elif status == "rolling":
        threshold = policy.rolling_threshold_days
    elif status == "closed":
        threshold = policy.closed_threshold_days

    if threshold is not None and age_days > threshold:
        findings.append(
            MonitoringFinding(
                code="stale_verification",
                severity="warning",
                message=f"Verified {age_days} days ago (exceeds {threshold}-day threshold for '{status}').",
                recommended_action="Check source for updates and re-verify."
            )
        )

    return findings

def evaluate_lifecycle_consistency(
    opportunity,
    today: date
) -> List[MonitoringFinding]:
    """Pure evaluation of deadline and lifecycle status consistency."""
    findings = []
    status = opportunity.lifecycle_status

    if status == "unknown":
        findings.append(
            MonitoringFinding(
                code="lifecycle_unconfirmed",
                severity="info",
                message="Lifecycle status is unknown and needs human verification.",
                recommended_action="Inspect source to determine whether opportunity is open, upcoming, or closed."
            )
        )

    if opportunity.deadline is not None:
        d_date = parse_iso_date(opportunity.deadline)
        if not d_date:
            findings.append(
                MonitoringFinding(
                    code="invalid_date",
                    severity="warning",
                    message=f"Stored deadline '{opportunity.deadline}' is not a valid ISO date.",
                    recommended_action="Correct deadline format to YYYY-MM-DD."
                )
            )
        elif status == "open" and d_date < today:
            findings.append(
                MonitoringFinding(
                    code="expired_deadline",
                    severity="warning",
                    message=f"Opportunity is marked 'open' but deadline {d_date.isoformat()} has passed.",
                    recommended_action="Check if deadline was extended or close the opportunity."
                )
            )

    return findings

def evaluate_opportunity(
    opportunity,
    today: date,
    policy: FreshnessPolicy = FreshnessPolicy()
) -> List[MonitoringFinding]:
    """Evaluates all monitoring rules for an opportunity."""
    return evaluate_freshness(opportunity, today, policy) + evaluate_lifecycle_consistency(opportunity, today)
