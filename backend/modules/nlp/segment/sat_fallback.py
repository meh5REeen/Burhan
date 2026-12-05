"""B4: sentence-level fallback for very long clauses. Uses wtpsplit SaT when installed, else a regex splitter."""
from __future__ import annotations

import re

_sat = None
_sat_name = None
_ABBR = re.compile(r"(?:\b(?:No|Rs|Mr|Mrs|Dr|Ltd|Co|Inc|St|vs|e\.g|i\.e|etc|Art|Sec|cl)\.|\b[A-Z]\.|\d\.)$", re.I)
_SPLIT = re.compile(r"(?<=[.!?۔؟])\s+")


def rule_split(text: str) -> list[tuple[int, int]]:
    """Regex sentence splitter returning (start, end) spans that tile the stripped text."""
    spans, pos = [], 0
    for m in _SPLIT.finditer(text):
        head = text[pos:m.start() + 1]
        if _ABBR.search(head.strip()):
            continue
        spans.append((pos, m.start()))
        pos = m.end()
    spans.append((pos, len(text)))
    return [(a, b) for a, b in spans if text[a:b].strip()]


def _get_sat(name: str):
    global _sat, _sat_name
    if _sat is None or _sat_name != name:
        from wtpsplit import SaT  # optional dependency
        _sat, _sat_name = SaT(name), name
    return _sat


def split(text: str, model: str | None = None, threshold: float = 0.5) -> list[tuple[int, int]]:
    """Split `text` into sentence spans (start, end) in `text` coordinates."""
    if model:
        try:
            # SaT splits at every newline by default, and OCR text has one at the end of each printed line.
            # One space per newline keeps every character offset unchanged.
            flat = text.replace("\r", " ").replace("\n", " ")
            sents = _get_sat(model).split(flat, threshold=threshold)
            spans, pos = [], 0
            for s in sents:
                if not s.strip():
                    continue
                i = flat.find(s.strip(), pos)
                if i < 0:
                    raise ValueError("misaligned")
                spans.append((i, i + len(s.strip())))
                pos = i + len(s.strip())
            if spans:
                return spans
        except Exception:
            pass
    return rule_split(text)


def needs_split(text: str, n_lines: int, has_internal_boundary: bool) -> bool:
    return len(text.split()) > 120 or (n_lines > 10 and not has_internal_boundary)
