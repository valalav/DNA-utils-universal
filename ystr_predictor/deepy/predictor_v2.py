#!/usr/bin/env python3
"""
DeepY Predictor v2 — Hierarchical Drill-Down Inference

Loads trained models from trainer_v2.py and predicts haplogroup
using the Gatekeeper + Beam Search + Relaxation protocol.

Usage:
  python3 deepy/predictor_v2.py --models models/deepy_v2 --kit 55520

  # Or from Python:
  from deepy.predictor_v2 import DeepYPredictor
  p = DeepYPredictor("models/deepy_v2")
  result = p.predict(marker_dict)
"""
import argparse
import json
import logging
import sys
from dataclasses import dataclass, field
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
import psycopg2
import psycopg2.extras

log = logging.getLogger("deepy.predictor")
logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(name)s] %(message)s")

# Defaults for DB lookup (can be overridden)
DEFAULT_DB = {
    "host": "localhost",
    "port": 5432,
    "dbname": "ystr_matcher",
    "user": "postgres",
    "password": "secure_password",
}

# Gatekeeper threshold
GATEKEEPER_THRESHOLD = 0.80
# Relaxation threshold — if best posterior is below this, return parent
RELAXATION_THRESHOLD = 0.50
# Beam width — how many branches to explore when LC < gatekeeper
BEAM_WIDTH = 2


@dataclass
class PredictionResult:
    """Result of a hierarchical prediction."""
    predicted_haplogroup: str
    confidence: float
    path: list = field(default_factory=list)
    beam_used: bool = False
    relaxed: bool = False

    def __str__(self):
        path_str = " → ".join(self.path) if self.path else self.predicted_haplogroup
        flags = []
        if self.beam_used:
            flags.append("beam")
        if self.relaxed:
            flags.append("relaxed")
        flag_str = f" [{', '.join(flags)}]" if flags else ""
        return f"{path_str} (conf={self.confidence:.4f}){flag_str}"


