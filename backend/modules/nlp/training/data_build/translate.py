"""NLLB translation with EasyProject-style marker label projection (spec 7.5). Needs a GPU (run on Colab)."""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

from .common import PROC, bio_from_spans, read_jsonl, spans_from_bio, write_jsonl, rng

CODES = {"en": "eng_Latn", "ur": "urd_Arab"}
_DIG = {**{0x06F0 + i: 48 + i for i in range(10)}, **{0x0660 + i: 48 + i for i in range(10)},
        0x060C: ",", 0x066C: ",", 0x066B: "."}   # Urdu/Arabic digits, comma (U+060C), thousands and decimal separators
MARK = re.compile(r"\[\s*(.+?)\s*\]")


def load_model(name: str = "facebook/nllb-200-distilled-1.3B"):
    import torch
    from transformers import AutoModelForSeq2SeqLM, AutoTokenizer
    tok = AutoTokenizer.from_pretrained(name)
    model = AutoModelForSeq2SeqLM.from_pretrained(name, torch_dtype=torch.float16).cuda().eval()
    return tok, model


def translate(tok, model, texts: list[str], src: str, tgt: str, bs: int = 24, beams: int = 4, max_new: int = 256):
    import torch
    tok.src_lang = CODES[src]
    order = sorted(range(len(texts)), key=lambda i: len(texts[i]))
    out = [None] * len(texts)
    for b in range(0, len(order), bs):
        idx = order[b:b + bs]
        enc = tok([texts[i] for i in idx], return_tensors="pt", padding=True, truncation=True, max_length=256).to("cuda")
        with torch.no_grad():
            gen = model.generate(**enc, forced_bos_token_id=tok.convert_tokens_to_ids(CODES[tgt]),
                                 num_beams=beams, max_new_tokens=max_new)
        for i, g in zip(idx, tok.batch_decode(gen, skip_special_tokens=True)):
            out[i] = g
    return out


def mark(tokens: list[str], tags: list[str]):
    spans = spans_from_bio(tags)
    parts, types, i = [], [], 0
    for s, e, t in spans:
        parts += tokens[i:s] + ["[", *tokens[s:e], "]"]
        types.append(t)
        i = e
    parts += tokens[i:]
    return " ".join(parts), types, spans


def _numbers(s: str) -> list[str]:
    return re.findall(r"\d[\d,\-./]*\d|\d", s)


def project(src_tokens, src_tags, translated: str):
    """Return (tokens, tags) or None when projection is unreliable (spec 7.5 filtering)."""
    _, types, _ = mark(src_tokens, src_tags)
    found = list(MARK.finditer(translated))
    if len(found) != len(types) or translated.count("[") != translated.count("]"):
        return None
    if sorted(_numbers(re.sub(r"[\[\]]", " ", translated).translate(_DIG))) != sorted(_numbers(" ".join(src_tokens))):
        return None
    toks, spans, pos = [], [], 0
    for m, t in zip(found, types):
        toks += translated[pos:m.start()].split()
        ent = m.group(1).split()
        if not ent:
            return None
        spans.append((len(toks), len(toks) + len(ent), t))
        toks += ent
        pos = m.end()
    toks += translated[pos:].split()
    return toks, bio_from_spans(len(toks), spans)


def _script_ratio(tokens) -> float:
    s = " ".join(tokens)
    ur = sum(1 for c in s if "؀" <= c <= "ۿ" and c.isalpha())
    la = sum(1 for c in s if c.isascii() and c.isalpha())
    return ur / max(1, ur + la)


def _loops(tokens) -> bool:
    n = len(tokens)
    if n < 12:
        return False
    g = [" ".join(tokens[i:i + 4]) for i in range(n - 3)]
    return len(set(g)) / len(g) < 0.6


def good_output(tgt: str, src_tokens, tokens) -> bool:
    """Quality gate: output must be in the TARGET script, must not loop, and must have a sane length.
    (An untranslated copy of the source passes the marker/number checks, so it must be rejected here.)"""
    r = _script_ratio(tokens)
    if tgt == "ur" and r < 0.6:
        return False
    if tgt == "en" and r > 0.1:
        return False
    if _loops(tokens):
        return False
    return 0.3 <= len(tokens) / max(1, len(src_tokens)) <= 3.0


# Longest plausible entity (in tokens) per type. Projection through translation sometimes lets a bracket
# swallow half a sentence ("LOCATION" over 17 tokens); such rows would teach the model wrong boundaries.
MAX_SPAN = {"PERSON": 6, "ORG": 8, "LOCATION": 6, "ROLE": 5, "ITEM": 6, "ID": 8,
            "DATE": 7, "MONEY": 5, "DURATION": 5, "PERCENT": 3}


def span_ok(tokens, tags) -> bool:
    from .common import spans_from_bio
    for s, e, t in spans_from_bio(list(tags)):
        if e - s > MAX_SPAN.get(t, 8):
            return False
        if t in ("MONEY", "DATE", "DURATION", "PERCENT", "ID") and not any(ch.isdigit() for tok in tokens[s:e] for ch in tok) \
                and t != "DURATION":
            return False
    return True


def _file_ok(path: Path, tgt: str, n: int = 300) -> bool:
    """True when the first rows of an existing result file are really in the target language."""
    try:
        rows = []
        with open(path, encoding="utf-8") as f:
            for line in f:
                rows.append(json.loads(line))
                if len(rows) >= n:
                    break
        if not rows:
            return False
        ok = sum(1 for r in rows if good_output(tgt, r["tokens"], r["tokens"]))
        return ok / len(rows) >= 0.8
    except Exception:
        return False


