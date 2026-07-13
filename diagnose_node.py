import argparse
import json
import joblib
import pandas as pd
import numpy as np
import sys
import os
import psycopg2
from pathlib import Path

def fetch_kit_markers(kit_number):
    conn = psycopg2.connect(
        host="localhost",
        port="5432",
        dbname="ystr_matcher",
        user="postgres",
        password=os.getenv("DB_PASS", "secure_password")
    )
    cur = conn.cursor()
    cur.execute("SELECT markers FROM ystr_profiles WHERE kit_number = %s", (kit_number,))
    row = cur.fetchone()
    conn.close()
    
    if not row:
        raise ValueError(f"Kit {kit_number} not found")
        
    markers_json = row[0]
    if isinstance(markers_json, str):
        markers_json = json.loads(markers_json)
        
    # Simplified flattening (assuming single copy for simplicity in debugging)
    flattened = {}
    for k, v in markers_json.items():
        if isinstance(v, list):
            # Take min for multi-copy as a quick heuristic if not parsing fully
            # ideally match data_curator logic but this is for quick debug
            try:
                flattened[k] = min(float(x) for x in v)
            except:
                pass
        else:
            try:
                flattened[k] = float(v)
            except:
                pass
    return flattened

def find_node(tree, target_name):
    queue = [tree]
    while queue:
        node = queue.pop(0)
        if node.get('name') == target_name:
            return node
        for child in node.get('children', {}).values():
            queue.append(child)
    return None

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("node_name")
    parser.add_argument("kit_number")
    args = parser.parse_args()
    
    base_dir = Path("ystr_predictor/models/deepy_v3")
    
    with open(base_dir / "tree_structure.json") as f:
        tree = json.load(f)
        
    node = find_node(tree, args.node_name)
    if not node:
        print(f"Node {args.node_name} not found")
        return
        
    print(f"Analyzing Node: {args.node_name}")
    print(f"Children: {list(node.get('children', {}).keys())}")
    
    model_path = base_dir / node['model_path']
    le_path = base_dir / node['le_path']
    
    print(f"Loading model: {model_path}")
    model = joblib.load(model_path)
    le = joblib.load(le_path)
    
    # Feature Importance
    booster = model.get_booster()
    importance = booster.get_score(importance_type='gain')
    sorted_importance = sorted(importance.items(), key=lambda x: x[1], reverse=True)
    
    print("\nTop 10 Important Features for Split:")
    top_features = []
    for k, v in sorted_importance[:10]:
        print(f"  {k}: {v:.2f}")
        top_features.append(k)
        
    # Kit Data
    print(f"\nFetching Kit {args.kit_number}...")
    kit_markers = fetch_kit_markers(args.kit_number)
    
    print("\nKit Values for Top Features:")
    missing_count = 0
    for feat in top_features:
        val = kit_markers.get(feat, "MISSING")
        if val == "MISSING":
            missing_count += 1
            print(f"  ❌ {feat}: {val}")
        else:
            print(f"  ✅ {feat}: {val}")
            
    print(f"\nMissing {missing_count}/10 top discriminatory markers.")
    
    # Prediction
    # Create DataFrame for prediction
    # model expects all features
    all_features = booster.feature_names
    row = {f: kit_markers.get(f, -1.0) for f in all_features}
    df = pd.DataFrame([row])
    
    probs = model.predict_proba(df)[0]
    
    print("\nModel Prediction Probabilities:")
    label_probs = []
    for i, prob in enumerate(probs):
        label = le.inverse_transform([i])[0]
        label_probs.append((label, prob))
        
    label_probs.sort(key=lambda x: x[1], reverse=True)
    
    for label, prob in label_probs:
        print(f"  {label}: {prob:.4f}")

if __name__ == "__main__":
    main()
