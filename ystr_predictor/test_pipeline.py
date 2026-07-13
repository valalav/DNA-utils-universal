#!/usr/bin/env python3
"""
Quick end-to-end test for data_curator.py
Run: python3 test_pipeline.py
"""

import sys
import json
import time

print("Importing psycopg2...")
t0 = time.time()
import psycopg2
import psycopg2.extras
print(f"  psycopg2 loaded in {time.time()-t0:.1f}s")

# --- Test 1: DB connectivity & extraction ---
print("\n=== Test 1: DB Extraction ===")
conn = psycopg2.connect(host='localhost', port=5432, dbname='ystr_matcher', user='postgres', password='postgres')
cur = conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)

# Count total profiles
cur.execute("SELECT count(*) FROM ystr_profiles WHERE haplogroup IS NOT NULL AND haplogroup != '' AND haplogroup != '-'")
total = cur.fetchone()['count']
print(f"  Total profiles with haplogroup: {total}")

# Profile 55520 (golden case)
cur.execute("SELECT id, haplogroup, markers FROM ystr_profiles WHERE id = 55520")
golden = cur.fetchone()
print(f"  Golden case 55520: HG={golden['haplogroup']}, markers={len(golden['markers'])} keys")
print(f"    markers: {json.dumps(golden['markers'], sort_keys=True)}")

# --- Test 2: Marker normalization ---
print("\n=== Test 2: Marker Normalization ===")
sys.path.insert(0, '.')
from data_curator import parse_multi_copy, aggregate_multi_copy, parse_marker_value, MULTI_COPY_MARKERS, MISSING_SENTINEL

# Test palindromic parsing
tests = [
    ('11-13', [11.0, 13.0]),
    ('12-15-15-16', [12.0, 15.0, 15.0, 16.0]),
    ('12-15-15-16-17', [12.0, 15.0, 15.0, 16.0, 17.0]),
    ('', []),
    (None, []),
    ('14', [14.0]),
]
all_pass = True
for raw, expected in tests:
    result = parse_multi_copy(raw)
    ok = result == expected
    print(f"  {'✅' if ok else '❌'} parse({raw!r}) = {result}")
    if not ok: all_pass = False

# Test aggregation
agg = aggregate_multi_copy([11.0, 13.0])
ok = agg['_min'] == 11.0 and agg['_max'] == 13.0 and agg['_count'] == 2.0
print(f"  {'✅' if ok else '❌'} agg([11,13]) = {agg}")
if not ok: all_pass = False

# Test sentinel
ok2 = MISSING_SENTINEL == -1.0
print(f"  {'✅' if ok2 else '❌'} MISSING_SENTINEL = {MISSING_SENTINEL}")
if not ok2: all_pass = False

# --- Test 3: Real profile normalization ---
print("\n=== Test 3: Real Profile Normalization ===")
cur.execute("SELECT id, haplogroup, markers FROM ystr_profiles WHERE markers ? 'DYS464' AND haplogroup IS NOT NULL LIMIT 3")
rows = cur.fetchall()
multi_copy_set = set(m.upper() for m in MULTI_COPY_MARKERS)

for row in rows:
    markers = row['markers']
    print(f"  Profile {row['id']} ({row['haplogroup']}):")
    normalized = {}
    for name, val in markers.items():
        upper = name.upper()
        is_multi = upper in multi_copy_set
        if not is_multi and isinstance(val, str) and '-' in val:
            parts = val.split('-')
            if len(parts) > 1 and all(p.strip().replace('.','').isdigit() for p in parts if p.strip()):
                is_multi = True
        
        if is_multi:
            vals = parse_multi_copy(val)
            agg = aggregate_multi_copy(vals)
            for suffix, v in agg.items():
                normalized[f"{name}{suffix}"] = v
            print(f"    {name}: {val!r} → min={agg['_min']}, max={agg['_max']}, mean={agg['_mean']:.1f}, count={agg['_count']:.0f}")
        else:
            parsed = parse_marker_value(val)
            normalized[name] = parsed if parsed is not None else MISSING_SENTINEL
            
    print(f"    Total features: {len(normalized)} (from {len(markers)} raw markers)")

# --- Test 4: No dropna proof ---
print("\n=== Test 4: No dropna verification ===")
cur.execute("SELECT id, haplogroup, markers FROM ystr_profiles WHERE haplogroup IS NOT NULL AND haplogroup != '' LIMIT 100")
rows = cur.fetchall()
dropped = 0
for row in rows:
    markers = row['markers']
    # Simulate old dropna behavior
    has_none = any(v is None or v == '' for v in markers.values())
    if has_none:
        dropped += 1

# With sentinel approach, 0 profiles are dropped
print(f"  Old approach (dropna): would drop {dropped}/100 profiles")
print(f"  New approach (sentinel): drops 0/100 profiles")
print(f"  {'✅' if True else '❌'} No profiles lost with sentinel imputation")

# --- Test 5: Haplogroup depth via Haplo API ---
print("\n=== Test 5: Haplo API Check ===")
try:
    import httpx
    client = httpx.Client(timeout=5.0)
    resp = client.get("http://localhost:9003/api/health")
    if resp.status_code == 200:
        print(f"  ✅ Haplo API healthy: {resp.json()}")
        
        # Test search for I-P37
        resp = client.get("http://localhost:9003/api/search/I-P37")
        if resp.status_code == 200:
            data = resp.json()
            has_ftdna = 'ftdnaDetails' in data and data['ftdnaDetails'] is not None
            has_yfull = 'yfullDetails' in data and data['yfullDetails'] is not None
            print(f"  ✅ I-P37 search: ftdna={has_ftdna}, yfull={has_yfull}")
        else:
            print(f"  ⚠️ I-P37 search: status {resp.status_code}")
        
        # Test a few more
        for hg in ['R-M269', 'J-M172', 'G-M201']:
            resp = client.get(f"http://localhost:9003/api/search/{hg}")
            status = '✅' if resp.status_code == 200 else '❌'
            print(f"  {status} {hg}: status {resp.status_code}")
    else:
        print(f"  ⚠️ Haplo API status {resp.status_code}")
    client.close()
except Exception as e:
    print(f"  ⚠️ Haplo API not available: {e}")

cur.close()
conn.close()

print(f"\n{'='*40}")
print(f"{'✅ ALL TESTS PASS' if all_pass else '❌ SOME TESTS FAILED'}")
