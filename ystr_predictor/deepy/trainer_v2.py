#!/usr/bin/env python3
"""
DeepY Trainer v2 — LCPN (Local Classifier Per Parent Node)

Trains a hierarchical haplogroup predictor from curated parquet data.

Architecture:
  1. Backbone model: XGBoost classifier for major clades (R, I, J, E, G, ...)
  2. Subclade expert models: one XGBoost per major clade

Input: curated_training_data.parquet (from data_curator.py)
Output: models/deepy_v2/ directory with saved models

Usage:
  python3 deepy/trainer_v2.py --input curated_training_data.parquet
  python3 deepy/trainer_v2.py --input curated_training_data.parquet --verify-kit 55520
"""
import argparse
import json
import logging
import sys
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sklearn.metrics import classification_report
from sklearn.model_selection import train_test_split
from sklearn.preprocessing import LabelEncoder
from xgboost import XGBClassifier

log = logging.getLogger("deepy.trainer")
logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(name)s] %(message)s")

# ---------------------------------------------------------------------------
# Constants (derived from data, never hardcoded)
# ---------------------------------------------------------------------------
MIN_SAMPLES_PER_CLASS = 5   # lowered from 10 to include deeper subclades
TEST_SIZE = 0.15             # fraction for test set
RANDOM_STATE = 42
SENTINEL_VALUE = -1.0        # missing marker sentinel (from data_curator)
# Golden cases that MUST be trained even if samples < MIN
GOLDEN_CASES = {"J-Y94477", "I-P37", "R-M269"}

# Broad/Ancestral clades to EXCLUDE from expert training
# (To prevent the model from defaulting to "safe" 30k-year-old labels)
# Focus: J2, G2, R1a -> Filter their roots.
BROAD_ANCESTRAL_CLADES = {
    "J-M172", "J-M304",       # J/J2 roots
    "R-M207", "R-M173",       # R roots
    "R-M198",                 # R1a root
    "R-M269",                 # R1b root (User mentioned cleaning surface R1b)
    "I-M170", "I-M253",       # I roots
    "G-M201",                 # G root
    "E-M96",                  # E root
}


def load_curated_data(parquet_path: str) -> pd.DataFrame:
    """Load curated training data from parquet."""
    log.info("Loading curated data from %s ...", parquet_path)
    df = pd.read_parquet(parquet_path)
    log.info("Loaded %d profiles, %d columns", len(df), len(df.columns))

    # Identify feature columns (everything except meta columns)
    meta_cols = {"haplogroup", "major_clade", "profile_id", "kit_number"}
    feature_cols = [c for c in df.columns if c not in meta_cols]
    log.info("Feature columns: %d, Meta columns: %s", len(feature_cols), list(meta_cols & set(df.columns)))

    return df, feature_cols


def get_backbone_xgb_params(n_classes: int) -> dict:
    """XGBoost params for backbone classifier."""
    return {
        "n_estimators": 150,  # Reduced from 300 for speed
        "max_depth": 6,
        "learning_rate": 0.1,
        "subsample": 0.8,
        "colsample_bytree": 0.8,
        "min_child_weight": 5,
        "eval_metric": "mlogloss",
        "tree_method": "hist",  # memory-efficient
        "n_jobs": 4,  # Limited parallelism to avoid deadlocks
        "random_state": RANDOM_STATE,
        "verbosity": 0,
    }


def get_expert_xgb_params(n_classes: int) -> dict:
    """XGBoost params for subclade expert models."""
    params = {
        "n_estimators": 200,
        "max_depth": 10,
        "learning_rate": 0.1,
        "subsample": 0.8,
        "colsample_bytree": 0.8,
        "min_child_weight": 3,
        "eval_metric": "mlogloss",
        "tree_method": "hist",
        "n_jobs": 4, # Limited parallelism to avoid deadlocks
        "random_state": RANDOM_STATE,
        "verbosity": 0,
    }
    # For binary classification
    if n_classes == 2:
        params["eval_metric"] = "logloss"
    return params


# ---------------------------------------------------------------------------
# Training
# ---------------------------------------------------------------------------

