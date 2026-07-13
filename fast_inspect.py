import pandas as pd
import sys

def check_file(path):
    print(f"Checking {path}...")
    try:
        # Try string match
        df = pd.read_parquet(path, columns=['kit_number', 'Haplogroup', 'ancestry_chain'])
        
        # Check types
        print(f"Column types: \n{df.dtypes}")
        
        # Filter in memory (reliable)
        # Check for string '55520'
        row_str = df[df['kit_number'] == '55520']
        if not row_str.empty:
             print(f"Found as string '55520':\n{row_str.iloc[0].to_string()}")
             return

        # Check for int 55520
        # Convert to numeric to be safe
        df_numeric = df.copy()
        df_numeric['kit_num_int'] = pd.to_numeric(df['kit_number'], errors='coerce')
        row_int = df_numeric[df_numeric['kit_num_int'] == 55520]
        if not row_int.empty:
             print(f"Found as int 55520:\n{row_int.iloc[0].to_string()}")
             return
             
        print(f"Kit 55520 NOT found in {len(df)} rows.")

    except Exception as e:
        print(f"Error reading {path}: {e}")

if __name__ == "__main__":
    check_file('/app/curated_training_data.parquet')
    check_file('/app/curated_training_data_v3.parquet')
