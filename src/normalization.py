import hashlib
import sqlite3
from dataclasses import dataclass
from typing import Literal, Sequence, Optional

from src.discovery import RawCandidate, validate_raw_candidate
import re
from typing import TypedDict, List
from src.models import (
    Opportunity,
    CITIZENSHIP_REQ_ALLOWED,
    COMPENSATION_ALLOWED,
    EDUCATION_LEVELS_ALLOWED,
    PARTICIPATION_COST_ALLOWED,
    PARTICIPATION_MODE_ALLOWED,
)


class ExtractedEligibility(TypedDict, total=False):
    warnings: List[str]
    education_levels: List[str]
    citizenship_requirement: str
    eligible_countries: List[str]
    participation_mode: str
    participation_cost: str
    compensation: str
    min_age: int
    max_age: int

def _extract_eligibility(evidence: Optional[str]) -> ExtractedEligibility:
    """
    Conservatively extracts structured eligibility fields from eligibility_evidence.
    - Evaluates clauses independently to avoid negation/scope bleed.
    - Fails closed to defaults on ambiguity or conflict, recording field-scoped warnings.
    - Never emits restricted_countries without a verified non-empty country list.
    """
    out: ExtractedEligibility = {"warnings": []}
    if not evidence or not evidence.strip():
        return out

    text = evidence.strip()
    lower = text.lower()
    clauses = [c.strip() for c in re.split(r"[.;!]+", lower) if c.strip()]

    # 1. Education levels
    edu_confirmed = set()
    edu_conflict = False
    edu_map = {
        "high_school": r"\bhigh school\b",
        "undergraduate": r"\bundergraduate(?:s|\s+students)?\b",
        "graduate": r"\bgraduate(?:s|\s+students)?\b",
        "postgraduate": r"\bpostgraduate(?:s|\s+students)?\b",
    }
    for clause in clauses:
        if any(w in clause for w in ("workshop", "spectator", "observer", "public attendance")):
            if any(w in clause for w in ("cannot submit", "not eligible for the competition", "but cannot")):
                continue
        for level, pat in edu_map.items():
            if not re.search(pat, clause):
                continue
            if re.search(r"\b(?:need not be|not required to be|do not need to be)\b.*" + pat, clause):
                continue
            is_excluded = bool(
                re.search(pat + r".*\b(?:are not eligible|may not apply|cannot apply|excluded|ineligible)\b", clause)
                or re.search(r"\b(?:not open to|excludes|excluding)\b.*" + pat, clause)
            )
            is_affirmed = not is_excluded and bool(
                re.search(r"\b(?:open to|eligible|may apply|may enter|for|must be|consist of)\b.*" + pat, clause)
                or re.search(pat + r".*\b(?:may apply|are eligible|can apply|may enter)\b", clause)
            )
            if is_excluded and level in edu_confirmed:
                edu_conflict = True
            elif is_affirmed:
                edu_confirmed.add(level)

    if edu_conflict:
        out["warnings"].append("education: conflicting eligibility statements in source evidence.")
    elif edu_confirmed:
        valid_edu = sorted(e for e in edu_confirmed if e in EDUCATION_LEVELS_ALLOWED)
        if valid_edu:
            out["education_levels"] = valid_edu

    # 2. Citizenship requirement
    has_global = False
    has_global_exclusion = False
    for clause in clauses:
        if re.search(r"\b(?:open worldwide|globally|worldwide|international|all countries)\b", clause):
            if re.search(r"\b(?:not open|not eligible|ineligible)\b", clause):
                has_global_exclusion = True
            else:
                has_global = True

    has_us_only = bool(re.search(r"\b(?:u\.?s\.? citizens only|only u\.?s\.? citizens)\b", lower))
    has_restriction = bool(
        re.search(
            r"\b(?:except\b.*\bcountr|restricted-country|restricted countr|eligible countries|sanctioned|embargoed|policy)\b",
            lower,
        )
    )

    if has_global and (has_restriction or has_global_exclusion):
        out["warnings"].append("citizenship: global claim qualified by country restriction or policy.")
    elif has_restriction:
        out["warnings"].append("citizenship: restricted to eligible countries, but no explicit country list extracted.")
    elif has_us_only and "us_citizen_only" in CITIZENSHIP_REQ_ALLOWED:
        out["citizenship_requirement"] = "us_citizen_only"
    elif has_global and "global" in CITIZENSHIP_REQ_ALLOWED:
        out["citizenship_requirement"] = "global"

    # 3. Participation mode
    comp_team = False
    comp_indiv = False
    for clause in clauses:
        if "workshop" in clause and ("cannot submit" in clause or "not submit" in clause):
            continue

        team_match = bool(re.search(r"\b(?:teams?\b.*\b(?:eligible|open|must|consist)|teams? of \d+|open to.*teams)\b", clause))
        indiv_match = bool(re.search(r"\b(?:individuals?\b.*\b(?:eligible|may apply|open)|open to individuals)\b", clause))

        if team_match:
            comp_team = True
        if indiv_match:
            comp_indiv = True

    if comp_team and comp_indiv and "both" in PARTICIPATION_MODE_ALLOWED:
        out["participation_mode"] = "both"
    elif comp_team and "team" in PARTICIPATION_MODE_ALLOWED:
        out["participation_mode"] = "team"
    elif comp_indiv and "individual" in PARTICIPATION_MODE_ALLOWED:
        out["participation_mode"] = "individual"

    # 4. Participation cost
    has_free = bool(re.search(r"\b(?:no (?:application |entry |registration )?fee\b|free entry|free to enter|no cost to apply|free of charge)\b", lower))
    has_fee = bool(re.search(r"\b(?:(?:application|entry|registration) fee(?: is)? required|fee of \$|must pay a fee)\b", lower))

    # Guard against negated conditions like "no fee waiver"
    if re.search(r"\bno (?:application |entry |registration )?fee waiver\b", lower):
        has_free = False

    if has_free and has_fee:
        out["warnings"].append("cost: conflicting fee statements in source evidence.")
    elif has_free and "free" in PARTICIPATION_COST_ALLOWED:
        out["participation_cost"] = "free"
    elif has_fee and "fee_required" in PARTICIPATION_COST_ALLOWED:
        out["participation_cost"] = "fee_required"

    # 5. Compensation
    has_stipend = bool(re.search(r"\b(?:receive a (?:paid )?stipend|paid stipend|stipend is provided|stipend of)\b", lower))
    has_unpaid = bool(re.search(r"\b(?:is unpaid|unpaid opportunity|no stipend is provided|no financial compensation)\b", lower))
    if has_stipend and has_unpaid:
        out["warnings"].append("compensation: conflicting compensation statements in source evidence.")
    elif has_stipend and "paid_stipend" in COMPENSATION_ALLOWED:
        out["compensation"] = "paid_stipend"
    elif has_unpaid and "unpaid" in COMPENSATION_ALLOWED:
        out["compensation"] = "unpaid"

    # 6. Age bounds
    min_ages = [int(m) for m in re.findall(r"\b(?:at least|minimum age(?: of)?)\s*(\d{1,2})\b", lower)]
    min_ages.extend([int(m) + 1 for m in re.findall(r"\b(?:over|older than)\s*(\d{1,2})\b", lower)])

    max_ages = [int(m) - 1 for m in re.findall(r"\b(?:under|younger than)\s*(\d{1,2})\b", lower)]
    max_ages.extend([int(m) for m in re.findall(r"\b(?:at most|maximum age(?: of)?|up to)\s*(\d{1,2})\b", lower)])

    if len(set(min_ages)) > 1 or len(set(max_ages)) > 1:
        out["warnings"].append("age: conflicting age bounds in source evidence.")
    else:
        cand_min = min_ages[0] if min_ages else None
        cand_max = max_ages[0] if max_ages else None
        if cand_min is not None and cand_max is not None and cand_max < cand_min:
            out["warnings"].append("age: conflicting minimum and maximum age requirements in source evidence.")
        else:
            if cand_min is not None:
                out["min_age"] = cand_min
            if cand_max is not None:
                out["max_age"] = cand_max

    return out

