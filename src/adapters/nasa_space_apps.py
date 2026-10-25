import json
from collections.abc import Mapping
from typing import Any
from src.discovery import RawCandidate, SourceDefinition, DiscoveryError

def parse_candidates(
    payload: Mapping[str, Any] | str,
    source: SourceDefinition,
    *,
    discovered_at: str,
) -> list[RawCandidate]:
    if isinstance(payload, str):
        try:
            data = json.loads(payload)
        except Exception as e:
            raise DiscoveryError(f"Malformed JSON payload for {source.source_id}: {e}") from e
    elif isinstance(payload, Mapping):
        data = payload
    else:
        raise DiscoveryError(f"Invalid payload type: {type(payload)}")

    events = data.get("events")
    if events is None:
        raise DiscoveryError(f"Missing required 'events' key in {source.source_id} payload.")

    candidates: list[RawCandidate] = []
    for item in events:
        title = (item.get("title") or "").strip()
        url = (item.get("url") or "").strip()
        if not title or not url:
            continue

        raw_content = (item.get("summary") or "").strip()
        dates = item.get("event_dates") or {}
        deadline = dates.get("submission_deadline") if isinstance(dates, Mapping) else None
        
        eligibility = item.get("eligibility")
        lifecycle = "open" if deadline else "unknown"
        uncertainty = None if deadline else "No explicit deadline or eligibility guidelines provided in source response."

        candidate = RawCandidate(
            source_id=source.source_id,
            source_url=source.source_url,
            title=title,
            canonical_url=url,
            raw_content=raw_content,
            discovered_at=discovered_at,
            deadline=deadline,
            eligibility_evidence=eligibility,
            evidence_url=url if eligibility else None,
            lifecycle_status=lifecycle,
            uncertainty_reason=uncertainty,
        )
        candidates.append(candidate)

    return candidates
