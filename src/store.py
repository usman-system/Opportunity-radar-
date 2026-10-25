import sqlite3
from typing import Optional, List
from src.models import OpportunityRecord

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
            review_status TEXT NOT NULL
        );
    """)
    conn.commit()
    return conn

def insert_record(conn: sqlite3.Connection, record: OpportunityRecord) -> bool:
    """Inserts an opportunity. Returns True if inserted, False if canonical_url already exists."""
    sql = """
        INSERT OR IGNORE INTO opportunities (
            id, title, source_url, canonical_url, raw_content, 
            deadline, eligibility_status, eligibility_evidence,
            evidence_url, uncertainty_reason, last_verified_at,
            discovered_at, review_status
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
    """
    deadline_str = record.deadline.isoformat() if record.deadline else None
    last_verified_str = record.last_verified_at.isoformat() if record.last_verified_at else None
    
    with conn:
        cursor = conn.execute(sql, (
            record.id,
            record.title,
            record.source_url,
            record.canonical_url,
            record.raw_content,
            deadline_str,
            record.eligibility_status,
            record.eligibility_evidence,
            record.evidence_url,
            record.uncertainty_reason,
            last_verified_str,
            record.discovered_at.isoformat(),
            record.review_status,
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
