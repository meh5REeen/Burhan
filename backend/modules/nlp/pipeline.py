"""End-to-end pipeline: OCR JSON -> clauses, entities, relations, slots, obligations (spec 4.2)."""
from __future__ import annotations

import json
import re
from pathlib import Path

from . import __version__
from .adapters import ocr_adapter
from .adapters.ocr_adapter import OcrDoc
from .ner import duties, lexicon, parties, postrules, property_layer, regex_layer, resolve, summary, textutil
from .model_files import require_weights
from .normalize import normalize, span_to_original
from .segment import merge, rules, sat_fallback


_DEFAULTS = {k: getattr(merge, k) for k in ("T_RULE", "T_MODEL", "T_RULE_LOW", "T_MODEL_LOW", "T_NOISE")}
_DEFAULTS["TAU"] = resolve.TAU


def apply_thresholds(path: Path | None = None, values: dict | None = None) -> None:
    """Reset merge / conflict thresholds to the spec defaults, then apply validation-tuned ones if given."""
    vals = dict(_DEFAULTS)
    if path is not None and Path(path).exists():
        vals.update(json.loads(Path(path).read_text(encoding="utf-8")))
    vals.update(values or {})
    for k, v in vals.items():
        setattr(resolve if k == "TAU" else merge, k, v)