from src.store import insert_record

class NormalizationError(Exception):
    """Raised when a RawCandidate fails validation or normalization."""
    pass

@dataclass(frozen=True)
class IngestResult:
    canonical_url: str
    outcome: Literal["inserted", "duplicate", "rejected", "error"]
    reason: Optional[str] = None
    record_id: Optional[str] = None

def generate_opportunity_id(canonical_url: str) -> str:
    """Generate a deterministic opportunity ID from the canonical URL."""
    clean_url = canonical_url.strip().lower()
    return f"opp_{hashlib.sha256(clean_url.encode('utf-8')).hexdigest()[:16]}"

def normalize_candidate(candidate: RawCandidate) -> Opportunity:
    """
    Pure transformation of an untrusted RawCandidate into a validated Opportunity.
    Enforces core invariants:
      - review_status is strictly forced to 'pending_review'
      - eligibility_status is conservatively derived ('unconfirmed')
      - ID is generated deterministically by the system, never accepted from raw data
    """
    errors = validate_raw_candidate(candidate)
    if errors:
        raise NormalizationError(f"Candidate validation failed: {'; '.join(errors)}")

    opp_id = generate_opportunity_id(candidate.canonical_url)
    clean_title = candidate.title.strip()
    clean_canonical_url = candidate.canonical_url.strip()
    clean_source_url = candidate.source_url.strip()
    clean_raw_content = candidate.raw_content.strip()

    eligibility_status = "unconfirmed"

    extracted = _extract_eligibility(candidate.eligibility_evidence)

    reasons: list[str] = []
    if candidate.uncertainty_reason:
        reasons.append(candidate.uncertainty_reason.strip())
    if not candidate.deadline and not reasons:
        reasons.append("No explicit deadline provided in source evidence.")
    for warning in extracted.get("warnings", []):
        if warning not in reasons:
            reasons.append(warning)

    education_levels = (
        candidate.education_levels
        if candidate.education_levels is not None
        else extracted.get("education_levels", None)
    )
    participation_mode = (
        candidate.participation_mode
        if candidate.participation_mode != "unknown"
        else extracted.get("participation_mode", "unknown")
    )
    citizenship_requirement = (
        candidate.citizenship_requirement
        if candidate.citizenship_requirement != "unknown"
        else extracted.get("citizenship_requirement", "unknown")
    )
    eligible_countries = (
        candidate.eligible_countries
        if candidate.eligible_countries is not None
        else extracted.get("eligible_countries", None)
    )
    if citizenship_requirement == "restricted_countries" and not eligible_countries:
        citizenship_requirement = "unknown"
        fallback_msg = "citizenship: restricted_countries requires non-empty eligible_countries."
        if fallback_msg not in reasons:
            reasons.append(fallback_msg)

    participation_cost = (
        candidate.participation_cost
        if candidate.participation_cost != "unknown"
        else extracted.get("participation_cost", "unknown")
    )
    compensation = (
        candidate.compensation
        if candidate.compensation != "unknown"
        else extracted.get("compensation", "unknown")
    )
    min_age = (
        candidate.min_age
        if candidate.min_age is not None
        else extracted.get("min_age", None)
    )
    max_age = (
        candidate.max_age
        if candidate.max_age is not None
        else extracted.get("max_age", None)
    )

    uncertainty_reason = "; ".join(reasons) if reasons else None

    return Opportunity(
        id=opp_id,
        title=clean_title,
        canonical_url=clean_canonical_url,
        source_url=clean_source_url,
        raw_content=clean_raw_content,
        discovered_at=candidate.discovered_at,
        deadline=candidate.deadline,
        lifecycle_status=candidate.lifecycle_status,
        eligibility_status=eligibility_status,
        eligibility_evidence=candidate.eligibility_evidence,
        evidence_url=candidate.evidence_url,
        uncertainty_reason=uncertainty_reason,
        review_status="pending_review",
        last_verified_at=None,
        education_levels=education_levels,
        participation_mode=participation_mode,
        citizenship_requirement=citizenship_requirement,
        eligible_countries=eligible_countries,
        participation_cost=participation_cost,
        compensation=compensation,
        min_age=min_age,
        max_age=max_age,
    )

