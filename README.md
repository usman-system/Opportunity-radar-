# Opportunity Radar

Curated discovery, verification, and publication platform for student and early-career STEM opportunities.

## Core Safety Guarantees
- **Explicit Approval Required**: Public listings (`/`) display only `approved` records; `pending_review` and `rejected` records remain private.
- **Strict Eligibility Integrity**: Missing `eligible_countries` never implies global eligibility, and unconfirmed eligibility is never shown as verified.
- **Reviewer Preservation**: Rediscovery never overwrites manual reviewer decisions or `last_verified_at`; material changes raise a `review_signal`.
- **Distinct Statuses**: Lifecycle/deadline state, eligibility status, and review status are stored and presented independently.

## Running & Verifying
    pip install -r requirements.txt
    uvicorn src.app:app --reload
    python3 -m pytest -q

- **Public Feed**: `GET /` (pass `/?include_closed=1` to view closed/past editions)
- **Reviewer Queue**: `GET /review` and `POST /review/{id}` (`approved`, `rejected`, `clear_signal`)
