"""Human review CLI for Opportunity Radar."""
import argparse
import sqlite3
import sys
from typing import Optional
from src.models import Opportunity
from src.store import (
    get_record,
    row_to_opportunity,
    init_db,
    list_records_by_status,
    update_review_status,
)

VALID_REVIEW_STATUSES = {"pending_review", "approved", "rejected"}

def _record_to_opportunity(record: dict) -> Opportunity:
    """Rebuild the validated model from fields stored in SQLite."""
    return Opportunity(
        id=record["id"],
        title=record["title"],
        source_url=record["source_url"],
        canonical_url=record["canonical_url"],
        raw_content=record["raw_content"],
        deadline=record.get("deadline"),
        eligibility_status=record["eligibility_status"],
        eligibility_evidence=record.get("eligibility_evidence"),
        evidence_url=record.get("evidence_url"),
        uncertainty_reason=record.get("uncertainty_reason"),
        last_verified_at=record.get("last_verified_at"),
        discovered_at=record.get("discovered_at"),
        review_status=record["review_status"],
        lifecycle_status=record.get("lifecycle_status", "unknown"),
        review_signal=record.get("review_signal"),
        last_observed_at=record.get("last_observed_at"),
    )

def list_pending(conn: sqlite3.Connection) -> int:
    records = list_records_by_status(conn, "pending_review")
    if not records:
        print("No opportunities are pending review.")
        return 0
    print(f"{len(records)} pending opportunity/opportunities:\n")
    for record in records:
        print(f"ID:          {record['id']}")
        if record.get("review_signal"):
            print(f"  [REVIEW SIGNAL] {record['review_signal']}")
        print(f"Title:       {record['title']}")
        print(f"Lifecycle:   {record.get('lifecycle_status', 'unknown')}")
        print(f"Deadline:    {record.get('deadline') or 'Unknown'}")
        print(f"Eligibility: {record['eligibility_status']}")
        print(f"Discovered:  {record.get('discovered_at') or 'Unknown'}")
        print("-" * 60)
    return 0

def format_field_value(key: str, value: object) -> str:
    import json
    if key in ("education_levels", "eligible_countries"):
        if value is None or value == "":
            return "Not specified"
        items = value
        if isinstance(value, str):
            try:
                parsed = json.loads(value)
                if isinstance(parsed, list):
                    items = parsed
                else:
                    items = [value]
            except Exception:
                items = [value]
        if isinstance(items, (list, tuple)):
            clean_items = [str(x).strip() for x in items if str(x).strip()]
            return ", ".join(clean_items) if clean_items else "Not specified"
        return str(value)

    if key in ("min_age", "max_age"):
        if value is None or value == "":
            return "Not specified"
        return str(value)

    if key in ("participation_mode", "citizenship_requirement", "participation_cost", "compensation"):
        if value is None or value == "":
            return "Not specified"
        val_str = str(value).strip()
        if val_str == "unknown":
            return "Unknown"
        return val_str.replace("_", " ").capitalize()

    if value in (None, ""):
        return "Not provided"
    return str(value)


