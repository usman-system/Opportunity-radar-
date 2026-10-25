import sqlite3
import pytest
from src.store import init_db

def test_legacy_database_migration_preserves_records_and_decisions(tmp_path):
    db_file = str(tmp_path / "legacy_v1.db")
    
    conn = sqlite3.connect(db_file)
    cur = conn.cursor()
    cur.execute("""
        CREATE TABLE opportunities (
            id TEXT PRIMARY KEY,
            title TEXT NOT NULL,
            source_url TEXT NOT NULL,
            canonical_url TEXT NOT NULL,
            raw_content TEXT NOT NULL,
            deadline TEXT,
            eligibility_status TEXT NOT NULL,
            eligibility_evidence TEXT,
            evidence_url TEXT,
            uncertainty_reason TEXT,
            last_verified_at TEXT,
            discovered_at TEXT NOT NULL,
            review_status TEXT NOT NULL DEFAULT 'pending_review'
        );
    """)
    
    cur.execute("""
        INSERT INTO opportunities (
            id, title, source_url, canonical_url, raw_content,
            deadline, eligibility_status, discovered_at, review_status
        ) VALUES (
            'legacy-app-1', 'Legacy Approved Mission', 'https://example.org/src1',
            'https://example.org/can1', 'raw content', '2026-10-01',
            'unconfirmed', '2026-01-01T00:00:00Z', 'approved'
        ), (
            'legacy-rej-2', 'Legacy Rejected Mission', 'https://example.org/src2',
            'https://example.org/can2', 'raw content', NULL,
            'unconfirmed', '2026-01-01T00:00:00Z', 'rejected'
        );
    """)
    conn.commit()
    conn.close()

    migrated_conn = init_db(db_file)
    migrated_cur = migrated_conn.cursor()
    
    migrated_cur.execute("PRAGMA table_info(opportunities);")
    columns = [col[1] for col in migrated_cur.fetchall()]
    assert "lifecycle_status" in columns
    
    migrated_cur.execute("SELECT id, review_status, lifecycle_status FROM opportunities ORDER BY id;")
    rows = migrated_cur.fetchall()
    migrated_conn.close()
    
    assert len(rows) == 2
    assert rows[0] == ("legacy-app-1", "approved", "unknown")
    assert rows[1] == ("legacy-rej-2", "rejected", "unknown")
