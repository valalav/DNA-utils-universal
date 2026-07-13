import json

t = json.load(open('models/deepy_v4_prod/tree_structure.json'))
q = [t]
c = 0
m = 0
max_depth = 0

def walk(node, depth=0):
    global c, m, max_depth
    c += 1
    if depth > max_depth:
        max_depth = depth
    if node.get('model_path') is not None:
        m += 1
    for child in node.get('children', {}).values():
        walk(child, depth + 1)

walk(t)
print(f"Total nodes: {c}")
print(f"Nodes with models: {m}")
print(f"Max tree depth: {max_depth}")
