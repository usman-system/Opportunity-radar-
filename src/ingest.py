import sys
from src.store import init_db, insert_record, list_records_by_status
from src.seed_data import get_seed_records

def run_ingestion(db_path: str = "opportunities.db"):
    conn = init_db(db_path)
    seeds = get_seed_records()
    
    inserted_count = 0
    duplicate_count = 0
    
    for s in seeds:
        if insert_record(conn, s):
            inserted_count += 1
        else:
            duplicate_count += 1
            
    print(f"Ingestion complete: {inserted_count} new opportunities inserted, {duplicate_count} duplicates skipped.")
    
    pending = list_records_by_status(conn, "pending_review")
    print(f"Current pending review count: {len(pending)}")
    conn.close()

if __name__ == "__main__":
    db_file = sys.argv[1] if len(sys.argv) > 1 else "opportunities.db"
    run_ingestion(db_file)
