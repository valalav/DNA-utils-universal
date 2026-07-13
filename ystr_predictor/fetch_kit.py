#!/usr/bin/env python3
"""Expand raw JSONB markers into ML features and save."""
import json

with open('/tmp/kit_55520_raw.json') as f:
    raw = json.load(f)

print(f"Raw markers: {len(raw)} keys")

expanded = {}
for k, v in raw.items():
    if v is None:
        continue
    sv = str(v).strip()
    if '-' in sv and not sv.startswith('-'):
        parts = sv.split('-')
        try:
            nums = [float(p) for p in parts]
            expanded[f"{k}_min"] = min(nums)
            expanded[f"{k}_max"] = max(nums)
            expanded[f"{k}_mean"] = sum(nums) / len(nums)
            expanded[f"{k}_count"] = float(len(nums))
        except ValueError:
            try:
                expanded[k] = float(sv)
            except ValueError:
                pass
    else:
        try:
            expanded[k] = float(sv)
        except ValueError:
            pass

print(f"Expanded markers: {len(expanded)} features")
with open('/tmp/kit_55520_markers.json', 'w') as f:
    json.dump(expanded, f)
print("Saved to /tmp/kit_55520_markers.json")
