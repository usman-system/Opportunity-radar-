import argparse
import os
import sys
import urllib.request
import urllib.error
from typing import Sequence
import sqlite3

from src.discovery import RawCandidate, DiscoveryError, utc_now_iso
from src.source_registry import REGISTRY, ADAPTER_MAP
from src.normalization import normalize_candidate, ingest_candidates, NormalizationError
from src.store import init_db

MAX_RESPONSE_BYTES = 5 * 1024 * 1024  # 5 MB safety limit

def fetch_source_payload(url: str, timeout_seconds: int) -> str:
    """Fetch registered source URL with timeout, header, and size limit."""
    req = urllib.request.Request(
        url,
        headers={"User-Agent": "OpportunityRadar/1.0 (+https://github.com/opportunity-radar)"},
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout_seconds) as response:
            data = response.read(MAX_RESPONSE_BYTES + 1)
            if len(data) > MAX_RESPONSE_BYTES:
                raise DiscoveryError(f"Response size exceeded safety limit of {MAX_RESPONSE_BYTES} bytes.")
            return data.decode("utf-8", errors="replace")
    except urllib.error.URLError as e:
        raise DiscoveryError(f"Network error fetching {url}: {e.reason}") from e
    except Exception as e:
        raise DiscoveryError(f"Fetch failure for {url}: {e}") from e

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="discover",
        description="Controlled discovery pipeline for Opportunity Radar.",
    )
    default_db = os.environ.get("OPPORTUNITY_RADAR_DB", "opportunities.db")
    parser.add_argument("--db", default=default_db, help="Path to SQLite database.")
    parser.add_argument("--source", action="append", dest="sources", help="Specific registered source ID to run (repeatable).")
    parser.add_argument("--list-sources", action="store_true", help="List registered sources and exit.")
    parser.add_argument("--dry-run", action="store_true", help="Preview discovery without database writes.")
    parser.add_argument("--timeout", type=int, default=None, help="Override default timeout in seconds.")
    parser.add_argument("--max-candidates", type=int, default=None, help="Cap candidates processed across the run.")
    return parser

