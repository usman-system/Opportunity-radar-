from html.parser import HTMLParser
import re
from urllib.parse import urljoin
from src.discovery import RawCandidate, SourceDefinition, DiscoveryError

class _URCParser(HTMLParser):
    def __init__(self, base_url: str):
        super().__init__()
        self.base_url = base_url
        self.items: list[dict] = []
        self._current: dict | None = None
        self._in_h2 = False
        self._in_a = False
        self._in_summary = False
        self._in_dates = False
        self._in_eligibility = False

    def handle_starttag(self, tag, attrs):
        attr_dict = dict(attrs)
        classes = attr_dict.get("class", "").split()

        if tag == "div" and "competition-announcement" in classes:
            self._current = {
                "title": "",
                "url": "",
                "raw_content": "",
                "deadline": None,
                "eligibility": None,
            }
        elif self._current is not None:
            if tag == "h2":
                self._in_h2 = True
            elif tag == "a" and self._in_h2:
                self._in_a = True
                href = attr_dict.get("href", "").strip()
                if href:
                    self._current["url"] = urljoin(self.base_url, href)
            elif tag == "p" and "summary" in classes:
                self._in_summary = True
            elif tag == "div" and "dates" in classes:
                self._in_dates = True
            elif tag == "div" and "eligibility" in classes:
                self._in_eligibility = True

    def handle_endtag(self, tag):
        if tag == "div" and self._current is not None and not any([self._in_dates, self._in_eligibility]):
            self.items.append(self._current)
            self._current = None
        elif tag == "h2":
            self._in_h2 = False
        elif tag == "a":
            self._in_a = False
        elif tag == "p":
            self._in_summary = False
        elif tag == "div":
            self._in_dates = False
            self._in_eligibility = False

    def handle_data(self, data):
        if not self._current:
            return
        clean_text = data.strip()
        if not clean_text:
            return

        if self._in_a and self._in_h2:
            self._current["title"] += (" " + clean_text if self._current["title"] else clean_text)
        elif self._in_summary:
            self._current["raw_content"] += (" " + clean_text if self._current["raw_content"] else clean_text)
        elif self._in_dates:
            match = re.search(r"\b(\d{4}-\d{2}-\d{2})\b", clean_text)
            if match:
                self._current["deadline"] = match.group(1)
        elif self._in_eligibility:
            elig_text = clean_text.replace("Eligibility:", "").strip()
            self._current["eligibility"] = elig_text

def parse_candidates(
    payload: str,
    source: SourceDefinition,
    *,
    discovered_at: str,
) -> list[RawCandidate]:
    if not isinstance(payload, str):
        raise DiscoveryError(f"Payload for {source.source_id} must be HTML string, got {type(payload)}")

    parser = _URCParser(base_url=source.source_url)
    try:
        parser.feed(payload)
    except Exception as e:
        raise DiscoveryError(f"Failed to parse HTML for {source.source_id}: {e}") from e

    candidates: list[RawCandidate] = []
    for item in parser.items:
        title = item["title"].strip()
        url = item["url"].strip()
        if not title or not url:
            continue

        raw_content = item["raw_content"].strip()
        deadline = item["deadline"]
        eligibility = item["eligibility"]
        lifecycle = "open" if deadline else "unknown"
        uncertainty = None if deadline else "No explicit deadline or eligibility details provided in source announcement."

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
