import pandas as pd
import sys

files = ['ystr_predictor/curated_training_data.parquet', 'ystr_predictor/curated_training_data_v3.parquet']
for f in files:
    try:
        print(f"Checking {f}...")
        df = pd.read_parquet(f, columns=['kit_number', 'haplogroup', 'major_clade', 'ancestry_chain'])
        row = df[df['kit_number'] == '55520']
        if not row.empty:
            print(f"--- Kit 55520 Data in {f} ---")
            print(f"Haplogroup: {row.iloc[0]['haplogroup']}")
            print(f"Chain: {row.iloc[0]['ancestry_chain']}")
            sys.exit(0)
    except Exception as e:
        print(f"Error reading {f}: {e}")
