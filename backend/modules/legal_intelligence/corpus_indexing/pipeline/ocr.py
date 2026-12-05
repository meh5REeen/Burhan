"""OCR for pages whose text layer cannot be trusted (stage 1 flagged them as scanned or garbled).

Safety rules (the plan's, and why a digit slip is the dangerous error: section 73 vs 78):
  * Two independent engines read every page (Tesseract through its command line; RapidOCR through onnxruntime when
    installed) and every orientation that makes sense (upright and mirrored: one corpus page is a mirror-reversed scan).
  * A page is ACCEPTED only when the best engine is confident AND the two engines agree AND no number is read
    differently. Otherwise it is REJECTED: the text is kept for a human to look at, but is never loaded as law.
  * With a single engine there is nothing to cross-check, so the bar is much higher.
  * Nothing here rewrites text that has a good text layer; only flagged pages are touched.
"""
import difflib
import io
import os
import re
import shutil
import subprocess
import tempfile

import pymupdf

COMMON = frozenset("the of and to in a is be by or for any shall may as that this with on at from under it not which such "
                   "who has are was were have been but if its their his her an all other person act section than then there "
                   "where when what upon into out so no only also one said provided government order rules rule law court".split())
ACCEPT_CONF = 75.0              # best engine's mean word confidence (0-100)
ACCEPT_CONF_SINGLE = 90.0       # when only one engine is available
ACCEPT_AGREEMENT = 0.85         # share of words the two engines agree on
MIN_WORDS = 20
_NUMTOK = re.compile(r"\d")


def tesseract_available() -> bool:
    return shutil.which("tesseract") is not None


def rapidocr_available() -> bool:
    try:
        import rapidocr_onnxruntime  # noqa: F401
        return True
    except Exception:
        return False


def render(pdf_path, page_no: int, dpi: int = 300):
    from PIL import Image
    with pymupdf.open(pdf_path) as doc:
        pix = doc[page_no - 1].get_pixmap(dpi=dpi)
        return Image.open(io.BytesIO(pix.tobytes("png"))).convert("L")


def _prep(img, mirrored: bool):
    from PIL import ImageOps
    if mirrored:
        img = ImageOps.mirror(img)
    return ImageOps.autocontrast(img, cutoff=2)


def read_tesseract(img) -> dict:
    """Words with confidence and position. Uses the command line so no Python wrapper is needed."""
    fd, path = tempfile.mkstemp(suffix=".png")
    os.close(fd)
    try:
        img.save(path)
        out = subprocess.run(["tesseract", path, "stdout", "--psm", "6", "-l", "eng", "tsv"], capture_output=True, text=True,
                             encoding="utf-8", timeout=180)
    finally:
        os.unlink(path)
    words = []
    for ln in out.stdout.splitlines()[1:]:
        c = ln.split("\t")
        if len(c) >= 12 and c[11].strip() and float(c[10]) >= 0:
            words.append({"text": c[11].strip(), "conf": float(c[10]), "box": [int(c[6]), int(c[7]), int(c[6]) + int(c[8]), int(c[7]) + int(c[9])],
                          "line_key": (c[2], c[3], c[4])})
    return {"engine": "tesseract", "words": words}


def read_rapidocr(img) -> dict:
    import numpy as np
    from rapidocr_onnxruntime import RapidOCR
    res, _ = RapidOCR()(np.array(img.convert("RGB")))
    words = []
    for i, r in enumerate(res or []):
        xs = [p[0] for p in r[0]]
        ys = [p[1] for p in r[0]]
        for w in str(r[1]).split():
            words.append({"text": w, "conf": float(r[2]) * 100.0, "box": [int(min(xs)), int(min(ys)), int(max(xs)), int(max(ys))], "line_key": ("r", i)})
    return {"engine": "rapidocr", "words": words}


def _tokens(words) -> list[str]:
    return [re.sub(r"[^a-z0-9]", "", w["text"].lower()) for w in words if re.sub(r"[^a-z0-9]", "", w["text"].lower())]


def quality(read: dict) -> dict:
    toks = _tokens(read["words"])
    conf = [w["conf"] for w in read["words"]]
    return {"engine": read["engine"], "words": len(toks), "mean_conf": round(sum(conf) / max(len(conf), 1), 1),
            "common_rate": round(sum(t in COMMON for t in toks) / max(len(toks), 1), 3)}


def compare(a: dict, b: dict) -> dict:
    """Agreement between two engines on the same page, and every number they read differently."""
    ta, tb = _tokens(a["words"]), _tokens(b["words"])
    if not ta or not tb:
        return {"agreement": 0.0, "digit_disagreements": []}
    sm = difflib.SequenceMatcher(None, ta, tb, autojunk=False)
    digit = []
    for op, i1, i2, j1, j2 in sm.get_opcodes():
        if op != "equal":
            left, right = ta[i1:i2], tb[j1:j2]
            if any(_NUMTOK.search(t) for t in left + right):
                digit.append({"engine_a": left[:4], "engine_b": right[:4]})
    return {"agreement": round(sm.ratio(), 3), "digit_disagreements": digit[:10]}


