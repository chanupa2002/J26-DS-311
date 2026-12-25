"""Reuse Model 3 paths, backend environment loader and embedding dimensions."""
from ..plan_ingest.config import JSON_DIR, JSON_RAW_DIR, DATA_LOCAL_DIR, TEMPLATE_SCHEMA_PATH
from ..plan_ingest.canonicalise import MODEL, DIMENSIONS

OUTPUT_DIR = DATA_LOCAL_DIR / "kb"
CACHE_PATH = DATA_LOCAL_DIR / "embedding_cache.json"
MAX_CHARS = 800
OVERLAP = 100
SEED = 42
BATCH_SIZE = 20
