"""English number-word parser ('fifty thousand' -> 50000), incl. lakh / crore."""
from __future__ import annotations

import re

UNITS = {w: i for i, w in enumerate(
    "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen "
    "fifteen sixteen seventeen eighteen nineteen".split())}
TENS = {w: 10 * (i + 2) for i, w in enumerate(
    "twenty thirty forty fifty sixty seventy eighty ninety".split())}
SCALES = {"hundred": 100, "thousand": 1000, "lakh": 10**5, "lac": 10**5, "lakhs": 10**5,
          "crore": 10**7, "crores": 10**7, "million": 10**6, "billion": 10**9}

NUMWORD_PATTERN = "|".join(sorted([*UNITS, *TENS, *SCALES], key=len, reverse=True))


def parse(text: str) -> int | None:
    toks = [t for t in re.split(r"[\s-]+", text.lower().strip()) if t and t not in ("and", "only")]
    if not toks:
        return None
    total, cur, seen = 0, 0, False
    for t in toks:
        if t in UNITS:
            cur += UNITS[t]
        elif t in TENS:
            cur += TENS[t]
        elif t in SCALES:
            s = SCALES[t]
            if s == 100:
                cur = (cur or 1) * 100
            else:
                total += (cur or 1) * s
                cur = 0
        else:
            return None
        seen = True
    return total + cur if seen else None
