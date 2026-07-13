#!/usr/bin/env python3
"""
DeepY V3: Recursive Hierarchical Predictor
==========================================
Traverses the trained tree of classifiers to predict haplogroup depth.
Includes strict confidence thresholding to prevent deep but wrong predictions.

Usage:
    python predictor_v3.py --models models/deepy_v3 --markers '{"DYS393":13, ...}'
    python predictor_v3.py --models models/deepy_v3 --kit 55520
"""

import argparse
import json
import logging
import sys
import time
from pathlib import Path
from typing import Dict, List, Optional, Tuple, Any

import joblib
import numpy as np
import pandas as pd

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%H:%M:%S",
)
log = logging.getLogger("deepy.predictor_v3")

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

CONFIDENCE_THRESHOLD = 0.50  # Low Node threshold (allow weak links if path is strong)
MIN_PATH_SCORE = 0.40        # Cumulative Path Score threshold (Stop if total prob < 40%)
ROOT_NODE_NAME = "ROOT"
MISSING_SENTINEL = -1.0

# ---------------------------------------------------------------------------
# Classes
# ---------------------------------------------------------------------------

class NodeModel:
    def __init__(self, name: str, model_path: str, le_path: str, base_dir: Path):
        self.name = name
        self.model = joblib.load(base_dir / model_path)
        self.le = joblib.load(base_dir / le_path)
        self.child_classes = list(self.le.classes_)

    def predict(self, X: pd.DataFrame) -> Tuple[str, float]:
        """Returns (predicted_class, confidence)"""
        # XGBoost predict_proba
        probs = self.model.predict_proba(X)[0]
        # Get max
        max_idx = np.argmax(probs)
        conf = probs[max_idx]
        label = self.le.inverse_transform([max_idx])[0]
        return label, float(conf)