class DeepYPredictor:
    """Hierarchical haplogroup predictor with gatekeeper protocol."""

    def __init__(self, model_dir: str):
        self.model_dir = Path(model_dir)
        self.backbone = None
        self.backbone_le = None
        self.experts = {}
        self.expert_encoders = {}
        self.feature_cols = None
        self.metadata = None
        self._load_models()

    def _load_models(self):
        """Load all models from directory."""
        if not self.model_dir.exists():
            raise FileNotFoundError(f"Model directory not found: {self.model_dir}")

        self.backbone = joblib.load(self.model_dir / "backbone.joblib")
        # Load backbone label encoder if exists
        le_path = self.model_dir / "backbone_le.joblib"
        if le_path.exists():
            self.backbone_le = joblib.load(le_path)
            
        # Load metadata
        metadata_path = self.model_dir / "metadata.json"
        if metadata_path.exists():
            with open(metadata_path, 'r') as f:
                self.metadata = json.load(f)
                self.feature_cols = self.metadata.get("feature_cols", [])
        elif (self.model_dir / "feature_cols.joblib").exists():
            self.feature_cols = joblib.load(self.model_dir / "feature_cols.joblib")
        else:
            log.warning("No feature_cols found in metadata.json or joblib. Prediction might fail if features mismatch.")
            self.feature_cols = []

        # Load expert models and encoders
        for path in self.model_dir.glob("expert_*.joblib"):
            if "le.joblib" in path.name:
                continue
            clade = path.stem.replace("expert_", "")
            self.experts[clade] = joblib.load(path)
            
            le_path = self.model_dir / f"expert_{clade}_le.joblib"
            if le_path.exists():
                self.expert_encoders[clade] = joblib.load(le_path)

        log.info("Loaded backbone + %d expert models from %s", len(self.experts), self.model_dir)

    def _prepare_features(self, marker_dict: dict) -> np.ndarray:
        """Convert marker dict to feature vector matching training columns."""
        # This reuses the same normalization as data_curator
        # For now, simple: fill known markers, sentinel for missing
        sentinel = self.metadata.get("sentinel_value", -1.0)
        features = np.full(len(self.feature_cols), sentinel)

        for i, col in enumerate(self.feature_cols):
            if col in marker_dict:
                try:
                    features[i] = float(marker_dict[col])
                except (ValueError, TypeError):
                    pass  # keep sentinel

        return features.reshape(1, -1)

    def predict(self, marker_dict: dict) -> PredictionResult:
        """
        Predict haplogroup using hierarchical drill-down.

        Steps:
          1. Backbone: classify major clade (R, I, J, E, G, ...)
          2. Gatekeeper: if LC >= 0.80, prune siblings
          3. Expert: classify subclade within winning clade
          4. Relaxation: if posterior < 0.50, return parent clade
        """
        X = self._prepare_features(marker_dict)
        path = []
        beam_used = False

        # --- Level 0: Backbone ---
        # --- Level 0: Backbone ---
        bb_proba = self.backbone.predict_proba(X)[0]
        
        if self.backbone_le:
            # Decode classes
            bb_classes_enc = self.backbone.classes_
            bb_classes = self.backbone_le.inverse_transform(bb_classes_enc)
        else:
            bb_classes = self.backbone.classes_
            
        bb_conf = dict(zip(bb_classes, bb_proba))
        sorted_bb = sorted(bb_conf.items(), key=lambda x: -x[1])

        winner_clade = sorted_bb[0][0]
        winner_conf = sorted_bb[0][1]

        path.append(f"{winner_clade}({winner_conf:.2f})")

        # Gatekeeper check
        if winner_conf < GATEKEEPER_THRESHOLD:
            # Beam search: keep top-k
            beam_used = True
            beam = sorted_bb[:BEAM_WIDTH]
            log.info("Beam search activated: LC=%.4f < %.2f, exploring %d branches",
                     winner_conf, GATEKEEPER_THRESHOLD, len(beam))
        else:
            beam = [sorted_bb[0]]

        # --- Level 1: Expert models ---
        best_result = None

        for clade, clade_conf in beam:
            if clade not in self.experts:
                # No expert model — return major clade
                result = PredictionResult(
                    predicted_haplogroup=clade,
                    confidence=clade_conf,
                    path=[f"{clade}({clade_conf:.2f})"],
                    beam_used=beam_used,
                    relaxed=False,
                )
                if best_result is None or clade_conf > best_result.confidence:
                    best_result = result
                continue

            expert = self.experts[clade]
            exp_proba = expert.predict_proba(X)[0]
            
            if clade in self.expert_encoders:
                le = self.expert_encoders[clade]
                exp_classes = le.inverse_transform(expert.classes_)
            else:
                exp_classes = expert.classes_
                
            exp_conf = dict(zip(exp_classes, exp_proba))
            sorted_exp = sorted(exp_conf.items(), key=lambda x: -x[1])

            sub_winner = sorted_exp[0][0]
            sub_conf = sorted_exp[0][1]

            # Relaxation: if expert confidence is too low, return major clade
            if sub_conf < RELAXATION_THRESHOLD:
                result = PredictionResult(
                    predicted_haplogroup=clade,
                    confidence=clade_conf,
                    path=[f"{clade}({clade_conf:.2f})", f"relaxed(max_sub={sub_conf:.2f})"],
                    beam_used=beam_used,
                    relaxed=True,
                )
            else:
                # Global confidence = backbone_conf * expert_conf
                global_conf = clade_conf * sub_conf
                result = PredictionResult(
                    predicted_haplogroup=sub_winner,
                    confidence=global_conf,
                    path=[f"{clade}({clade_conf:.2f})", f"{sub_winner}({sub_conf:.2f})"],
                    beam_used=beam_used,
                    relaxed=False,
                )

            if best_result is None or result.confidence > best_result.confidence:
                best_result = result

        return best_result

    def predict_from_db(self, kit_number: str, db_params: dict = None) -> PredictionResult:
        """Load a profile from DB by kit_number and predict."""
        params = db_params or DEFAULT_DB
        conn = psycopg2.connect(**params)
        cur = conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
        cur.execute(
            "SELECT id, kit_number, haplogroup, markers FROM ystr_profiles WHERE kit_number = %s",
            (kit_number,),
        )
        row = cur.fetchone()
        cur.close()
        conn.close()

        if not row:
            log.error("Kit %s not found in database", kit_number)
            return None

        markers = row["markers"]
        true_haplo = row["haplogroup"]

        log.info("Kit %s: %s (%d markers)", kit_number, true_haplo, len(markers))

        result = self.predict(markers)

        log.info("True: %s", true_haplo)
        log.info("Predicted: %s", result)

        return result


def main():
    parser = argparse.ArgumentParser(description="DeepY Predictor v2 — Hierarchical Inference")
    parser.add_argument("--models", default="models/deepy_v2", help="Path to models directory")
    parser.add_argument("--kit", help="Kit number to predict (loads from DB)")
    parser.add_argument("--markers-json", help="Path to JSON file with marker values")
    args = parser.parse_args()

    predictor = DeepYPredictor(args.models)

    if args.kit:
        result = predictor.predict_from_db(args.kit)
    elif args.markers_json:
        with open(args.markers_json) as f:
            markers = json.load(f)
        result = predictor.predict(markers)
    else:
        parser.error("Specify --kit or --markers-json")
        return

    if result:
        print(f"\nResult: {result}")


if __name__ == "__main__":
    main()