def run_projection(rows, src, tgt, tok, model, out_path: Path, limit: int | None = None, chunk: int = 100):
    """Translate + project in chunks. Each chunk is appended to <out>.partial.jsonl on (Drive) disk and the
    progress counter is saved, so a disconnect resumes from the last finished chunk. The final file
    <out> appears only when everything is done (the notebook's `test -f` guard relies on that)."""
    import os
    rows = rows[:limit] if limit else rows
    part = out_path.with_name(out_path.name + ".partial")
    prog = out_path.with_name(out_path.name + ".progress")
    st = {"done": 0, "kept": 0, "dropped": 0}
    if prog.exists() and part.exists():
        if _file_ok(part, tgt):
            st = json.loads(prog.read_text())
        else:
            print("saved partial file is NOT in the target language -> discarding it and starting over", flush=True)
            part.unlink()
            prog.unlink()
    elif part.exists():
        part.unlink()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    print(f"resuming from row {st['done']} / {len(rows)}", flush=True)
    for s in range(st["done"], len(rows), chunk):
        batch = rows[s:s + chunk]
        trans = translate(tok, model, [mark(r["tokens"], r["tags"])[0] for r in batch], src, tgt)
        lines = []
        for r, tr in zip(batch, trans):
            p = project(r["tokens"], r["tags"], tr)
            if p is None or len(p[0]) < 3 or not good_output(tgt, r["tokens"], p[0]) or not span_ok(p[0], p[1]):
                st["dropped"] += 1
                continue
            lines.append(json.dumps({"id": r["id"] + f"_{tgt}", "lang": tgt, "src": r.get("src_new", "N5"),
                                     "tokens": p[0], "tags": p[1]}, ensure_ascii=False))
        with open(part, "a", encoding="utf-8") as f:
            f.write("".join(l + "\n" for l in lines))
            f.flush(); os.fsync(f.fileno())
        if st["done"] == 0 and s == 0 and len(lines) < 0.05 * len(batch):
            raise RuntimeError(f"first chunk kept only {len(lines)}/{len(batch)} rows: the output is not in the target "
                               f"language ({tgt}). Stopping instead of wasting GPU hours; check the model / language code.")
        st["kept"] += len(lines)
        st["done"] = s + len(batch)
        prog.write_text(json.dumps(st))
        print(f"[checkpoint] {st['done']}/{len(rows)} rows, kept {st['kept']}, dropped {st['dropped']}", flush=True)
    os.replace(part, out_path)
    prog.unlink(missing_ok=True)
    return {"input": len(rows), "kept": st["kept"], "dropped": st["dropped"],
            "drop_rate": round(st["dropped"] / max(1, len(rows)), 3)}


def run_plain(texts: list[str], src: str, tgt: str, tok, model, bs: int = 32):
    return translate(tok, model, texts, src, tgt, bs=bs, beams=2)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("job", choices=["n5", "n6", "ledgar"])
    ap.add_argument("--limit", type=int, default=None)
    a = ap.parse_args()
    stats = {}
    if a.job == "n5":     # Urdu -> English, projected from N1
        tok, model = load_model("facebook/nllb-200-distilled-1.3B")
        rows = [dict(r, src_new="N5") for r in read_jsonl(PROC / "ner" / "n1_train.jsonl")]
        rng().shuffle(rows)
        stats = run_projection([r for r in rows if len(r["tokens"]) <= 60], "ur", "en", tok, model,
                               PROC / "ner" / "n5_train.jsonl", a.limit or 30000)
    elif a.job == "n6":   # English -> Urdu, N3 + N4
        # NOTE: the "...-easyproject" NLLB variant only COPIED the English (0% Urdu), so the plain model is used
        # (the same one that translated LEDGAR to Urdu correctly).
        final = PROC / "ner" / "n6_train.jsonl"
        if final.exists():
            if _file_ok(final, "ur"):
                print("n6_train.jsonl already exists and is valid Urdu -> skipping")
                raise SystemExit(0)
            print("existing n6_train.jsonl is NOT Urdu -> deleting it and redoing", flush=True)
            final.unlink()
        tok, model = load_model("facebook/nllb-200-distilled-1.3B")
        rows = [dict(r, src_new="N6") for p in ("n3_train.jsonl", "n4_train.jsonl")
                if (PROC / "ner" / p).exists() for r in read_jsonl(PROC / "ner" / p)]
        rng().shuffle(rows)
        stats = run_projection([r for r in rows if 4 <= len(r["tokens"]) <= 60], "en", "ur", tok, model,
                               PROC / "ner" / "n6_train.jsonl", a.limit or 40000)
    else:
        from datasets import load_from_disk
        from .common import RAW
        ds = load_from_disk(str(RAW / "d2_ledgar"))
        names = ds["train"].features["label"].names
        tok, model = load_model("facebook/nllb-200-distilled-1.3B")
        rows = [ex for ex in ds["train"] if len(ex["text"].split()) <= 120][: (a.limit or 15000)]
        texts = [ex["text"].replace("\n", " ") for ex in rows]
        ur = run_plain(texts, "en", "ur", tok, model)
        lab = {n: x for n, x in zip(set(names), run_plain(sorted(set(names)), "en", "ur", tok, model))}
        write_jsonl(PROC / "translated" / "ledgar_ur.jsonl",
                    ({"text_en": t, "text_ur": u, "label_ur": lab.get(names[ex["label"]])} for t, u, ex in zip(texts, ur, rows)))
        stats = {"translated": len(ur)}
    print(json.dumps(stats))