class TreePredictor:
    def __init__(self, models_dir: Path):
        self.models_dir = models_dir
        self.tree_structure = self._load_tree()
        self.loaded_models: Dict[str, NodeModel] = {}

    def _load_tree(self) -> Dict:
        path = self.models_dir / "tree_structure.json"
        if not path.exists():
            raise FileNotFoundError(f"Tree structure not found at {path}")
        with open(path) as f:
            return json.load(f)

    def _get_model(self, node_data: Dict) -> Optional[NodeModel]:
        """Lazy load model for a node."""
        name = node_data.get("name", "Unknown")
        model_path = node_data.get("model_path")
        le_path = node_data.get("le_path")
        
        if not model_path or not le_path:
            return None
            
        if name not in self.loaded_models:
            try:
                self.loaded_models[name] = NodeModel(name, model_path, le_path, self.models_dir)
            except Exception as e:
                log.error(f"Failed to load model for node {name}: {e}")
                return None
        return self.loaded_models[name]

    def _find_first_model(self, node: Dict) -> Optional[NodeModel]:
        """BFS to find the first available model to get feature names."""
        queue = [node]
        while queue:
            curr = queue.pop(0)
            model = self._get_model(curr)
            if model:
                return model
            for child in curr.get("children", {}).values():
                queue.append(child)
        return None

    def predict_beam(self, markers: Dict[str, float], beam_width: int = 1) -> List[List[Dict[str, Any]]]:
        """
        Traverse tree using Beam Search.
        Returns sorted list of completed paths (best first).
        """
        # 1. Prepare Features
        root_data = self.tree_structure
        first_model = self._find_first_model(root_data)
        
        if not first_model:
            log.error("No models found in the entire tree! Cannot predict.")
            return []
            
        booster = first_model.model.get_booster()
        feature_names = booster.feature_names
        
        row = {}
        for f in feature_names:
            row[f] = markers.get(f, MISSING_SENTINEL)
        
        X = pd.DataFrame([row], columns=feature_names)
        
        # Candidate: (score, current_node_data, history_log)
        initial_candidate = {
            "score": 1.0,
            "node_data": self.tree_structure,
            "log": []
        }
        
        candidates = [initial_candidate]
        finished_paths = []
        
        max_depth = 50 # Safety break
        
        for depth in range(max_depth):
            if not candidates:
                break
                
            next_generation = []
            
            for cand in candidates:
                current_node_data = cand["node_data"]
                curr_name = current_node_data.get("name", "Unknown")
                current_log = cand["log"]
                current_score = cand["score"]
                
                # Check for stop conditions
                children = current_node_data.get("children", {})
                
                # Strategy: Determine next step(s)
                
                # 1. One-Way / Auto-Advance
                one_way = current_node_data.get("one_way_next")
                if one_way and one_way in children:
                    step = {
                        "node": curr_name,
                        "action": "auto-advance",
                        "next": one_way,
                        "confidence": 1.0,
                        "msg": "Training defined one-way path"
                    }
                    new_cand = {
                        "score": current_score,
                        "node_data": children[one_way],
                        "log": current_log + [step]
                    }
                    next_generation.append(new_cand)
                    continue
                    
                # 2. Model Prediction
                model = self._get_model(current_node_data)
                
                if model:
                    # Get probabilities
                    probs = model.model.predict_proba(X)[0]
                    # Map to labels
                    label_probs = []
                    for i, prob in enumerate(probs):
                        label = model.le.inverse_transform([i])[0]
                        label_probs.append((label, float(prob)))
                    
                    # Sort desc
                    label_probs.sort(key=lambda x: x[1], reverse=True)
                    
                    # Take top N branches
                    top_branches = label_probs[:beam_width]
                    
                    branches_added = 0
                    for pred_label, conf in top_branches:
                        if conf < 0.01: continue # Ignore impossible
                        
                        step = {
                            "node": curr_name,
                            "action": "predict",
                            "next": pred_label,
                            "confidence": round(conf, 4),
                        }
                        
                        if pred_label in children:
                            # CRITICAL: STOP if confidence is too low
                            if conf < CONFIDENCE_THRESHOLD:
                                msg = f"Uncertain prediction ({conf:.4f} < {CONFIDENCE_THRESHOLD}). Stopping traversal."
                                log.info(f"[{curr_name}] {msg}")
                                cand["log"].append({
                                    "node": curr_name,
                                    "action": "stop",
                                    "reason": msg,
                                    "suggested_next": pred_label,
                                    "confidence": round(conf, 4)
                                })
                                finished_paths.append(cand)
                                continue

                            # Calculate new cumulative score
                            new_score = current_score * conf
                            
                            # CRITICAL: Check Cumulative Score
                            if new_score < MIN_PATH_SCORE:
                                msg = f"Cumulative score too low ({new_score:.4f} < {MIN_PATH_SCORE}). Stopping."
                                log.info(f"[{curr_name}] -> {pred_label} : {msg}")
                                cand["log"].append({
                                    "node": curr_name,
                                    "action": "stop",
                                    "reason": msg,
                                    "suggested_next": pred_label,
                                    "confidence": round(conf, 4),
                                    "cumulative_score": round(new_score, 4)
                                })
                                finished_paths.append(cand)
                                continue

                            step["status"] = "advanced"
                            step["cumulative"] = round(new_score, 4)
                            
                            new_cand = {
                                "score": new_score,
                                "node_data": children[pred_label],
                                "log": current_log + [step]
                            }
                            next_generation.append(new_cand)
                            branches_added += 1
                        else:
                            pass
                            
                    if branches_added == 0 and not any(log_entry.get("action") == "stop" for log_entry in cand["log"][-1:]):
                         # If we didn't add any branches AND didn't explicitly stop due to low confidence above
                         cand["log"].append({
                            "node": curr_name,
                            "action": "stop",
                            "reason": "No valid high-confidence children found"
                        })
                         finished_paths.append(cand)
                    
                else:
                    # No model
                    if len(children) == 1:
                        # Structural auto-advance
                        only_child_name = next(iter(children))
                        step = {
                            "node": curr_name,
                            "action": "auto-advance",
                            "next": only_child_name,
                            "confidence": 1.0,
                            "msg": "Structural trivial split"
                        }
                        new_cand = {
                            "score": current_score,
                            "node_data": children[only_child_name],
                            "log": current_log + [step]
                        }
                        next_generation.append(new_cand)
                    else:
                        # Ambiguous stop
                        term_reason = f"No model and {len(children)} children"
                        cand["log"].append({
                            "node": curr_name,
                            "action": "stop",
                            "reason": term_reason
                        })
                        finished_paths.append(cand)

            # Global Beam Pruning
            next_generation.sort(key=lambda x: x["score"], reverse=True)
            candidates = next_generation[:beam_width]
            
        # Add remaining active candidates to finished
        for cand in candidates:
             finished_paths.append(cand)
             
        # Sort all finished
        finished_paths.sort(key=lambda x: x["score"], reverse=True)
        
        return [f["log"] for f in finished_paths]

    def predict_path(self, markers: Dict[str, float]) -> List[Dict[str, Any]]:
        # Greedy wrapper
        paths = self.predict_beam(markers, beam_width=1)
        return paths[0] if paths else []

