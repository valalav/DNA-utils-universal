
#!/usr/bin/env python3
"""
DeepY V4: CatBoost Recursive Hierarchical Predictor
===================================================
Traverses the trained CatBoost tree to predict haplogroup depth.
Key V4 Features:
- Native NaN support (no -1.0 sentinel).
- CatBoost model loading.
- Beam Search for ambiguous paths.

Usage:
    python predictor_v4.py --models models/deepy_v4 --markers '{"DYS393":13, ...}'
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
from catboost import CatBoostClassifier

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%H:%M:%S",
)
log = logging.getLogger("deepy.predictor_v4")

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

CONFIDENCE_THRESHOLD = 0.01  # Very permissive: advance unless near-zero confidence
MIN_PATH_SCORE = 0.0001      # Cumulative floor: allow deep chains with multiplicative decay
MIN_SAMPLES_FOR_TRUST = 3    # Min samples per class to trust CatBoost over Modal Scout
ROOT_NODE_NAME = "ROOT"
MISSING_SENTINEL = -1.0 # Only used in input parsing, replaced with NaN for model
MAX_MODAL_DIST = 10     # Max distance to consider a modal match relevant

def calculate_distance(m1: Dict[str, float], m2: Dict[str, float]) -> int:
    """Hamming distance for intersecting markers."""
    dist = 0
    common = 0
    for k, v1 in m1.items():
        if k in m2:
            v2 = m2[k]
            if v1 != MISSING_SENTINEL and v2 != MISSING_SENTINEL:
                dist += abs(v1 - v2)
                common += 1
    if common < 5: return 999
    return dist

# ---------------------------------------------------------------------------
# Classes
# ---------------------------------------------------------------------------

class NodeModel:
    def __init__(self, name: str, model_path: str, le_path: str, base_dir: Path):
        self.name = name
        
        # Load Model (Joblib or CatBoost Binary)
        full_path = base_dir / model_path
        if str(model_path).endswith(".joblib"):
             self.model = joblib.load(full_path)
        else:
             self.model = CatBoostClassifier()
             self.model.load_model(str(full_path))
        
        # Load LabelEncoder
        self.le = joblib.load(base_dir / le_path)
        self.child_classes = list(self.le.classes_)

    def predict(self, X: pd.DataFrame) -> List[Tuple[str, float]]:
        """Returns list of (label, probability) sorted DESC."""
        # CatBoost predict_proba
        probs = self.model.predict_proba(X)[0]
        
        results = []
        for i, prob in enumerate(probs):
            label = self.le.inverse_transform([i])[0]
            results.append((label, float(prob)))
            
        results.sort(key=lambda x: x[1], reverse=True)
        return results
        return results

class ModalScout:
    def __init__(self, modals_path: Path):
        self.modals = {}
        if modals_path.exists():
            try:
                with open(modals_path) as f:
                    self.modals = json.load(f)
                log.info(f"Loaded {len(self.modals)} phylogenetic modals.")
            except Exception as e:
                log.error(f"Failed to load modals: {e}")
                
    def find_top_candidates(self, markers: Dict[str, float], top_n: int = 5) -> List[Tuple[str, int]]:
        """Returns sorted list of (haplogroup, distance)."""
        scores = []
        for hg, modal in self.modals.items():
            dist = calculate_distance(markers, modal)
            scores.append((hg, dist))
        
        scores.sort(key=lambda x: x[1])
        return scores[:top_n]
    
    def arbitrate(self, markers: Dict[str, float], children_names: List[str]) -> Optional[Tuple[str, Dict[str, float]]]:
        """Compare modal distances for sibling branches.
        Returns (best_child, {child: distance}) or None if no modals available."""
        distances = {}
        for name in children_names:
            if name in self.modals:
                distances[name] = calculate_distance(markers, self.modals[name])
        
        if not distances:
            return None  # No modals for any child
        
        best = min(distances, key=distances.get)
        return best, distances

class TreePredictor:
    def __init__(self, models_dir: Path):
        self.models_dir = models_dir
        self.tree_structure = self._load_tree()
        self.loaded_models: Dict[str, NodeModel] = {}
        
        
        # Load Modals (Stage 0: Modal Scout)
        self.modal_scout = ModalScout(models_dir / "modals.json")
        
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

    def _find_node(self, name: str, node: Dict = None) -> Optional[Dict]:
        """Recursively find a node by name in the tree structure."""
        if node is None:
            node = self.tree_structure
        if node.get("name") == name:
            return node
        for child in node.get("children", {}).values():
            result = self._find_node(name, child)
            if result:
                return result
        return None

    def _path_to_node(self, target: str, node: Dict = None, path: List[str] = None) -> Optional[List[str]]:
        """Find the path from root to the target node."""
        if node is None:
            node = self.tree_structure
        if path is None:
            path = []
        current_name = node.get("name", "Unknown")
        current_path = path + [current_name]
        if current_name == target:
            return current_path
        for child in node.get("children", {}).values():
            result = self._path_to_node(target, child, current_path)
            if result:
                return result
        return None

    def predict_beam(self, markers: Dict[str, float], beam_width: int = 1, start_node: str = None) -> List[List[Dict[str, Any]]]:
        """
        Traverse tree using Beam Search.
        Returns sorted list of completed paths (best first).
        If start_node is given, traversal begins from that node with
        a fixed path prefix (known SNP constraint).
        """
        # 1. Prepare Features
        root_data = self.tree_structure
        first_model = self._find_first_model(root_data)
        
        if not first_model:
            log.error("No models found in the entire tree! Cannot predict.")
            return []
        
        # Store raw markers for Modal Arbitration
        self.raw_markers = markers
            
        # Stage 0: Modal Scout (Log hint)
        top_modals = self.modal_scout.find_top_candidates(markers, top_n=3)
        if top_modals:
             log.info(f"Modal Scout Suggestions (Stage 0): {top_modals}")

        feature_names = first_model.model.feature_names_
        
        row = {}
        for f in feature_names:
            val = markers.get(f)
            if val is not None and val != MISSING_SENTINEL:
                row[f] = val
            else:
                row[f] = np.nan # Native NaN for CatBoost
        
        X = pd.DataFrame([row], columns=feature_names)
        
        # Handle start_node: build fixed prefix path
        prefix_log = []
        start_data = self.tree_structure
        if start_node:
            target_node = self._find_node(start_node)
            if target_node:
                path_names = self._path_to_node(start_node)
                if path_names and len(path_names) > 1:
                    for i in range(len(path_names) - 1):
                        prefix_log.append({
                            "node": path_names[i],
                            "action": "snp_constraint",
                            "next": path_names[i + 1],
                            "confidence": 1.0,
                            "msg": f"Known SNP: forced path to {start_node}"
                        })
                start_data = target_node
                log.info(f"Starting prediction from SNP constraint: {start_node}")
            else:
                log.warning(f"start_node '{start_node}' not found in tree, starting from Root")
        
        # Candidate: (score, current_node_data, history_log)
        initial_candidate = {
            "score": 1.0,
            "node_data": start_data,
            "log": prefix_log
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
                    # Get probabilities (sorted)
                    label_probs = model.predict(X)
                    
                    # Take top N branches
                    top_branches = label_probs[:beam_width]
                    
                    # --- Modal Arbitration ---
                    # Check if this node has low sample counts
                    samples_per_class = current_node_data.get('samples_per_class', {})
                    min_class_samples = min(samples_per_class.values()) if samples_per_class else 999
                    
                    branches_added = 0
                    for pred_label, conf in top_branches:
                        if conf < 0.01: continue 
                        
                        actual_label = pred_label  # Default: trust CatBoost
                        arbitration_info = None
                        
                        # Modal Arbitration triggers when CatBoost may be unreliable.
                        # Two scenarios:
                        # 1) CatBoost picked a class with <3 training samples → directly unreliable
                        # 2) ANY sibling has <3 samples → the model may not have learned the
                        #    rare class's pattern AND it wrongly attributes input to the majority.
                        #    In this case, modal distance is the tiebreaker.
                        picked_class_samples = samples_per_class.get(pred_label, 999)
                        if self.modal_scout.modals:
                            modal_result = self.modal_scout.arbitrate(self.raw_markers, list(children.keys()))
                            if modal_result:
                                modal_pick, modal_distances = modal_result
                                if modal_pick != pred_label and modal_pick in children:
                                    modal_dist = modal_distances.get(modal_pick, 999)
                                    catboost_dist = modal_distances.get(pred_label, 999)
                                    modal_pick_samples = samples_per_class.get(modal_pick, 999)
                                    
                                    # Graduated override strength:
                                    # 1) CatBoost picked a WEAK class → override if modal is closer
                                    # 2) Modal points to a RARE class that CatBoost missed →
                                    #    the model likely can't distinguish the rare pattern,
                                    #    override if modal is closer at all
                                    # 3) Both CatBoost pick and modal pick are well-sampled →
                                    #    require significant gap (>20%)
                                    
                                    # Dynamic Threshold: High for stable upper clades, Low for sparse terminal tips
                                    threshold = 1.2 if picked_class_samples > 100 else 1.1
                                    
                                    ratio = catboost_dist / max(0.001, modal_dist)
                                    override = catboost_dist > 0 and modal_dist > 0 and ratio > threshold

                                    # Only log if there is a conflict (Modal is better than CatBoost) or an override
                                    if ratio > 1.0:
                                        log.info(f"[{curr_name}] ARBITRATION CONFLICT:")
                                        log.info(f"  CatBoost: {pred_label} (d={catboost_dist:.2f}, n={picked_class_samples}) | Modal: {modal_pick} (d={modal_dist:.2f}, n={modal_pick_samples})")
                                        log.info(f"  Ratio: {ratio:.2f} (Threshold: {threshold}) -> Override: {override}")
                                    
                                    if override:
                                        arbitration_info = {
                                            "type": "modal_override",
                                            "catboost_pick": pred_label,
                                            "catboost_samples": picked_class_samples,
                                            "modal_pick": modal_pick,
                                            "modal_pick_samples": modal_pick_samples,
                                            "modal_distances": {k: round(v, 2) for k, v in modal_distances.items()},
                                            "min_class_samples": min_class_samples,
                                        }
                                        log.info(f"[{curr_name}] 🔄 Modal Override: CatBoost={pred_label}({picked_class_samples}smp) → Modal={modal_pick}({modal_pick_samples}smp) "
                                                 f"(distances: {', '.join(f'{k}={v:.1f}' for k,v in sorted(modal_distances.items(), key=lambda x:x[1]))})")
                                        actual_label = modal_pick
                        
                        step = {
                            "node": curr_name,
                            "action": "predict",
                            "next": actual_label,
                            "confidence": round(conf, 4),
                            "branch_distribution": {
                                k: round(v, 4) for k, v in label_probs[:5]
                            }
                        }
                        if arbitration_info:
                            step["arbitration"] = arbitration_info
                        
                        if actual_label in children:
                            # CRITICAL: STOP if confidence is too low
                            if conf < CONFIDENCE_THRESHOLD:
                                msg = f"Uncertain prediction ({conf:.4f} < {CONFIDENCE_THRESHOLD}). Stopping traversal."
                                log.info(f"[{curr_name}] {msg}")
                                cand["log"].append({
                                    "node": curr_name,
                                    "action": "stop",
                                    "reason": msg,
                                    "suggested_next": actual_label,
                                    "confidence": round(conf, 4)
                                })
                                finished_paths.append(cand)
                                continue

                            # Calculate new cumulative score
                            new_score = current_score * conf
                            
                            # CRITICAL: Check Cumulative Score
                            if new_score < MIN_PATH_SCORE:
                                msg = f"Cumulative score too low ({new_score:.4f} < {MIN_PATH_SCORE}). Stopping."
                                log.info(f"[{curr_name}] -> {actual_label} : {msg}")
                                cand["log"].append({
                                    "node": curr_name,
                                    "action": "stop",
                                    "reason": msg,
                                    "suggested_next": actual_label,
                                    "confidence": round(conf, 4),
                                    "cumulative_score": round(new_score, 4)
                                })
                                finished_paths.append(cand)
                                continue

                            step["status"] = "advanced"
                            step["cumulative"] = round(new_score, 4)
                            
                            new_cand = {
                                "score": new_score,
                                "node_data": children[actual_label],
                                "log": current_log + [step]
                            }
                            next_generation.append(new_cand)
                            branches_added += 1
                        else:
                            # Prediction not in children? (Should not happen if LE matches classes)
                            pass
                            
                    if branches_added == 0 and not any(log_entry.get("action") == "stop" for log_entry in cand["log"][-1:]):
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

    def predict_path(self, markers: Dict[str, float], start_node: str = None) -> List[Dict[str, Any]]:
        # Greedy wrapper
        paths = self.predict_beam(markers, beam_width=1, start_node=start_node)
        return paths[0] if paths else []

    def predict_tree(self, markers: Dict[str, float], start_node: str = None, max_depth: int = 999) -> Dict[str, Any]:
        """
        Returns full prediction tree with probabilities at each branch.
        Used by the dashboard for interactive tree visualization.
        """
        self.raw_markers = markers
        
        # Prepare features
        first_model = self._find_first_model(self.tree_structure)
        if not first_model:
            return {"error": "No models found"}
        
        feature_names = first_model.model.feature_names_
        row = {}
        for f in feature_names:
            val = markers.get(f)
            if val is not None and val != MISSING_SENTINEL:
                row[f] = val
            else:
                row[f] = np.nan
        X = pd.DataFrame([row], columns=feature_names)
        
        # Determine start
        root_data = self.tree_structure
        prefix_path = []
        if start_node:
            target = self._find_node(start_node)
            if target:
                path_names = self._path_to_node(start_node)
                if path_names:
                    prefix_path = path_names[:-1]  # All except last (which is start_node itself)
                root_data = target
        
        def build_tree(node_data: Dict, depth: int, cumulative_score: float) -> Dict[str, Any]:
            name = node_data.get("name", "Unknown")
            children = node_data.get("children", {})
            samples_per_class = node_data.get("samples_per_class", {})
            
            result = {
                "name": name,
                "cumulative_score": round(cumulative_score, 4),
                "children": []
            }
            
            if depth >= max_depth or not children:
                result["is_leaf"] = True
                return result
            
            # 1. One-Way / Auto-Advance (training-defined shortcuts)
            one_way = node_data.get("one_way_next")
            if one_way and one_way in children:
                child_tree = build_tree(children[one_way], depth + 1, cumulative_score)
                child_tree["probability"] = 1.0
                child_tree["action"] = "auto-advance"
                result["children"] = [child_tree]
                return result
            
            # 2. Model Prediction
            model = self._get_model(node_data)
            if not model:
                # No model: auto-advance if single child
                if len(children) == 1:
                    only_child_name = next(iter(children))
                    child_tree = build_tree(children[only_child_name], depth + 1, cumulative_score)
                    child_tree["probability"] = 1.0
                    child_tree["action"] = "auto-advance"
                    result["children"] = [child_tree]
                else:
                    result["is_leaf"] = True
                    result["reason"] = f"No model, {len(children)} children"
                return result
            
            # Get predictions
            label_probs = model.predict(X)
            
            # Modal arbitration 
            modal_result = None
            modal_pick = None
            if self.modal_scout.modals:
                modal_result = self.modal_scout.arbitrate(self.raw_markers, list(children.keys()))
                if modal_result:
                    modal_pick, modal_distances = modal_result
            
            # Determine the WINNER branch:
            # CatBoost rank-0 is default, but Modal Scout can override
            catboost_top = None
            catboost_top_conf = 0
            for pred_label, conf in label_probs:
                if pred_label in children and conf > 0.001:
                    catboost_top = pred_label
                    catboost_top_conf = conf
                    break
            
            # Modal Override: if modal_pick is different from CatBoost top-1
            # AND modal distance clearly favors modal_pick over catboost choice
            winner = catboost_top
            is_modal_override = False
            if modal_pick and catboost_top and modal_pick != catboost_top and modal_pick in children:
                # Distance-based threshold: only override if modal_pick is 
                # significantly closer than catboost_top (ratio < 0.7)
                modal_d = modal_distances.get(modal_pick, float('inf'))
                catboost_d = modal_distances.get(catboost_top, float('inf'))
                # Override if: modal is 30%+ closer, or catboost branch has no modal at all
                if catboost_d == float('inf') or (catboost_d > 0 and modal_d / catboost_d < 0.7):
                    winner = modal_pick
                    is_modal_override = True
                    log.info(f"[Tree] Modal Override at {name}: CatBoost={catboost_top} ({catboost_top_conf:.1%}, d={catboost_d:.1f}), Modal={modal_pick} (d={modal_d:.1f})")
                else:
                    log.info(f"[Tree] Modal disagrees but not overriding at {name}: CatBoost={catboost_top} (d={catboost_d:.1f}), Modal={modal_pick} (d={modal_d:.1f}), ratio={modal_d/catboost_d:.2f}")
            
            for rank, (pred_label, conf) in enumerate(label_probs):
                if pred_label not in children:
                    continue
                if conf < 0.001 and pred_label != winner:  # Skip near-zero, but never skip winner
                    continue
                
                new_score = cumulative_score * conf
                
                child_info = {
                    "probability": round(conf, 4),
                    "action": "predict",
                    "samples": samples_per_class.get(pred_label, 0),
                }
                
                # Add arbitration info
                if modal_result:
                    if pred_label in modal_distances:
                        child_info["modal_distance"] = round(modal_distances[pred_label], 2)
                    if modal_pick == pred_label:
                        child_info["modal_match"] = True
                
                # Modal Override: adjust score BEFORE recursion gate
                if is_modal_override and pred_label == winner:
                    child_info["action"] = "modal-override"
                    # Use cumulative_score directly — Modal Scout guarantees this branch
                    new_score = cumulative_score * max(conf, 0.5)
                    child_info["probability"] = round(max(conf, 0.5), 4)
                
                # Recurse into WINNER branch only
                if pred_label == winner and new_score >= MIN_PATH_SCORE:
                    child_tree = build_tree(children[pred_label], depth + 1, new_score)
                    child_tree.update(child_info)
                    result["children"].append(child_tree)
                else:
                    # Alternative / low-score: flat leaf, no recursion
                    child_info["name"] = pred_label
                    child_info["cumulative_score"] = round(new_score, 4)
                    child_info["is_leaf"] = True
                    reason = "alternative"
                    if is_modal_override and pred_label == catboost_top:
                        reason = "catboost-overridden"
                    child_info["reason"] = reason
                    child_info["children"] = []
                    result["children"].append(child_info)
            
            # If modal override picked a child not in CatBoost predictions, add it manually
            if is_modal_override and winner not in [lp[0] for lp in label_probs]:
                modal_conf_val = 0.5
                new_score = cumulative_score * modal_conf_val
                child_tree = build_tree(children[winner], depth + 1, new_score)
                child_tree.update({
                    "probability": modal_conf_val,
                    "action": "modal-override",
                    "modal_match": True,
                })
                if modal_result and winner in modal_distances:
                    child_tree["modal_distance"] = round(modal_distances[winner], 2)
                result["children"].append(child_tree)
            
            # Sort children by probability (winner first)
            result["children"].sort(key=lambda x: x.get("probability", 0), reverse=True)
            return result
        
        tree = build_tree(root_data, 0, 1.0)
        
        # Add prefix path for SNP constraints
        if prefix_path:
            tree["constraint_path"] = prefix_path
        
        # Extract primary path (follow highest probability at each level)
        primary_path = []
        node = tree
        while node:
            step = {"name": node.get("name", "?"), "cumulative_score": node.get("cumulative_score", 0)}
            if node.get("probability") is not None:
                step["probability"] = node["probability"]
            if node.get("action"):
                step["action"] = node["action"]
            if node.get("samples"):
                step["samples"] = node["samples"]
            primary_path.append(step)
            children = node.get("children", [])
            if children:
                node = children[0]  # Already sorted by probability desc
            else:
                break
        
        # Add modal candidates
        top_modals = self.modal_scout.find_top_candidates(markers, top_n=10)
        
        return {
            "tree": tree,
            "primary_path": primary_path,
            "modal_candidates": [{"haplogroup": h, "distance": d} for h, d in top_modals],
            "start_node": start_node or root_data.get("name", "ROOT")
        }

# ---------------------------------------------------------------------------
# Database Helper
# ---------------------------------------------------------------------------

def fetch_kit_markers(kit_number: str) -> tuple:
    """Fetch markers from DB and expand multi-copy values into ML features.
    
    Returns:
        tuple: (expanded_markers: Dict[str, float], raw_markers: Dict[str, Any])
            - expanded_markers: transformed features for CatBoost model
            - raw_markers: original values from database for display
    """
    import psycopg2
    import os
    import json
    
    try:
        conn = psycopg2.connect(
            host=os.getenv("DB_HOST", "localhost"),
            port=os.getenv("DB_PORT", "5432"),
            dbname=os.getenv("DB_NAME", "ystr_matcher"),
            user=os.getenv("DB_USER", "postgres"),
            password=os.getenv("DB_PASSWORD", "secure_password")
        )
        
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT markers, haplogroup FROM ystr_profiles WHERE kit_number = %s", (kit_number,))
                row = cur.fetchone()
                if not row:
                    raise ValueError(f"Kit {kit_number} not found in database")
                markers_data = row[0]
                haplogroup = row[1]
        finally:
            conn.close()
            
        if isinstance(markers_data, str):
            markers_json = json.loads(markers_data)
        else:
            markers_json = markers_data
            
    except Exception as e:
        raise RuntimeError(f"Database connection failed: {e}")

    # Keep raw markers for display (filter nulls)
    raw_markers = {k: v for k, v in markers_json.items() if v is not None}
    if haplogroup:
        raw_markers["Haplogroup"] = haplogroup

    # Expand multi-copy markers into ML features
    expanded = {}
    for k, v in markers_json.items():
        if v is None:
            continue
        sv = str(v).strip()
        # Check for multi-copy pattern (e.g. "36-37", "12-15-16-17")
        if '-' in sv and not sv.startswith('-'):
            parts = sv.split('-')
            try:
                nums = [float(p) for p in parts]
                expanded[f"{k}_min"] = min(nums)
                expanded[f"{k}_max"] = max(nums)
                expanded[f"{k}_mean"] = sum(nums) / len(nums)
                expanded[f"{k}_count"] = float(len(nums))
            except ValueError:
                try:
                    expanded[k] = float(sv)
                except ValueError:
                    pass
        else:
            try:
                expanded[k] = float(sv)
            except ValueError:
                pass
    
    return expanded, raw_markers

# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main():
    parser = argparse.ArgumentParser(description="DeepY V4 Predictor (CatBoost)")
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
            markers, _ = fetch_kit_markers(args.kit)
            log.info(f"Loaded {len(markers)} markers for Kit {args.kit}")
        except Exception as e:
            log.error(f"Error fetching kit: {e}")
            sys.exit(1)
    elif args.markers:
        # 1. Try parsing as JSON string directly
        try:
            markers = json.loads(args.markers)
        except json.JSONDecodeError:
            # 2. If not valid JSON, treat as file path
            try:
                if Path(args.markers).exists():
                    with open(args.markers) as f:
                        markers = json.load(f)
                else:
                    log.error("Markers argument is neither valid JSON nor an existing file.")
                    sys.exit(1)
            except OSError:
                # Catch "File name too long" etc.
                log.error("Markers argument is invalid (too long for filename and not valid JSON).")
                sys.exit(1)
            except Exception as e:
                log.error(f"Failed to read markers: {e}")
                sys.exit(1)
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
    if not paths:
        print("No valid path found.")
        sys.exit(0)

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
