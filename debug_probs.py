import sys
import json
import argparse
import pandas as pd
import joblib
from pathlib import Path
from xgboost import XGBClassifier
from deepy.predictor_v3 import fetch_kit_markers

# Path to models (Container path)
MODEL_DIR = Path("/app/models/deepy_v3")

def load_node_model(node_name):
    # Find node path in tree
    with open(MODEL_DIR / "tree_structure.json") as f:
        tree = json.load(f)
    
    queue = [tree]
    node_data = None
    while queue:
        curr = queue.pop(0)
        if curr.get("name") == node_name:
            node_data = curr
            break
        for child in curr.get("children", {}).values():
            queue.append(child)
            
    if not node_data:
        print(f"Node {node_name} not found")
        sys.exit(1)
        
    model_path = node_data.get("model_path")
    le_path = node_data.get("le_path")
    
    print(f"Loading model from {model_path}")
    model = joblib.load(MODEL_DIR / model_path)
    
    le = joblib.load(MODEL_DIR / le_path)
    return model, le

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("node_name", nargs="?", default="J-PF5087")
    parser.add_argument("kit_number", nargs="?", default=None)
    args = parser.parse_args()
    
    node_name = args.node_name
    kit_number = args.kit_number
    
    print(f"Debugging Node: {node_name}")
    
    model, le = load_node_model(node_name)
    
    raw_markers = {}
    if kit_number:
        print(f"Fetching markers for Kit {kit_number}...")
        try:
            raw_markers = fetch_kit_markers(kit_number)
            print(f"Loaded {len(raw_markers)} markers for Kit {kit_number}")
        except Exception as e:
            print(f"Error fetching markers: {e}")
            return
    else:
        # Fallback to hardcoded B72080 (or empty/dummy)
        print("No kit_number provided. Using hardcoded B72080 for test.")
        raw_markers = {
            "CDY": "36-36", "DYS19": "15", "YCAII": "19-20", "DYS385": "13-16", 
            # ... (truncated for brevity, user can pass kit_number)
        }

    # Features expected by model
    # Matches data_curator.py logic
    # Note: feature names in model might be 'DYS464_min', 'DYS464_max' etc.
    
    input_data = {}
    
    # We need to handle multi-copy expansion exactly as trainer does
    # The keys in raw_markers are like "DYS464", value "15-15-16-16"
    
    for k, v in raw_markers.items():
        # Clean value
        v_str = str(v).strip()
        if not v_str:
            continue
            
        is_multi = "-" in v_str
        
        if is_multi:
            parts = [float(p) for p in v_str.split("-") if p.strip()]
            parts.sort()
            if not parts:
                continue
                
            input_data[f"{k}_min"] = min(parts)
            input_data[f"{k}_max"] = max(parts)
            input_data[f"{k}_count"] = float(len(parts))
            input_data[f"{k}_mean"] = sum(parts) / len(parts)
            
            # For palindromes/special markers, we might simply map specific indices if needed
            # But deepy metadata usually relies on min/max/count/mean
        else:
            try:
                val = float(v_str)
                input_data[k] = val
            except ValueError:
                pass
            
    feature_names = model.feature_names_in_
    print(f"Model expects {len(feature_names)} features")
    
    # Create DF
    df = pd.DataFrame([input_data])
    # Reindex with fillna(-1) to match missing sentinel
    df = df.reindex(columns=feature_names, fill_value=-1.0)
    
    probs = model.predict_proba(df)[0]
    
    print(f"\nPredictions for {node_name}:")
    # Sort by probability
    class_probs = list(zip(le.classes_, probs))
    class_probs.sort(key=lambda x: x[1], reverse=True)
    
    for cls, prob in class_probs:
        print(f"  {cls}: {prob:.4f}")

if __name__ == "__main__":
    main()