def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    try:
        args = parser.parse_args(argv)
    except SystemExit as e:
        return 2 if e.code != 0 else 0

    if args.timeout is not None and args.timeout <= 0:
        print("Error: --timeout must be a positive integer.", file=sys.stderr)
        return 2

    if args.max_candidates is not None and args.max_candidates <= 0:
        print("Error: --max-candidates must be a positive integer.", file=sys.stderr)
        return 2

    # 1. Handle --list-sources (no network, no DB)
    if args.list_sources:
        print("Registered Sources:")
        for s_id, s_def in REGISTRY.items():
            status = "enabled" if s_def.enabled else "disabled"
            print(f"  - {s_id}: {s_def.name} [{s_def.access_method}] ({status}) -> {s_def.source_url}")
        return 0

    # 2. Select Sources
    selected_sources = []
    if args.sources:
        for s_id in args.sources:
            if s_id not in REGISTRY:
                print(f"Error: Unknown source '{s_id}'.", file=sys.stderr)
                return 2
            s_def = REGISTRY[s_id]
            if not s_def.enabled:
                print(f"Notice: Source '{s_id}' is disabled in registry.", file=sys.stderr)
            else:
                selected_sources.append(s_def)
    else:
        selected_sources = [s for s in REGISTRY.values() if s.enabled]

    if not selected_sources:
        print("No eligible sources selected to run.")
        return 0

    sources_succeeded = 0
    sources_failed = 0
    fetch_failures = 0
    parse_failures = 0
    zero_candidates = 0
    sources_with_candidates = 0
    all_raw_candidates: list[RawCandidate] = []
    discovery_time = utc_now_iso()

    # 3. Fetch and Parse
    for source in selected_sources:
        timeout = args.timeout if args.timeout is not None else source.timeout_seconds
        adapter_fn = ADAPTER_MAP.get(source.source_id)
        if not adapter_fn:
            print(f"Error: No adapter mapped for {source.source_id}.", file=sys.stderr)
            sources_failed += 1
            continue

        try:
            payload = fetch_source_payload(source.source_url, timeout)
        except Exception as e:
            print(f"Source failure [{source.source_id}]: FETCH_FAILED - {e}", file=sys.stderr)
            fetch_failures += 1
            sources_failed += 1
            continue

        try:
            parsed = adapter_fn(payload, source, discovered_at=discovery_time)
        except Exception as e:
            print(f"Source failure [{source.source_id}]: PARSE_FAILED - {e}", file=sys.stderr)
            parse_failures += 1
            sources_failed += 1
            continue

        if not parsed:
            print(f"Warning: Source '{source.source_id}' returned ZERO_CANDIDATES.", file=sys.stderr)
            zero_candidates += 1
            sources_succeeded += 1
        else:
            print(f"Source '{source.source_id}': CANDIDATES_FOUND ({len(parsed)})")
            sources_with_candidates += 1
            sources_succeeded += 1
            all_raw_candidates.extend(parsed)

    total_discovered = len(all_raw_candidates)
    
    # 4. Apply --max-candidates across all candidates
    candidates_to_process = all_raw_candidates
    truncated = False
    if args.max_candidates is not None and len(candidates_to_process) > args.max_candidates:
        candidates_to_process = candidates_to_process[:args.max_candidates]
        truncated = True

    total_processed = len(candidates_to_process)

    inserted = 0
    duplicates = 0
    rejected = 0
    errors = 0

    # 5. Process Candidates (Dry-run or Live Ingestion)
    if args.dry_run:
        db_exists = os.path.exists(args.db)
        existing_urls = set()
        if db_exists:
            try:
                conn = sqlite3.connect(args.db)
                cur = conn.cursor()
                cur.execute("SELECT canonical_url FROM opportunities")
                existing_urls = {row[0] for row in cur.fetchall()}
                conn.close()
            except Exception:
                existing_urls = set()

        seen_in_batch = set()
        for cand in candidates_to_process:
            try:
                opp = normalize_candidate(cand)
            except NormalizationError:
                rejected += 1
                continue
            except Exception:
                rejected += 1
                continue

            if opp.canonical_url in existing_urls or opp.canonical_url in seen_in_batch:
                duplicates += 1
            else:
                inserted += 1
                seen_in_batch.add(opp.canonical_url)
    else:
        # Live Database Ingestion
        try:
            conn = init_db(args.db)
            results = ingest_candidates(conn, candidates_to_process)
            conn.close()
            for r in results:
                if r.outcome == "inserted":
                    inserted += 1
                elif r.outcome == "duplicate":
                    duplicates += 1
                elif r.outcome == "rejected":
                    rejected += 1
                elif r.outcome == "error":
                    errors += 1
        except Exception as e:
            print(f"Database error: {e}", file=sys.stderr)
            return 1

    # Print Summary
    print("\nOpportunity Radar · Discovery Summary")
    print(f"Sources selected: {len(selected_sources)}")
    print(f"Sources succeeded: {sources_succeeded}")
    print(f"Sources failed: {sources_failed}")
    print(f"Discovery outcomes:")
    print(f"  Fetch failures: {fetch_failures}")
    print(f"  Parse failures: {parse_failures}")
    print(f"  Zero-candidate sources: {zero_candidates}")
    print(f"  Sources with candidates: {sources_with_candidates}")
    print(f"Candidates discovered: {total_discovered}")
    print(f"Candidates processed: {total_processed}" + (" (capped)" if truncated else ""))
    print(f"Inserted: {inserted}" if not args.dry_run else f"Would insert: {inserted}")
    print(f"Duplicates: {duplicates}")
    print(f"Rejected: {rejected}")
    print(f"Errors: {errors}")
    print("Review status for new records: pending_review")
    print(f"Database writes: {'disabled (dry-run)' if args.dry_run else 'enabled'}")

    if sources_failed > 0:
        return 3
    if errors > 0:
        return 1
    return 0

if __name__ == "__main__":
    sys.exit(main())
