#!/usr/bin/env python3
"""Quick verify curated_training_data.parquet"""
import pandas as pd
df = pd.read_parquet('curated_training_data.parquet')
print(f'Shape: {df.shape}')
print(f'Columns: {list(df.columns)[:10]}... total={len(df.columns)}')
print(f'Meta: {[c for c in ["haplogroup","profile_id","major_clade"] if c in df.columns]}')

# Profile 55520
g = df[df['profile_id'] == 55520]
if not g.empty:
    r = g.iloc[0]
    print(f'\n=== Profile 55520 ===')
    print(f'  HG={r["haplogroup"]}, major={r["major_clade"]}')
    nm = {k:v for k,v in r.items() if k not in ['haplogroup','profile_id','major_clade'] and v != -1.0}
    print(f'  Non-sentinel: {len(nm)} markers: {dict(list(nm.items())[:8])}')

# Sentinel stats
data = df.drop(['haplogroup','profile_id','major_clade'], axis=1, errors='ignore')
sent = (data == -1.0).mean()
print(f'\nSentinel avg: {sent.mean():.2%}, all-sentinel rows: {(data == -1.0).all(axis=1).sum()}')

# Multi-copy
mc = [c for c in df.columns if '_min' in c or '_max' in c or '_mean' in c or '_count' in c]
print(f'Multi-copy features: {len(mc)}, examples: {mc[:8]}')
