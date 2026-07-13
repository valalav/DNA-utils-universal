import sys
from pathlib import Path
import logging

# Add parent dir to path
sys.path.append(str(Path(__file__).parent.parent))

from predictor_v4 import ModalScout, calculate_distance

# Setup Logging
logging.basicConfig(level=logging.INFO)
log = logging.getLogger("test_modal_scout")

def test_modal_scout():
    # 1. Locate modals.json
    # It is in ystr_predictor/modals.json
    repo_root = Path(__file__).parent.parent.parent
    modals_path = repo_root / "modals.json"
    
    if not modals_path.exists():
        log.error(f"modals.json not found at {modals_path}")
        return

    # 2. Init Scout
    scout = ModalScout(modals_path)
    
    if not scout.modals:
        log.error("Failed to load modals.")
        return
        
    log.info(f"Loaded {len(scout.modals)} modals.")
    
    # 3. Test Distance Calculation
    # Let's pick a known modal, e.g. R-M269 (if exists) or just the first one
    first_hg = next(iter(scout.modals))
    first_modal = scout.modals[first_hg]
    
    log.info(f"Testing against {first_hg}...")
    
    # Exact match -> 0 distance
    dist = calculate_distance(first_modal, first_modal)
    assert dist == 0, f"Self-distance should be 0, got {dist}"
    log.info("Self-distance check passed.")
    
    # Modified match -> non-zero
    modified = first_modal.copy()
    keys = list(modified.keys())
    if keys:
        k = keys[0]
        modified[k] += 1
        dist_mod = calculate_distance(first_modal, modified)
        assert dist_mod == 1, f"Distance should be 1, got {dist_mod}"
        log.info("Modified distance check passed.")
        
    # 4. Test Top Candidates
    candidates = scout.find_top_candidates(first_modal, top_n=5)
    log.info(f"Top 5 candidates for {first_hg}: {candidates}")
    
    assert candidates[0][0] == first_hg, f"Top candidate should be self ({first_hg}), got {candidates[0][0]}"
    assert candidates[0][1] == 0, "Top candidate distance should be 0"
    
    log.info("✅ Modal Scout Logic Verified.")

if __name__ == "__main__":
    test_modal_scout()
