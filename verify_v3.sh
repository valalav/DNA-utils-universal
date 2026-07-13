#!/bin/bash

# Markers corresponding to J-Y94477 (Pizhinov case - partial markers for test)
# Using features that should trigger deep prediction
PAYLOAD='{
  "markers": {
    "DYS393": 13, 
    "DYS390": 24, 
    "DYS19": 14, 
    "DYS391": 11, 
    "DYS385a": 11, 
    "DYS385b": 14,
    "DYS439": 12, 
    "DYS389i": 12, 
    "DYS392": 11, 
    "DYS389ii": 28
  },
  "beam_width": 3,
  "beamWidth": 3,
  "method": "python_v3"
}'

echo "---------------------------------------------------"
echo "🧬 Testing DeepY V3 API Integration"
echo "---------------------------------------------------"

echo -e "\n1. Testing Direct Service (Port 8081)..."
curl -s -X POST http://localhost:8081/api/predict/v3 \
  -H "Content-Type: application/json" \
  -d "$PAYLOAD" | jq '.'

echo -e "\n---------------------------------------------------"
echo -e "\n2. Testing Backend Integration (Port 9004)..."
curl -s -X POST http://localhost:9004/api/haplogroups/predict \
  -H "Content-Type: application/json" \
  -d "$PAYLOAD" | jq '.'

echo -e "\n---------------------------------------------------"
echo "✅ Done. Check if 'prediction' fields match."
