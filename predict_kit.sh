#!/bin/bash

# Usage: ./predict_kit.sh <KIT_NUMBER> [BEAM_WIDTH]

KIT=$1
BEAM=${2:-3}

if [ -z "$KIT" ]; then
  echo "Usage: $0 <KIT_NUMBER> [BEAM_WIDTH]"
  exit 1
fi

echo "🔍 Predicting Haplogroup for Kit $KIT (Beam Width: $BEAM)..."
echo "---------------------------------------------------"

RESPONSE=$(curl -s -X POST http://localhost:8081/api/predict/v3 \
  -H "Content-Type: application/json" \
  -d "{
    \"kit_number\": \"$KIT\",
    \"beam_width\": $BEAM
  }")

# Check if jq is installed for pretty printing
if command -v jq &> /dev/null; then
  # Print nicely formatted JSON
  # We extract the main prediction and the path for clarity
  echo "$RESPONSE" | jq -r '
    if .success then
      "🏆 Final Prediction: \(.prediction)\n" +
      "---------------------------------------------------\n" +
      "Path Traversal:\n" +
      (.path | map("\(.node) -> \(.next // "STOP") (Conf: \(.confidence), \(.action))") | join("\n"))
    else
      "❌ Error: " + .reason
    end
  '
else
  # Fallback to raw output
  echo "$RESPONSE"
fi

echo -e "\n---------------------------------------------------"