def read_page(pdf_path, page_no: int, dpi: int = 300) -> dict:
    """Read one page: both orientations, every available engine. Returns the decision and the evidence."""
    engines = []
    if tesseract_available():
        engines.append(("tesseract", read_tesseract))
    if rapidocr_available():
        engines.append(("rapidocr", read_rapidocr))
    if not engines:
        return {"page": page_no, "status": "rejected", "reason": "no_ocr_engine_available", "engines": []}
    img = render(pdf_path, page_no, dpi)
    tries = []
    for mirrored in (False, True):
        prepared = _prep(img, mirrored)
        reads = [fn(prepared) for _, fn in engines]
        qs = [quality(r) for r in reads]
        score = max(q["mean_conf"] * (0.5 + q["common_rate"]) for q in qs)
        tries.append({"mirrored": mirrored, "reads": reads, "quality": qs, "score": score})
    best = max(tries, key=lambda t: t["score"])
    qs, reads = best["quality"], best["reads"]
    cmp = compare(reads[0], reads[1]) if len(reads) > 1 else {"agreement": None, "digit_disagreements": []}
    top = max(qs, key=lambda q: q["mean_conf"])
    reason = None
    if top["words"] < MIN_WORDS:
        reason = "too_few_words_read"
    elif len(reads) > 1:
        if top["mean_conf"] < ACCEPT_CONF:
            reason = f"low_confidence_{top['mean_conf']}"
        elif cmp["agreement"] < ACCEPT_AGREEMENT:
            reason = f"engines_disagree_{cmp['agreement']}"
        elif cmp["digit_disagreements"]:
            reason = "numbers_read_differently"
    elif top["mean_conf"] < ACCEPT_CONF_SINGLE:
        reason = f"single_engine_low_confidence_{top['mean_conf']}"
    primary = next(r for r in reads if r["engine"] == top["engine"])
    return {"page": page_no, "status": "rejected" if reason else "accepted", "reason": reason, "mirrored": best["mirrored"],
            "engines": [q["engine"] for q in qs], "quality": qs, "agreement": cmp["agreement"],
            "digit_disagreements": cmp["digit_disagreements"], "single_engine": len(reads) == 1,
            "text": _lines_text(primary), "lines": _lines(primary)}


def _lines(read: dict) -> list[dict]:
    by: dict = {}
    for w in read["words"]:
        by.setdefault(w["line_key"], []).append(w)
    out = []
    for ws in by.values():
        ws.sort(key=lambda w: w["box"][0])
        out.append({"text": " ".join(w["text"] for w in ws),
                    "bbox": [min(w["box"][0] for w in ws), min(w["box"][1] for w in ws), max(w["box"][2] for w in ws), max(w["box"][3] for w in ws)],
                    "conf": round(sum(w["conf"] for w in ws) / len(ws), 1)})
    out.sort(key=lambda l: (l["bbox"][1], l["bbox"][0]))
    return out


def _lines_text(read: dict) -> str:
    return "\n".join(l["text"] for l in _lines(read))


def to_pipeline_lines(page: dict, page_no: int, page_height_pt: float, body_size: float, dpi: int = 300) -> list[dict]:
    """OCR lines in the same shape stage 2 produces, so every later stage works unchanged. Boxes are scaled from
    pixels to PDF points. Marked source='ocr' so nothing downstream mistakes them for a text layer."""
    scale = 72.0 / dpi
    out = []
    for i, l in enumerate(page["lines"]):
        x0, y0, x1, y1 = (round(v * scale, 1) for v in l["bbox"])
        out.append({"text": l["text"], "size": body_size, "markers": [], "marker_source": [], "bold": 0.0, "italic": 0.0, "sup_other": [],
                    "page": page_no, "block": 0, "line": i, "bbox": [x0, y0, x1, y1], "y_baseline": y1, "source": "ocr", "ocr_conf": l["conf"]})
    return out


def ocr_flagged_pages(pdf_path, triage: dict, lines: list[dict]) -> tuple[dict, list[dict]]:
    """Stage driver. Returns (report, new_lines). Pages with a trustworthy text layer are never touched."""
    flagged = list(triage.get("needs_ocr_pages", []))
    report = {"pages": [], "engines": {"tesseract": tesseract_available(), "rapidocr": rapidocr_available()}}
    if not flagged:
        return report, lines
    sizes = sorted(l["size"] for l in lines if l.get("size") and l["page"] not in flagged)
    body_size = sizes[len(sizes) // 2] if sizes else 12.0
    new_lines = [l for l in lines if l["page"] not in flagged]
    with pymupdf.open(pdf_path) as doc:
        heights = {p: doc[p - 1].rect.height for p in flagged}      # pages are 1-based
    for p in flagged:
        res = read_page(pdf_path, p)
        accepted = res["status"] == "accepted"
        report["pages"].append({k: v for k, v in res.items() if k != "lines"} | {"line_count": len(res.get("lines", []))})
        if accepted:
            new_lines += to_pipeline_lines(res, p, heights[p], body_size)
        else:
            # keep the unreliable text out of the pipeline; it stays in the report for a human to read
            report["pages"][-1]["unreliable_text_preview"] = (res.get("text") or "")[:600]
    new_lines.sort(key=lambda l: (l["page"], l["bbox"][1], l["bbox"][0]))
    return report, new_lines
