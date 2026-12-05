"""Find the numbers in a clause so the model is told them explicitly. Code does this, never the model.

Handles what real contracts write: digits with thousands commas ("15,000", Indian "1,00,000"), a currency prefix
("PKR 15,000", "Rs. 25,000/-"), lakh / crore / million / thousand, written numbers ("sixty", "twenty-four", "one hundred and
twenty") and a working/calendar/business/consecutive qualifier ("30 working days"). Each item is
{"raw", "value", "unit", "per"}. `unit` is the word as written, lower-cased ("hours", "days"); a currency amount has unit "rupees".
`value` is the figure with any lakh/crore multiplier applied (5 lakh -> 500000). Nothing is converted between units.
Not handled: Urdu-script number words, "a week" / "a month" without a figure, ranges ("8 to 10 hours" is read as "10 hours").
"""
import re

_UNITS = {"zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9,
          "ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14, "fifteen": 15, "sixteen": 16,
          "seventeen": 17, "eighteen": 18, "nineteen": 19}
_TENS = {"twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90}
_MULTIPLIER = {"lakh": 100_000, "lac": 100_000, "crore": 10_000_000, "million": 1_000_000, "thousand": 1_000}

_DIGITS = r"\d{1,3}(?:,\d{2,3})+(?:\.\d+)?|\d+(?:\.\d+)?"
_UNIT_WORDS = "|".join(sorted(_UNITS, key=len, reverse=True))
_TEN_WORDS = "|".join(_TENS)
_WORD_NUMBER = (
    rf"(?:(?:{_UNIT_WORDS})\s+hundred(?:\s+and)?\s+)?"
    rf"(?:(?:{_TEN_WORDS})(?:[-\s](?:one|two|three|four|five|six|seven|eight|nine))?|{_UNIT_WORDS})"
)
_MULT = r"(?:\s*(?P<mult>lakhs?|lacs?|crores?|millions?|thousands?))?"
_QUALIFIER = r"(?:(?:working|calendar|business|consecutive)\s+)?"
_TIME_UNIT = r"hours?|days?|weeks?|months?|years?"
_UNIT = rf"(?P<unit>{_TIME_UNIT}|rupees?|employees?|per\s*cent|percent|%)"
_PER = r"(?:\s*(?:per|a|an|/)\s*(?P<per>hour|day|week|month|year))?"

_CURRENCY = re.compile(rf"(?:\b(?:PKR|Rs\.?|Rupees)|₨)\s*(?P<amt>{_DIGITS}){_MULT}(?:\s*/-)?{_PER}", re.I)
_DIGIT_UNIT = re.compile(rf"(?<![\w,.])(?P<amt>{_DIGITS}){_MULT}\s*{_QUALIFIER}{_UNIT}(?![A-Za-z]){_PER}", re.I)
_WORD_UNIT = re.compile(rf"\b(?P<words>{_WORD_NUMBER}){_MULT}\s+{_QUALIFIER}{_UNIT}(?![A-Za-z]){_PER}", re.I)


def _number(raw: str):
    cleaned = raw.replace(",", "")
    return float(cleaned) if "." in cleaned else int(cleaned)


def _words_to_int(words: str) -> int:
    total = 0
    for token in re.split(r"[-\s]+", words.lower()):
        if token in _UNITS:
            total += _UNITS[token]
        elif token in _TENS:
            total += _TENS[token]
        elif token == "hundred":
            total = (total or 1) * 100
    return total


def _multiplier(raw: str | None) -> int:
    return _MULTIPLIER.get((raw or "").lower().rstrip("s"), 1)


def _clean(value):
    return int(value) if isinstance(value, float) and value.is_integer() else value


def _item(match, value, unit: str) -> dict:
    return {"raw": match.group(0).strip(), "value": _clean(value), "unit": unit.lower(), "per": (match.groupdict().get("per") or "").lower()}


def extract(text: str) -> tuple:
    """Every quantity in `text`, in the order they appear. Overlapping matches keep the longer one."""
    found: list[tuple[int, int, dict]] = []
    for match in _CURRENCY.finditer(text or ""):
        found.append((match.start(), match.end(), _item(match, _number(match.group("amt")) * _multiplier(match.group("mult")), "rupees")))
    for match in _DIGIT_UNIT.finditer(text or ""):
        unit = re.sub(r"\s+", "", match.group("unit"))
        found.append((match.start(), match.end(), _item(match, _number(match.group("amt")) * _multiplier(match.group("mult")), unit)))
    for match in _WORD_UNIT.finditer(text or ""):
        unit = re.sub(r"\s+", "", match.group("unit"))
        found.append((match.start(), match.end(), _item(match, _words_to_int(match.group("words")) * _multiplier(match.group("mult")), unit)))
    found.sort(key=lambda t: (t[0], -(t[1] - t[0])))
    kept: list[tuple[int, int, dict]] = []
    for start, end, item in found:
        if kept and start < kept[-1][1]:
            if end - start > kept[-1][1] - kept[-1][0]:
                kept[-1] = (start, end, item)
            continue
        kept.append((start, end, item))
    return tuple(item for _, _, item in kept)
