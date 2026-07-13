#!/usr/bin/env python3
"""
DeepY Data Curation Pipeline
=============================
Extracts training data from PostgreSQL, normalizes palindromic markers,
resolves haplogroup synonyms via Haplo API, and filters shallow labels.

Usage:
    python data_curator.py [--output curated_training_data.parquet] [--db-host localhost]
"""

import argparse
import json
import logging
import math
import sys
from pathlib import Path
from typing import Any

import httpx
import pandas as pd
import psycopg2
import psycopg2.extras

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%H:%M:%S",
)
log = logging.getLogger("data_curator")

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

# Palindromic / multi-copy markers that come as "val1-val2-..." strings
MULTI_COPY_MARKERS = [
    "DYS385", "DYS459", "DYS464", "CDY", "YCAII",
    "DYS413", "DYF395S1",
]

# Default DB connection
DEFAULT_DB = dict(
    host="localhost",
    port=5432,
    dbname="ystr_matcher",
    user="postgres",
    password="secure_password",
)

HAPLO_API = "http://localhost:9003/api"

# Sentinel for missing markers (NOT NaN, NOT mean — raw sentinel)
MISSING_SENTINEL = -1.0

# Golden cases that MUST be kept even if they fail depth filtering
GOLDEN_CASES = {"J-Y94477", "I-P37", "R-M269"}

# Golden Kits that MUST be kept regardless of depth/haplogroup stats
# 497202: User reported catastrophic failure (E-FT93202 mispredicted as J)
# B72080: User reported logic failure (J-Z39963 mispredicted as J-Y94477)
# 55520: Previous regression case (J-Y94477)
GOLDEN_KITS = {"497202", "B72080", "55520"}


# ---------------------------------------------------------------------------
# 1. PostgreSQL Extraction
# ---------------------------------------------------------------------------

def extract_from_db(db_params: dict) -> pd.DataFrame:
    """Extract profiles with haplogroup labels from PostgreSQL."""
    log.info("Connecting to PostgreSQL %s:%s/%s ...", db_params["host"], db_params["port"], db_params["dbname"])

    conn = psycopg2.connect(**db_params)
    cur = conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)

    query = """
        SELECT id, kit_number, haplogroup, markers
        FROM ystr_profiles
        WHERE haplogroup IS NOT NULL
          AND haplogroup != ''
          AND haplogroup != '-'
    """
    cur.execute(query)
    rows = cur.fetchall()
    cur.close()
    conn.close()

    log.info("Extracted %d profiles from DB", len(rows))
    return pd.DataFrame(rows)


# ---------------------------------------------------------------------------
# 2. Marker Normalization
# ---------------------------------------------------------------------------

def parse_marker_value(raw: Any) -> float | None:
    """Parse a single (non-multi-copy) marker value to float."""
    if raw is None or raw == "" or raw == "0":
        return None
    try:
        return float(raw)
    except (ValueError, TypeError):
        return None


def parse_multi_copy(raw: Any) -> list[float]:
    """Parse a multi-copy marker string like '11-14' or '12-15-15-16' into sorted list of floats."""
    if raw is None or raw == "" or raw == "0":
        return []
    s = str(raw)
    parts = s.split("-")
    values = []
    for p in parts:
        p = p.strip()
        if p:
            try:
                values.append(float(p))
            except ValueError:
                continue
    values.sort()
    return values


def aggregate_multi_copy(values: list[float]) -> dict[str, float]:
    """
    Convert a variable-length list of copy values into fixed-length aggregates.
    Returns: {_min, _max, _mean, _count}
    """
    if not values:
        return {
            "_min": MISSING_SENTINEL,
            "_max": MISSING_SENTINEL,
            "_mean": MISSING_SENTINEL,
            "_count": MISSING_SENTINEL,
        }
    return {
        "_min": min(values),
        "_max": max(values),
        "_mean": sum(values) / len(values),
        "_count": float(len(values)),
    }


def normalize_markers(df: pd.DataFrame) -> pd.DataFrame:
    """
    Unpack JSONB markers column into a flat DataFrame with:
    - Regular markers as single float columns
    - Multi-copy markers as (min, max, mean, count) aggregate columns
    - Missing values filled with MISSING_SENTINEL (-1)
    """
    log.info("Normalizing markers for %d profiles...", len(df))

    records = []
    multi_copy_set = set(m.upper() for m in MULTI_COPY_MARKERS)

    for _, row in df.iterrows():
        markers_json = row["markers"]
        if isinstance(markers_json, str):
            markers_json = json.loads(markers_json)

        record: dict[str, float] = {}

        for marker_name, raw_value in markers_json.items():
            upper_name = marker_name.upper()

            # Check if this is a known multi-copy marker
            # Also detect multi-copy by presence of '-' with multiple numeric parts
            is_multi = upper_name in multi_copy_set
            if not is_multi and isinstance(raw_value, str) and "-" in raw_value:
                parts = raw_value.split("-")
                if len(parts) > 1 and all(p.strip().replace(".", "").isdigit() for p in parts if p.strip()):
                    is_multi = True

            if is_multi:
                values = parse_multi_copy(raw_value)
                agg = aggregate_multi_copy(values)
                for suffix, val in agg.items():
                    record[f"{marker_name}{suffix}"] = val
            else:
                parsed = parse_marker_value(raw_value)
                record[marker_name] = parsed if parsed is not None else MISSING_SENTINEL

        records.append(record)

    markers_df = pd.DataFrame(records)
    # Fill any remaining NaN with sentinel
    markers_df = markers_df.fillna(MISSING_SENTINEL)

    log.info(
        "Normalized to %d features (from %d raw marker keys)",
        len(markers_df.columns),
        len(set().union(*(r.keys() for r in records)) if records else set()),
    )
    return markers_df


