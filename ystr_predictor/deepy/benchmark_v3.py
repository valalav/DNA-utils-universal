
import argparse
import json
import logging
import sys
import random
import time
from pathlib import Path
import pandas as pd
import numpy as np

# Add parent directory to path to import deepy modules
sys.path.append(str(Path(__file__).parent.parent))
from deepy.predictor_v3 import TreePredictor, MISSING_SENTINEL

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
log = logging.getLogger("benchmark")

def parse_chain_col(val):
    if isinstance(val, str):
        try:
            return json.loads(val)
        except:
            return []
    return val if isinstance(val, (list, np.ndarray)) else []

def build_ancestry_map(tree_node, chain=[]):
    """
    Builds map: node_name -> list of ancestors (chain)
    """
    name = tree_node.get("name")
    my_chain = chain + [name]
    
    mapping = {name: set(my_chain)}
    
    for child in tree_node.get("children", {}).values():
        mapping.update(build_ancestry_map(child, my_chain))
        
    return mapping

def check_compatibility(pred_node, gt_node, ancestry_map):
    """
    Returns status: EXACT, UNDER, OVER, DIVERGED, UNKNOWN
    """
    if pred_node == gt_node:
        return "EXACT"
        
    pred_ancestors = ancestry_map.get(pred_node, set())
    gt_ancestors = ancestry_map.get(gt_node, set())
    
    if not pred_ancestors or not gt_ancestors:
        return "UNKNOWN"
        
    # Under-prediction: Pred is an ancestor of GT
    if pred_node in gt_ancestors:
        return "UNDER"
        
    # Over-prediction: GT is an ancestor of Pred (Valid Deep Prediction)
    if gt_node in pred_ancestors:
        return "OVER (VALID)"
        
    return "DIVERGED"

def benchmark(models_dir, data_path, n_samples=50):
    predictor = TreePredictor(Path(models_dir))
    
    # Build ancestry map from predictor's tree structure
    log.info("Building ancestry map from tree structure...")
    ancestry_map = build_ancestry_map(predictor.tree_structure)
    log.info(f" mapped {len(ancestry_map)} nodes.")

    log.info(f"Loading data from {data_path}...")
    df = pd.read_parquet(data_path)
    
    # Parse chains
    df['ancestry_chain'] = df['ancestry_chain'].apply(parse_chain_col)
    
    # Filter for markers > 25 (imputed markers are -1.0)
    # Count how many columns are NOT -1.0
    exclude_cols = {'ancestry_chain', 'haplogroup', 'kit_number', 'major_clade', 'id'}
    feature_cols = [c for c in df.columns if c not in exclude_cols]
    
    # Vectorized count
    df['_marker_count'] = (df[feature_cols] != MISSING_SENTINEL).sum(axis=1)
    df_filtered = df[df['_marker_count'] >= 25]
    log.info(f"Filtered {len(df)} -> {len(df_filtered)} samples with >= 25 markers.")
    
    # Stratified Sampling
    if 'major_clade' in df_filtered.columns:
        clades = df_filtered['major_clade'].unique()
        samples = []
        per_clade = max(2, n_samples // len(clades))
        for clade in clades:
            clade_df = df_filtered[df_filtered['major_clade'] == clade]
            if len(clade_df) > per_clade:
                 samples.append(clade_df.sample(per_clade))
            else:
                 samples.append(clade_df)
        test_df = pd.concat(samples).sample(frac=1).reset_index(drop=True)
    else:
        test_df = df_filtered.sample(n=min(n_samples, len(df_filtered)))
        
    log.info(f"Selected {len(test_df)} samples for benchmarking.")
    
    # Metrics
    results = []
    
    for idx, row in test_df.iterrows():
        markers = row.to_dict()
        markers = {k: float(v) for k,v in markers.items() if k in feature_cols and isinstance(v, (int, float)) and v != MISSING_SENTINEL}
        gt_label = row['haplogroup']
        marker_count = len(markers)
        
        # Greedy
        start = time.time()
        greedy_paths = predictor.predict_beam(markers, beam_width=1)
        greedy_time = (time.time() - start) * 1000
        
        greedy_pred = "N/A"
        if greedy_paths:
            last = greedy_paths[0][-1]
            greedy_pred = last.get("next") if last.get("status") in ["advanced", "auto-advance"] else last.get("node")
            
        greedy_status = check_compatibility(greedy_pred, gt_label, ancestry_map)
        
        # Beam=3
        start = time.time()
        beam_paths = predictor.predict_beam(markers, beam_width=3)
        beam_time = (time.time() - start) * 1000
        
        beam_pred = "N/A"
        beam_status = "DIVERGED"
        best_idx = -1
        
        # Check top 3
        compatible_statuses = ["EXACT", "UNDER", "OVER (VALID)"]
        
        for i, path in enumerate(beam_paths):
            last = path[-1]
            pred = last.get("next") if last.get("status") in ["advanced", "auto-advance"] else last.get("node")
            status = check_compatibility(pred, gt_label, ancestry_map)
            
            if status in compatible_statuses:
                beam_pred = pred
                beam_status = status
                best_idx = i
                break
        
        if beam_status == "DIVERGED" and beam_paths:
             # Default to top 1
            last = beam_paths[0][-1]
            beam_pred = last.get("next") if last.get("status") in ["advanced", "auto-advance"] else last.get("node")
        
        # Fix logic
        fix_msg = ""
        is_greedy_bad = greedy_status not in compatible_statuses
        is_beam_good = beam_status in compatible_statuses
        
        if is_greedy_bad and is_beam_good:
            fix_msg = "✅ BEAM FIXED"
        elif not is_greedy_bad and not is_beam_good:
            fix_msg = "❌ BEAM BROKE"
            
        print(f"[{idx+1}/{len(test_df)}] Markers:{marker_count} | GT: {gt_label} | Greedy: {greedy_pred} ({greedy_status}) | Beam: {beam_pred} ({beam_status} @ #{best_idx+1}) {fix_msg}")
        
        results.append({
            "gt": gt_label,
            "greedy_status": greedy_status,
            "beam_status": beam_status,
            "fixed": 1 if "FIXED" in fix_msg else 0,
            "broken": 1 if "BROKE" in fix_msg else 0,
            "time_diff": beam_time - greedy_time
        })

    # Summary
    df_res = pd.DataFrame(results)
    greedy_acc = len(df_res[df_res['greedy_status'].isin(["EXACT", "UNDER", "OVER (VALID)"])]) / len(df_res)
    beam_acc = len(df_res[df_res['beam_status'].isin(["EXACT", "UNDER", "OVER (VALID)"])]) / len(df_res)
    
    print("\n=== Benchmark Summary ===")
    print(f"Total Samples: {len(df_res)} (Min Markers: 25)")
    print(f"Greedy Accuracy: {greedy_acc:.2%}")
    print(f"Beam Accuracy:   {beam_acc:.2%}")
    print(f"Beam Fixes:      {df_res['fixed'].sum()}")
    print(f"Beam Breaks:     {df_res['broken'].sum()}")
    print(f"Avg Time Cost:   +{df_res['time_diff'].mean():.2f}ms")

if __name__ == "__main__":
    benchmark("models/deepy_v3", "curated_training_data_v3.parquet", n_samples=50)
