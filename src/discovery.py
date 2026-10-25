from dataclasses import dataclass
from datetime import datetime, timezone
import re
from typing import Literal, Optional

LifecycleStatus = Literal[
    "upcoming",
    "open",
    "closed",
    "rolling",
    "unknown",
]

VALID_LIFECYCLES = {"upcoming", "open", "closed", "rolling", "unknown"}

@dataclass(frozen=True)
class RawCandidate:
    """Untrusted, source-derived data awaiting normalization."""
    source_id: str
    source_url: str
    title: str
    canonical_url: str
    raw_content: str
    discovered_at: str
    deadline: Optional[str] = None
    eligibility_evidence: Optional[str] = None
    evidence_url: Optional[str] = None
    lifecycle_status: LifecycleStatus = "unknown"
    uncertainty_reason: Optional[str] = None
    education_levels: Optional[list[str]] = None
    participation_mode: str = "unknown"
    citizenship_requirement: str = "unknown"
    eligible_countries: Optional[list[str]] = None
    participation_cost: str = "unknown"
    compensation: str = "unknown"
    min_age: Optional[int] = None
    max_age: Optional[int] = None

@dataclass(frozen=True)
class SourceDefinition:
    """Configuration for one explicitly allowlisted source."""
    source_id: str
    name: str
    source_url: str
    access_method: Literal["json", "rss", "atom", "html"]
    timeout_seconds: int = 10
    enabled: bool = True

class DiscoveryError(Exception):
    """Raised when source discovery or network fetch fails."""
    pass

SOURCE_REGISTRY: dict[str, SourceDefinition] = {
    "nasa_space_apps": SourceDefinition(
        source_id="nasa_space_apps",
        name="NASA International Space Apps Challenge",
        source_url="https://www.spaceappschallenge.org",
        access_method="json",
        timeout_seconds=10,
        enabled=True,
    ),
    "university_rover_challenge": SourceDefinition(
        source_id="university_rover_challenge",
        name="University Rover Challenge / Mars Society",
        source_url="https://urc.marssociety.org",
        access_method="html",
        timeout_seconds=10,
        enabled=True,
    ),
}

def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()

def is_valid_http_url(url: str) -> bool:
    if not isinstance(url, str):
        return False
    return url.startswith("https://") or url.startswith("http://")

def validate_raw_candidate(candidate: RawCandidate) -> list[str]:
    """Pure validation function for untrusted raw candidates."""
    errors: list[str] = []

    if candidate.source_id not in SOURCE_REGISTRY:
        errors.append(f"Source ID '{candidate.source_id}' is not in the approved source registry.")

    if not candidate.title or not candidate.title.strip():
        errors.append("Title must not be empty.")

    if not is_valid_http_url(candidate.source_url):
        errors.append("source_url must be a valid HTTP(S) URL.")

    if not is_valid_http_url(candidate.canonical_url):
        errors.append("canonical_url must be a valid HTTP(S) URL.")

    if candidate.evidence_url and not is_valid_http_url(candidate.evidence_url):
        errors.append("evidence_url must be a valid HTTP(S) URL when provided.")

    try:
        datetime.fromisoformat(candidate.discovered_at.replace("Z", "+00:00"))
    except (ValueError, TypeError):
        errors.append("discovered_at must be a valid ISO-8601 timestamp.")

    if candidate.deadline is not None:
        if not re.match(r"^\d{4}-\d{2}-\d{2}$", candidate.deadline):
            errors.append("deadline must follow ISO YYYY-MM-DD format when provided.")
        else:
            try:
                datetime.strptime(candidate.deadline, "%Y-%m-%d")
            except ValueError:
                errors.append("deadline date values are invalid.")

    if candidate.lifecycle_status not in VALID_LIFECYCLES:
        errors.append(f"lifecycle_status '{candidate.lifecycle_status}' is invalid.")

    return errors
