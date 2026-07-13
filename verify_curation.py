import pandas as pd
import sys
import logging
# Add module path
sys.path.append('ystr_predictor')
from data_curator import resolve_haplogroups, extract_from_db

# Mock DB or just fetch 55520
import psycopg2
import psycopg2.extras

def fetch_55520():
    print("Fetching 55520 from DB...")
    conn = psycopg2.connect(host="localhost", dbname="ystr_matcher", user="postgres", password="secure_password")
    cur = conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
    cur.execute("SELECT id, kit_number, haplogroup FROM ystr_profiles WHERE kit_number = '55520'")
    row = cur.fetchone()
    conn.close()
    return row

def verify():
    row = fetch_55520()
    if not row:
        print("Kit 55520 not found in DB")
        return

    print(f"DB Row: {row}")
    
    # Resolve
    haplogroups = pd.Series([row['haplogroup']])
    resolved, res_log = resolve_haplogroups(haplogroups)
    
    print("\n--- Resolution Result ---")
    print(f"Resolved Label: {resolved[0]}")
    print(f"Log Entry:\n{res_log.iloc[0].to_dict()}")

if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    verify()
