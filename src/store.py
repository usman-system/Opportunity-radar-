import sqlite3
from typing import Optional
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
            discovered_at TEXT NOT NULL,
            review_status TEXT NOT NULL
        );
    """)
    conn.commit()
    return conn

def insert_record(conn: sqlite3.Connection, record: OpportunityRecord) -> bool:
    sql = """
        INSERT OR IGNORE INTO opportunities (
            id, title, source_url, canonical_url, raw_content, 
            deadline, eligibility_status, discovered_at, review_status
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?);
    """
    deadline_str = record.deadline.isoformat() if record.deadline else None
    
    with conn:
        cursor = conn.execute(sql, (
            record.id,
            record.title,
            record.source_url,
            record.canonical_url,
            record.raw_content,
            deadline_str,
            record.eligibility_status,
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
