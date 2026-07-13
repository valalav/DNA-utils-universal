import sys
sys.path.append("ystr_predictor")
import pandas as pd
import numpy as np
import json
from data_curator import parse_marker_value, parse_multi_copy, aggregate_multi_copy, MISSING_SENTINEL, MULTI_COPY_MARKERS

# Load data
print("Loading data...")
try:
    df = pd.read_parquet("curated_training_data.parquet")
    print(f"Loaded DataFrame: {df.shape}")
    print(f"Columns: {df.columns.tolist()}")
    print("Sample ancestry_chain:")
    print(df['ancestry_chain'].head())
    print("Sample ancestry_chain type:", type(df['ancestry_chain'].iloc[0]))
except Exception as e:
    print(f"Error loading parquet: {e}")
    sys.exit(1)

# Define target kit markers (Parsed manually from previous step)
# {"CDY": "35-36", "DYS19": "13", "YCAII": "19-22", "DYS385": "13-18", "DYS388": "15", "DYS390": "23", "DYS391": "11", "DYS392": "11", "DYS393": "12", "DYS426": "11", "DYS437": "15", "DYS438": "9", "DYS439": "12", "DYS442": "12", "DYS447": "25", "DYS448": "20", "DYS449": "31", "DYS454": "11", "DYS455": "11", "DYS456": "15", "DYS458": "15", "DYS459": "9-9", "DYS460": "11", "DYS464": "12-13-15-15", "DYS570": "14", "DYS576": "18", "DYS607": "14", "DYS389i": "13", "DYS389ii": "29", "Y-GATA-H4": "11"}

target_markers = {
    "CDY_min": 35, "CDY_max": 36, 
    "DYS19": 13, 
    "YCAII_min": 19, "YCAII_max": 22, 
    "DYS385_min": 13, "DYS385_max": 18, 
    "DYS388": 15, "DYS390": 23, "DYS391": 11, "DYS392": 11, "DYS393": 12, 
    "DYS426": 11, "DYS437": 15, "DYS438": 9, "DYS439": 12, 
    "DYS442": 12, "DYS447": 25, "DYS448": 20, "DYS449": 31, 
    "DYS454": 11, "DYS455": 11, "DYS456": 15, "DYS458": 15, 
    "DYS459_min": 9, "DYS459_max": 9, 
    "DYS460": 11, 
    "DYS464_min": 12, "DYS464_max": 15, 
    "DYS570": 14, "DYS576": 18, "DYS607": 14, 
    "DYS389i": 13, "DYS389ii": 29, "Y-GATA-H4": 11
}

# Recursively get descendants of a node using 'ancestry_chain' column
def get_descendants(df, node_name):
    # ancestry_chain might be numpy array of objects (lists) or strings
    # Robust check
    sample = df['ancestry_chain'].iloc[0]
    if isinstance(sample, (list, np.ndarray)):
        # It's a list/array
        mask = df['ancestry_chain'].apply(lambda x: node_name in x)
    elif isinstance(sample, str):
        # It's a string representation
        mask = df['ancestry_chain'].str.contains(node_name, regex=False)
    else:
        print(f"Unknown type for ancestry_chain: {type(sample)}")
        return pd.DataFrame()
        
    return df[mask]

# Candidates: J-PF5160 vs J-PF5116
candidates = ["J-PF5160", "J-PF5116"]
results = {}

for cand in candidates:
    print(f"Analyzing {cand}...")
    sub_df = get_descendants(df, cand)
    print(f"  Found {len(sub_df)} samples")
    
    if len(sub_df) < 5:
        print("  Not enough samples")
        continue

    # Calculate Modal (Mode) for each target marker
    mismatches = 0
    dist = 0
    comparisons = 0
    
    print("  Marker Comparison:")
    for marker, value in target_markers.items():
        if marker not in sub_df.columns:
            continue
            
        # Get mode
        series = sub_df[marker]
        series = series[series != -1] # efficient dropna
        if len(series) == 0:
            continue
            
        mode_val = series.mode()
        if len(mode_val) > 0:
            modal = mode_val[0]
        else:
            modal = -1
            
        diff = abs(value - modal)
        dist += diff
        comparisons += 1
        
        if diff > 0:
            print(f"    Mismatch {marker}: Kit={value} vs Modal={modal} (Diff={diff})")
            
    print(f"  Total Distance: {dist}")
    print(f"  Comparisons: {comparisons}")
    avg_dist = dist / comparisons if comparisons > 0 else 999
    print(f"  Avg Distance: {avg_dist:.2f}")
    results[cand] = avg_dist

print("\n=== FINAL RESULTS ===")
if not results:
    print("No results found.")
    sys.exit(0)

for cand, dist in results.items():
    print(f"{cand}: Avg Dist = {dist:.2f}")

best = min(results, key=results.get)
print(f"Winner: {best}")
