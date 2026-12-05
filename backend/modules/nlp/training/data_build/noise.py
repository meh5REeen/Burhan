"""OCR-style noise augmentation (spec 7.2)."""
from __future__ import annotations

import random

UR_SETS = ["بپتٹث", "جچحخ", "دڈذ", "رڑزژ", "سش", "صض", "طظ", "عغ", "فق", "کگ", "ےی"]
UR_CONF = {c: s for s in UR_SETS for c in s}
UR_DOTS = {"ب": "ا", "پ": "ا", "ت": "ٹ", "ث": "ٹ", "ج": "ح", "چ": "ح", "خ": "ح", "ذ": "د", "ز": "ر", "ش": "س", "ض": "ص",
           "ظ": "ط", "غ": "ع", "ق": "ف", "ن": "ں"}
EN_PAIRS = [("rn", "m"), ("m", "rn"), ("l", "1"), ("1", "l"), ("I", "l"), ("l", "I"), ("O", "0"), ("0", "O"),
            ("S", "5"), ("5", "S")]
DIGITS = "0123456789"


def corrupt_text(text: str, cer: float, r: random.Random) -> str:
    """Corrupt roughly `cer` fraction of characters."""
    out, i, n = [], 0, len(text)
    while i < n:
        ch = text[i]
        if ch.isspace() or r.random() >= cer:
            out.append(ch)
            i += 1
            continue
        if ch in UR_CONF and r.random() < 0.6:
            opts = [c for c in UR_CONF[ch] if c != ch]
            out.append(r.choice(opts))
        elif ch in UR_DOTS and r.random() < 0.5:
            out.append(UR_DOTS[ch])
        elif ch.isdigit():
            op = r.random()
            if op < 0.3:
                pass  # drop
            else:
                out.append(r.choice(DIGITS))
        else:
            cands = [(a, b) for a, b in EN_PAIRS if text.startswith(a, i)]
            if cands:
                a, b = r.choice(cands)
                out.append(b)
                i += len(a)
                continue
            out.append(ch if r.random() < 0.5 else "")  # drop
        i += 1
    return "".join(out)


def noisy_lines(lines: list[str], labels: list[str], cer: float, r: random.Random):
    """Corrupt lines of a segmentation document; corrupt numbering on 10% of B lines; merge/split lines at 5%."""
    import re
    new_l, new_y = [], []
    for t, y in zip(lines, labels):
        if y == "B" and r.random() < 0.10:
            t = re.sub(r"^(\s*\(?)([^\s]{1,6})", lambda m: m.group(1) + corrupt_text(m.group(2), 0.5, r), t, count=1)
        t = corrupt_text(t, cer, r)
        new_l.append(t)
        new_y.append(y)
    out_l, out_y = [], []
    i = 0
    while i < len(new_l):
        op = r.random()
        if op < 0.025 and i + 1 < len(new_l) and new_y[i + 1] == "I":     # merge with next line
            out_l.append(new_l[i] + " " + new_l[i + 1])
            out_y.append(new_y[i])
            i += 2
            continue
        if op < 0.05 and len(new_l[i].split()) > 4:                          # split line
            ws = new_l[i].split()
            k = r.randint(2, len(ws) - 2)
            out_l += [" ".join(ws[:k]), " ".join(ws[k:])]
            out_y += [new_y[i], "I"]
            i += 1
            continue
        out_l.append(new_l[i])
        out_y.append(new_y[i])
        i += 1
    return out_l, out_y


def noisy_tokens(tokens: list[str], tags: list[str], cer: float, r: random.Random):
    """Token-level noise for NER sentences: tags stay token-aligned; tokens that vanish are removed."""
    nt, ng = [], []
    for t, g in zip(tokens, tags):
        c = corrupt_text(t, cer, r)
        if c.strip():
            nt.append(c)
            ng.append(g)
    from .common import bio_repair
    return nt, bio_repair(ng)


def measured_cer(clean: str, noisy: str) -> float:
    import edlib
    if not clean:
        return 0.0
    return edlib.align(clean, noisy)["editDistance"] / len(clean)
