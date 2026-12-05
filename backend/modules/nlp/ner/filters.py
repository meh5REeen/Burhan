"""Clean-up of tagger output that is wrong on its face. No learning: fixed word lists and simple checks."""
from __future__ import annotations

import re

from . import numwords_en as nen
from . import numwords_ur as nur
from .lexicon import keywords
from .regex_layer import Ent

# Words that on their own never make up a person's name: titles, pronouns, form labels, job titles,
# party words and place / body words. A PERSON is dropped only when EVERY word in it is one of these
# (or a role term), so "Ali Khan" or "Mr Ahmed" are kept.
_GENERIC = set("""a an the and or of for to by in on at mr mrs ms miss dr m s i we us he she they
    name names father mother husband wife son daughter detail details signature deponent witness
    user users person persons party parties owner property authorized authorised representative representatives
    assignee assignees heirs nominee nominees agent agents successors
    executive chief revenue officer director deputy assistant manager president secretary chairman
    thumb impression seal stamp signatures cnic no
    نشان انگوٹھا دستخط مہر نام ولدیت پتہ شناختی کارڈ نمبر
    housing national police foundation punjab sindh kpk balochistan""".split())


_NOT_ORG = {"cnic", "no", "thumb", "impression", "signature", "signatures", "name", "seal", "firm", "bank", "society", "فرم", "بینک", "دفتر", "ادارہ"}
_UNIT_ONLY = re.compile(r"کنال|مرلہ|مرلے|ایکڑ|kanals?|marlas?|acres?", re.I)


def _words(text: str) -> list[str]:
    """Lower-case words without punctuation or possessive endings."""
    t = re.sub(r"['’]s\b", "", text.lower())
    return re.findall(r"[a-z؀-ۿ]+", t)


def _role_terms() -> set[str]:
    roles = keywords()["roles"]
    return {" ".join(_words(t)) for lang in ("en", "ur") for t in roles[lang]}


def _has_number(text: str) -> bool:
    if re.search(r"\d", text):
        return True
    if any(re.fullmatch(nen.NUMWORD_PATTERN, w) for w in re.findall(r"[a-z]+", text.lower())):
        return True
    return any(w in nur.WORDS or w in nur.MULTIPLIERS for w in re.findall(r"[؀-ۿ]+", text))


def clean(model_ents: list[Ent]) -> list[Ent]:
    """Drop or retype tagger entities. Regex and rule entities are not passed through here."""
    roles = _role_terms()
    role_words = {w for r in roles for w in r.split()}
    out = []
    for e in model_ents:
        # An amount or a length of time needs a number: blank lines and "travel expenses" are not values.
        if e.type in ("MONEY", "DURATION") and not _has_number(e.text):
            continue
        if e.type == "DATE" and not (_has_number(e.text) or re.search(r"\b(?:every|each)\b|ہر", e.text, re.I)):
            continue                                        # "date of transfer" is not a date
        if e.type == "ITEM" and _UNIT_ONLY.fullmatch(e.text.strip()):
            continue
        if e.type == "ORG" and all(w in _NOT_ORG for w in _words(e.text)):
            continue
        if e.type in ("PERSON", "ORG"):
            words = _words(e.text)
            if words and words[0] == "the":
                words = words[1:]
            if " ".join(words) in roles:
                e.type = "ROLE"
            elif e.type == "PERSON" and all(w in _GENERIC or w in role_words for w in words):
                continue
        out.append(e)
    return out
