#!/bin/bash
# Reproduce Golden Case: Pizhinov (Kit 55520)
# Expected result: J-Y94477 (or parent clade J-Z387 -> J-L25 if confidence low)
# Actual result should be verified in output.

echo "=== Reproducing Golden Case 55520 (Pizhinov) ==="
echo "Target: J-Y94477"
python3 deepy/predictor_v2.py --markers-json tests/fixtures/pizhinov.json