# ---------------------------------------------------------------------------
# 3. Haplogroup Resolution via Haplo API
# ---------------------------------------------------------------------------

def resolve_haplogroups(haplogroups: pd.Series) -> tuple[pd.Series, pd.DataFrame]:
    """
    Resolve haplogroup labels via the Haplo API (localhost:9003).
    
    For each unique label:
    1. Search in both FTDNA and YFull trees
    2. Get canonical name
    3. Compute depth (number of nodes in ancestry path)
    4. Build ancestry chain for hierarchical training
    
    Returns:
        - resolved_labels: Series with canonical names
        - resolution_log: DataFrame with resolution details including ancestry
    """
    unique_labels = haplogroups.unique()
    log.info("Resolving %d unique haplogroup labels via Haplo API...", len(unique_labels))

    resolution_map: dict[str, dict] = {}
    client = httpx.Client(timeout=10.0)

    resolved_count = 0
    unresolved_count = 0

    for i, label in enumerate(unique_labels):
        if i % 1000 == 0 and i > 0:
            log.info("  ... resolved %d / %d labels (%d unresolved)", i, len(unique_labels), unresolved_count)

        try:
            resp = client.get(f"{HAPLO_API}/search/{label}")
            if resp.status_code == 200:
                data = resp.json()
                ftdna = data.get("ftdnaDetails")
                yfull = data.get("yfullDetails")

                canonical = label
                depth = -1
                source = "none"
                ancestry_chain: list[str] = []

                if yfull:
                    canonical = yfull.get("name", label)
                    source = "yfull"
                    if "path" in yfull and isinstance(yfull["path"], (dict, list)):
                        path_data = yfull["path"]
                        if isinstance(path_data, dict):
                            nodes = path_data.get("nodes", [])
                        else:
                            nodes = path_data
                        if isinstance(nodes, list):
                            ancestry_chain = [str(n.get("name", n) if isinstance(n, dict) else n) for n in nodes]
                            depth = len(ancestry_chain)
                elif ftdna:
                    canonical = ftdna.get("name", label)
                    source = "ftdna"
                    # Extract ancestry path — list of ancestor nodes from root to leaf
                    if "path" in ftdna and isinstance(ftdna["path"], (dict, list)):
                        path_data = ftdna["path"]
                        if isinstance(path_data, dict):
                            nodes = path_data.get("nodes", [])
                        else:
                            nodes = path_data
                        if isinstance(nodes, list):
                            ancestry_chain = [str(n.get("name", n) if isinstance(n, dict) else n) for n in nodes]
                            depth = len(ancestry_chain)

                # Determine major clade from first letter or ancestry
                major_clade = label[0] if label else "?"

                resolution_map[label] = {
                    "original": label,
                    "canonical": canonical,
                    "major_clade": major_clade,
                    "depth": depth,
                    "source": source,
                    "ancestry_chain": ancestry_chain,
                    "status": "resolved",
                }
                resolved_count += 1
            else:
                # Not found — use string-based fallback
                major_clade = label[0] if label else "?"
                resolution_map[label] = {
                    "original": label,
                    "canonical": label,
                    "major_clade": major_clade,
                    "depth": -1,
                    "source": "none",
                    "ancestry_chain": [],
                    "status": "unresolved",
                }
                unresolved_count += 1

        except Exception as e:
            major_clade = label[0] if label else "?"
            resolution_map[label] = {
                "original": label,
                "canonical": label,
                "major_clade": major_clade,
                "depth": -1,
                "source": "error",
                "ancestry_chain": [],
                "status": f"error: {str(e)[:80]}",
            }
            unresolved_count += 1

    client.close()

    log.info(
        "Resolution complete: %d resolved, %d unresolved out of %d unique labels",
        resolved_count, unresolved_count, len(unique_labels),
    )

    # Build resolution log (ancestry_chain as JSON string for CSV compatibility)
    log_records = []
    for entry in resolution_map.values():
        log_records.append({
            "original": entry["original"],
            "canonical": entry["canonical"],
            "major_clade": entry["major_clade"],
            "depth": entry["depth"],
            "source": entry["source"],
            "ancestry_chain": json.dumps(entry["ancestry_chain"]),
            "status": entry["status"],
        })
    resolution_log = pd.DataFrame(log_records)

    # Map labels to canonical names
    resolved_labels = haplogroups.map(lambda x: resolution_map.get(x, {}).get("canonical", x))

    return resolved_labels, resolution_log


