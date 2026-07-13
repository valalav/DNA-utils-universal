# c:\projects\DNA-utils-universal\ystr_predictor\app.py
from fastapi import FastAPI, UploadFile, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
import pandas as pd
from typing import Dict, Optional
import logging
from pathlib import Path
from models.hierarchical_predictor import HierarchicalHaploPredictor
from deepy.predictor_v4 import TreePredictor, fetch_kit_markers

logging.basicConfig(level=logging.INFO)

Path("static").mkdir(exist_ok=True)
Path("models/saved").mkdir(exist_ok=True)

app = FastAPI()

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.mount("/static", StaticFiles(directory="static"), name="static")

@app.get("/")
def read_root():
    return {
        "service": "DeepY V4 Predictor API",
        "status": "online",
        "docs": "/docs"
    }

class Markers(BaseModel):
    markers: Dict[str, int]

class MarkersV3(BaseModel):
    markers: Optional[Dict[str, float]] = None
    kit_number: Optional[str] = None
    beam_width: Optional[int] = 3
    start_node: Optional[str] = None

class MarkersV4Tree(BaseModel):
    markers: Optional[Dict[str, float]] = None
    kit_number: Optional[str] = None
    start_node: Optional[str] = None
    beam_width: Optional[int] = 3

predictor = HierarchicalHaploPredictor()
# Initialize DeepY V4 (Production)
try:
    # Use V4 production models
    predictor_v3 = TreePredictor(Path("models/deepy_v4_prod"))
    logging.info("DeepY V4 Predictor loaded.")
except Exception as e:
    logging.error(f"Failed to load DeepY V4 models: {e}")
    predictor_v3 = None

try:
    predictor.load_model()
    logging.info("Legacy Model loaded successfully")
except Exception as e:
    logging.warning(f"Could not load Legacy model: {str(e)}")

@app.post("/api/predict")
async def predict(data: Markers):
    if not predictor.is_trained:
        raise HTTPException(status_code=400, detail="Model not trained")

    try:
        input_df = pd.DataFrame([data.markers])
        
        # DEBUG: Log incoming keys vs expected keys
        if hasattr(predictor.base_scaler, 'feature_names_in_'):
            expected = predictor.base_scaler.feature_names_in_
            incoming = list(data.markers.keys())
            logging.info(f"Incoming markers ({len(incoming)}): {incoming[:5]}...")
            logging.info(f"Expected features ({len(expected)}): {expected[:5]}...")
            
            # Check intersection
            common = set(incoming).intersection(set(expected))
            logging.info(f"Common markers: {len(common)}")
            if len(common) < 10:
                logging.warning(f"CRITICAL: Very few common markers! Incoming sample: {incoming}")

        # Align with training features
        if hasattr(predictor.base_scaler, 'feature_names_in_'):
            feature_names = predictor.base_scaler.feature_names_in_
            # Reindex adds missing columns as NaN
            input_df = input_df.reindex(columns=feature_names)
            
            # Fill NaNs with mean values from scaler
            if hasattr(predictor.base_scaler, 'mean_'):
                # mean_ is an array corresponding to feature_names
                fill_values = dict(zip(feature_names, predictor.base_scaler.mean_))
                input_df = input_df.fillna(fill_values)
            else:
                 # Fallback if no mean (unlikely for StandardScaler)
                 input_df = input_df.fillna(0)

        predictions = predictor.predict(input_df)
        return {"success": True, "predictions": predictions[0]}
    except Exception as e:
        logging.error(f"Prediction error: {str(e)}")
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/predict/v3")
async def predict_v3(data: MarkersV3):
    if not predictor_v3:
        raise HTTPException(status_code=503, detail="DeepY V4 model not loaded")
        
    try:
        # Logic: Merge DB markers (base) + Input markers (override)
        final_markers = {}
        
        if data.kit_number:
            try:
                db_markers, _ = fetch_kit_markers(data.kit_number)
                final_markers.update(db_markers)
                logging.info(f"Fetched {len(db_markers)} markers for kit {data.kit_number}")
            except Exception as e:
                logging.warning(f"Could not fetch markers for kit {data.kit_number}: {e}")

        if data.markers:
            final_markers.update(data.markers)
            
        if not final_markers:
            raise HTTPException(status_code=400, detail="Must provide 'markers' or valid 'kit_number'")
            
        markers = final_markers

        # V4 returns list of candidates: [{"log": [...], "score": ..., "label": ...}]
        candidates = predictor_v3.predict_beam(markers, beam_width=data.beam_width)
        
        if not candidates:
            return {"success": False, "reason": "No paths found"}
            
        # Select best candidate (first one is highest score)
        # Select best candidate (first one is highest score)
        best_path = candidates[0]
        full_log = best_path
        
        # Determine final haplogroup
        final_haplo = "Unknown"
        if full_log:
            last = full_log[-1]
            if last.get("status") in ["advanced", "auto-advance"] or last.get("action") == "auto-advance":
                final_haplo = last.get("next")
            else:
                final_haplo = last.get("node")
        
        return {
            "success": True, 
            "prediction": final_haplo,
            "path": full_log,  # Main path log
            "all_paths": candidates,  # Return all beam candidates for debugging
            "kit_number": data.kit_number
        }
        
    except HTTPException:
        raise
    except Exception as e:
        logging.error(f"DeepY V3 Error: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/predict/v4/tree")
