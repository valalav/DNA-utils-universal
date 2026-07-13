import json
import sys

def check_node():
    try:
        with open('ystr_predictor/models/deepy_v3/tree_structure.json') as f:
            tree = json.load(f)
            
        queue = [tree]
        while queue:
            node = queue.pop(0)
            if node.get('name') == 'J-FGC34168':
                print(f"Node: {node.get('name')}")
                print(f"Model Path: {node.get('model_path')}")
                print(f"Children: {list(node.get('children', {}).keys())}")
                return
            for child in node.get('children', {}).values():
                queue.append(child)
                
        print("Node J-FGC35461 not found")
    except Exception as e:
        print(f"Error: {e}")

check_node()
