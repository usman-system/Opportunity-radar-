import json
import sqlite3
import uuid
from datetime import datetime, timezone, date
from typing import Optional, List, Dict, Any, Union
from src.models import Opportunity, REVIEW_STATUS_ALLOWED, REVIEW_DECISIONS_ALLOWED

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
            lifecycle_status TEXT NOT NULL DEFAULT 'unknown',
            education_levels TEXT,
            participation_mode TEXT NOT NULL DEFAULT 'unknown',
            citizenship_requirement TEXT NOT NULL DEFAULT 'unknown',
            eligible_countries TEXT,
            participation_cost TEXT NOT NULL DEFAULT 'unknown',
            compensation TEXT NOT NULL DEFAULT 'unknown',
            min_age INTEGER,
            max_age INTEGER,
            review_signal TEXT DEFAULT NULL,
            last_observed_at TEXT DEFAULT NULL
        );
    """)

    cursor = conn.cursor()
    cursor.execute("PRAGMA table_info(opportunities);")
    columns = [row[1] for row in cursor.fetchall()]

    migrations = [
        ("lifecycle_status", "ALTER TABLE opportunities ADD COLUMN lifecycle_status TEXT NOT NULL DEFAULT 'unknown';"),
        ("education_levels", "ALTER TABLE opportunities ADD COLUMN education_levels TEXT;"),
        ("participation_mode", "ALTER TABLE opportunities ADD COLUMN participation_mode TEXT NOT NULL DEFAULT 'unknown';"),
        ("citizenship_requirement", "ALTER TABLE opportunities ADD COLUMN citizenship_requirement TEXT NOT NULL DEFAULT 'unknown';"),
        ("eligible_countries", "ALTER TABLE opportunities ADD COLUMN eligible_countries TEXT;"),
        ("participation_cost", "ALTER TABLE opportunities ADD COLUMN participation_cost TEXT NOT NULL DEFAULT 'unknown';"),
        ("compensation", "ALTER TABLE opportunities ADD COLUMN compensation TEXT NOT NULL DEFAULT 'unknown';"),
        ("min_age", "ALTER TABLE opportunities ADD COLUMN min_age INTEGER;"),
        ("max_age", "ALTER TABLE opportunities ADD COLUMN max_age INTEGER;"),
        ("review_signal", "ALTER TABLE opportunities ADD COLUMN review_signal TEXT DEFAULT NULL;"),
        ("last_observed_at", "ALTER TABLE opportunities ADD COLUMN last_observed_at TEXT DEFAULT NULL;"),
    ]

    for col, stmt in migrations:
        if col not in columns:
            cursor.execute(stmt)

    conn.execute("""
        CREATE TABLE IF NOT EXISTS audit_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            admin_user TEXT NOT NULL,
            action TEXT NOT NULL,
            opportunity_id TEXT NOT NULL,
            timestamp_utc TEXT NOT NULL,
            previous_state TEXT,
            resulting_state TEXT
        );
    """)
    conn.commit()
    return conn

def _to_iso(val: Any) -> Optional[str]:
    if val is None:
        return None
    if hasattr(val, "isoformat"):
        return val.isoformat()
    return str(val)

def _dump_json_list(val: Optional[List[str]]) -> Optional[str]:
    if val is None:
        return None
    return json.dumps(val)

def _load_json_list(val: Optional[str]) -> Optional[List[str]]:
    if not val:
        return None
    try:
        parsed = json.loads(val)
        return parsed if isinstance(parsed, list) else None
    except Exception:
        return None

def row_to_opportunity(row: Dict[str, Any]) -> Opportunity:
    return Opportunity(
        canonical_url=row["canonical_url"],
        title=row["title"],
        raw_content=row["raw_content"],
        source_url=row["source_url"],
        eligibility_status=row["eligibility_status"],
        eligibility_evidence=row["eligibility_evidence"],
        evidence_url=row["evidence_url"],
        uncertainty_reason=row["uncertainty_reason"],
        deadline=row["deadline"],
        last_verified_at=row["last_verified_at"],
        review_status=row["review_status"],
        lifecycle_status=row.get("lifecycle_status") or "unknown",
        id=row["id"],
        discovered_at=row["discovered_at"],
        education_levels=_load_json_list(row.get("education_levels")),
        participation_mode=row.get("participation_mode") or "unknown",
        citizenship_requirement=row.get("citizenship_requirement") or "unknown",
        eligible_countries=_load_json_list(row.get("eligible_countries")),
        participation_cost=row.get("participation_cost") or "unknown",
        compensation=row.get("compensation") or "unknown",
        min_age=row.get("min_age"),
        max_age=row.get("max_age"),
        review_signal=row.get("review_signal"),
        last_observed_at=row.get("last_observed_at"),
    )

def insert_record(conn: sqlite3.Connection, record: Opportunity) -> bool:
    sql = """
        INSERT INTO opportunities (
            id, title, source_url, canonical_url, raw_content,
            deadline, eligibility_status, eligibility_evidence,
            evidence_url, uncertainty_reason, last_verified_at,
            discovered_at, review_status, lifecycle_status,
            education_levels, participation_mode, citizenship_requirement,
            eligible_countries, participation_cost, compensation,
            min_age, max_age
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
    """
    rec_id = getattr(record, "id", None) or str(uuid.uuid4())
    deadline_str = _to_iso(getattr(record, "deadline", None))
    last_verified_str = _to_iso(getattr(record, "last_verified_at", None))
    disc_at = getattr(record, "discovered_at", None)
    discovered_str = _to_iso(disc_at) if disc_at else datetime.now(timezone.utc).isoformat()
    lifecycle = getattr(record, "lifecycle_status", "unknown") or "unknown"

    edu_levels_json = _dump_json_list(getattr(record, "education_levels", None))
    part_mode = getattr(record, "participation_mode", "unknown") or "unknown"
    cit_req = getattr(record, "citizenship_requirement", "unknown") or "unknown"
    countries_json = _dump_json_list(getattr(record, "eligible_countries", None))
    part_cost = getattr(record, "participation_cost", "unknown") or "unknown"
    comp = getattr(record, "compensation", "unknown") or "unknown"
    min_age_val = getattr(record, "min_age", None)
    max_age_val = getattr(record, "max_age", None)

    try:
        with conn:
            cursor = conn.execute(sql, (
                rec_id,
                getattr(record, "title"),
                getattr(record, "source_url"),
                getattr(record, "canonical_url"),
                getattr(record, "raw_content"),
                deadline_str,
                getattr(record, "eligibility_status"),
                getattr(record, "eligibility_evidence", None),
                getattr(record, "evidence_url", None),
                getattr(record, "uncertainty_reason", None),
                last_verified_str,
                discovered_str,
                getattr(record, "review_status"),
                lifecycle,
                edu_levels_json,
                part_mode,
                cit_req,
                countries_json,
                part_cost,
                comp,
                min_age_val,
                max_age_val,
            ))
            return cursor.rowcount > 0
    except sqlite3.IntegrityError:
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()
        cursor.execute(
            "SELECT * FROM opportunities WHERE id = ? OR canonical_url = ?",
            (rec_id, getattr(record, "canonical_url", None)),
        )
        existing = cursor.fetchone()
        if not existing:
            return False

        existing_dict = dict(existing)

        def _norm_ws(val):
            if val is None:
                return None
            return " ".join(str(val).split())

        def _norm_json_list(val):
            lst = _load_json_list(val) if isinstance(val, str) else val
            if not lst:
                return []
            return sorted(str(x).strip() for x in lst if str(x).strip())

        comparisons = {
            "title": (_norm_ws(existing_dict.get("title")), _norm_ws(getattr(record, "title", None))),
            "raw_content": (_norm_ws(existing_dict.get("raw_content")), _norm_ws(getattr(record, "raw_content", None))),
            "deadline": (existing_dict.get("deadline"), deadline_str),
            "eligibility_evidence": (_norm_ws(existing_dict.get("eligibility_evidence")), _norm_ws(getattr(record, "eligibility_evidence", None))),
            "evidence_url": (existing_dict.get("evidence_url"), getattr(record, "evidence_url", None)),
            "education_levels": (_norm_json_list(existing_dict.get("education_levels")), _norm_json_list(edu_levels_json)),
            "participation_mode": (existing_dict.get("participation_mode") or "unknown", part_mode),
            "citizenship_requirement": (existing_dict.get("citizenship_requirement") or "unknown", cit_req),
            "eligible_countries": (_norm_json_list(existing_dict.get("eligible_countries")), _norm_json_list(countries_json)),
            "participation_cost": (existing_dict.get("participation_cost") or "unknown", part_cost),
            "compensation": (existing_dict.get("compensation") or "unknown", comp),
            "min_age": (existing_dict.get("min_age"), min_age_val),
            "max_age": (existing_dict.get("max_age"), max_age_val),
        }

        changed_fields = [col for col, (ex_v, in_v) in comparisons.items() if ex_v != in_v]

        existing_sig = existing_dict.get("review_signal") or ""
        if existing_sig.startswith("changes_detected: "):
            current_flagged = {
                f.strip()
                for f in existing_sig.replace("changes_detected: ", "").split(",")
                if f.strip()
            }
        else:
            current_flagged = set()

        if changed_fields:
            current_flagged.update(changed_fields)

        if current_flagged:
            final_sig = "changes_detected: " + ", ".join(sorted(current_flagged))
        else:
            final_sig = existing_sig if existing_sig else None

        now_str = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")

        with conn:
            conn.execute(
                "UPDATE opportunities SET last_observed_at = ?, review_signal = ? WHERE id = ?",
                (now_str, final_sig, existing_dict["id"]),
            )
        return False

def get_record(conn: sqlite3.Connection, record_id: str) -> Optional[Dict[str, Any]]:
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM opportunities WHERE id = ?", (record_id,))
    row = cursor.fetchone()
    return dict(row) if row else None

def list_records_by_status(conn: sqlite3.Connection, status: str) -> List[Dict[str, Any]]:
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM opportunities WHERE review_status = ? ORDER BY discovered_at DESC", (status,))
    return [dict(row) for row in cursor.fetchall()]

def update_review_status(
    conn: sqlite3.Connection,
    record_id: str,
    new_status: str,
    last_verified_at: Optional[str] = None,
    commit: bool = True,
) -> bool:
    if new_status not in REVIEW_STATUS_ALLOWED:
        raise ValueError(f"Invalid review_status: {new_status!r}")
    sql = "UPDATE opportunities SET review_status = ?"
    params = [new_status]
    if last_verified_at is not None:
        sql += ", last_verified_at = ?"
        params.append(last_verified_at)
    sql += " WHERE id = ?"
    params.append(record_id)
    if commit:
        with conn:
            cursor = conn.execute(sql, params)
            return cursor.rowcount > 0
    cursor = conn.execute(sql, params)
    return cursor.rowcount > 0


def record_audit_log(
    conn: sqlite3.Connection,
    admin_user: str,
    action: str,
    opportunity_id: str,
    previous_state: Optional[Dict[str, Any]],
    resulting_state: Optional[Dict[str, Any]],
    timestamp_utc: Optional[str] = None,
    commit: bool = True,
) -> int:
    ts = timestamp_utc or datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    prev_json = json.dumps(previous_state, sort_keys=True) if previous_state is not None else None
    res_json = json.dumps(resulting_state, sort_keys=True) if resulting_state is not None else None
    sql = """
        INSERT INTO audit_log (
            admin_user, action, opportunity_id, timestamp_utc, previous_state, resulting_state
        ) VALUES (?, ?, ?, ?, ?, ?);
    """
    params = (admin_user, action, opportunity_id, ts, prev_json, res_json)
    if commit:
        with conn:
            cursor = conn.execute(sql, params)
            return int(cursor.lastrowid)
    cursor = conn.execute(sql, params)
    return int(cursor.lastrowid)


def apply_review_decision(
    conn: sqlite3.Connection,
    record_id: str,
    decision: str,
    admin_user: str,
) -> bool:
    if decision not in REVIEW_DECISIONS_ALLOWED:
        raise ValueError(f"Invalid review decision: {decision!r}")
    if not admin_user or not str(admin_user).strip():
        raise ValueError("admin_user is required.")
    admin_clean = str(admin_user).strip()

    with conn:
        conn.execute("BEGIN IMMEDIATE")
        existing = get_record(conn, record_id)
        if existing is None:
            return False

        previous_state = {
            "review_status": existing["review_status"],
            "last_verified_at": existing["last_verified_at"],
            "review_signal": existing["review_signal"],
        }

        if decision in ("approved", "rejected"):
            ver = datetime.now(timezone.utc).strftime("%Y-%m-%d") if decision == "approved" else None
            update_review_status(conn, record_id, decision, ver, commit=False)
            conn.execute("UPDATE opportunities SET review_signal = NULL WHERE id = ?", (record_id,))
            resulting_state = {
                "review_status": decision,
                "last_verified_at": ver if ver is not None else existing["last_verified_at"],
                "review_signal": None,
            }
        else:
            conn.execute("UPDATE opportunities SET review_signal = NULL WHERE id = ?", (record_id,))
            resulting_state = {
                "review_status": existing["review_status"],
                "last_verified_at": existing["last_verified_at"],
                "review_signal": None,
            }

        record_audit_log(
            conn,
            admin_user=admin_clean,
            action=decision,
            opportunity_id=record_id,
            previous_state=previous_state,
            resulting_state=resulting_state,
            commit=False,
        )
        return True