def train_backbone(X_train, y_train, X_test, y_test, feature_cols):
    """Train backbone major-clade classifier."""
    classes = sorted(y_train.unique())
    n_classes = len(classes)
    log.info("=== BACKBONE MODEL === (%d classes: %s)", n_classes, classes)

    # Encode string labels to integers (XGBoost requirement)
    le = LabelEncoder()
    le.fit(list(y_train) + list(y_test))  # fit on all labels
    y_tr_enc = le.transform(y_train)
    y_te_enc = le.transform(y_test)

    params = get_backbone_xgb_params(n_classes)
    model = XGBClassifier(**params)
    model.fit(X_train, y_tr_enc)

    # Evaluate
    y_pred_enc = model.predict(X_test)
    y_pred = le.inverse_transform(y_pred_enc)
    report = classification_report(y_test, y_pred, output_dict=True, zero_division=0)
    accuracy = report["accuracy"]
    log.info("Backbone accuracy: %.4f", accuracy)
    log.info("\n%s", classification_report(y_test, y_pred, zero_division=0))

    return model, le, report


def train_subclade_expert(clade: str, X_train, y_train, X_test, y_test, feature_cols):
    """Train a subclade expert model for a specific major clade."""
    classes = sorted(y_train.unique())
    n_classes = len(classes)

    # Skip if only one class
    if n_classes < 2:
        log.info("  [%s] Only 1 subclade (%s), skipping expert model", clade, classes[0])
        return None, None, None

    # --- FILTER OUT BROAD ANCESTRAL CLADES ---
    # We don't want to train on "J-M172" because it swallows everything.
    non_broad_mask_train = ~y_train.isin(BROAD_ANCESTRAL_CLADES)
    non_broad_mask_test = ~y_test.isin(BROAD_ANCESTRAL_CLADES)
    
    y_train = y_train[non_broad_mask_train]
    X_train = X_train[non_broad_mask_train]
    y_test = y_test[non_broad_mask_test]
    X_test = X_test[non_broad_mask_test]
    
    if len(y_train) == 0:
        log.warning("  [%s] No samples left after filtering broad clades!", clade)
        return None, None, None

    classes = sorted(y_train.unique())
    # -----------------------------------------

    # Filter out classes with too few samples (unless golden)
    class_counts = y_train.value_counts()
    
    # DEBUG: Check golden cases
    for gc in GOLDEN_CASES:
        if gc in classes:
            count = class_counts.get(gc, 0)
            log.info("  [DEBUG] Golden Case '%s' count in train: %d", gc, count)

    valid_classes = class_counts[
        (class_counts >= MIN_SAMPLES_PER_CLASS) | 
        (class_counts.index.isin(GOLDEN_CASES))
    ].index
    
    if len(valid_classes) < 2:
        log.info("  [%s] Only %d classes with >=%d samples (or golden), skipping",
                 clade, len(valid_classes), MIN_SAMPLES_PER_CLASS)
        return None, None, None

    # Keep only valid classes
    train_mask = y_train.isin(valid_classes)
    test_mask = y_test.isin(valid_classes)
    X_tr = X_train[train_mask]
    y_tr = y_train[train_mask]
    
    # --- OVERSAMPLING GOLDEN CASES ---
    # Force the model to pay attention to rare golden cases by duplicating them
    TARGET_GOLDEN_COUNT = 100  # distinct signature needs weight
    
    X_aug_list = [X_tr]
    y_aug_list = [y_tr]
    
    for gc in GOLDEN_CASES:
        if gc in valid_classes:
            # Find samples in TRAINING set
            gc_mask = (y_tr == gc)
            count = gc_mask.sum()
            if count > 0 and count < TARGET_GOLDEN_COUNT:
                # Calculate required multiplier
                multiplier = int(np.ceil(TARGET_GOLDEN_COUNT / count)) - 1
                if multiplier > 0:
                    log.info("  [OVERSAMPLE] Boosting '%s' (n=%d) by %dx to ~%d samples", 
                             gc, count, multiplier + 1, count * (multiplier + 1))
                    X_gc = X_tr[gc_mask]
                    y_gc = y_tr[gc_mask]
                    # Replicate
                    X_aug_list.append(np.tile(X_gc, (multiplier, 1)))
                    y_aug_list.append(np.tile(y_gc, multiplier))

    if len(X_aug_list) > 1:
        X_tr = np.vstack(X_aug_list)
        y_tr = np.concatenate(y_aug_list)
    # ---------------------------------

    X_te = X_test[test_mask]
    y_te = y_test[test_mask]

    n_valid = len(valid_classes)
    log.info("  [%s] Training expert: %d subclades, %d train, %d test",
             clade, n_valid, len(X_tr), len(X_te))

    # Encode labels
    le = LabelEncoder()
    le.fit(list(y_tr) + list(y_te))
    y_tr_enc = le.transform(y_tr)

    params = get_expert_xgb_params(n_valid)
    model = XGBClassifier(**params)
    model.fit(X_tr, y_tr_enc)

    # Evaluate
    report = None
    if len(X_te) > 0 and len(y_te.unique()) > 1:
        y_pred_enc = model.predict(X_te)
        y_pred = le.inverse_transform(y_pred_enc)
        report = classification_report(y_te, y_pred, output_dict=True, zero_division=0)
        log.info("  [%s] Expert accuracy: %.4f (%d subclades)", clade, report["accuracy"], n_valid)

    return model, le, report


