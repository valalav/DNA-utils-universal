import joblib
import sys
import json
from pathlib import Path

# Path to models
MODELS_DIR = Path("ystr_predictor/models/deepy_v3")

def get_node_model_path(node_name):
    with open(MODELS_DIR / "tree_structure.json") as f:
        tree = json.load(f)
    
    # Simple BFS to find node
    queue = [tree]
    while queue:
        curr = queue.pop(0)
        if curr.get("name") == node_name:
            return curr
        for child in curr.get("children", {}).values():
            queue.append(child)
    return None

node_name = "J-Y17949"
node_data = get_node_model_path(node_name)

if not node_data:
    print(f"Node {node_name} not found in tree")
    sys.exit(1)

le_path = node_data.get("le_path")
if not le_path:
    print(f"Node {node_name} has no model (Leaf or too small)")
    sys.exit(0)

le = joblib.load(MODELS_DIR / le_path)
print(f"Node: {node_name}")
print(f"Classes: {le.classes_}")

if "J-FGC35461" in le.classes_:
    print("✅ J-FGC35461 IS in the model classes.")
else:
    print("❌ J-FGC35461 is NOT in the model classes.")