async def predict_v4_tree(data: MarkersV4Tree):
    """Returns full prediction tree with probabilities at each branch."""
    if not predictor_v3:
        raise HTTPException(status_code=503, detail="DeepY V4 model not loaded")
    
    try:
        final_markers = {}
        raw_markers = {}
        
        if data.kit_number:
            try:
                db_markers, db_raw = fetch_kit_markers(data.kit_number)
                final_markers.update(db_markers)
                raw_markers.update(db_raw)
                logging.info(f"[Tree] Fetched {len(db_markers)} markers for kit {data.kit_number}")
            except Exception as e:
                logging.warning(f"Could not fetch markers for kit {data.kit_number}: {e}")

        if data.markers:
            final_markers.update(data.markers)
            
        if not final_markers:
            raise HTTPException(status_code=400, detail="Must provide 'markers' or valid 'kit_number'")
        
        result = predictor_v3.predict_tree(
            final_markers, 
            start_node=data.start_node
        )
        
        return {
            "success": True,
            **result,
            "kit_number": data.kit_number,
            "markers_used": len(final_markers),
            "markers_loaded": {k: v for k, v in sorted(raw_markers.items()) if v is not None}
        }
        
    except HTTPException:
        raise
    except Exception as e:
        logging.error(f"DeepY V4 Tree Error: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/train/csv")
async def train_from_csv(file: UploadFile):
    try:
        content = await file.read()
        with open("temp.csv", "wb") as f:
            f.write(content)
        
        df = pd.read_csv("temp.csv", sep=';', low_memory=False)
        
        def process_value(val):
            try:
                if pd.isna(val):
                    return None
                if isinstance(val, (int, float)):
                    return float(val)
                if '-' in str(val):
                    return float(str(val).split('-')[0])
                return float(val)
            except:
                return None

        # Обрабатываем только числовые маркеры
        for col in df.columns:
            if col != 'Haplogroup':
                df[col] = df[col].apply(process_value)

        df = df.dropna()
        X = df.drop('Haplogroup', axis=1)
        y = df['Haplogroup']

        logging.info(f"Data loaded: {len(df)} samples")
        logging.info(f"Markers: {', '.join(X.columns[:5])}...")
        logging.info(f"Unique haplogroups: {len(y.unique())}")

        # Обучаем дерево
        await predictor.train(X, y)
        predictor.save_model()

        return {
            "message": "Model trained successfully",
            "samples": len(df),
            "haplogroups": len(y.unique()),
            "markers": len(X.columns)
        }

    except Exception as e:
        logging.error(f"Training error: {str(e)}")
        raise HTTPException(status_code=500, detail=str(e))