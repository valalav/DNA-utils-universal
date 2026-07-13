#!/usr/bin/env python3
"""Trace the path to R-BY65281 and check if R-Z93 is an ancestor."""
import json

tree = json.load(open('models/deepy_v4_prod/tree_structure.json'))

def find_path(node, target_name, path=[]):
    if node.get('name') == target_name:
        return path + [target_name]
    for child_name, child in node.get('children', {}).items():
        result = find_path(child, target_name, path + [node['name']])
        if result:
            return result
    return None

path = find_path(tree, 'R-BY65281')
if path:
    print(f"Path to R-BY65281: {' -> '.join(path)}")
    if 'R-Z93' in path:
        print("\n✅ R-Z93 is an ancestor.")
    else:
        print("\n❌ R-Z93 is NOT in the path.")
