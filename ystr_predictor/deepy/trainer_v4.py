
#!/usr/bin/env python3
"""
DeepY V4: CatBoost Recursive Hierarchical Trainer
=================================================
Builds a dynamic tree of CatBoost classifiers.
Key V4 Features:
- Native NaN handling (nan_mode='Min') - No more -1 feature pollution.
- Auto Class Weights (Balanced) - Fixes imbalance within splits.
- Dynamic Boosting Type: 'Ordered' for small samples (anti-overfitting), 'Plain' for large (speed).

Usage:
    python trainer_v4.py --input curated_training_data.parquet --output models/deepy_v4
"""

import argparse
import json
import logging
import sys
import shutil
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple

import joblib
import numpy as np
import pandas as pd
from sklearn.preprocessing import LabelEncoder
from sklearn.utils.class_weight import compute_sample_weight
from catboost import CatBoostClassifier, Pool

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%H:%M:%S",
)
log = logging.getLogger("deepy.trainer_v4")

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

MIN_SAMPLES_PER_NODE = 5      # Slightly higher for CatBoost overhead?
MIN_SAMPLES_PER_CHILD = 2
MISSING_SENTINEL = -1.0

COL_HAPLOGROUP = "haplogroup"
COL_CHAIN = "ancestry_chain"
COL_ID = "profile_id"

# ---------------------------------------------------------------------------
# Data Structures
# ---------------------------------------------------------------------------

class Node:
    def __init__(self, name: str):
        self.name = name
        self.children: Dict[str, Node] = {}
        self.samples: List[int] = []  # List of dataframe indices
        self.model_path: Optional[str] = None
        self.le_path: Optional[str] = None
        self.child_classes: List[str] = []
        self.one_way_next: Optional[str] = None
        self.samples_per_class: Dict[str, int] = {}  # {child_name: count}

    def add_child(self, name: str) -> "Node":
        if name not in self.children:
            self.children[name] = Node(name)
        return self.children[name]

    def to_dict(self) -> Dict:
        return {
            "name": self.name,
            "children": {k: v.to_dict() for k, v in self.children.items()},
            "model_path": self.model_path,
            "le_path": self.le_path,
            "child_classes": self.child_classes,
            "one_way_next": self.one_way_next,
            "samples_per_class": self.samples_per_class,
        }

# ---------------------------------------------------------------------------
# 1. Tree Builder
# ---------------------------------------------------------------------------

def build_tree_from_chains(df: pd.DataFrame) -> Node:
    """Constructs the sample tree from ancestry chains."""
    root = Node("ROOT")
    log.info("Building tree from %d samples...", len(df))
    
    count_skipped = 0
    count_malformed = 0
    
    for idx, row in df.iterrows():
        chain = row.get(COL_CHAIN)
        
        if not isinstance(chain, (list, np.ndarray)):
            count_skipped += 1
            continue
        
        if len(chain) == 0:
            root.samples.append(idx)
            continue

        # Walk the chain
        current = root
        current.samples.append(idx) # Root contains everyone
        
        for node_name in chain:
            node_name = str(node_name).strip()
            if not node_name:
                continue
                
            current = current.add_child(node_name)
            current.samples.append(idx)
            
    log.info("Tree built. Skipped %d invalid chains.", count_skipped)
    return root

# ---------------------------------------------------------------------------
# 2. Recursive Trainer
# ---------------------------------------------------------------------------