def ingest_candidates(
    conn: sqlite3.Connection,
    candidates: Sequence[RawCandidate],
) -> list[IngestResult]:
    """
    Ingests a batch of RawCandidates into SQLite under strict invariants:
      - Malformed candidates are rejected with explicit reasons without aborting the batch.
      - Duplicates (by canonical_url) are safely skipped without overwriting existing rows or decisions.
      - New valid candidates are inserted with review_status='pending_review'.
    """
    results: list[IngestResult] = []

    for candidate in candidates:
        try:
            opp = normalize_candidate(candidate)
        except NormalizationError as e:
            results.append(
                IngestResult(
                    canonical_url=candidate.canonical_url or "unknown",
                    outcome="rejected",
                    reason=str(e),
                )
            )
            continue
        except Exception as e:
            results.append(
                IngestResult(
                    canonical_url=candidate.canonical_url or "unknown",
                    outcome="rejected",
                    reason=f"Unexpected normalization failure: {e}",
                )
            )
            continue

        cur = conn.cursor()
        cur.execute("SELECT id FROM opportunities WHERE canonical_url = ?", (opp.canonical_url,))
        existing_row = cur.fetchone()

        if existing_row:
            results.append(
                IngestResult(
                    canonical_url=opp.canonical_url,
                    outcome="duplicate",
                    reason="Opportunity with this canonical_url already exists in store.",
                    record_id=existing_row[0],
                )
            )
            continue

        try:
            insert_record(conn, opp)
            results.append(
                IngestResult(
                    canonical_url=opp.canonical_url,
                    outcome="inserted",
                    record_id=opp.id,
                )
            )
        except Exception as e:
            results.append(
                IngestResult(
                    canonical_url=opp.canonical_url,
                    outcome="error",
                    reason=f"Database insertion failed: {e}",
                )
            )

    return results
