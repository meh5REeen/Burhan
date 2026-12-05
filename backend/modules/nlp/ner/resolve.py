"""C3: conflict resolution between regex and model entities."""
from __future__ import annotations

from . import filters
from .regex_layer import Ent

REGEX_WINS = {"CNIC", "PHONE", "PERCENT", "MONEY", "DATE", "DURATION"}
MODEL_TYPES = {"PERSON", "ORG", "LOCATION", "ROLE", "ITEM"}
TAU = 0.5


def _overlap(a: Ent, b: Ent) -> bool:
    return a.start < b.end and b.start < a.end


def resolve(regex_ents: list[Ent], model_ents: list[Ent], rule_ents: list[Ent] | None = None,
            tau: float | None = None) -> list[Ent]:
    """regex_ents: exact patterns; model_ents: tagger output; rule_ents: lexicon / rule fallbacks."""
    tau = TAU if tau is None else tau   # read at call time so a tuned value applies
    out: list[Ent] = []
    for e in regex_ents:
        e.extra["kind"] = e.type
        out.append(e)
    covered = [e for e in out]
    cand = []
    for m in filters.clean(model_ents):
        if m.type in MODEL_TYPES and m.conf >= tau:
            cand.append(m)
        elif m.type in ("MONEY", "DATE", "DURATION", "PERCENT", "ID"):
            if not any(_overlap(m, r) for r in regex_ents):
                m.value = None
                cand.append(m)
    for r in rule_ents or []:
        cand.append(r)
    # overlapping non-regex spans: higher confidence, then longer
    cand.sort(key=lambda e: (-e.conf, -(e.end - e.start), e.start))
    for c in cand:
        if any(_overlap(c, k) for k in covered):
            continue
        out.append(c)
        covered.append(c)
    return sorted(out, key=lambda e: (e.start, e.end))
