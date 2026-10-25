import argparse
import sys
from datetime import date
from typing import Optional, List
from src.store import init_db
from src.models import Opportunity
from src.monitoring import FreshnessPolicy, evaluate_opportunity

def parse_args(argv: Optional[List[str]] = None):
    parser = argparse.ArgumentParser(description="Opportunity Radar · Quality and Freshness Monitor")
    parser.add_argument("--db", default="opportunities.db", help="Path to SQLite database")
    parser.add_argument("--status", choices=["all", "stale", "inconsistent"], default="all", help="Filter findings")
    parser.add_argument("--open-threshold", type=int, default=7, help="Days before open record is stale")
    parser.add_argument("--upcoming-threshold", type=int, default=14, help="Days before upcoming record is stale")
    parser.add_argument("--rolling-threshold", type=int, default=30, help="Days before rolling record is stale")
    return parser.parse_args(argv)

def _row_to_opp(row: dict) -> Opportunity:
    return Opportunity(
        id=row["id"],
        title=row["title"],
        canonical_url=row["canonical_url"],
        source_url=row["source_url"],
        raw_content=row["raw_content"],
        discovered_at=row["discovered_at"],
        deadline=row["deadline"],
        lifecycle_status=row["lifecycle_status"],
        eligibility_status=row["eligibility_status"],
        eligibility_evidence=row["eligibility_evidence"],
        evidence_url=row["evidence_url"],
        uncertainty_reason=row["uncertainty_reason"],
        review_status=row["review_status"],
        last_verified_at=row["last_verified_at"],
    )

def main(argv: Optional[List[str]] = None) -> int:
    args = parse_args(argv)
    policy = FreshnessPolicy(
        open_threshold_days=args.open_threshold,
        upcoming_threshold_days=args.upcoming_threshold,
        rolling_threshold_days=args.rolling_threshold,
    )
    today = date.today()

    try:
        conn = init_db(args.db)
        conn.row_factory = lambda cursor, row: {
            col[0]: row[idx] for idx, col in enumerate(cursor.description)
        }
        cur = conn.cursor()
        cur.execute("SELECT * FROM opportunities WHERE review_status = 'approved' ORDER BY id")
        rows = cur.fetchall()
        conn.close()
    except Exception as e:
        print(f"Database error: {e}", file=sys.stderr)
        return 1

    total_inspected = len(rows)
    fresh_count = 0
    stale_count = 0
    inconsistent_count = 0
    report_items = []

    for row in rows:
        opp = _row_to_opp(row)
        findings = evaluate_opportunity(opp, today, policy)

        is_stale = any(f.code in ("stale_verification", "missing_verification_date") for f in findings)
        is_inconsistent = any(f.code in ("expired_deadline", "invalid_date") for f in findings)

        if is_stale:
            stale_count += 1
        if is_inconsistent:
            inconsistent_count += 1
        if not is_stale and not is_inconsistent and not any(f.severity == "warning" for f in findings):
            fresh_count += 1

        # Apply filter
        matched_findings = findings
        if args.status == "stale":
            matched_findings = [f for f in findings if f.code in ("stale_verification", "missing_verification_date")]
        elif args.status == "inconsistent":
            matched_findings = [f for f in findings if f.code in ("expired_deadline", "invalid_date")]

        if matched_findings:
            report_items.append((opp, matched_findings))

    # Print summary
    print(f"Opportunity Radar · Freshness & Lifecycle Monitor ({today.isoformat()})")
    print("=" * 60)
    print(f"Total Approved Inspected: {total_inspected}")
    print(f"Fresh: {fresh_count} | Stale: {stale_count} | Inconsistent: {inconsistent_count}")
    print("-" * 60)

    for opp, findings in report_items:
        print(f"[{opp.id}] {opp.title} ({opp.lifecycle_status})")
        for f in findings:
            print(f"  - [{f.severity.upper()}] {f.code}: {f.message}")
            print(f"    Action: {f.recommended_action}")
        print()

    return 0

if __name__ == "__main__":
    raise SystemExit(main())
