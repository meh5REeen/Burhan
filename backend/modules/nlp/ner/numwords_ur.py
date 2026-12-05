"""Urdu number-word lookup tables (0-100, each number has its own word) and a greedy parser.

Linguistic lookup table written as code, not training data (spec 6.7).
"""
from __future__ import annotations

_UNITS = (
    "صفر ایک دو تین چار پانچ چھ سات آٹھ نو دس "
    "گیارہ بارہ تیرہ چودہ پندرہ سولہ سترہ اٹھارہ انیس بیس "
    "اکیس بائیس تئیس چوبیس پچیس چھبیس ستائیس اٹھائیس انتیس تیس "
    "اکتیس بتیس تینتیس چونتیس پینتیس چھتیس سینتیس اڑتیس انتالیس چالیس "
    "اکتالیس بیالیس تینتالیس چوالیس پینتالیس چھیالیس سینتالیس اڑتالیس انچاس پچاس "
    "اکاون باون ترپن چون پچپن چھپن ستاون اٹھاون انسٹھ ساٹھ "
    "اکسٹھ باسٹھ تریسٹھ چوسٹھ پینسٹھ چھیاسٹھ سڑسٹھ اڑسٹھ انہتر ستر "
    "اکہتر بہتر تہتر چوہتر پچھتر چھہتر ستتر اٹھہتر انیاسی اسی "
    "اکیاسی بیاسی تراسی چوراسی پچاسی چھیاسی ستاسی اٹھاسی نواسی نوے "
    "اکانوے بانوے ترانوے چورانوے پچانوے چھیانوے ستانوے اٹھانوے ننانوے"
).split()
assert len(_UNITS) == 100, len(_UNITS)

WORDS: dict[str, int] = {w: i for i, w in enumerate(_UNITS)}
# common spelling variants
WORDS.update({"چھے": 6, "ساتھ": 60, "پینتالس": 45, "اٹھاره": 18, "بائس": 22, "تیئس": 23})
MULTIPLIERS: dict[str, int] = {"سو": 100, "ہزار": 1000, "لاکھ": 100000, "کروڑ": 10**7, "ارب": 10**9}

NUMWORD_PATTERN = "|".join(sorted([*WORDS, *MULTIPLIERS], key=len, reverse=True))


def parse(text: str) -> int | None:
    """Parse a sequence of Urdu number words ('پانچ لاکھ پچاس ہزار') to an int. None if invalid."""
    toks = text.split()
    if not toks:
        return None
    total, cur, seen = 0, 0, False
    for t in toks:
        if t in WORDS:
            cur += WORDS[t]
            seen = True
        elif t in MULTIPLIERS:
            m = MULTIPLIERS[t]
            seen = True
            if m == 100:
                cur = (cur or 1) * 100 if cur < 100 else cur * 100
            else:
                total += (cur or 1) * m
                cur = 0
        else:
            return None
    return total + cur if seen else None