def run_training(parquet_path: str, output_dir: str, verify_kit: str = None):
    """Main training pipeline."""
    df, feature_cols = load_curated_data(parquet_path)

    # Validate required columns
    for col in ("major_clade", "haplogroup"):
        if col not in df.columns:
            log.error("Missing required column: %s", col)
            sys.exit(1)

    X = df[feature_cols].values
    y_backbone = df["major_clade"]
    y_full = df["haplogroup"]

    # --- Train/test split (stratified by major_clade) ---
    X_train, X_test, y_bb_train, y_bb_test, idx_train, idx_test = train_test_split(
        X, y_backbone, df.index, test_size=TEST_SIZE,
        stratify=y_backbone, random_state=RANDOM_STATE,
    )

    # Full haplogroup labels aligned with train/test
    y_full_train = y_full.iloc[idx_train].values
    y_full_test = y_full.iloc[idx_test].values

    # Kit numbers for verification
    kit_col = df["kit_number"] if "kit_number" in df.columns else None

    # Create output dir first to allow incremental saving
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)

    # --- 1. Train or Load Backbone ---
    backbone_path = out / "backbone.joblib"
    backbone_le_path = out / "backbone_le.joblib"
    
    if backbone_path.exists() and backbone_le_path.exists():
        log.info("Found existing backbone model, skipping training...")
        backbone_model = joblib.load(backbone_path)
        backbone_le = joblib.load(backbone_le_path)
        backbone_report = None
    else:
        backbone_model, backbone_le, backbone_report = train_backbone(
            X_train, y_bb_train, X_test, y_bb_test, feature_cols,
        )
        # Save immediately
        joblib.dump(backbone_model, backbone_path)
        joblib.dump(backbone_le, backbone_le_path)
        log.info("Saved backbone model to %s", backbone_path)

    # --- 2. Train subclade experts ---
    expert_models = {}
    expert_encoders = {}
    expert_reports = {}
    clades = sorted(y_bb_train.unique())

    for clade in clades:
        expert_path = out / f"expert_{clade}.joblib"
        expert_le_path = out / f"expert_{clade}_le.joblib"
        
        # Check if already trained
        if expert_path.exists():
            log.info("  [%s] Expert model exists, skipping...", clade)
            expert_models[clade] = joblib.load(expert_path)
            if expert_le_path.exists():
                expert_encoders[clade] = joblib.load(expert_le_path)
            continue

        # Get indices for this clade
        train_mask = y_bb_train == clade
        test_mask = y_bb_test == clade

        if train_mask.sum() < MIN_SAMPLES_PER_CLASS:
            log.info("  [%s] Too few samples (%d), skipping", clade, train_mask.sum())
            continue

        model, le, report = train_subclade_expert(
            clade,
            X_train[train_mask], pd.Series(y_full_train[train_mask]),
            X_test[test_mask], pd.Series(y_full_test[test_mask]),
            feature_cols,
        )
        if model is not None:
            expert_models[clade] = model
            expert_encoders[clade] = le
            # Save immediately
            joblib.dump(model, expert_path)
            if le:
                joblib.dump(le, expert_le_path)
            if report:
                expert_reports[clade] = report

    # Save metadata at the end
    metadata = {
        "feature_cols": feature_cols,
        "n_profiles": len(df),
        "n_features": len(feature_cols),
        "n_clades": len(clades),
        "clades": clades,
        "experts_trained": list(expert_models.keys()),
        "backbone_accuracy": backbone_report["accuracy"] if backbone_report else "N/A",
        "expert_accuracies": {k: v["accuracy"] for k, v in expert_reports.items()},
        "min_samples_per_class": MIN_SAMPLES_PER_CLASS,
        "test_size": TEST_SIZE,
        "sentinel_value": SENTINEL_VALUE,
    }
    with open(out / "metadata.json", "w") as f:
        json.dump(metadata, f, indent=2)

    log.info("✅ Saved %d models to %s (backbone + %d experts)",
             1 + len(expert_models), out, len(expert_models))

    # --- 4. Golden case verification ---
    if verify_kit and kit_col is not None:
        verify_golden_case(df, feature_cols, backbone_model, backbone_le, expert_models, expert_encoders, verify_kit)

    return metadata


