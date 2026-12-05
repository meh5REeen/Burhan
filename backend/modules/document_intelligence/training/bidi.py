"""
Logical -> visual order for training labels (Unicode bidi algorithm via FriBiDi).

Tesseract's LSTM emits characters in left-to-right IMAGE order; Tesseract's
normal recognition reorders them to reading order afterwards. Measured on
urd_naw: lstmeval's raw output for "گواہ ملتان" is "ہاوگ ناتم". So fine-tuning
labels must be in visual order too -- and for mixed lines that is not a plain
reversal: number/Latin runs stay left-to-right (bidi algorithm).

Uses the FriBiDi DLL shipped with Tesseract (no extra install); only the
reordering is used (fribidi_log2vis's V->L index map), never its Arabic
shaping, so characters stay the same code points.
"""

from __future__ import annotations

import ctypes
from functools import lru_cache
from pathlib import Path

TESS_DIR = Path(r"C:\Program Files\Tesseract-OCR")
FRIBIDI_PAR_RTL = 0x00000111
FRIBIDI_PAR_LTR = 0x00000110

_MIRROR = str.maketrans("()[]{}<>", ")(][}{><")


@lru_cache(maxsize=1)
def _lib():
    lib = ctypes.CDLL(str(TESS_DIR / "libfribidi-0.dll"))
    lib.fribidi_log2vis.restype = ctypes.c_int8
    lib.fribidi_log2vis.argtypes = [
        ctypes.POINTER(ctypes.c_uint32), ctypes.c_int, ctypes.POINTER(ctypes.c_uint32),
        ctypes.POINTER(ctypes.c_uint32), ctypes.POINTER(ctypes.c_int), ctypes.POINTER(ctypes.c_int),
        ctypes.POINTER(ctypes.c_int8)]
    return lib


def visual_order(text: str, rtl: bool = True, mirror: bool = False) -> str:
    """Characters of `text` in left-to-right display order (base direction RTL by default)."""
    n = len(text)
    if n == 0:
        return text
    src = (ctypes.c_uint32 * n)(*[ord(c) for c in text])
    vis = (ctypes.c_uint32 * (n + 1))()
    v2l = (ctypes.c_int * n)()
    base = ctypes.c_uint32(FRIBIDI_PAR_RTL if rtl else FRIBIDI_PAR_LTR)
    if not _lib().fribidi_log2vis(src, n, ctypes.byref(base), vis, None, v2l, None):
        raise RuntimeError("fribidi_log2vis failed")
    out = "".join(text[v2l[i]] for i in range(n))  # reorder original code points (no shaping)
    return out.translate(_MIRROR) if mirror else out
