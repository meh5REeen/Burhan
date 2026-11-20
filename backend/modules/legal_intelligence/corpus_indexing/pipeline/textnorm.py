"""Character-level normalisation. Raw text is always kept alongside the result."""
import re
import unicodedata

# Dash look-alikes the portal uses as artefacts; all become an em dash in the normalised text.
_DASH_ARTEFACTS = re.compile("[⎯⸺⸻―─]+")
# The portal renders the dash of "heading.—" / "namely:—" / "word—word" as a short run of
# underscores (2-4). Real form blanks are longer runs (5+) or stand alone after a word and a
# space, so those are left alone.
_UNDERSCORE_DASH = re.compile(r"(?<=[.:;,])\s*_{2,4}(?!_)")        # "heading.___(1)", "namely: __"
_GLUED_UNDERSCORES = re.compile(r"(?<=[^\s_])_{2,4}(?!_)")          # "this Part___", "sale__according"
_SPACE_LIKE = re.compile("[       ]")
_ZERO_WIDTH = re.compile("[­​‌‍﻿]")
_MULTI_SPACE = re.compile(r"[ \t]+")
_PUA = re.compile("[-]")
_BAD_CHARS = re.compile("[�\x00-\x08\x0b\x0c\x0e-\x1f]")
_STRAY_UNDERSCORES = re.compile(r"_{2,}")


def _symbol_font(m: "re.Match") -> str:
    """Word's Symbol-font glyphs arrive as U+F0xx where xx is the ASCII code (a space, a digit, a hyphen);
    U+F0BE is what the portal uses for the dash after a heading. Anything else is left for the gate."""
    cp = ord(m.group(0))
    if cp == 0xF0BE:
        return "—"
    code = cp - 0xF000
    return chr(code) if 0x20 <= code <= 0x7E else m.group(0)


_SYMBOL_FONT = re.compile("[-]")


def normalize_line(raw: str) -> str:
    """NFC, unify spaces and hyphens, turn dash artefacts into an em dash."""
    t = _SYMBOL_FONT.sub(_symbol_font, raw)
    t = unicodedata.normalize("NFC", t)        # also maps U+037E (Greek question mark) to ';'
    t = _ZERO_WIDTH.sub("", t)
    t = _SPACE_LIKE.sub(" ", t)
    t = t.replace("‑", "-")               # non-breaking hyphen
    t = _DASH_ARTEFACTS.sub("—", t)
    t = _UNDERSCORE_DASH.sub("—", t)
    t = _GLUED_UNDERSCORES.sub("—", t)
    t = _MULTI_SPACE.sub(" ", t)
    return t.strip()


def char_flags(text: str) -> dict:
    """Counts used for character sanity checks."""
    return {
        "pua": len(_PUA.findall(text)),
        "bad": len(_BAD_CHARS.findall(text)),
        "stray_underscores": len(_STRAY_UNDERSCORES.findall(text)),
    }
