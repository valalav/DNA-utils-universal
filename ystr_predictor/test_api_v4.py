import requests
import json

url = "http://localhost:9004/api/predict/v3"
payload = {"kit_number": "39625", "beam_width": 3}

try:
    response = requests.post(url, json=payload)
    if response.status_code == 200:
        data = response.json()
        print(json.dumps(data, indent=2))
        
        # Check for arbitration info in the path
        has_arbitration = any("arbitration_info" in step for step in data.get("path", []))
        if has_arbitration:
            print("\n✅ Arbitration info found in response path.")
        else:
            print("\n⚠️ No arbitration info found in response path (might be expected if no override triggered, but for 39625 it should).")
            
    else:
        print(f"Error: {response.status_code}")
        print(response.text)
except Exception as e:
    print(f"Request failed: {e}")
