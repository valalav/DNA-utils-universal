import joblib
import sys
import os

model_path = "models/deepy_v2/expert_J.joblib"
le_path = "models/deepy_v2/expert_J_le.joblib"

if not os.path.exists(le_path):
    print(f"LabelEncoder not found at {le_path}")
    sys.exit(1)

try:
    le = joblib.load(le_path)
    print(f"Loaded {le_path}")
    print(f"Classes: {len(le.classes_)}")
    if "J-Y94477" in le.classes_:
        print("✅ J-Y94477 IS in the label encoder!")
    else:
        print("❌ J-Y94477 is NOT in the label encoder.")
        # print("First 10 classes:", le.classes_[:10])
except Exception as e:
    print(f"Error loading LE: {e}")
