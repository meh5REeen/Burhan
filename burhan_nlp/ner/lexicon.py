"""Lexicon-based ROLE tagger (B0 NER baseline: regex + lexicons only) and resource loader."""
from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path

import yaml

from .regex_layer import Ent
from .textutil import words_re

RES = Path(__file__).resolve().parents[2] / "resources"


@lru_cache(maxsize=1)
def keywords() -> dict:
    data = yaml.safe_load((RES / "keywords.yaml").read_text(encoding="utf-8"))
    mined = RES / "keywords_mined.yaml"
    if mined.exists():  # automatically mined extensions (data_build/mine_lexicons.py)
        extra = yaml.safe_load(mined.read_text(encoding="utf-8")) or {}
        for slot, v in (extra.get("slots") or {}).items():
            for lang in ("en", "ur"):
                data["slots"][slot][lang] = sorted(set(data["slots"][slot][lang]) | set(v.get(lang, [])))
        for lang in ("en", "ur"):
            r = (extra.get("roles") or {}).get(lang, [])
            data["roles"][lang] = sorted(set(data["roles"][lang]) | set(r))
    return data


@lru_cache(maxsize=1)
def _role_re() -> re.Pattern:
    roles = keywords()["roles"]
    terms = sorted({t for l in ("en", "ur") for t in roles[l]}, key=len, reverse=True)
    return words_re(terms)


def find_roles(text: str) -> list[Ent]:
    return [Ent("ROLE", m.start(), m.end(), m.group(0), None, source="rule", conf=0.7)
            for m in _role_re().finditer(text)
            if not (m.group(0) == "شریک" and re.match(r"\s*(?:ہو|کر|رہ)", text[m.end():]))]   # "to take part"
