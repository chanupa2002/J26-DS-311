"""Reuse the backend configuration and Model 3 private paths."""
from ..plan_ingest.config import JSON_DIR, DATA_LOCAL_DIR

OUTPUT_DIR = DATA_LOCAL_DIR / "stats"
BOOTSTRAP_SAMPLES = 1000
SEED = 42
SHRINKAGE_M = 10
MIN_PLANS = 5
FENCE_MULTIPLIER = 1.5
