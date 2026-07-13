
#!/usr/bin/env python3
"""
DeepY V4: Generate Phylogenetic Modals
======================================
Calculates modal haplotypes using a Bottom-Up Post-Order Traversal approach.
This eliminates "Star Cluster Skew" by treating every child branch as an equal voter
regardless of its population size.

Usage:
    python3 generate_phylogenetic_modals.py --input curated_training_data.parquet --output modals.json
"""

import argparse
import pandas as pd
import numpy as np
import json
import logging
from pathlib import Path
from deepy.modals import PhylogeneticModalCalculator, MISSING_SENTINEL

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[logging.StreamHandler()]
)
log = logging.getLogger("generate_modals")

def main():
    parser = argparse.ArgumentParser(description="Generate Phylogenetic Modals (DeepY V4)")
    parser.add_argument("--input", "-i", required=True, help="Path to curated parquet file")
    parser.add_argument("--output", "-o", default="modals.json", help="Output JSON path")
    args = parser.parse_args()
    
    input_path = Path(args.input)
    if not input_path.exists():
        log.error("Input file not found: %s", input_path)
        exit(1)
        
    log.info("Loading dataset: %s", input_path)
    df = pd.read_parquet(input_path)
    
    # Extract markers (exclude metadata columns)
    meta_cols = {"haplogroup", "kit_number", "profile_id", "major_clade", "ancestry_chain"}
    marker_cols = [c for c in df.columns if c not in meta_cols]
    
    markers_df = df[marker_cols]
    haplogroups = df["haplogroup"]
    
    # Extract ancestry chains
    # Parquet stores lists as arrays. Ensure they are python lists.
    # Note: If loaded as numpy array of objects, need to be careful.
    if "ancestry_chain" not in df.columns:
        log.error("Dataset missing 'ancestry_chain' column! Cannot build tree.")
        exit(1)
        
    ancestry_chains = df["ancestry_chain"].tolist()
    
    # Check chain format
    if ancestry_chains:
        # If stored as string (JSON), parse it
        if isinstance(ancestry_chains[0], str):
            try:
                ancestry_chains = [json.loads(c) for c in ancestry_chains]
            except json.JSONDecodeError:
                log.error("Failed to parse ancestry_chain JSON strings!")
                exit(1)
        # If stored as numpy array of objects
        elif isinstance(ancestry_chains[0], np.ndarray):
            ancestry_chains = [list(c) for c in ancestry_chains]
        
    # Initialize Calculator
    calc = PhylogeneticModalCalculator()
    
    # 1. Build Tree
    calc.build_tree(ancestry_chains)
    
    # 2. Register Raw Data
    calc.register_raw_data(markers_df, haplogroups)
    
    # 3. Compute Bottom-Up Modals
    modals = calc.compute_all_modals()
    
    # 4. Serialize and Save
    # Modals are pandas Series. Convert to dict for JSON serialization.
    # Handle NaNs and Sentinels.
    output_dict = {}
    for hg, modal_series in modals.items():
        # Convert -1.0 sentinel back to something distinct if needed, 
        # or just leave as float. JSON supports null, but we use -1.0.
        # Series to dict: {DYS393: 13.0, DYS390: 24.0, ...}
        modal_dict = modal_series.to_dict()
        output_dict[hg] = modal_dict
        
    output_path = Path(args.output)
    with open(output_path, "w") as f:
        json.dump(output_dict, f, indent=2)
        
    log.info("✅ Saved %d phylogenetic modals to %s", len(modals), output_path)

if __name__ == "__main__":
    main()
