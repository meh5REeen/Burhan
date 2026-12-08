"""Checks on the trained-model files before PyTorch touches them.

The two `model.pt` files are stored with Git LFS. A checkout made without `git lfs pull` holds a ~130 byte text
pointer in their place; `torch.load` on it fails with an unhelpful unpickling error, so it is detected here first.
"""
from __future__ import annotations

from pathlib import Path

_LFS_MAGIC = b"version https://git-lfs.github.com/spec/"


class ModelWeightsUnavailable(RuntimeError):
    """A model file is missing or is only a Git LFS pointer."""


def is_lfs_pointer(path: str | Path) -> bool:
    """True if `path` is a Git LFS pointer file (text stub) rather than real weights."""
    p = Path(path)
    try:
        if not p.is_file() or p.stat().st_size > 1024:   # real weights are hundreds of MB
            return False
        with open(p, "rb") as f:
            return f.read(len(_LFS_MAGIC)) == _LFS_MAGIC
    except OSError:
        return False


def require_weights(path: str | Path) -> Path:
    """Return `path` if it is a real weights file, else raise ModelWeightsUnavailable with the fix."""
    p = Path(path)
    if not p.is_file():
        raise ModelWeightsUnavailable(f"model file not found: {p}")
    if is_lfs_pointer(p):
        raise ModelWeightsUnavailable(
            f"{p} is a Git LFS pointer, not the model weights. Run `git lfs install` and `git lfs pull` "
            f"in the repository, or pass models_dir/--models-dir for a folder with the real files "
            f"(rules-only mode runs without them).")
    return p
