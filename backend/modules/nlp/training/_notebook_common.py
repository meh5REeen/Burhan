"""Shared helpers for the notebook generators (make_notebook.py, make_notebook_kaggle.py, make_finalize_notebook.py).

The notebooks run on Colab / Kaggle from an extracted copy of this repository's NLP module, with the working
directory at the extracted repository root. Everything below is expressed relative to that root, so the commands
inside the notebooks use the same `backend.modules.nlp...` package paths as the code in this repository.
"""
from __future__ import annotations

import base64
import io
import sys
import zipfile
from pathlib import Path

NLP_DIR = Path(__file__).resolve().parents[1]          # backend/modules/nlp
REPO_ROOT = NLP_DIR.parents[2]                          # repository root
NLP = "backend/modules/nlp"                             # as seen from the repository root (inside the notebooks)
PKG = "backend.modules.nlp"
DATA = f"{NLP}/training/data"                           # generated data; on Colab it is a symlink to Google Drive
ART = f"{NLP}/artifacts"                                # trained models; on Colab a symlink to Google Drive
RES = f"{NLP}/resources"
TESTS = f"{NLP}/tests"

# Not embedded in the notebooks: models and generated data live on Drive / in the notebook session, and the old
# notebooks must not embed themselves.
_SKIP_PREFIXES = ("artifacts/", "training/data/", "training/notebooks/")
_SKIP_SUFFIXES = (".zip", ".ipynb", ".pyc", ".pt", ".onnx")


def output_dir() -> Path:
    """Where the generated .ipynb files go: optional first CLI argument, else training/notebooks (created if absent)."""
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parent / "notebooks"
    out.mkdir(parents=True, exist_ok=True)
    return out


def repo_zip() -> bytes:
    """Zip of the NLP module (code, resources, schema, tests, configs; no weights or data) rooted at the repo root."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for p in sorted(NLP_DIR.rglob("*")):
            rel = p.relative_to(NLP_DIR).as_posix()
            if (p.is_file() and "__pycache__" not in rel and not rel.startswith(_SKIP_PREFIXES)
                    and not rel.endswith(_SKIP_SUFFIXES) and ".egg-info" not in rel):
                z.write(p, p.relative_to(REPO_ROOT).as_posix())
    return buf.getvalue()


def repo_zip_b64() -> str:
    return base64.b64encode(repo_zip()).decode()
