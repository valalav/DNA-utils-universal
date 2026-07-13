import numpy as np
import pandas as pd

MISSING_SENTINEL = -1.0

def get_robust_modal(df: pd.DataFrame) -> pd.Series:
    """
    Calculate median haplotype, ignoring missing values (-1.0).
    Returns Series with marker names as index.
    """
    # Replace sentinel with NaN for calculation
    # Only work on numeric columns (float)
    numeric_df = df.select_dtypes(include=[np.number])
    masked = numeric_df.replace(MISSING_SENTINEL, np.nan)
    
    median = masked.median(axis=0)
    return median.fillna(MISSING_SENTINEL)

def calculate_avg_distance(df: pd.DataFrame, modal: pd.Series) -> pd.Series:
    """
    Calculate Average Absolute Distance (Manhattan) per marker.
    Metric: Sum(|Value - Median|) / Valid_Marker_Count
    
    Returns Series of distances (one per row).
    """
    # Align columns
    common_cols = df.columns.intersection(modal.index)
    if len(common_cols) == 0:
        return pd.Series(0.0, index=df.index)

    df_subset = df[common_cols].select_dtypes(include=[np.number])
    mask_df = df_subset.replace(MISSING_SENTINEL, np.nan)
    
    modal_subset = modal[common_cols].replace(MISSING_SENTINEL, np.nan)
    
    diff = (mask_df - modal_subset).abs()
    
    # Sum differences
    total_dist = diff.sum(axis=1)
    
    # Count valid comparisons (where both are not NaN)
    # diff is NaN if either df value or modal value is NaN
    valid_counts = diff.notna().sum(axis=1)
    
    # Avoid division by zero
    avg_dist = total_dist / valid_counts.replace(0, 1)
    
    # If valid_counts is 0, distance is 0 (undefined/perfect match context)
    avg_dist[valid_counts == 0] = 0.0
    
    return avg_dist

def detect_outliers_mad(distances: pd.Series, threshold_sigma: float = 3.5) -> pd.Series:
    """
    Detect outliers using Median Absolute Deviation (MAD) on distances.
    Returns boolean mask (True = Outlier).
    """
    if len(distances) < 3:
        return pd.Series([False] * len(distances), index=distances.index)

    median_dist = distances.median()
    mad = (distances - median_dist).abs().median()
    
    # If all distances are identical (e.g. 0), mad is 0.
    if mad < 1e-6:
        # If variance is zero, any deviation is technically infinite sigma.
        # But in genetics, strict clones (dist=0) are common.
        # If we have a clone cluster, and one guy has dist=1, is he an outlier?
        # Maybe. 
        # Fallback: if MAD=0, use Mean Absolute Deviation? 
        # Or just accept that strict clusters have no outliers unless they are massive.
        # Let's return False to be safe (conservative purging).
        return pd.Series([False] * len(distances), index=distances.index)
        
    modified_z_score = 0.6745 * (distances - median_dist) / mad
    return modified_z_score > threshold_sigma