class Pipeline:
    def __init__(self, models_dir: str | Path | None = None, use_sat_model: str | None = None,
                 segmenter_mode: str = "auto", ner_mode: str = "auto"):
        """models_dir: folder containing trained `line_tagger/` and `ner/` (ONNX or torch). Absent -> baseline B0."""
        self.models_dir = Path(models_dir) if models_dir else Path(__file__).resolve().parent / "artifacts"
        self.sat_model = use_sat_model
        self.line_tagger = None
        self.ner_tagger = None
        if segmenter_mode != "rules" and (self.models_dir / "line_tagger" / "model.pt").exists():
            require_weights(self.models_dir / "line_tagger" / "model.pt")   # LFS pointer -> clear error, not a torch crash
            from .segment.line_tagger import LineTagger
            self.line_tagger = LineTagger.load(self.models_dir / "line_tagger")
        if ner_mode != "regex" and (self.models_dir / "ner" / "model.pt").exists():
            require_weights(self.models_dir / "ner" / "model.pt")
            from .ner.tagger import NerTagger
            self.ner_tagger = NerTagger.load(self.models_dir / "ner")
        apply_thresholds(self.models_dir / "thresholds.json" if self.line_tagger or self.ner_tagger else None)

    # ------------------------------------------------------------------
    def process_file(self, path: str | Path) -> dict:
        return self.process(ocr_adapter.load(path))

    def segment(self, doc: OcrDoc | dict) -> dict:
        """STAGE 1: OCR doc -> clauses + noise segments (no NER). Output feeds `extract`."""
        if isinstance(doc, dict):
            doc = ocr_adapter.from_dict(doc)
        nt, omap = normalize(doc.doc_text)
        nlines = nt.split("\n") if doc.lines else []
        # normalised line start offsets
        nstart, pos = [], 0
        for l in nlines:
            nstart.append(pos)
            pos += len(l) + 1
        hits = rules.detect(nlines)
        probs = self.line_tagger.predict(doc, nlines, hits) if self.line_tagger else None
        segs = merge.build_segments(nlines, hits, probs)
        assert merge.check_partition(segs, len(nlines))

        clauses, noise = [], []
        top_id = None
        cn = 0
        for s in segs:
            ns, ne = nstart[s.first], nstart[s.last] + len(nlines[s.last])
            if s.kind == "noise":
                a, b = span_to_original(omap, ns, ne) if ne > ns else (omap[ns], omap[ns])
                noise.append({"text": doc.doc_text[a:b], "start": a, "end": b,
                              "line_ids": [doc.lines[i].line_id for i in range(s.first, s.last + 1)]})
                continue
            spans = [(ns, ne)]
            body = nt[ns:ne]
            n_internal = sum(1 for i in range(s.first + 1, s.last + 1) if hits[i].conf >= 0.6)
            # Extra sentence splitting is off unless a SaT model is requested: it lowered clause F1 on validation data
            # (0.924 without it, 0.817 with it).
            if self.sat_model and sat_fallback.needs_split(body, s.last - s.first + 1, n_internal > 0):
                parts = sat_fallback.split(body, self.sat_model)
                if len(parts) > 1:
                    spans = [(ns + a, ns + b) for a, b in parts]
            for k, (a, b) in enumerate(spans):
                cn += 1
                cid = f"{doc.doc_id}_C{cn}"
                is_sub = k > 0 or (s.level >= 1 and top_id is not None)
                parent = top_id if (s.level >= 1 and k == 0) else (cid_first if k > 0 else None)
                if k == 0:
                    cid_first = cid
                    if s.level == 0:
                        top_id = cid
                oa, ob = span_to_original(omap, a, b)
                li = [doc.lines[i].line_id for i in range(s.first, s.last + 1)
                      if doc.lines[i].end > oa and doc.lines[i].start < ob] or [doc.lines[s.first].line_id]
                clauses.append({
                    "clause_id": cid, "parent_id": parent, "number": s.number if k == 0 else None,
                    "heading": s.heading if k == 0 else None, "text": doc.doc_text[oa:ob],
                    "start": oa, "end": ob, "line_ids": li,
                    "lang": ocr_adapter.detect_lang(doc.doc_text[oa:ob]),
                    "seg_source": "sat" if k > 0 else s.seg_source, "seg_conf": round(float(s.seg_conf), 3)})
        return {"stage": "segmentation", "doc_id": doc.doc_id, "lang": doc.lang, "pipeline_version": __version__,
                "doc_text": doc.doc_text, "clauses": clauses, "noise_segments": noise}

    def extract(self, seg: dict) -> dict:
        """STAGE 2: segmentation output -> entities, relations, slots, obligations (full output of spec 4.2)."""
        import bisect
        doc = type("D", (), {"doc_id": seg["doc_id"], "lang": seg["lang"], "doc_text": seg["doc_text"]})()
        nt, omap = textutil.separate_words(*normalize(doc.doc_text))   # OCR joins words such as "بابرولد"
        clauses = [dict(c) for c in seg["clauses"]]
        for c in clauses:   # original offsets -> normalised offsets (omap is monotonic)
            c["_n"] = (bisect.bisect_left(omap, c["start"]), bisect.bisect_left(omap, c["end"]))
        return self._assemble(doc, nt, omap, clauses, seg["noise_segments"], *self._ner(nt, clauses))

    def process(self, doc: OcrDoc | dict) -> dict:
        """Both stages in one call."""
        return self.extract(self.segment(doc))

    def segment_only(self, doc: OcrDoc | dict):
        """Return (segments, normalised lines) without running NER (used by evaluation)."""
        if isinstance(doc, dict):
            doc = ocr_adapter.from_dict(doc)
        nt, _ = normalize(doc.doc_text)
        nlines = nt.split("\n") if doc.lines else []
        hits = rules.detect(nlines)
        probs = self.line_tagger.predict(doc, nlines, hits) if self.line_tagger else None
        return merge.build_segments(nlines, hits, probs), nlines

    # ------------------------------------------------------------------
    def _ner(self, nt: str, clauses: list[dict]):
        all_ents: list[regex_layer.Ent] = []
        for c in clauses:
            lo, hi = c["_n"]
            seg = nt[lo:hi]
            rx = regex_layer.extract(seg)
            for e in rx:
                e.start += lo; e.end += lo; e.clause_id = c["clause_id"]
            model = []
            if self.ner_tagger:
                model = self.ner_tagger.predict(seg)
                for e in model:
                    e.start += lo; e.end += lo
            rule = lexicon.find_roles(seg)
            for e in rule:
                e.start += lo; e.end += lo
            rule += postrules.rule_persons(nt, rx + model + rule, lo, hi)
            ents = resolve.resolve(rx, model, rule)
            for e in ents:
                e.clause_id = c["clause_id"]
            all_ents.extend(ents)
        first = next((c["_n"][0] for c in clauses if c["number"]), len(nt))      # end of the opening section
        closing = frozenset(c["clause_id"] for c in clauses if c["_n"][0] > first and merge.CLOSING.match(nt[c["_n"][0]:c["_n"][1]]))
        all_ents = [e for e in map(_tidy, all_ents) if e]
        where = lambda e: next((c["clause_id"] for c in clauses if c["_n"][0] <= e.start < c["_n"][1]), "")
        overlap = lambda x, y: x.start < y.end and y.start < x.end

        def put(new: list[regex_layer.Ent], keep: tuple = ()) -> None:
            """Add rule entities; they replace what they overlap, except the types in `keep`."""
            nonlocal all_ents
            for e in new:
                e.clause_id = where(e)
                if not e.clause_id or any(overlap(e, x) and x.type in keep for x in all_ents):
                    continue
                all_ents = [x for x in all_ents if not overlap(e, x)] + [e]

        # "First Partner": the tagger often returns only "Partner"
        put([r for r in lexicon.find_roles(nt) if parties.ordinal(r.text)])
        put(property_layer.extract(nt), keep=("CNIC", "PHONE", "MONEY", "PERCENT"))
        plist, found = parties.find(nt, all_ents, first)
        put(found, keep=("CNIC", "PHONE"))
        homes = [(e.start, e.end) for e in found if e.type == "LOCATION"]
        put(parties.loose_addresses(nt, homes), keep=("CNIC", "PHONE", "MONEY", "AREA"))
        put([a for a in parties.aliases(nt, all_ents) if not any(overlap(a, e) and e.value for e in found)])
        put(parties.known_names(nt, plist, found), keep=("LOCATION",))
        put(parties.role_mentions(nt, plist), keep=("LOCATION", "ORG"))
        parties.spelling_variants(plist, all_ents)
        all_ents.sort(key=lambda e: (e.start, e.end))

        rels = []
        for c in clauses:
            lo, hi = c["_n"]
            cents = [e for e in all_ents if e.clause_id == c["clause_id"]]
            for r in postrules.relations(nt, cents, lo, hi) + postrules.definitions(nt, cents, lo, hi, unlinked=True):
                for key in ("head", "tail"):
                    t = r.get(key)
                    if t is not None and not any(t is e for e in all_ents):
                        if any(overlap(t, e) for e in all_ents):     # a piece of something already found
                            t = r[key] = next(e for e in all_ents if overlap(t, e))
                        else:
                            t.clause_id = c["clause_id"]
                            all_ents.append(t)
                rels.append(r)
        defs = [r for r in rels if r["type"] == "DEFINED_AS"]
        for d in defs:                      # "X s/o Y ... called the Seller": the Seller is X, not Y
            d["head"] = next((m.name for p in plist for m in p.members if m.parent is d["head"] and d["head"] is not None), d["head"])
        put(parties.add_defined(nt, plist, defs), keep=("CNIC", "PHONE"))
        rels = [r for r in rels if r["type"] != "DEFINED_AS" or r["head"] is not None]
        rels = [r for r in rels if all(r.get(k) is None or any(r[k] is e for e in all_ents) for k in ("head", "tail"))]
        # what the document says about each party directly, also when it is printed as a form
        here = lambda e: any(e is x for x in all_ents)
        for m in (m for p in plist for m in p.members if here(m.name)):
            own = [("SPOUSE_OF" if m.relation in ("wife", "widow") else "CHILD_OF", m.parent), ("RESIDES_AT", m.address),
                   ("HAS_ID", next((e for e in all_ents if e.type == "CNIC" and m.begin <= e.start < m.end + 40
                                    and not any(o.begin > m.begin and o.begin <= e.start for p in plist for o in p.members)), None))]
            for typ, tail in own:
                if tail is not None and here(tail):
                    rels = [r for r in rels if r["type"] != typ or (r["tail"] is not tail and r["head"] is not m.name)]
                    rels.append({"type": typ, "head": m.name, "tail": tail, "alias": None})
        all_ents.sort(key=lambda e: (e.start, e.end))
        for e in all_ents:
            if e.type == "PERSON" and isinstance(e.value, dict) and e.value.get("alias"):
                rels.append({"type": "HAS_ALIAS", "head": e, "tail": None, "alias": e.value["alias"]})
        for p in plist:
            for m in p.members:
                if any(m.name is e for e in all_ents):
                    rels += [{"type": "HAS_ROLE", "head": m.name, "tail": None, "alias": r} for r in p.roles]
        clause_spans = [(c["clause_id"], *c["_n"]) for c in clauses]
        share = summary.shares(nt, all_ents, plist, clause_spans)
        rels += [{"type": "HAS_SHARE", "head": h, "tail": s["quantity"], "alias": s["of"]} for s in share for h in s["holders"]]
        duty = duties.extract(nt, all_ents, clause_spans, closing,
                              lambda e: parties.party_of(e, plist) is not None or parties.scope(nt, e) is not None)
        summ = summary.build(nt, all_ents, rels, plist, duty, share, clause_spans, first, closing)
        return all_ents, rels, duty, summ

    def _assemble(self, doc, nt, omap, clauses, noise, ents, rels, duty, summ) -> dict:
        for i, e in enumerate(ents, 1):
            e.ent_id = f"E{i}"
        out_ents = []
        for e in ents:
            a, b = span_to_original(omap, e.start, e.end)
            out_ents.append({"ent_id": e.ent_id, "clause_id": e.clause_id, "type": e.type,
                             "text": doc.doc_text[a:b], "start": a, "end": b,
                             "value": _value(e), "source": e.source, "conf": round(float(e.conf), 3)})
        out_rels = [{"type": r["type"], "head": r["head"].ent_id if r.get("head") else None,
                     "tail": r["tail"].ent_id if r.get("tail") else None, "alias": r.get("alias")} for r in rels]
        cl = [(c["clause_id"], *c["_n"]) for c in clauses]
        sl = postrules.slots(nt, ents, cl)
        out_slots = {k: (None if v is None else {"value": _value(v["ent"]), "ent_id": v["ent"].ent_id,
                                                 "clause_id": v["clause_id"]}) for k, v in sl.items()}
        obs = [{"clause_id": o["clause_id"], "kind": o["kind"], "actor": o["actor"].ent_id if o["actor"] else None,
                "actors": [a.ent_id for a in o["actors"]], "trigger": o["trigger"], "action_text": o["action_text"],
                "text": o["text"], "deadline_ent": o["deadline"].ent_id if o["deadline"] else None}
               for o in duty if o["kind"] in ("duty", "prohibition")]
        for c in clauses:
            c.pop("_n")
        return {"doc_id": doc.doc_id, "lang": doc.lang, "pipeline_version": __version__,
                "summary": summ, "clauses": clauses, "noise_segments": noise, "entities": out_ents,
                "relations": out_rels, "slots": out_slots, "obligations": obs}