# ---------------------------------------------------------------------------
# Database Helper
# ---------------------------------------------------------------------------

def fetch_kit_markers(kit_number: str) -> Dict[str, float]:
    import psycopg2
    import os
    
    conn = psycopg2.connect(
        host=os.getenv("DB_HOST", "localhost"),
        port=os.getenv("DB_PORT", "5432"),
        dbname=os.getenv("DB_NAME", "ystr_matcher"),
        user=os.getenv("DB_USER", "postgres"),
        password=os.getenv("DB_PASS", "secure_password"),
    )
    cur = conn.cursor()
    cur.execute("SELECT markers FROM ystr_profiles WHERE kit_number = %s", (kit_number,))
    row = cur.fetchone()
    conn.close()
    
    if not row:
        raise ValueError(f"Kit {kit_number} not found in database")
        
    markers_json = row[0]
    if isinstance(markers_json, str):
        markers_json = json.loads(markers_json)
        
    from data_curator import parse_marker_value, parse_multi_copy, aggregate_multi_copy, MISSING_SENTINEL, MULTI_COPY_MARKERS
    
    flattened = {}
    multi_copy_set = set(MULTI_COPY_MARKERS)
    
    for k, v in markers_json.items():
        upper_name = k.upper()
        
        is_multi = upper_name in multi_copy_set
        if not is_multi and isinstance(v, str) and "-" in v:
             parts = v.split("-")
             if len(parts) > 1 and all(p.strip().replace(".", "").isdigit() for p in parts if p.strip()):
                 is_multi = True
        
        if is_multi:
             values = parse_multi_copy(v)
             agg = aggregate_multi_copy(values)
             for sfx, val in agg.items():
                 flattened[f"{k}{sfx}"] = val
        else:
             parsed = parse_marker_value(v)
             if parsed is not None:
                 flattened[k] = parsed
                 
    return flattened

# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main():
    parser = argparse.ArgumentParser(description="DeepY V3 Predictor")
    parser.add_argument("--models", required=True, help="Path to models directory (containing tree_structure.json)")
    parser.add_argument("--markers", help="JSON string of markers")
    parser.add_argument("--kit", help="Kit number to fetch from DB")
    parser.add_argument("--beam", type=int, default=1, help="Beam width for search")
    args = parser.parse_args()
    
    # Load markers
    markers = {}
    if args.kit:
        try:
            log.info(f"Fetching markers for Kit {args.kit}...")
            markers = fetch_kit_markers(args.kit)
            log.info(f"Loaded {len(markers)} markers for Kit {args.kit}")
        except Exception as e:
            log.error(f"Error fetching kit: {e}")
            sys.exit(1)
    elif args.markers:
        markers = json.loads(args.markers)
    else:
        log.error("Must provide --markers or --kit")
        sys.exit(1)
        
    # Run
    start_t = time.time()
    log.info(f"Starting Recursive Prediction (Beam Width={args.beam})...")
    
    predictor = TreePredictor(Path(args.models))
    paths = predictor.predict_beam(markers, beam_width=args.beam)
    
    duration = time.time() - start_t
    
    print(f"\n=== Path #1 ===")
    best_path = paths[0]
    final_node = "Unknown"
    
    for step in best_path:
        action = step.get("action")
        node = step.get("node")
        
        if action == "stop":
            reason = step.get("reason", "Unknown")
            print(f"[{node}] Stopped: {reason}")
            final_node = node
        elif action == "auto-advance":
            next_node = step.get("next")
            print(f"[{node}] -> {next_node} (Auto - Single Child)")
            final_node = next_node
        elif action == "predict":
            next_node = step.get("next")
            conf = step.get("confidence")
            status = step.get("status", "unknown")
            if status == "advanced":
                print(f"[{node}] -> {next_node} (Conf: {conf}) [advanced]")
                final_node = next_node
            else:
                print(f"[{node}] -> {next_node} (Conf: {conf}) [pruned/stopped]")
    
    print(f"🏁 Endpoint: {final_node}")
    print(f"\n🏆 Final Prediction: {final_node}")

if __name__ == "__main__":
    main()
