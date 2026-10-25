import argparse
from pathlib import Path
from src.seed_data import get_seed_records
from src.store import init_db, insert_record

def main():
    parser = argparse.ArgumentParser(description="Seed audited records into a review database.")
    parser.add_argument(
        "--db",
        default="data/stage6d_review.db",
        help="Path to the review database",
    )
    args = parser.parse_args()
    db_path = Path(args.db)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    
    conn = init_db(str(db_path))
    inserted = 0
    skipped = 0
    try:
        records = get_seed_records()
        for record in records:
            record.review_status = "pending_review"
            if insert_record(conn, record):
                inserted += 1
            else:
                skipped += 1
        print(f"Inserted: {inserted}")
        print(f"Already present or skipped: {skipped}")
        print(f"Database: {db_path}")
    finally:
        conn.close()

if __name__ == "__main__":
    main()