def train_node_recursive(
    node: Node, 
    df: pd.DataFrame, 
    X_features: pd.DataFrame, 
    output_dir: Path,
    depth: int = 0,
    max_tree_depth: int = 999,
    iterations: int = 1000
):
    indent = "  " * depth
    
    # Prune recursion if too deep
    if depth >= max_tree_depth:
        return

    if len(node.samples) < MIN_SAMPLES_PER_NODE:
        return

    # --- Step 1: Identify Next Hops (Targets) ---
    labels = []
    valid_indices = []
    
    for idx in node.samples:
        chain = df.at[idx, COL_CHAIN]
        target = None
        
        if node.name == "ROOT":
            if len(chain) > 0:
                target = chain[0]
        else:
            try:
                # Optimized: We assume chain validity from build_tree
                curr_pos = chain.index(node.name)
                if curr_pos + 1 < len(chain):
                    target = chain[curr_pos + 1]
            except ValueError:
                continue
        
        if target:
            labels.append(target)
            valid_indices.append(idx)
    
    # --- Step 2: Filter Valid Branches ---
    if not labels:
        pass # Terminal node logic handled by recursion structure

    y_series = pd.Series(labels)
    class_counts = y_series.value_counts()
    valid_children = class_counts[class_counts >= MIN_SAMPLES_PER_CHILD].index.tolist()
    
    # --- Step 3: Train CatBoost (if >= 2 branches) ---
    if len(valid_children) >= 2:
        log.info(f"{indent}Training '{node.name}': {len(valid_children)} branches (N={len(labels)})")
        
        # Filter training data
        mask = y_series.isin(valid_children)
        idx_to_train = [valid_indices[i] for i in range(len(valid_indices)) if mask[i]]
        y_to_train = y_series[mask]
        
        # Get features and REPLACE SENTINELS WITH NAN for CatBoost
        X_train = X_features.loc[idx_to_train].replace(MISSING_SENTINEL, np.nan)
        
        # Encode targets
        le = LabelEncoder()
        y_enc = le.fit_transform(y_to_train)
        
        # Dynamic Boosting Scheme
        # GPU requires 'Plain' boosting. On CPU, 'Ordered' is better for small data.
        n_samples = len(X_train)
        use_gpu = True  # Try GPU first, fallback to CPU
        
        if use_gpu:
            boosting_type = 'Plain'  # GPU only supports Plain
        else:
            boosting_type = 'Ordered' if n_samples < 5000 else 'Plain'
        
        # Initialize CatBoost with GPU + all CPU cores
        try:
            clf = CatBoostClassifier(
                iterations=iterations,
                depth=4,
                learning_rate=0.1,
                loss_function='MultiClass',
                nan_mode='Min',
                auto_class_weights='Balanced',
                boosting_type=boosting_type,
                task_type='GPU' if use_gpu else 'CPU',
                devices='0:1',           # Use both V100 GPUs via NVLink
                verbose=False,
                allow_writing_files=False,
                thread_count=-1          # All CPU cores (32)
            )
            clf.fit(X_train, y_enc)
        except Exception as gpu_err:
            if use_gpu:
                log.warning(f"{indent}GPU failed ({str(gpu_err)[:60]}), falling back to CPU")
                boosting_type = 'Ordered' if n_samples < 5000 else 'Plain'
                clf = CatBoostClassifier(
                    iterations=iterations,
                    depth=4,
                    learning_rate=0.1,
                    loss_function='MultiClass',
                    nan_mode='Min',
                    auto_class_weights='Balanced',
                    boosting_type=boosting_type,
                    task_type='CPU',
                    verbose=False,
                    allow_writing_files=False,
                    thread_count=-1
                )
                clf.fit(X_train, y_enc)
            else:
                raise
        


        # Save artifacts
        safe_name = node.name.replace("/", "_").replace(" ", "_")
        if node.name == "ROOT": safe_name = "ROOT"
        
        model_filename = f"model_{safe_name}.joblib"
        le_filename = f"le_{safe_name}.joblib"
        
        joblib.dump(clf, output_dir / model_filename)
        joblib.dump(le, output_dir / le_filename)
        
        node.model_path = model_filename
        node.le_path = le_filename
        node.child_classes = list(le.classes_)
        node.samples_per_class = {cls: int(count) for cls, count in class_counts.items() if cls in valid_children}
    
    elif len(valid_children) == 1:
        # Auto-advance
        target_child = valid_children[0]
        if target_child in node.children:
            node.one_way_next = target_child
            log.info(f"{indent}Node '{node.name}' -> Auto-advance to '{target_child}'")

    # --- Step 4: Recurse ---
    # Sort children by size for nicer logs? Or just iterate.
    # Prerequisite: Child MUST have samples to be worth recursing
    for child_name, child_node in node.children.items():
        if child_node.samples:
            train_node_recursive(child_node, df, X_features, output_dir, depth + 1, max_tree_depth, iterations)

# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main():
    parser = argparse.ArgumentParser(description="DeepY V4 CatBoost Trainer")
    parser.add_argument("--input", "-i", required=True, help="Path to curated parquet file")
    parser.add_argument("--output", "-o", required=True, help="Output directory for V4 models")
    parser.add_argument("--max-tree-depth", type=int, default=999, help="Max recursion depth (for testing)")
    parser.add_argument("--iterations", type=int, default=1000, help="CatBoost iterations")
    parser.add_argument("--rebuild-tree-only", action="store_true", help="Rebuild tree_structure.json with sample counts (no retraining)")
    args = parser.parse_args()
    
    input_path = Path(args.input)
    output_dir = Path(args.output)
    
    # Rebuild-tree-only mode: regenerate tree_structure.json with sample counts
    # WITHOUT retraining models (preserves all .joblib files)
    if args.rebuild_tree_only:
        log.info(f"REBUILD-TREE-ONLY mode: regenerating tree_structure.json with sample counts")
        output_dir.mkdir(parents=True, exist_ok=True)
        
        log.info(f"Loading data from {input_path} ...")
        df = pd.read_parquet(input_path)
        
        first_chain = df[COL_CHAIN].iloc[0]
        if isinstance(first_chain, str):
            log.info("Parsing ancestry chains from JSON strings...")
            df[COL_CHAIN] = df[COL_CHAIN].apply(lambda x: json.loads(x) if isinstance(x, str) else [])
        elif isinstance(first_chain, np.ndarray):
            df[COL_CHAIN] = df[COL_CHAIN].apply(list)
        
        exclude_cols = {COL_HAPLOGROUP, COL_ID, "kit_number", "major_clade", COL_CHAIN}
        feature_cols = [c for c in df.columns if c not in exclude_cols]
        X = df[feature_cols].copy()
        
        log.info("Building Hierarchical Tree...")
        root = build_tree_from_chains(df)
        
        # Run training logic but skip actual model fitting — just compute sample counts
        log.info("Computing sample counts per node...")
        _compute_sample_counts_recursive(root, df, depth=0, max_tree_depth=args.max_tree_depth)
        
        # Restore model_path/le_path from existing files
        _restore_model_paths(root, output_dir)
        
        tree_def = root.to_dict()
        with open(output_dir / "tree_structure.json", "w") as f:
            json.dump(tree_def, f, indent=2)
        
        log.info("✅ Tree structure rebuilt with sample counts.")
        return
    
    if output_dir.exists():
        shutil.rmtree(output_dir)
    output_dir.mkdir(parents=True)
    
    log.info(f"Loading data from {input_path} ...")
    df = pd.read_parquet(input_path)
    
    if COL_CHAIN not in df.columns:
        log.error(f"Column '{COL_CHAIN}' missing.")
        sys.exit(1)
        
    # Check if ancestry_chain needs parsing (from str/json)
    first_chain = df[COL_CHAIN].iloc[0]
    if isinstance(first_chain, str):
        log.info("Parsing ancestry chains from JSON strings...")
        df[COL_CHAIN] = df[COL_CHAIN].apply(lambda x: json.loads(x) if isinstance(x, str) else [])
    elif isinstance(first_chain, np.ndarray):
        df[COL_CHAIN] = df[COL_CHAIN].apply(list)
        
    # Prepare Features
    exclude_cols = {COL_HAPLOGROUP, COL_ID, "kit_number", "major_clade", COL_CHAIN}
    feature_cols = [c for c in df.columns if c not in exclude_cols]
    log.info(f"Features: {len(feature_cols)} columns")
    
    X = df[feature_cols].copy()
    # Note: We do NOT replace sentinels globally here to save memory/time.
    # We replace them on the fly in `train_node_recursive` for the specific slice X_train.
    
    # Build Tree
    log.info("Building Hierarchical Tree...")
    root = build_tree_from_chains(df)
    
    # Train
    log.info("Starting Recursive CatBoost Training (V4)...")
    train_node_recursive(root, df, X, output_dir, max_tree_depth=args.max_tree_depth, iterations=args.iterations)
    
    # Save Structure
    log.info("Saving Tree Definition...")
    tree_def = root.to_dict()
    with open(output_dir / "tree_structure.json", "w") as f:
        json.dump(tree_def, f, indent=2)
        
    log.info("✅ DeepY V4 Training Complete.")

def _compute_sample_counts_recursive(node: Node, df: pd.DataFrame, depth: int = 0, max_tree_depth: int = 999):
    """Compute samples_per_class for each node WITHOUT training models."""
    if depth >= max_tree_depth or len(node.samples) < MIN_SAMPLES_PER_NODE:
        return
    
    labels = []
    for idx in node.samples:
        chain = df.at[idx, COL_CHAIN]
        target = None
        if node.name == "ROOT":
            if len(chain) > 0:
                target = chain[0]
        else:
            try:
                curr_pos = chain.index(node.name)
                if curr_pos + 1 < len(chain):
                    target = chain[curr_pos + 1]
            except ValueError:
                continue
        if target:
            labels.append(target)
    
    if labels:
        y_series = pd.Series(labels)
        class_counts = y_series.value_counts()
        valid_children = class_counts[class_counts >= MIN_SAMPLES_PER_CHILD].index.tolist()
        
        if len(valid_children) >= 2:
            node.samples_per_class = {cls: int(count) for cls, count in class_counts.items() if cls in valid_children}
            node.child_classes = valid_children
        elif len(valid_children) == 1:
            target_child = valid_children[0]
            if target_child in node.children:
                node.one_way_next = target_child
    
    for child_node in node.children.values():
        if child_node.samples:
            _compute_sample_counts_recursive(child_node, df, depth + 1, max_tree_depth)

def _restore_model_paths(node: Node, output_dir: Path):
    """Restore model_path and le_path from existing .joblib files on disk."""
    safe_name = node.name.replace("/", "_").replace(" ", "_")
    if node.name == "ROOT": safe_name = "ROOT"
    
    model_file = f"model_{safe_name}.joblib"
    le_file = f"le_{safe_name}.joblib"
    
    if (output_dir / model_file).exists():
        node.model_path = model_file
    if (output_dir / le_file).exists():
        node.le_path = le_file
    
    for child in node.children.values():
        _restore_model_paths(child, output_dir)

if __name__ == "__main__":
    main()
