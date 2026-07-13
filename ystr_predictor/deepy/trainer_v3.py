#!/usr/bin/env python3
"""
DeepY V3: Recursive Hierarchical Trainer
========================================
Builds a dynamic tree of classifiers based on ancestry chains.
No hardcoded depths. No flat classification.

Usage:
    python trainer_v3.py --input curated_training_data.parquet --output models/deepy_v3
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
from sklearn.model_selection import StratifiedKFold
from sklearn.utils.class_weight import compute_sample_weight
from xgboost import XGBClassifier

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%H:%M:%S",
)
log = logging.getLogger("deepy.trainer_v3")

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

MIN_SAMPLES_PER_NODE = 2      # Minimum samples to trigger training (was 10)
MIN_SAMPLES_PER_CHILD = 1     # Minimum samples for a child branch (was 3)
TEST_SIZE = 0.1              # Hold-out for validation (if needed)

# Nodes to skip/ignore as "structural" if they don't provide value?
# Currently none - trust the data.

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
        self.child_classes: List[str] = [] # The specific children this node's model predicts
        self.one_way_next: Optional[str] = None

    def add_child(self, name: str) -> "Node":
        if name not in self.children:
            self.children[name] = Node(name)
        return self.children[name]

    def to_dict(self) -> Dict:
        """Serialize structure for inference."""
        return {
            "name": self.name,
            "children": {k: v.to_dict() for k, v in self.children.items()},
            "model_path": self.model_path,
            "le_path": self.le_path,
            "child_classes": self.child_classes,
            "one_way_next": self.one_way_next,
        }

# ---------------------------------------------------------------------------
# 1. Tree Builder
# ---------------------------------------------------------------------------

def build_tree_from_chains(df: pd.DataFrame) -> Node:
    """
    Constructs the sample tree from ancestry chains.
    Returns the ROOT node.
    """
    root = Node("ROOT")
    
    # Pre-compute valid indices to avoid .iloc overhead in loops if possible
    # But here we just iterate
    log.info("Building tree from %d samples...", len(df))
    
    count_skipped = 0
    
    for idx, row in df.iterrows():
        chain = row.get(COL_CHAIN)
        
        # Guard against malformed chains
        if not isinstance(chain, (list, np.ndarray)):
            count_skipped += 1
            # log.warning(f"Skipping index {idx}: chain type {type(chain)}")
            continue
        
        if len(chain) == 0:
            # Assign to ROOT? Or skip?
            # If no chain, we can only put it in Root samples but it has no path down.
            root.samples.append(idx)
            continue

        # Walk the chain
        current = root
        current.samples.append(idx) # Root contains everyone
        
        for node_name in chain:
            # Normalize node_name
            node_name = str(node_name).strip()
            if not node_name:
                continue
                
            current = current.add_child(node_name)
            current.samples.append(idx)
            
    log.info("Tree built. Skipped %d malformed samples.", count_skipped)
    return root

# ---------------------------------------------------------------------------
# 2. Recursive Trainer
# ---------------------------------------------------------------------------

def train_node_recursive(
    node: Node, 
    df: pd.DataFrame, 
    X_features: pd.DataFrame, 
    output_dir: Path,
    depth: int = 0
):
    """
    Recursive function to train distinct classifiers at each node.
    
    Protocol:
    1. Identify 'Next Step' labels for all samples in this node.
       - If sample path is [A, B, C] and we are at A, next step is B.
       - If sample path is [A, B] and we are at A, next step is B.
       - If sample path is [A] and we are at A, it STOPS here (Leaf for this context).
    
    2. Filter out samples that stop here (they are undifferentiated at this level).
       We only train to distinguish DIVISIONS.
       
    3. If >= 2 branches have enough data -> Train XGBoost.
    
    4. Recurse into children.
    """
    indent = "  " * depth
    # log.debug(f"{indent}Processing node '{node.name}' (Samples: {len(node.samples)})")
    
    # Stop if too few samples total
    if len(node.samples) < MIN_SAMPLES_PER_NODE:
        return

    # --- Step 1: Determine targets (Next Hops) ---
    # We need to map sample_idx -> child_node_name
    
    labels = []
    valid_indices = []
    
    # We need to look up the chain for each sample
    # Optimization: This loop might be slow for 300k samples at Root.
    # But it shrinks rapidly down the tree.
    
    for idx in node.samples:
        chain = df.at[idx, COL_CHAIN]
        # logic: find node.name in chain, get next element.
        # Special case: ROOT. chain[0] is the first element.
        
        target = None
        if node.name == "ROOT":
            if len(chain) > 0:
                target = chain[0]
        else:
            # Find self in chain
            # Note: A sample might have 'J' in chain multiple times? Unlikely in haplo path.
            try:
                # Fast search - usually at depth-1 or depth
                # Actually, we rely on the strict order built in `build_tree`
                # If we are at node.name, and sample is here, node.name IS in chain
                # (unless we handled ROOT).
                
                # Careful: chain might look like ['R', 'R-M198', ...]
                # If node.name is 'R', next is 'R-M198'.
                curr_pos = -1
                # optimization: we know the depth roughly? No, chains vary.
                # Just use list.index, strictly safer.
                curr_pos = chain.index(node.name)
                
                if curr_pos + 1 < len(chain):
                    target = chain[curr_pos + 1]
                    
            except ValueError:
                # This should not happen if tree integrity is kept
                continue
        
        if target:
            labels.append(target)
            valid_indices.append(idx)
    
    # --- Step 2: Validate Branches ---
    if not labels:
        # All samples stop here. This is a terminal node.
        # Recurse? No, children logic handles structure, but no model needed.
        # But wait, we still need to recurse down the structure if children exist
        # (maybe we didn't have next-steps but children nodes exist from other samples?)
        # Actually impossible. If children exist in Node structure, some samples MUST go there.
        pass

    # Count classes
    y_series = pd.Series(labels)
    class_counts = y_series.value_counts()
    
    # Filter valid children (must have >= N samples)
    valid_children = class_counts[class_counts >= MIN_SAMPLES_PER_CHILD].index.tolist()
    
    # --- Step 3: Train Model (if >= 2 valid branches) ---
    if len(valid_children) >= 2:
        log.info(f"{indent}Training '{node.name}': {len(valid_children)} branches {valid_children} (N={len(labels)})")
        
        # Filter data for training
        mask = y_series.isin(valid_children)
        idx_to_train = [valid_indices[i] for i in range(len(valid_indices)) if mask[i]]
        y_to_train = y_series[mask]
        
        X_train = X_features.loc[idx_to_train]
        
        # Encode targets
        le = LabelEncoder()
        y_enc = le.fit_transform(y_to_train)
        
        # Balanced weights for imbalanced siblings
        classes = np.unique(y_enc)
        weights = compute_sample_weight(class_weight='balanced', y=y_enc)
        
        # Train XGBoost
        # Lightweight model for split
        clf = XGBClassifier(
            n_estimators=100,
            max_depth=4,         # Shallower trees for local splits
            learning_rate=0.1,
            subsample=0.8,
            colsample_bytree=0.8,
            n_jobs=1,            # Sequential processing of nodes, parallelizing inside xgboost might contend
            eval_metric="mlogloss",
            verbosity=0
        )
        clf.fit(X_train, y_enc, sample_weight=weights)
        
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
    
    elif len(valid_children) == 1:
        # Trivial split (only 1 valid child path).
        # We record this as a "one-way" street so predictor can auto-advance.
        target_child = valid_children[0]
        # Only set if it's actually in children (it should be)
        if target_child in node.children:
            node.one_way_next = target_child
            log.info(f"{indent}Node '{node.name}' -> Auto-advance to '{target_child}'")

    # --- Step 4: Recurse ---
    # We recurse into ALL children that were created in `build_tree`
    # (even if we didn't train a model for them, they might be deeper roots)
    for child_name, child_node in node.children.items():
        # Only recurse if this child actually has samples
        if child_node.samples:
            train_node_recursive(child_node, df, X_features, output_dir, depth + 1)


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main():
    parser = argparse.ArgumentParser(description="DeepY V3 Recursive Trainer")
    parser.add_argument("--input", "-i", required=True, help="Path to curated parquet v3")
    parser.add_argument("--output", "-o", required=True, help="Output directory for models")
    args = parser.parse_args()
    
    input_path = Path(args.input)
    output_dir = Path(args.output)
    
    # 1. Setup
    if output_dir.exists():
        shutil.rmtree(output_dir)
    output_dir.mkdir(parents=True)
    
    log.info(f"Loading data from {input_path} ...")
    df = pd.read_parquet(input_path)
    
    # Check for ancestry chain
    if COL_CHAIN not in df.columns:
        log.error(f"Column '{COL_CHAIN}' is missing! Run data_curator.py with v3 updates.")
        sys.exit(1)

    # Global parsing of ancestry chains
    log.info("Parsing ancestry chains...")
    def parse_chain_col(val):
        if isinstance(val, str):
            try:
                return json.loads(val)
            except:
                return []
        return val if isinstance(val, (list, np.ndarray)) else []
    
    df[COL_CHAIN] = df[COL_CHAIN].apply(parse_chain_col)

    # 2. Prepare Features
    # Exclude metadata columns
    exclude_cols = {COL_HAPLOGROUP, COL_ID, "kit_number", "major_clade", COL_CHAIN}
    feature_cols = [c for c in df.columns if c not in exclude_cols]
    log.info(f"Features: {len(feature_cols)} columns")
    
    X = df[feature_cols].copy()
    
    # Handle missing values (sentinel -1.0 is already there from curator)
    # Check if we need to do anything else. XGBoost handles missing vals if specified?
    # Curator uses -1.0. We should probably treat it as numeric.
    
    # 3. Build Tree
    log.info("Building Hierarchical Tree...")
    root = build_tree_from_chains(df)
    
    # 4. Train Recursively
    log.info("Starting Recursive Traning...")
    train_node_recursive(root, df, X, output_dir)
    
    # 5. Save Tree Structure
    log.info("Saving Tree Definition...")
    tree_def = root.to_dict()
    with open(output_dir / "tree_structure.json", "w") as f:
        json.dump(tree_def, f, indent=2)
        
    log.info("✅ Training Complete.")

if __name__ == "__main__":
    main()
