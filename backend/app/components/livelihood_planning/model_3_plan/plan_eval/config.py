"""Reuse private paths and fixed evaluation settings."""
from ..plan_ingest.config import JSON_DIR, DATA_LOCAL_DIR

OUTPUT_DIR = DATA_LOCAL_DIR / "eval"
CACHE_PATH = DATA_LOCAL_DIR / "embedding_cache.json"
SEED = 42
BOOTSTRAP_SAMPLES = 1000