def build_hierarchy_map(resolution_log: pd.DataFrame) -> dict:
    """
    Build a hierarchy map from resolution results.
    
    This is critical for hierarchical training:
    - For backbone: every profile gets mapped to its major_clade (R, I, J, G, E...)
    - For expert models: profiles within a clade keep their deepest label
    
    Example: I-L22 → major_clade="I", the expert model for "I" will predict
    I-M253 vs I-M223 vs I-P37, and a deeper expert may predict I-L22 within I-M253.
    
    Returns dict with:
        - major_clade_counts: {R: 179008, I: 54185, ...}
        - clade_members: {R: [R-M269, R-M198, ...], I: [I-M253, I-P37, ...]}
        - label_to_major: {R-M269: R, I-P37: I, ...}
    """
    hierarchy = {
        "major_clade_counts": {},
        "clade_members": {},
        "label_to_major": {},
    }

    for _, row in resolution_log.iterrows():
        major = row["major_clade"]
        label = row["original"]

        hierarchy["label_to_major"][label] = major

        if major not in hierarchy["clade_members"]:
            hierarchy["clade_members"][major] = []
        hierarchy["clade_members"][major].append(label)

    # Count total profiles per major clade (will be filled by caller)
    return hierarchy


# ---------------------------------------------------------------------------
# 4. Depth Filtering
# ---------------------------------------------------------------------------

def compute_depth_threshold(resolution_log: pd.DataFrame, percentile: int = 10) -> int:
    """Compute the P(percentile) depth threshold from resolved labels."""
    resolved = resolution_log[resolution_log["depth"] > 0]
    if resolved.empty:
        log.warning("No resolved labels with depth > 0, skipping depth filtering")
        return 0

    threshold = int(resolved["depth"].quantile(percentile / 100.0))
    log.info(
        "Depth stats: min=%d, P10=%d, median=%d, P90=%d, max=%d (using P%d=%d as threshold)",
        resolved["depth"].min(),
        threshold,
        int(resolved["depth"].median()),
        int(resolved["depth"].quantile(0.9)),
        resolved["depth"].max(),
        percentile,
        threshold,
    )
    return threshold


def filter_shallow_labels(
    haplogroups: pd.Series, 
    resolution_log: pd.DataFrame, 
    threshold: int,
    kit_numbers: pd.Series = None
) -> tuple[pd.Series, pd.DataFrame]:
    """
    Filters out profiles with haplogroups shallower than the given threshold.
    Golden cases are always kept.

    Args:
        haplogroups: Series of haplogroup labels for all profiles.
        resolution_log: DataFrame containing resolution details for each unique haplogroup.
        threshold: Minimum depth required for a haplogroup to be kept.

    Returns:
        - keep_mask: Boolean Series indicating which profiles to keep.
        - dropped_log: DataFrame with details of dropped profiles.
    """
    if threshold <= 0:
        # Keep all if threshold is 0 or negative
        log.info("Depth threshold is %d, skipping depth filtering.", threshold)
        return pd.Series([True] * len(haplogroups), index=haplogroups.index), pd.DataFrame()

    # Map haplogroups to their depths from the resolution log
    depth_map = dict(zip(resolution_log["original"], resolution_log["depth"]))
    profile_depths = haplogroups.map(depth_map).fillna(-1).astype(int)

    # Create a mask for profiles to keep
    # 1. Keep if depth is >= threshold
    # 2. Always keep GOLDEN_CASES (haplogroups)
    # 3. Always keep GOLDEN_KITS (specific profiles)
    
    keep_mask = (profile_depths >= threshold) | haplogroups.isin(GOLDEN_CASES)
    
    if kit_numbers is not None:
        golden_kits_mask = kit_numbers.isin(GOLDEN_KITS)
        if golden_kits_mask.any():
            log.info("Rescuing %d profiles via GOLDEN_KITS whitelist", golden_kits_mask.sum())
            keep_mask = keep_mask | golden_kits_mask
    drop_mask = ~keep_mask

    # Create a log for dropped profiles
    dropped_profiles = haplogroups[drop_mask]
    dropped_log_records = []
    for original_hg in dropped_profiles.unique():
        count = (dropped_profiles == original_hg).sum()
        depth = depth_map.get(original_hg, -1)
        dropped_log_records.append({
            "haplogroup": original_hg,
            "depth": depth,
            "count": count,
            "reason": f"Depth {depth} < threshold {threshold}" if original_hg not in GOLDEN_CASES else "Golden case but still dropped (should not happen)",
        })
    dropped_log = pd.DataFrame(dropped_log_records)

    log.info(
        "Depth filtering (threshold=%d): keeping %d / %d profiles, dropping %d",
        threshold,
        keep_mask.sum(),
        len(haplogroups),
        drop_mask.sum(),
    )

    return keep_mask, dropped_log



