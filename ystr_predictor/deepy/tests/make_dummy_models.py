import catboost as cb
import pandas as pd
import numpy as np
import json
import joblib
from pathlib import Path
from sklearn.preprocessing import LabelEncoder

def make_dummy_models():
    output_dir = Path("models/dummy_v4_test")
    output_dir.mkdir(parents=True, exist_ok=True)
    
    print(f"Creating dummy models in {output_dir}...")

    # 1. Create Dummy Data
    # Features: DYS393, DYS390, DYS19
    X = pd.DataFrame({
        'DYS393': [13, 13, 13, 14, 14, 14, 12, 12, 12],
        'DYS390': [24, 24, 24, 23, 23, 23, 25, 25, 25],
        'DYS19':  [14, 14, 14, 15, 15, 15, 13, 13, 13]
    })
    y = ['A', 'A', 'A', 'B', 'B', 'B', 'C', 'C', 'C']
    
    # 2. Train Root Model
    le = LabelEncoder()
    y_enc = le.fit_transform(y)
    
    model = cb.CatBoostClassifier(iterations=10, depth=2, verbose=False)
    model.fit(X, y_enc)
    
    # 3. Save Artifacts
    model_path = output_dir / "ROOT_model.cbm"
    model.save_model(str(model_path))
    
    le_path = output_dir / "ROOT_le.joblib"
    joblib.dump(le, le_path)
    
    # 4. Create Tree Structure
    tree = {
        "name": "ROOT",
        "depth": 0,
        "samples": 9,
        "model_path": "ROOT_model.cbm",
        "le_path": "ROOT_le.joblib",
        "one_way_next": None,
        "children": {
            "A": {
                "name": "A",
                "depth": 1,
                "samples": 3,
                "model_path": None,
                "le_path": None,
                "children": {}  # Leaf
            },
            "B": {
                "name": "B",
                "depth": 1,
                "samples": 3,
                "model_path": None,
                "le_path": None,
                "children": {}  # Leaf
            },
            "C": {
                "name": "C",
                "depth": 1,
                "samples": 3,
                "model_path": None,
                "le_path": None,
                "children": {}  # Leaf
            }
        }
    }
    
    with open(output_dir / "tree_structure.json", "w") as f:
        json.dump(tree, f, indent=2)
        
    print("Dummy models created successfully.")

if __name__ == "__main__":
    make_dummy_models()
