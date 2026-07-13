
import pandas as pd
from pathlib import Path

base_path = "test_base.parquet"
aug_path = "test_aug.parquet"
outlier_path = "dropped_outliers.csv"
quality_path = "dropped_low_quality.csv"

def print_stats(path, name):
    if not Path(path).exists():
        print(f"{name}: File not found")
        return
    
    if path.endswith(".parquet"):
        df = pd.read_parquet(path)
    else:
        df = pd.read_csv(path)
        
    print(f"--- {name} ({path}) ---")
    print(f"Rows: {len(df)}")
    
    # Check for augmentation artifacts
    if "profile_id" in df.columns:
         # Augmentation adds clones with IDs + 10M/20M
         # IDs are usually integers.
         try:
             ids = df["profile_id"].astype(int)
             clones_y67 = ids[(ids >= 10000000) & (ids < 20000000)]
             clones_y37 = ids[(ids >= 20000000)]
             if len(clones_y67) > 0 or len(clones_y37) > 0:
                 print(f"Synthetic Clones (Total): {len(clones_y67) + len(clones_y37)}")
                 print(f"  Y67 Clones: {len(clones_y67)}")
                 print(f"  Y37 Clones: {len(clones_y37)}")
         except:
             pass

    if "major_clade" in df.columns:
        print("Top 5 Major Clades:")
        print(df["major_clade"].value_counts().head(5))
    elif "haplogroup" in df.columns:
        # Approximate major clade if resolution didn't run
        print("Top 5 Major Clades (Approx):")
        print(df["haplogroup"].astype(str).str[0].value_counts().head(5))

print_stats(base_path, "Baseline Dataset")
print_stats(aug_path, "Augmented Dataset")
print_stats(outlier_path, "Dropped Outliers")
print_stats(quality_path, "Dropped Low Quality")
