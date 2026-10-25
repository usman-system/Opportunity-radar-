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
