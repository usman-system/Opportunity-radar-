# Opportunity Radar — Operations Manual

**1. Environment & Database Configuration**
The application stores verified records in a SQLite database.
* **Default Database Path:** `opportunities.db` (in project root)
* **Custom Database Override:** Set the `OPPORTUNITY_RADA_DB` environment variable:
	```bash
	export OPPORTUNITY_RADA_DB="data/production.db"
	```

**2. Initializing & Seeding Data**
To initialize the database schema and load initial audited opportunities:
```bash
python -m scripts.seed_stage6d --db data/production.db
```
* Deduplication is enforced on `canonical_url`. Re-running seeding skips existing records without corrupting state.

�*3. Review Workflow CLIj*
Records default to `review_status = 'pending_review'`. Only `approved` records are visible on the public portal.

* **List Pending Queue:**
	```bash
	python -m src.review_cli --db data/production.db list
	```
* **Inspect Record Details:**
	```bash
	python -m src.review_cli --db data/production.db show <RECORD_ID>
	```
* **Approve a Record (requires explicit 'APPROVE' confirmation):**
	```bash
	python -m src.review_cli --db data/production.db approve <RECORD_ID>
	```
* **Reject a Record (requires explicit 'REJECT' confirmation):**
	```bash
	python -m src.review_cli --db data/production.db reject <RECORD_ID>
	```

**4. Running the Test Suite**
Run the full test suite across models, CLI, store migrations, security hardening, and E2E boundaries:
```bash
python -m pytest -v
```

**5. Production Server Entrypoint**
Start the production ASGI server with `uvicorn`:
```bash
uvicorn src.app:app --host 0.0.0.0 --port 8000 --workers 2
```

**6. Backup & Recovery**
Because SQLite is file-backed, backups can be taken safely with SQLite's `.backup` command:
```bash
sqlite3 data/production.db ".backup 'data/backup_$(date +%Yem%d_%H$�4�S).db'"
```
## 7. Controlled Opportunity Discovery

The discovery system identifies potential student opportunities from explicitly registered, allowlisted sources without automatically approving or publishing them.

### A. Core Operational Commands
* **Inspect CLI Options:**
  ```bash
  python -m scripts.discover --help

## 8. Freshness & Lifecycle Monitoring

The monitoring engine identifies potentially outdated opportunities and deadline inconsistencies without mutating records or overriding human review decisions.

### A. Operational Commands
* **Inspect All Approved Records:**
  ```bash
  python -m src.monitor_cli --db opportunities.db

## 9. Reviewer Decision Support

The decision-support layer unifies model approval validation, freshness findings, and lifecycle consistency into a single diagnostic summary displayed via the review CLI.

### A. Review Command
To inspect a record with full provenance, evidence, and decision support:
```bash
python -m src.review_cli show <record_id>

## Stage 9.1: Structured Eligibility Metadata

### Changes Implemented
- **Schema & Persistence (`src/store.py`)**:
  - Implemented idempotent database schema migration via `PRAGMA table_info(opportunities)` checks for missing columns.
  - Added new columns: `education_levels` (TEXT / JSON), `participation_mode` (TEXT, default `'unknown'`), `citizenship_requirement` (TEXT, default `'unknown'`), `eligible_countries` (TEXT / JSON), `participation_cost` (TEXT, default `'unknown'`), `compensation` (TEXT, default `'unknown'`), `min_age` (INTEGER), and `max_age` (INTEGER).
  - Maintained backward compatibility via non-destructive defaults; legacy records preserve their review statuses, lifecycle states, and deadlines without automated eligibility inference.
  - Added `row_to_opportunity()` helper with JSON list deserialization for round-trip record loading.
- **Data Model & Policy (`src/models.py`)**:
  - Added structured eligibility fields to `Opportunity`.
  - Added `validate_structured_eligibility()` to enforce controlled vocabularies (`education_levels`, `participation_mode`, `citizenship_requirement`, `participation_cost`, `compensation`), non-negative age limits, and age range sanity (`min_age <= max_age`).
  - Required non-empty `eligible_countries` when `citizenship_requirement == 'restricted_countries'`.
  - Maintained `validate_for_approval()` contract and backward-compatibility aliases (`OpportunityRecord = Opportunity`, `_is_http_url`).
- **CLI & Review Tools (`src/review_cli.py`)**:
  - Updated `show_record` to format and display all structured eligibility fields alongside existing metadata.
- **Test Coverage (`tests/test_structured_eligibility.py`)**:
  - Added test suite covering fresh database initialization, legacy schema migration, idempotent re-runs, JSON round-trip serialization, and validation constraint enforcement.

### Verification
- Full test suite passed: 99 passed in 1.12s.

## Stage 9.2: Structured Eligibility Transport, Ingestion & Reviewer Presentation

### Changes Implemented
- **Transport & Storage (`src/store.py`, `src/models.py`)**:
  - Maintained structured eligibility fields across SQLite persistence and `row_to_opportunity()` round-trips.
  - Verified backward compatibility for legacy records with unpopulated eligibility metadata.
- **Adapter Ingestion (`src/discovery/`)**:
  - Validated default ingestion behaviors across active adapters with duplicate preservation intact.
- **Reviewer CLI Presentation (`src/review_cli.py`)**:
  - Implemented `format_field_value()` helper in `src/review_cli.py` to format eligibility fields cleanly for human reviewers.
  - Deserialized list fields (`education_levels`, `eligible_countries`) into readable comma-separated text without brackets or quotes; unpopulated/empty values format as `Not specified`.
  - Mapped enum strings (e.g., `unknown` -> `Unknown`) and numeric ages without modifying underlying database records.
- **Test Coverage (`tests/test_review_cli.py`)**:
  - Added unit tests covering formatted outputs, fallback handling for legacy records, and non-mutation invariants.

### Verification
- Full test suite passed: 105 passed in 1.10s.
- Working tree clean with zero regressions.

## Stages 10-15: Web Presentation, Hardening, Reviewer Queue & Release Readiness

### Changes & Safeguards
- **Public Feed (`GET /`)**: Enforces `review_status = 'approved'`, hides expired/closed records by default (`?include_closed=1` for historical records), and filters by education, mode, citizenship, country, cost, compensation, and age.
- **Rediscovery & Signals (`src/store.py`)**: Preserves manual reviewer decisions and `last_verified_at` while flagging field diffs via `review_signal`.
- **Reviewer Workflow (`GET /review`, `POST /review/{id}`)**: Exposes pending/reviewed queues, review signals, and explicit `approved`, `rejected`, and `clear_signal` actions.
- **Final Verification**: 144 automated tests passing across unit, hardening, and end-to-end suites.