# ---------------------------------------------------------------------------
# 4.5. Quality Filtering (Low Marker Count)
# ---------------------------------------------------------------------------

def filter_low_quality_profiles(
    markers_df: pd.DataFrame,
    threshold: int,
    kit_numbers: pd.Series = None
) -> tuple[pd.Series, pd.DataFrame]:
    """
    Filter profiles with fewer than `threshold` non-sentinel features.
    
    Approximation logic:
    - Y12 panel ~ 14 features (10 single + 1 multi*4)
    - Y25 panel ~ 29 features (17 single + 3 multi*4)
    - Y37 panel ~ 41 features (25 single + 4 multi*4)
    
    A threshold of 37 safely excludes Y12 and Y25 while keeping Y37+.
    """
    if threshold <= 0:
        log.info("Quality threshold is %d, skipping low-quality filtering.", threshold)
        return pd.Series([True] * len(markers_df), index=markers_df.index), pd.DataFrame()

    log.info("Filtering low-quality profiles (min_features=%d)...", threshold)
    
    # Count valid features per row (values != MISSING_SENTINEL)
    valid_counts = (markers_df != MISSING_SENTINEL).sum(axis=1)
    
    keep_mask = valid_counts >= threshold
    
    if kit_numbers is not None:
        golden_kits_mask = kit_numbers.isin(GOLDEN_KITS)
        if golden_kits_mask.any():
            rescued = golden_kits_mask & (~keep_mask)
            if rescued.any():
                log.info("Rescuing %d low-quality profiles via GOLDEN_KITS", rescued.sum())
            keep_mask = keep_mask | golden_kits_mask

    drop_mask = ~keep_mask
    dropped_count = drop_mask.sum()
    
    dropped_log = pd.DataFrame()
    if dropped_count > 0:
        dropped_ids = kit_numbers[drop_mask] if kit_numbers is not None else pd.Series(["unknown"] * dropped_count)
        dropped_log = pd.DataFrame({
            "kit_number": dropped_ids.values,
            "valid_features": valid_counts[drop_mask].values,
            "threshold": threshold,
            "reason": "Low marker count"
        })

    log.info(
        "Quality filtering: keeping %d / %d profiles, dropping %d (%.1f%%)",
        keep_mask.sum(),
        len(markers_df),
        dropped_count,
        100.0 * dropped_count / len(markers_df) if len(markers_df) > 0 else 0
    )
    
    return keep_mask, dropped_log


# ---------------------------------------------------------------------------
# 4.6. Outlier Purging (MAD + ASD)
# ---------------------------------------------------------------------------

try:
    from deepy.utils import get_robust_modal, calculate_avg_distance, detect_outliers_mad
except ImportError:
    # If running as script, maybe deepy is not in path?
    sys.path.append(str(Path(__file__).parent))
    from deepy.utils import get_robust_modal, calculate_avg_distance, detect_outliers_mad

def purge_outliers_mad(
    markers_df: pd.DataFrame,
    haplogroups: pd.Series,
    kit_numbers: pd.Series,
    mad_threshold: float = 3.5,
    min_samples: int = 5
) -> tuple[pd.Series, pd.DataFrame]:
    """
    Remove outliers from each haplogroup using MAD on genetic distance to modal.
    Only processes groups with >= min_samples.
    """
    if mad_threshold <= 0:
        log.info("MAD threshold is %.1f, skipping outlier purging.", mad_threshold)
        return pd.Series([True] * len(markers_df), index=markers_df.index), pd.DataFrame()

    log.info("Purging outliers (MAD=%.1f, min_samples=%d)...", mad_threshold, min_samples)
    
    unique_hgs = haplogroups.unique()
    drop_indices = []
    log_records = []
    
    processed_count = 0
    total_outliers = 0
    
    # Iterate over each haplogroup
    for hg in unique_hgs:
        mask = haplogroups == hg
        count = mask.sum()
        
        if count < min_samples:
            continue
            
        processed_count += 1
        
        # Get subset (keep original index to map back)
        subset_df = markers_df[mask]
        subset_kits = kit_numbers[mask]
        
        # Calculate robust modal (Median)
        modal = get_robust_modal(subset_df)
        
        # Calculate distances
        distances = calculate_avg_distance(subset_df, modal)
        
        # Detect outliers
        outlier_mask = detect_outliers_mad(distances, threshold_sigma=mad_threshold)
        
        if outlier_mask.any():
            # Respect GOLDEN_KITS
            current_kits = subset_kits[outlier_mask]
            is_golden = current_kits.isin(GOLDEN_KITS)
            
            # Filter actual drops (outliers that are NOT golden)
            actual_drops = outlier_mask & (~is_golden.values)
            
            if actual_drops.any():
                local_drop_indices = subset_df.index[actual_drops]
                drop_indices.extend(local_drop_indices)
                
                # Log details
                for idx in local_drop_indices:
                    log_records.append({
                        "kit_number": kit_numbers.at[idx],
                        "haplogroup": hg,
                        "distance": distances.at[idx],
                        "reason": f"Distance {distances.at[idx]:.2f} > MAD limit",
                        "mad_threshold": mad_threshold
                    })
                
                total_outliers += len(local_drop_indices)

    # Create keep mask - default True
    full_mask = pd.Series([True] * len(markers_df), index=markers_df.index)
    if drop_indices:
        full_mask.loc[drop_indices] = False
    
    dropped_log = pd.DataFrame(log_records)
    
    log.info(
        "Outlier purging: scanned %d groups, dropped %d outliers from %d profiles (%.2f%%)",
        processed_count,
        total_outliers,
        len(markers_df),
        100.0 * total_outliers / len(markers_df) if len(markers_df) > 0 else 0
    )
    
    return full_mask, dropped_log





