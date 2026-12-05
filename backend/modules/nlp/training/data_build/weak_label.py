"""N4: weak labels on real contract sentences (CUAD + LEDGAR) from regex, role lexicon and GLiNER (spec 7.4)."""
from __future__ import annotations

import json
import re
from pathlib import Path

from backend.modules.nlp.normalize import normalize
from backend.modules.nlp.ner import lexicon, regex_layer

from .common import PROC, RAW, bio_from_spans, rng, write_jsonl

GL_LABELS = ["person", "organization", "location", "date", "money", "duration"]
GL_MAP = {"person": "PERSON", "organization": "ORG", "location": "LOCATION", "date": "DATE", "money": "MONEY",
          "duration": "DURATION"}
TOK = re.compile(r"\S+")


def sentences_cuad(limit_per_doc=60):
    out = []
    for p in sorted((RAW / "d3_cuad").rglob("full_contract_txt/**/*.txt")):
        text = re.sub(r"\s+", " ", p.read_text(encoding="utf-8", errors="ignore"))
        sents = [s.strip() for s in re.split(r"(?<=[.;])\s+(?=[A-Z(])", text) if 6 <= len(s.split()) <= 60]
        out += [(p.stem, s) for s in sents[:limit_per_doc]]
    return out


def sentences_ledgar(n=20000):
    from datasets import load_from_disk
    ds = load_from_disk(str(RAW / "d2_ledgar"))["train"]
    out = []
    for i, ex in enumerate(ds):
        t = re.sub(r"\s+", " ", ex["text"])
        first = re.split(r"(?<=[.;])\s+", t)[0]
        if 6 <= len(first.split()) <= 60:
            out.append((f"ledgar{i}", first))
        if len(out) >= n:
            break
    return out


def lf_regex(text):
    n, omap = normalize(text)
    # normalisation can change length only by dropping chars; for English sentences it is identity
    return [(e.start, e.end, e.type) for e in regex_layer.extract(n) if e.type in ("MONEY", "DATE", "DURATION", "PERCENT", "CNIC")], n


def lf_roles(text):
    return [(e.start, e.end, "ROLE") for e in lexicon.find_roles(text)]


def overlaps(a, b):
    return a[0] < b[1] and b[0] < a[1]


def char_to_token_spans(text, spans):
    toks = [(m.start(), m.end()) for m in TOK.finditer(text)]
    out = []
    for s, e, t in spans:
        idx = [i for i, (a, b) in enumerate(toks) if a < e and s < b]
        if idx:
            out.append((idx[0], idx[-1] + 1, "ID" if t == "CNIC" else t))
    return [text[a:b] for a, b in toks], toks, out


def label_sentence(model, sid, text, thr, stats):
    lf1, n = lf_regex(text)
    if n != text:
        return None
    lf2 = lf_roles(text)
    gl = [(g["start"], g["end"], GL_MAP[g["label"]], g["score"]) for g in
          model.predict_entities(text, GL_LABELS, threshold=0.5)]
    spans = list(lf1) + list(lf2)
    for g in gl:
        ov = [x for x in spans if overlaps(x, g)]
        if ov:
            if any((x[2] if x[2] != "CNIC" else "ID") != g[2] for x in ov if x in lf1):
                stats["conflict_dropped"] += 1
                return None
            stats["agree_regex_gliner"] += 1
            continue
        if g[3] >= thr:
            spans.append((g[0], g[1], g[2]))
            stats["gliner_only"] += 1
    spans.sort()
    clean, last = [], -1
    for s in spans:
        if s[0] >= last:
            clean.append(s)
            last = s[1]
    toks, _, tspans = char_to_token_spans(text, clean)
    return {"lang": "en", "src": "N4", "doc": sid, "tokens": toks, "tags": bio_from_spans(len(toks), tspans)}


def run(limit=40000, thr=0.70, chunk=500):
    """Weak labels in chunks; each chunk is appended to a partial file on disk (Drive) with a progress counter,
    so a disconnect resumes from the last finished chunk."""
    import os
    from gliner import GLiNER
    model = GLiNER.from_pretrained("urchade/gliner_multi-v2.1").to("cuda")
    sents = sentences_cuad() + sentences_ledgar()
    rng().shuffle(sents)
    sents = sents[:limit]
    out = PROC / "ner"
    out.mkdir(parents=True, exist_ok=True)
    part, prog = out / "n4_all.partial.jsonl", out / "n4_all.progress"
    st = {"done": 0, "total": len(sents), "conflict_dropped": 0, "agree_regex_gliner": 0, "gliner_only": 0, "lf1_only": 0}
    if prog.exists() and part.exists():
        st = json.loads(prog.read_text())
    elif part.exists():
        part.unlink()
    print(f"weak-label resuming from {st['done']} / {len(sents)}", flush=True)
    for s0 in range(st["done"], len(sents), chunk):
        rows = []
        for sid, text in sents[s0:s0 + chunk]:
            r = label_sentence(model, sid, text, thr, st)
            if r:
                rows.append(r)
        with open(part, "a", encoding="utf-8") as f:
            f.write("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows))
            f.flush(); os.fsync(f.fileno())
        st["done"] = min(len(sents), s0 + chunk)
        prog.write_text(json.dumps(st))
        print(f"[weak-checkpoint] {st['done']}/{len(sents)}", flush=True)
    kept = []
    for line in open(part, encoding="utf-8"):
        r = json.loads(line)
        r["id"] = f"n4_{len(kept)}"
        kept.append(r)
    docs = sorted({k["doc"] for k in kept})
    rng().shuffle(docs)
    cut = {d: ("test" if i < len(docs) * 0.05 else "val" if i < len(docs) * 0.10 else "train") for i, d in enumerate(docs)}
    for sp in ("train", "val", "test"):
        write_jsonl(out / f"n4_{sp}.jsonl", [k for k in kept if cut[k["doc"]] == sp])
    st["kept"] = len(kept)
    (out / "n4_stats.json").write_text(json.dumps(st, indent=1))
    part.unlink(); prog.unlink()
    return st


if __name__ == "__main__":
    print(run())
