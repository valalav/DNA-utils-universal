
import numpy as np
import pandas as pd
import logging
from typing import Dict, List, Set, Optional, Tuple
from collections import defaultdict
from deepy.utils import get_robust_modal, MISSING_SENTINEL

log = logging.getLogger("deepy.modals")

class PhylogeneticModalCalculator:
    """
    DeepY V4: Bottom-Up Phylogenetic Modal Calculator.
    
    Instead of calculating modals by averaging all raw samples (which biases 
    towards populated 'Star Clusters'), we use a recursive Bottom-Up approach:
    
    Modal(Node) = Median([Modal(Child_1), Modal(Child_2), ..., Modal(Own_Samples)])
    
    This ensures that rare lineages have equal 'voting power' in determining 
    the parent's modal haplotype as massive lineages.
    """
    
    def __init__(self):
        self.tree = defaultdict(set) # Parent -> {Children}
        self.parents = {} # Child -> Parent
        self.leaves = set()
        self.nodes = set()
        self.raw_modals: Dict[str, pd.Series] = {} # Haplogroup -> Modal from raw data
        self.final_modals: Dict[str, pd.Series] = {} # Haplogroup -> Calculated bottom-up modal
        self.node_depths = {}

    def build_tree(self, ancestry_chains: List[List[str]]):
        """
        Builds the phylogenetic tree from a list of ancestry chains.
        Chain example: ['Root', 'R', 'R-M207', 'R-M173', ...]
        """
        log.info("Building phylogenetic tree from %d ancestry chains...", len(ancestry_chains))
        
        for chain in ancestry_chains:
            if not chain:
                continue
                
            self.nodes.update(chain)
            
            # Helper to track depth
            for i, node in enumerate(chain):
                self.node_depths[node] = max(self.node_depths.get(node, 0), i)

            # Link parent-child
            for i in range(len(chain) - 1):
                parent = chain[i]
                child = chain[i+1]
                self.tree[parent].add(child)
                self.parents[child] = parent
                
        # Identify leaves (nodes with no children in our observed tree)
        for node in self.nodes:
            if node not in self.tree:
                self.leaves.add(node)
                
        log.info("Tree built: %d nodes, %d leaves.", len(self.nodes), len(self.leaves))
        
    def register_raw_data(self, markers_df: pd.DataFrame, haplogroups: pd.Series):
        """
        Calculate and register 'Own Modals' from raw data.
        These represent the modal of the paragroup (undifferentiated samples).
        """
        log.info("Registering raw data for %d profiles...", len(markers_df))
        
        # Groupby is O(N)
        for hg, subset in markers_df.groupby(haplogroups):
            if len(subset) < 1:
                continue
                
            # Calculate raw modal for this specific label
            # e.g. "R-M269" samples specifically (not including children R-L23)
            modal = get_robust_modal(subset)
            self.raw_modals[hg] = modal
            
        log.info("Calculated raw modals for %d haplogroups.", len(self.raw_modals))

    def compute_all_modals(self) -> Dict[str, pd.Series]:
        """
        Execute Post-Order Traversal to compute modals bottom-up.
        """
        log.info("Starting Bottom-Up Modal Calculation...")
        
        # We need to process children before parents.
        # Sort nodes by depth descending (deepest first)
        sorted_nodes = sorted(self.nodes, key=lambda n: self.node_depths.get(n, 0), reverse=True)
        
        computed_count = 0
        
        for node in sorted_nodes:
            self._compute_node_modal(node)
            computed_count += 1
            
        log.info("Bottom-Up calculation complete. Computed %d modals.", len(self.final_modals))
        return self.final_modals

    def _compute_node_modal(self, node: str) -> Optional[pd.Series]:
        """
        Compute modal for a single node based on children + own raw data.
        """
        candidates = []
        
        # 1. Add Own Raw Modal (if exists)
        # This represents the "paragroup" samples (e.g. R* samples)
        if node in self.raw_modals:
            candidates.append(self.raw_modals[node])
            
        # 2. Add Children's Final Modals
        # Since we iterate depth-descending, children are already computed
        if node in self.tree:
            children = self.tree[node]
            for child in children:
                if child in self.final_modals:
                    candidates.append(self.final_modals[child])
        
        # 3. Calculate Median of Candidates
        if not candidates:
            return None
            
        if len(candidates) == 1:
            self.final_modals[node] = candidates[0]
            return candidates[0]
            
        # Stack candidates into a DataFrame to use get_robust_modal logic
        # candidates is list of Series. Align them?
        # pd.concat aligns indexes (markers) automatically
        candidates_df = pd.concat(candidates, axis=1).T
        
        # Calculate median of these representative modals
        # This gives equal weight to each child branch + the paragroup
        consensus_modal = get_robust_modal(candidates_df)
        
        self.final_modals[node] = consensus_modal
        return consensus_modal

