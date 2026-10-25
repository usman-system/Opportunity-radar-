from datetime import date
from src.normalizer import normalize_url, generate_opportunity_id
from src.models import OpportunityRecord

RAW_SEEDS = [
    {
        "title": "NASA International Space Apps Challenge",
        "url": "https://www.spaceappschallenge.org/resources/rules",
        "content": "Global hackathon for coders, scientists, and engineers to address real-world problems on Earth and space.",
        "deadline": date(2026, 10, 5),
        "eligibility_status": "verified_eligible",
        "eligibility_evidence": "Global participation is open to individuals and teams worldwide. Local leads host sanctioned in-person or virtual events in cities across Pakistan.",
        "evidence_url": "https://www.spaceappschallenge.org/resources/faq",
        "uncertainty_reason": None,
        "last_verified_at": date(2026, 10, 24)
    },
    {
        "title": "University Rover Challenge (URC) - The Mars Society",
        "url": "https://urc.marssociety.org/home/urc-rules",
        "content": "Premier robotics competition for university students to build the next generation of Mars rovers.",
        "deadline": date(2026, 12, 1),
        "eligibility_status": "verified_eligible",
        "eligibility_evidence": "Open to undergraduate and graduate students worldwide. Pakistani universities (e.g., NUST, GIKI) regularly compete.",
        "evidence_url": "https://urc.marssociety.org/home/faq",
        "uncertainty_reason": "In-person Utah finals require securing US B1/B2 visas; participation and PDR submission are fully open.",
        "last_verified_at": date(2026, 10, 24)
    },
    {
        "title": "European Rover Challenge (ERC) Remote Edition",
        "url": "https://roverchallenge.eu/en/erc-remote-edition",
        "content": "Space and robotics competition allowing teams to remotely control a physical Mars rover on the ERC Marsyard in Poland.",
        "deadline": date(2026, 4, 30),
        "eligibility_status": "verified_eligible",
        "eligibility_evidence": "The remote edition is open to university teams globally with no international travel required.",
        "evidence_url": "https://roverchallenge.eu/en/rules",
        "uncertainty_reason": None,
        "last_verified_at": date(2026, 10, 24)
    },
    {
        "title": "AIAA Design/Build/Fly (DBF) Competition",
        "url": "https://www.aiaa.org/dbf/rules-and-guidelines",
        "content": "Competition to design, fabricate, and demonstrate the flight capabilities of an unmanned, radio-controlled aircraft.",
        "deadline": date(2026, 10, 31),
        "eligibility_status": "unconfirmed",
        "eligibility_evidence": "Team must consist of university students with an active AIAA university student branch.",
        "evidence_url": "https://www.aiaa.org/dbf",
        "uncertainty_reason": "Requires active AIAA student branch charter at the university; individual applicants cannot register without branch affiliation.",
        "last_verified_at": date(2026, 10, 24)
    },
    {
        "title": "ESA Drop Your Thesis! Microgravity Programme",
        "url": "https://www.esa.int/Education/Drop_Your_Thesis",
        "content": "Opportunity for university students to conduct experiments in the ZARM Drop Tower in Bremen.",
        "deadline": date(2026, 11, 20),
        "eligibility_status": "unconfirmed",
        "eligibility_evidence": "Open to students enrolled in universities of ESA Member States, Associate States, or Cooperating States.",
        "evidence_url": "https://www.esa.int/Education/Drop_Your_Thesis/Eligibility",
        "uncertainty_reason": "Pakistan is not an ESA member state; international students can only participate if co-enrolled in an eligible European partner institution.",
        "last_verified_at": date(2026, 10, 24)
    }
]

def get_seed_records():
    records = []
    for s in RAW_SEEDS:
        canon = normalize_url(s["url"])
        rec_id = generate_opportunity_id(canon)
        record = OpportunityRecord(
            id=rec_id,
            title=s["title"],
            source_url=s["url"],
            canonical_url=canon,
            raw_content=s["content"],
            deadline=s["deadline"],
            eligibility_status=s["eligibility_status"],
            eligibility_evidence=s["eligibility_evidence"],
            evidence_url=s["evidence_url"],
            uncertainty_reason=s["uncertainty_reason"],
            last_verified_at=s["last_verified_at"],
            review_status="pending_review"  # Product Charter requirement: pending review by default
        )
        records.append(record)
    return records