# ---------------------------------------------------------------------------
# 4.6. Outlier Purging (MAD + ASD)
# ---------------------------------------------------------------------------

try:
    from deepy.utils import get_robust_modal, calculate_avg_distance, detect_outliers_mad
except ImportError:
    # If running as script, maybe deepy is not in path?
    sys.path.append(str(Path(__file__).parent))
    from deepy.utils import get_robust_modal, calculate_avg_distance, detect_outliers_mad

def purge_outliers_mad(
    markers_df: pd.DataFrame,
    haplogroups: pd.Series,
    kit_numbers: pd.Series,
    mad_threshold: float = 3.5,
    min_samples: int = 5
) -> tuple[pd.Series, pd.DataFrame]:
    """
    Remove outliers from each haplogroup using MAD on genetic distance to modal.
    Only processes groups with >= min_samples.
    """
    if mad_threshold <= 0:
        log.info("MAD threshold is %.1f, skipping outlier purging.", mad_threshold)
        return pd.Series([True] * len(markers_df), index=markers_df.index), pd.DataFrame()

    log.info("Purging outliers (MAD=%.1f, min_samples=%d)...", mad_threshold, min_samples)
    
    unique_hgs = haplogroups.unique()
    drop_indices = []
    log_records = []
    
    processed_count = 0
    total_outliers = 0
    
    # Iterate over each haplogroup using groupby (O(N) instead of O(N^2))
    # haplogroups is aligned with markers_df
    # We group markers_df by haplogroups
    
    for hg, subset_df in markers_df.groupby(haplogroups):
        # subset_df preserves original index
        count = len(subset_df)
        
        if count < min_samples:
            continue
            
        processed_count += 1
        
        # Get corresponding kits
        subset_kits = kit_numbers.loc[subset_df.index]
        
        # Calculate robust modal (Median)
        modal = get_robust_modal(subset_df)

        
        # Calculate distances
        distances = calculate_avg_distance(subset_df, modal)
        
        # Detect outliers
        outlier_mask = detect_outliers_mad(distances, threshold_sigma=mad_threshold)
        
        if outlier_mask.any():
            # Respect GOLDEN_KITS
            # outlier_mask is boolean of length len(subset_df)
            # current_kits is subset where outlier_mask is True
            current_kits = subset_kits[outlier_mask]
            is_golden = current_kits.isin(GOLDEN_KITS)
            
            # Filter actual drops (outliers that are NOT golden)
            # We need a mask of length len(subset_df)
            actual_drops = outlier_mask.copy()
            # Set False for golden kits (keep them)
            # We only update the True positions
            actual_drops[outlier_mask] = ~is_golden

            if actual_drops.any():
                local_drop_indices = subset_df.index[actual_drops]
                drop_indices.extend(local_drop_indices)
                
                # Log details
                for idx in local_drop_indices:
                    log_records.append({
                        "kit_number": kit_numbers.at[idx],
                        "haplogroup": hg,
                        "distance": distances.at[idx],
                        "reason": f"Distance {distances.at[idx]:.2f} > MAD limit",
                        "mad_threshold": mad_threshold
                    })
                
                total_outliers += len(local_drop_indices)

    # Create keep mask - default True
    full_mask = pd.Series([True] * len(markers_df), index=markers_df.index)
    if drop_indices:
        full_mask.loc[drop_indices] = False
    
    dropped_log = pd.DataFrame(log_records)
    
    log.info(
        "Outlier purging: scanned %d groups, dropped %d outliers from %d profiles (%.2f%%)",
        processed_count,
        total_outliers,
        len(markers_df),
        100.0 * total_outliers / len(markers_df) if len(markers_df) > 0 else 0
    )
    
    return full_mask, dropped_log


# ---------------------------------------------------------------------------
# 4.7. Panel-Based Augmentation (DeepY V4)
# ---------------------------------------------------------------------------

