from pathlib import Path

# Bump when any stage's logic changes so cached outputs are recomputed.
PARSER_VERSION = "phase7-0.1.2"
HASH_SPEC = "v1"

SOURCE = "The Pakistan Code"
AUTHORITY = "official portal"

# .../backend/modules/legal_intelligence/corpus_indexing/pipeline/config.py
REPO_ROOT = Path(__file__).resolve().parents[5]
DATASETS_DIR = REPO_ROOT / "datasets"
OUTPUT_DIR = REPO_ROOT / "data" / "pipeline"
PILOT_FILE = Path(__file__).resolve().parents[1] / "pilot_set.txt"

# Superscript detection (stage 2)
SUP_SIZE_RATIO = 0.75          # smaller than 0.75 x the line's median size ...
SUP_RAISE_RATIO = 0.10         # ... and raised above the baseline by 10% of that size
SUP_MAX_DIGITS = 3

# Page furniture zones, as fractions of page height (stage 3)
MARGIN_TOP = 0.07
MARGIN_BOTTOM = 0.90
