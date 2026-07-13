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


    return keep_mask, dropped

# ... (main pipeline)

    # Step 4: Depth filtering
    if not resolution_log.empty:
        threshold = compute_depth_threshold(resolution_log, depth_percentile)
        keep_mask, dropped_log = filter_shallow_labels(
            markers_df, haplogroups, resolution_log, threshold,
        )
        
        # Apply mask to ALL parallel series
        markers_df = markers_df[keep_mask].reset_index(drop=True)
        haplogroups = haplogroups[keep_mask].reset_index(drop=True)
        profile_ids = profile_ids[keep_mask].reset_index(drop=True)
        kit_numbers = kit_numbers[keep_mask].reset_index(drop=True)


# ---------------------------------------------------------------------------
# 5. Main Pipeline
# ---------------------------------------------------------------------------

def run_pipeline(
    db_params: dict,
    output_path: str = "curated_training_data.parquet",
    resolve_haplo: bool = True,
    depth_percentile: int = 10,
) -> pd.DataFrame:
    """Run the full data curation pipeline."""

    # Step 1: Extract
    raw_df = extract_from_db(db_params)
    haplogroups = raw_df["haplogroup"].copy()
    profile_ids = raw_df["id"].copy()
    kit_numbers = raw_df["kit_number"].copy() if "kit_number" in raw_df.columns else profile_ids.copy()

    # Step 2: Normalize markers
    markers_df = normalize_markers(raw_df)

    # Step 3: Resolve haplogroups (optional — requires Haplo API running)
    resolution_log = pd.DataFrame()
    if resolve_haplo:
        try:
            # Quick health check
            resp = httpx.get(f"{HAPLO_API}/health", timeout=3.0)
            if resp.status_code == 200:
                haplogroups, resolution_log = resolve_haplogroups(raw_df["haplogroup"])
            else:
                log.warning("Haplo API not healthy (status=%d), skipping resolution", resp.status_code)
        except Exception as e:
            log.warning("Haplo API not available (%s), skipping resolution", str(e)[:60])

    # Step 4: Depth filtering
    if not resolution_log.empty:
        threshold = compute_depth_threshold(resolution_log, depth_percentile)
        markers_df, haplogroups, dropped_log = filter_shallow_labels(
            markers_df, haplogroups, resolution_log, threshold,
        )
        profile_ids = profile_ids.iloc[markers_df.index] if len(markers_df) < len(profile_ids) else profile_ids
        kit_numbers = kit_numbers.iloc[markers_df.index] if len(markers_df) < len(kit_numbers) else kit_numbers

        # Save audit logs
        output_dir = Path(output_path).parent
        if not resolution_log.empty:
            res_path = output_dir / "resolution_log.csv"
            resolution_log.to_csv(res_path, index=False)
            log.info("Saved resolution log to %s", res_path)
        if not dropped_log.empty:
            drop_path = output_dir / "dropped_shallow_profiles.csv"
            dropped_log.to_csv(drop_path, index=False)
            log.info("Saved dropped profiles log to %s (%d profiles)", drop_path, len(dropped_log))

    # Step 5: Assemble final dataset
    result = markers_df.copy()
    result["haplogroup"] = haplogroups.values
    result["profile_id"] = profile_ids.values
    result["kit_number"] = kit_numbers.values

    # Add major_clade column for backbone training
    # This is CRITICAL: backbone model uses major_clade, expert models use deep haplogroup
    if not resolution_log.empty and "major_clade" in resolution_log.columns:
        major_map = dict(zip(resolution_log["original"], resolution_log["major_clade"]))
        # Also map ancestry chain for recursive training (list of strings)
        chain_map = dict(zip(resolution_log["original"], resolution_log["ancestry_chain"]))
        
        result["major_clade"] = result["haplogroup"].map(
            lambda x: major_map.get(x, str(x)[0] if x else "?")
        )
        # ancestry_chain is stored as list in map (from JSON in log, but here in memory it's list)
        # If it came from CSV load it might be string, but here in run_pipeline it's still fresh.
        # Wait, resolution_log is built from dict memory.
        result["ancestry_chain"] = result["haplogroup"].map(
            lambda x: chain_map.get(x, [])
        )
    else:
        # Fallback: extract first letter
        result["major_clade"] = result["haplogroup"].apply(
            lambda x: str(x)[0] if x else "?"
        )
        result["ancestry_chain"] = [[] for _ in range(len(result))]

    # Save hierarchy map (for trainer to know clade structure)
    output_dir = Path(output_path).parent
    if not resolution_log.empty:
        hierarchy = build_hierarchy_map(resolution_log)
        # Add profile counts per major clade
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

    # Summary stats — hierarchical view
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
    parser.add_argument("--depth-percentile", type=int, default=10, help="Depth percentile threshold (default: 10)")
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
    )


if __name__ == "__main__":
    main()