try:
    from deepy.panels import PANELS
except ImportError:
    # Fallback/Local import
    sys.path.append(str(Path(__file__).parent))
    from deepy.panels import PANELS

def augment_with_masked_clones(
    markers_df: pd.DataFrame,
    haplogroups: pd.Series,
    kit_numbers: pd.Series,
    profile_ids: pd.Series
) -> tuple[pd.DataFrame, pd.Series, pd.Series, pd.Series]:
    """
    Generate synthetic clones for high-coverage profiles by masking them 
    to Y37 and Y67 panels. This helps the model learn to predict deep 
    clades even when input data is truncated (Undertyped Bias fix).
    """
    log.info("Starting Panel-Based Augmentation (Y37/Y67 clones)...")
    
    # 1. Map panel loci to dataframe columns
    # Multi-copy markers (DYS385) have suffixes (_min, _max, ...)
    # Start with all cols
    all_cols = set(markers_df.columns)
    
    panel_cols_map = {}
    for panel_name in ["Y37", "Y67"]:
        loci = PANELS.get(panel_name, set())
        # Find matching columns
        cols = []
        for locus in loci:
            # Exact match
            if locus in all_cols:
                cols.append(locus)
            # Suffix match (DYS385_min, etc)
            for suffix in ["_min", "_max", "_mean", "_count"]:
                variant = f"{locus}{suffix}"
                if variant in all_cols:
                    cols.append(variant)
        panel_cols_map[panel_name] = set(cols)
        
    augmented_dfs = [markers_df]
    augmented_hgs = [haplogroups]
    augmented_kits = [kit_numbers]
    augmented_ids = [profile_ids]
    
    input_count = len(markers_df)
    clones_created = 0

    # 2. Generate clones
    # Criteria: To generate Y67 clone, source must have reasonable coverage (>50 features)
    # Criteria: To generate Y37 clone, source must have reasonable coverage (>25 features)
    
    valid_counts = (markers_df != MISSING_SENTINEL).sum(axis=1)
    
    # --- Y67 Clones ---
    # Source must be > Y67 (e.g. Y111 or WGS). Cutoff ~70 features.
    mask_y67_source = valid_counts >= 70
    if mask_y67_source.any():
        source_df = markers_df[mask_y67_source].copy()
        
        # Mask out columns NOT in Y67
        y67_cols = panel_cols_map["Y67"]
        cols_to_mask = [c for c in markers_df.columns if c not in y67_cols]
        
        if cols_to_mask:
            source_df[cols_to_mask] = MISSING_SENTINEL
            
        # Append
        augmented_dfs.append(source_df)
        augmented_hgs.append(haplogroups[mask_y67_source])
        augmented_kits.append(kit_numbers[mask_y67_source] + "_Y67")
        # Shift synthetic IDs to avoid collision (assuming IDs are < 10M)
        augmented_ids.append(profile_ids[mask_y67_source] + 10_000_000)
        
        clones_created += len(source_df)

    # --- Y37 Clones ---
    # Source must be > Y37 (e.g. Y67, Y111). Cutoff ~40 features.
    mask_y37_source = valid_counts >= 40
    if mask_y37_source.any():
        source_df = markers_df[mask_y37_source].copy()
        
        # Mask out columns NOT in Y37
        y37_cols = panel_cols_map["Y37"]
        cols_to_mask = [c for c in markers_df.columns if c not in y37_cols]
        
        if cols_to_mask:
            source_df[cols_to_mask] = MISSING_SENTINEL
            
        augmented_dfs.append(source_df)
        augmented_hgs.append(haplogroups[mask_y37_source])
        augmented_kits.append(kit_numbers[mask_y37_source] + "_Y37")
        augmented_ids.append(profile_ids[mask_y37_source] + 20_000_000)
        
        clones_created += len(source_df)

    # Concatenate
    final_markers = pd.concat(augmented_dfs, ignore_index=True)
    final_hgs = pd.concat(augmented_hgs, ignore_index=True)
    final_kits = pd.concat(augmented_kits, ignore_index=True)
    final_ids = pd.concat(augmented_ids, ignore_index=True)
    
    log.info(
        "Augmentation complete: +%d clones generated. Total: %d -> %d profiles.",
        clones_created, input_count, len(final_markers)
    )
    
    return final_markers, final_hgs, final_kits, final_ids


# ---------------------------------------------------------------------------
# 5. Main Pipeline
# ---------------------------------------------------------------------------

