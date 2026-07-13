#!/usr/bin/env python3
"""
DeepY Pipeline Updater

Runs the full data curation and training pipeline:
1. Extract data from Postgres -> cleaned parquet (data_curator.py)
2. Train hierarchical models -> models/deepy_v2 (trainer_v2.py)

Usage:
  python3 deepy/update_pipeline.py [--verify-kit 55520]
"""
import argparse
import subprocess
import sys
import logging
from pathlib import Path

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(name)s] %(message)s")
log = logging.getLogger("deepy.update")

def run_command(cmd, cwd=None):
    log.info("🚀 Running: %s", cmd)
    try:
        subprocess.run(cmd, shell=True, check=True, cwd=cwd)
    except subprocess.CalledProcessError as e:
        log.error("❌ Command failed with exit code %d", e.returncode)
        sys.exit(e.returncode)

def main():
    parser = argparse.ArgumentParser(description="DeepY Pipeline Updater")
    parser.add_argument("--verify-kit", help="Kit number to verify after training")
    parser.add_argument("--skip-curation", action="store_true", help="Skip data curation step")
    args = parser.parse_args()

    base_dir = Path(__file__).resolve().parent.parent
    curator_script = base_dir / "data_curator.py"
    trainer_script = base_dir / "deepy" / "trainer_v2.py"
    parquet_file = base_dir / "curated_training_data.parquet"

    # Step 1: Data Curation
    if not args.skip_curation:
        log.info("=== STEP 1: Data Curation ===")
        cmd = f"python3 {curator_script} --no-resolve -o {parquet_file}"
        run_command(cmd, cwd=base_dir)
    else:
        log.info("Skipping data curation step...")

    # Step 2: Training
    log.info("=== STEP 2: Model Training ===")
    cmd = f"python3 {trainer_script} -i {parquet_file}"
    if args.verify_kit:
        cmd += f" --verify-kit {args.verify_kit}"
    
    run_command(cmd, cwd=base_dir)

    log.info("✅ Pipeline completed successfully!")

if __name__ == "__main__":
    main()
