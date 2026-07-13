
import pandas as pd
import json
import numpy as np

def inspect():
    print("Loading modals.json...")
    with open("modals.json", "r") as f:
        modals = json.load(f)
        
    print(f"Loaded {len(modals)} modals.")
    
    # Check R-M269
    node = "R-M269"
    if node in modals:
        print(f"\nModal for {node}:")
        m = modals[node]
        # Print first 5 markers
        print({k: m[k] for k in list(m.keys())[:5]})
    else:
        print(f"Node {node} not found in modals.")

    # Check a deep clade
    node = "R-L23"
    if node in modals:
        print(f"\nModal for {node}:")
        m = modals[node]
        print({k: m[k] for k in list(m.keys())[:5]})

    # Check a leaf
    node = "R-M222"
    if node in modals:
        print(f"\nModal for {node}:")
        m = modals[node]
        print({k: m[k] for k in list(m.keys())[:5]})

if __name__ == "__main__":
    inspect()