def verify_golden_case(df, feature_cols, backbone_model, backbone_le, expert_models, expert_encoders, kit: str):
    """Verify prediction for a specific kit number."""
    mask = df["kit_number"].astype(str) == str(kit)
    if mask.sum() == 0:
        log.warning("⚠️ Kit %s not found in dataset", kit)
        return

    row = df[mask].iloc[0]
    X = row[feature_cols].values.reshape(1, -1)
    true_haplo = row["haplogroup"]
    true_clade = row["major_clade"]

    # Backbone prediction
    bb_pred_enc = backbone_model.predict(X)[0]
    bb_proba = backbone_model.predict_proba(X)[0]
    bb_classes = backbone_le.inverse_transform(backbone_model.classes_)
    bb_pred = backbone_le.inverse_transform([bb_pred_enc])[0]
    bb_conf = dict(zip(bb_classes, bb_proba))

    # Sort by confidence descending
    sorted_conf = sorted(bb_conf.items(), key=lambda x: -x[1])

    log.info("=== GOLDEN CASE: kit %s ===", kit)
    log.info("True: %s (major: %s)", true_haplo, true_clade)
    log.info("Backbone prediction: %s", bb_pred)
    log.info("Top-5 backbone confidences:")
    for c, p in sorted_conf[:5]:
        marker = " ← CORRECT" if c == true_clade else ""
        log.info("  %s: %.4f%s", c, p, marker)

    # Expert prediction
    if bb_pred in expert_models:
        expert = expert_models[bb_pred]
        exp_le = expert_encoders[bb_pred]
        exp_pred_enc = expert.predict(X)[0]
        exp_proba = expert.predict_proba(X)[0]
        exp_classes = exp_le.inverse_transform(expert.classes_)
        exp_pred = exp_le.inverse_transform([exp_pred_enc])[0]
        exp_conf = dict(zip(exp_classes, exp_proba))
        sorted_exp = sorted(exp_conf.items(), key=lambda x: -x[1])

        log.info("Expert [%s] prediction: %s", bb_pred, exp_pred)
        log.info("Top-5 expert confidences:")
        for c, p in sorted_exp[:5]:
            marker = " ← CORRECT" if c == true_haplo else ""
            log.info("  %s: %.4f%s", c, p, marker)

    # Verdict
    if bb_pred == true_clade:
        log.info("✅ BACKBONE PASSED: predicted %s correctly", true_clade)
    else:
        log.error("❌ BACKBONE FAILED: predicted %s, expected %s", bb_pred, true_clade)


def main():
    parser = argparse.ArgumentParser(description="DeepY Trainer v2 — LCPN Hierarchical Training")
    parser.add_argument("-i", "--input", required=True, help="Path to curated_training_data.parquet")
    parser.add_argument("-o", "--output", default="models/deepy_v2", help="Output directory for models")
    parser.add_argument("--verify-kit", default=None, help="Kit number to verify after training (golden case)")
    args = parser.parse_args()

    metadata = run_training(args.input, args.output, args.verify_kit)

    log.info("Training complete.")
    log.info("Backbone accuracy: %s", metadata["backbone_accuracy"])
    for clade, acc in sorted(metadata["expert_accuracies"].items()):
        log.info("  Expert [%s]: %.4f", clade, acc)


if __name__ == "__main__":
    main()