_COMPANY = re.compile(r"\b(?:Ltd|Limited|Pvt|LLC|Inc|Corporation|Enterprises?|Traders|Industries|Mills|Associates)\b|لمیٹڈ|پرائیویٹ|ٹریڈرز|انٹرپرائز", re.I)


def _tidy(e):
    """Edges and obvious rubbish of tagger output, judged with the document rather than one sentence in view."""
    if e.source != "model":
        return e
    t = e.text
    while t and t[-1] in " \"“”'‘’)/(،,.":
        t = t[:-1]
    t = re.sub(r"['’]s$", "", t)
    lead = len(t) - len(t.lstrip(" \"“”'‘’(/،,."))
    e.start, e.end, e.text = e.start + lead, e.start + len(t), t[lead:]
    if e.type in ("PERSON", "LOCATION") and _COMPANY.search(e.text):
        e.type = "ORG"
    if e.type == "ROLE" and re.match(r"the\s", e.text, re.I):
        e.start, e.text = e.start + 4, e.text[4:]
    latin = re.search(r"[A-Za-z]", e.text)
    if not e.text or (e.type in ("ORG", "PERSON", "LOCATION") and latin and not re.search(r"[A-Z]", e.text)):
        return None                         # "hawking vendors"
    if e.type == "LOCATION" and re.fullmatch(r"(?:plot|house|mohallah?|street|flat|no|\W)+", e.text, re.I):
        return None                         # a printed form label
    if e.type == "PERSON" and latin and not re.search(r"[A-Za-z]{3}", e.text):
        return None                         # list letters: "B.", "E. F. To"
    return e


def _value(e):
    if e.value is None:
        return None
    if e.type == "MONEY":
        return {"amount": e.value, "currency": "PKR"}
    if e.type == "PERCENT":
        return {"percent": e.value}
    return e.value


def process_path(inp: str | Path, out: str | Path | None = None, **kw) -> dict:
    res = Pipeline(**kw).process_file(inp)
    if out:
        Path(out).write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
    return res
