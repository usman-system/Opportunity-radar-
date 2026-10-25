import hashlib
import sqlite3
from dataclasses import dataclass
from typing import Literal, Sequence, Optional

from src.discovery import RawCandidate, validate_raw_candidate
from src.models import Opportunity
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
    
    uncertainty_reason = candidate.uncertainty_reason
    if not candidate.deadline and not uncertainty_reason:
        uncertainty_reason = "No explicit deadline provided in source evidence."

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
        education_levels=candidate.education_levels,
        participation_mode=candidate.participation_mode,
        citizenship_requirement=candidate.citizenship_requirement,
        eligible_countries=candidate.eligible_countries,
        participation_cost=candidate.participation_cost,
        compensation=candidate.compensation,
        min_age=candidate.min_age,
        max_age=candidate.max_age,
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