def run_pipeline(
    db_params: dict,
    output_path: str = "curated_training_data.parquet",
    resolve_haplo: bool = True,
    depth_percentile: int = 0,  # 0 = disabled. ancestry_chain handles depth naturally
    min_markers: int = 12,     # Y12 minimum — keep all panels for base clade classification
    outlier_sigma: float = 3.5,
    augment_panels: bool = False,
    load_resolution_path: str = None,
) -> pd.DataFrame:
    """Run the full data curation pipeline."""

    # Step 1: Extract
    raw_df = extract_from_db(db_params)
    haplogroups = raw_df["haplogroup"].copy()
    profile_ids = raw_df["id"].copy()
    kit_numbers = raw_df["kit_number"].copy() if "kit_number" in raw_df.columns else profile_ids.copy()

    # Step 2: Normalize markers
    markers_df = normalize_markers(raw_df)

    # Step 2.5: Quality Filtering (Drop < 37 markers)
    # Applied immediately after normalization to remove noise early
    keep_quality, dropped_quality_log = filter_low_quality_profiles(
        markers_df, 
        min_markers, 
        kit_numbers=kit_numbers
    )
    
    # Apply quality mask
    markers_df = markers_df[keep_quality].reset_index(drop=True)
    haplogroups = haplogroups[keep_quality].reset_index(drop=True)
    profile_ids = profile_ids[keep_quality].reset_index(drop=True)
    kit_numbers = kit_numbers[keep_quality].reset_index(drop=True)
    # Also filter raw_df just in case it's used later (it's not, but good practice)
    raw_df = raw_df[keep_quality].reset_index(drop=True)

    # Save quality drop log
    output_dir = Path(output_path).parent
    output_dir.mkdir(parents=True, exist_ok=True)
    
    if not dropped_quality_log.empty:
        drop_q_path = output_dir / "dropped_low_quality.csv"
        dropped_quality_log.to_csv(drop_q_path, index=False)
        log.info("Saved low-quality drop log to %s", drop_q_path)

    # Step 3: Resolve haplogroups (optional — requires Haplo API running)
    resolution_log = pd.DataFrame()
    
    if load_resolution_path and Path(load_resolution_path).exists():
        # Load pre-computed resolution log (skip slow API calls)
        log.info("Loading pre-computed resolution from %s", load_resolution_path)
        resolution_log = pd.read_csv(load_resolution_path)
        
        # Parse ancestry_chain from CSV string (stored as Python list repr with single quotes)
        if "ancestry_chain" in resolution_log.columns:
            import ast
            def _parse_chain(x):
                if not isinstance(x, str) or not x.strip():
                    return []
                try:
                    return ast.literal_eval(x)
                except (ValueError, SyntaxError):
                    try:
                        return json.loads(x)
                    except (json.JSONDecodeError, TypeError):
                        return []
            resolution_log["ancestry_chain"] = resolution_log["ancestry_chain"].apply(_parse_chain)
        
        # Map haplogroups to canonical names
        canon_map = dict(zip(resolution_log["original"], resolution_log["canonical"]))
        haplogroups = haplogroups.map(lambda x: canon_map.get(x, x))
        log.info("Loaded %d resolution entries, mapped haplogroups to canonical names", len(resolution_log))
    elif resolve_haplo:
        try:
            # Quick health check
            resp = httpx.get(f"{HAPLO_API}/health", timeout=3.0)
            if resp.status_code == 200:
                haplogroups, resolution_log = resolve_haplogroups(haplogroups)
            else:
                log.warning("Haplo API not healthy (status=%d), skipping resolution", resp.status_code)
        except Exception as e:
            log.warning("Haplo API not available (%s), skipping resolution", str(e)[:60])

    # Step 4: Depth filtering
    dropped_depth_log = pd.DataFrame()
    if not resolution_log.empty:
        threshold = compute_depth_threshold(resolution_log, depth_percentile)
        keep_depth, dropped_depth_log = filter_shallow_labels(
            haplogroups, 
            resolution_log, 
            threshold,
            kit_numbers=kit_numbers
        )
        
        # Apply mask to ALL parallel series
        markers_df = markers_df[keep_depth].reset_index(drop=True)
        haplogroups = haplogroups[keep_depth].reset_index(drop=True)
        profile_ids = profile_ids[keep_depth].reset_index(drop=True)
        kit_numbers = kit_numbers[keep_depth].reset_index(drop=True)

        if not dropped_depth_log.empty:
            drop_d_path = output_dir / "dropped_shallow_profiles.csv"
            dropped_depth_log.to_csv(drop_d_path, index=False)
            log.info("Saved shallow profiles log to %s (%d profiles)", drop_d_path, len(dropped_depth_log))
            
    if not resolution_log.empty:
        res_path = output_dir / "resolution_log.csv"
        resolution_log.to_csv(res_path, index=False)
        log.info("Saved resolution log to %s", res_path)

    # Step 4.6: Outlier Purging (MAD)
    # Applied AFTER depth filtering for robust modals within valid groups
    dropped_outlier_log = pd.DataFrame()
    if outlier_sigma > 0:
        keep_outliers, dropped_outlier_log = purge_outliers_mad(
            markers_df,
            haplogroups,
            kit_numbers,
            mad_threshold=outlier_sigma,
            min_samples=5
        )
        
        # Apply mask
        markers_df = markers_df[keep_outliers].reset_index(drop=True)
        haplogroups = haplogroups[keep_outliers].reset_index(drop=True)
        profile_ids = profile_ids[keep_outliers].reset_index(drop=True)
        kit_numbers = kit_numbers[keep_outliers].reset_index(drop=True)
        
        if not dropped_outlier_log.empty:
            drop_o_path = output_dir / "dropped_outliers.csv"
            dropped_outlier_log.to_csv(drop_o_path, index=False)
            log.info("Saved outlier log to %s (%d profiles)", drop_o_path, len(dropped_outlier_log))

    # Step 4.7: Panel-Based Augmentation (DeepY V4)
    # Applied last, before saving.
    if augment_panels:
        markers_df, haplogroups, kit_numbers, profile_ids = augment_with_masked_clones(
            markers_df,
            haplogroups,
            kit_numbers,
            profile_ids
        )

    # Step 5: Assemble final dataset
    result = markers_df.copy()
    result["haplogroup"] = haplogroups.values
    result["profile_id"] = profile_ids.values
    result["kit_number"] = kit_numbers.values

    # Add major_clade column
    if not resolution_log.empty and "major_clade" in resolution_log.columns:
        # Use CANONICAL name as key, because haplogroups series is already resolved
        major_map = dict(zip(resolution_log["canonical"], resolution_log["major_clade"]))
        chain_map = dict(zip(resolution_log["canonical"], resolution_log["ancestry_chain"]))
        
        result["major_clade"] = result["haplogroup"].map(
            lambda x: major_map.get(x, str(x)[0] if x else "?")
        )
        result["ancestry_chain"] = result["haplogroup"].map(
            lambda x: chain_map.get(x, [])
        )
    else:
        result["major_clade"] = result["haplogroup"].apply(
            lambda x: str(x)[0] if x else "?"
        )
        result["ancestry_chain"] = [[] for _ in range(len(result))]

    # Save hierarchy map
    if not resolution_log.empty:
        hierarchy = build_hierarchy_map(resolution_log)
        major_counts = result["major_clade"].value_counts().to_dict()
        hierarchy["major_clade_counts"] = major_counts
        hierarchy_path = output_dir / "haplogroup_hierarchy.json"
        with open(hierarchy_path, "w") as f:
            json.dump(hierarchy, f, indent=2, ensure_ascii=False)
        log.info("Saved hierarchy map to %s (%d major clades)", hierarchy_path, len(major_counts))

    # Save
    result.to_parquet(output_path, index=False)
    log.info(
        "✅ Curated dataset saved to %s: %d profiles, %d features, %d unique haplogroups",
        output_path,
        len(result),
        len(markers_df.columns),
        result["haplogroup"].nunique(),
    )

    # Summary stats
    log.info("Major haplogroup distribution (hierarchical):")
    for major, count in result["major_clade"].value_counts().head(15).items():
        unique_sub = result[result["major_clade"] == major]["haplogroup"].nunique()
        log.info("  %s: %d profiles (%d unique subclades, %.1f%%)", major, count, unique_sub, 100.0 * count / len(result))

    return result


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def main():
    parser = argparse.ArgumentParser(description="DeepY Data Curation Pipeline")
    parser.add_argument("--output", "-o", default="curated_training_data.parquet", help="Output parquet path")
    parser.add_argument("--db-host", default="localhost", help="PostgreSQL host")
    parser.add_argument("--db-port", type=int, default=5432, help="PostgreSQL port")
    parser.add_argument("--db-name", default="ystr_matcher", help="Database name")
    parser.add_argument("--db-user", default="postgres", help="Database user")
    parser.add_argument("--db-pass", default="secure_password", help="Database password")
    parser.add_argument("--no-resolve", action="store_true", help="Skip haplogroup resolution via Haplo API")
    parser.add_argument("--depth-percentile", type=int, default=0, help="Depth percentile threshold (default: 0 = disabled, ancestry_chain handles depth)")
    parser.add_argument("--min-markers", type=int, default=12, help="Minimum valid markers/features (default: 12 for Y12+)")
    parser.add_argument("--outlier-sigma", type=float, default=3.5, help="Outlier detection MAD sigma (default: 3.5)")
    parser.add_argument("--augment-panels", action="store_true", help="Enable panel-based data augmentation (Y37/Y67 clones)")
    parser.add_argument("--load-resolution", help="Path to existing resolution_log.csv to skip API calls")
    args = parser.parse_args()

    db_params = {
        "host": args.db_host,
        "port": args.db_port,
        "dbname": args.db_name,
        "user": args.db_user,
        "password": args.db_pass,
    }

    run_pipeline(
        db_params=db_params,
        output_path=args.output,
        resolve_haplo=not args.no_resolve,
        depth_percentile=args.depth_percentile,
        min_markers=args.min_markers,
        outlier_sigma=args.outlier_sigma,
        augment_panels=args.augment_panels,
        load_resolution_path=args.load_resolution,
    )


if __name__ == "__main__":
    main()
