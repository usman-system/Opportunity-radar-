import sqlite3
import uuid
from datetime import datetime, timezone
from typing import List, Optional
from src.models import Opportunity, OpportunityRecord

def init_db(db_path: str = "opportunities.db") -> sqlite3.Connection:
    conn = sqlite3.connect(db_path)
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("""
        CREATE TABLE IF NOT EXISTS opportunities (
            id TEXT PRIMARY KEY,
            title TEXT NOT NULL,
            source_url TEXT NOT NULL,
            canonical_url TEXT UNIQUE NOT NULL,
            raw_content TEXT NOT NULL,
            deadline TEXT,
            eligibility_status TEXT NOT NULL,
            eligibility_evidence TEXT,
            evidence_url TEXT,
            uncertainty_reason TEXT,
            last_verified_at TEXT,
            discovered_at TEXT NOT NULL,
            review_status TEXT NOT NULL,
            lifecycle_status TEXT NOT NULL DEFAULT 'unknown'
        );
    """)
    cursor = conn.cursor()
    cursor.execute("PRAGMA table_info(opportunities);")
    columns = [row[1] for row in cursor.fetchall()]
    if "lifecycle_status" not in columns:
        cursor.execute("ALTER TABLE opportunities ADD COLUMN lifecycle_status TEXT NOT NULL DEFAULT 'unknown';")
    conn.commit()
    return conn

def _to_iso(val) -> Optional[str]:
    if val is None:
        return None
    if hasattr(val, "isoformat"):
        return val.isoformat()
    return str(val)

def insert_record(conn: sqlite3.Connection, record: Opportunity) -> bool:
    sql = """
        INSERT OR IGNORE INTO opportunities (
            id, title, source_url, canonical_url, raw_content,
            deadline, eligibility_status, eligibility_evidence,
            evidence_url, uncertainty_reason, last_verified_at,
            discovered_at, review_status, lifecycle_status
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
    """
    rec_id = getattr(record, "id", None) or str(uuid.uuid4())
    deadline_str = _to_iso(getattr(record, "deadline", None))
    last_verified_str = _to_iso(getattr(record, "last_verified_at", None))
    disc_at = getattr(record, "discovered_at", None)
    discovered_str = _to_iso(disc_at) if disc_at else datetime.now(timezone.utc).isoformat()
    lifecycle = getattr(record, "lifecycle_status", "unknown") or "unknown"

    with conn:
        cursor = conn.execute(sql, (
            rec_id,
            record.title,
            record.source_url,
            record.canonical_url,
            record.raw_content,
            deadline_str,
            record.eligibility_status,
            getattr(record, "eligibility_evidence", None),
            getattr(record, "evidence_url", None),
            getattr(record, "uncertainty_reason", None),
            last_verified_str,
            discovered_str,
            record.review_status,
            lifecycle,
        ))
        return cursor.rowcount > 0

def get_record(conn: sqlite3.Connection, record_id: str) -> Optional[dict]:
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM opportunities WHERE id = ?", (record_id,))
    row = cursor.fetchone()
    return dict(row) if row else None

def list_records_by_status(conn: sqlite3.Connection, status: str) -> List[dict]:
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM opportunities WHERE review_status = ? ORDER BY discovered_at DESC", (status,))
    return [dict(row) for row in cursor.fetchall()]

def update_review_status(conn: sqlite3.Connection, record_id: str, new_status: str) -> bool:
    with conn:
        cursor = conn.execute(
            "UPDATE opportunities SET review_status = ? WHERE id = ?",
            (new_status, record_id)
        )
        return cursor.rowcount > 0