def show_record(conn: sqlite3.Connection, record_id: str) -> int:
    from datetime import date
    from src.reviewer_support import build_review_summary

    record = get_record(conn, record_id)
    if record is None:
        print(f"Error: opportunity '{record_id}' was not found.", file=sys.stderr)
        return 1
    fields = (
        ("ID", "id"),
        ("Title", "title"),
        ("Review status", "review_status"),
        ("Eligibility status", "eligibility_status"),
        ("Education levels", "education_levels"),
        ("Participation mode", "participation_mode"),
        ("Citizenship req", "citizenship_requirement"),
        ("Eligible countries", "eligible_countries"),
        ("Participation cost", "participation_cost"),
        ("Compensation", "compensation"),
        ("Min age", "min_age"),
        ("Max age", "max_age"),
        ("Lifecycle status", "lifecycle_status"),
        ("Deadline", "deadline"),
        ("Canonical URL", "canonical_url"),
        ("Official source URL", "source_url"),
        ("Eligibility evidence", "eligibility_evidence"),
        ("Evidence URL", "evidence_url"),
        ("Uncertainty notes", "uncertainty_reason"),
        ("Last verified", "last_verified_at"),
        ("Discovered", "discovered_at"),
        ("Raw content", "raw_content"),
    )
    for label, key in fields:
        value = record.get(key)
        formatted = format_field_value(key, value)
        print(f"{label}:\n  {formatted}")

    # Decision Support Section
    opp = row_to_opportunity(record)
    summary = build_review_summary(opp, today=date.today())

    print("-" * 60)
    print("REVIEWER DECISION SUPPORT")
    print(f"Readiness: {summary.readiness}")
    if summary.blockers:
        print("Blockers:")
        for b in summary.blockers:
            print(f"  [X] {b.message}")
    if summary.warnings:
        print("Warnings:")
        for w in summary.warnings:
            print(f"  [!] {w.code}: {w.message}")
    if summary.information:
        print("Context:")
        for info in summary.information:
            print(f"  [i] {info.code}: {info.message}")
    print("Recommended Actions:")
    for i, act in enumerate(summary.recommended_actions, 1):
        print(f"  {i}. {act}")
    print("-" * 60)
    return 0

def change_status(
    conn: sqlite3.Connection,
    record_id: str,
    new_status: str,
    confirm: bool = False,
) -> int:
    if new_status not in {"approved", "rejected"}:
        print("Error: unsupported review action.", file=sys.stderr)
        return 2
    record = get_record(conn, record_id)
    if record is None:
        print(f"Error: opportunity '{record_id}' was not found.", file=sys.stderr)
        return 1
    if record["review_status"] != "pending_review":
        print(
            f"Error: only pending records can be reviewed; "
            f"current status is '{record['review_status']}'.",
            file=sys.stderr,
        )
        return 1
    from datetime import date
    today_iso = date.today().isoformat()

    if new_status == "approved":
        opportunity = _record_to_opportunity(record)
        opportunity.last_verified_at = today_iso
        errors = opportunity.validate_for_approval(require_verified_date=True)
        if errors:
            print("Approval blocked. Fix these validation errors first:")
            for error in errors:
                print(f" - {error}")
            print(
                "Note: passing validation checks does not independently "
                "verify the authenticity of source evidence."
            )
            return 1

    action = "APPROVE" if new_status == "approved" else "REJECT"
    print(f"{action}: {record['title']}")
    print(f"ID: {record_id}")
    if confirm:
        answer = input(f"Type {action} to confirm: ").strip()
        if answer != action:
            print("Cancelled. No changes made.")
            return 1

    if new_status == "approved":
        cur = conn.cursor()
        cur.execute("UPDATE opportunities SET review_status = ?, last_verified_at = ? WHERE id = ?", (new_status, today_iso, record_id))
        conn.commit()
    elif not update_review_status(conn, record_id, new_status):
        print("Error: database update failed.", file=sys.stderr)
        return 1
    print(f"Review status updated to '{new_status}'.")
    return 0

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Review and moderate Opportunity Radar records."
    )
    parser.add_argument(
        "--db",
        default="opportunities.db",
        help="SQLite database path (default: opportunities.db)",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)
    subparsers.add_parser("list", help="List pending opportunities")
    show_parser = subparsers.add_parser("show", help="Inspect a record")
    show_parser.add_argument("record_id")
    approve_parser = subparsers.add_parser("approve", help="Approve a record")
    approve_parser.add_argument("record_id")
    reject_parser = subparsers.add_parser("reject", help="Reject a record")
    reject_parser.add_argument("record_id")
    return parser

def main(argv: Optional[list[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    conn = init_db(args.db)
    try:
        if args.command == "list":
            return list_pending(conn)
        if args.command == "show":
            return show_record(conn, args.record_id)
        if args.command == "approve":
            return change_status(
                conn, args.record_id, "approved", confirm=True
            )
        if args.command == "reject":
            return change_status(
                conn, args.record_id, "rejected", confirm=True
            )
        parser.error("Unknown command.")
    finally:
        conn.close()
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
