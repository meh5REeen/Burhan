"""
Line-reader bake-off: same segmentation (ocr/layout.py), different readers.

    python -m backend.modules.document_intelligence.tests.compare_line_readers [--readers ...]

Every reader gets the identical line crops; page text is rebuilt row by row
and scored against the hand-checked references (same cases and scoring as
compare_ocr_engines.py). This isolates recogniser quality from segmentation.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
import time
import warnings
from pathlib import Path

warnings.filterwarnings("ignore")

from PIL import Image

from ..ocr.layout import analyze_page
from .benchmark_ocr import DEFAULT_SMEDA_DIR, score
from .compare_ocr_engines import LOCAL_DIR, load_cases

TESSERACT = os.environ.get("TESSERACT_CMD", r"C:\Program Files\Tesseract-OCR\tesseract.exe")


def prep_for_tesseract(img: Image.Image, text_h: float, target: float) -> Image.Image:
    """Scale so letter bodies are ~target px tall, add a white margin."""
    s = target / max(1.0, text_h)
    if abs(s - 1) > 0.05:
        img = img.resize((max(1, int(img.width * s)), max(1, int(img.height * s))), Image.LANCZOS)
    pad = 12
    out = Image.new("RGB", (img.width + 2 * pad, img.height + 2 * pad), "white")
    out.paste(img.convert("RGB"), (pad, pad))
    return out


def tesseract_lines(images: list[Image.Image], lang: str, psm: int = 7) -> list[str]:
    """One tesseract process for many line images (list file); returns one string per image."""
    if not images:
        return []
    with tempfile.TemporaryDirectory() as tmp:
        paths = []
        for k, im in enumerate(images):
            p = Path(tmp) / f"l{k:04d}.png"
            im.save(p)
            paths.append(str(p))
        lst = Path(tmp) / "list.txt"
        lst.write_text("\n".join(paths), encoding="utf-8")
        proc = subprocess.run([TESSERACT, str(lst), "stdout", "-l", lang, "--psm", str(psm)],
                              capture_output=True, text=True, encoding="utf-8")
        if proc.returncode != 0:
            raise RuntimeError(proc.stderr[:300])
        pages = proc.stdout.split("\f")
    out = [p.strip().replace("\n", " ") for p in pages[: len(images)]]
    out += [""] * (len(images) - len(out))
    return out


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--readers", nargs="+", default=[
        "tess_urd_naw", "tess_urd", "tess_urd_naw+eng", "qaari",
        "route_qaari_tesseng", "route_urdnaw_tesseng"])
    ap.add_argument("--tess-height", type=float, default=30.0, help="target letter-body height for Tesseract")
    ap.add_argument("--show", action="store_true")
    args = ap.parse_args()

    cases = load_cases(DEFAULT_SMEDA_DIR, 200)
    layouts = {}
    for c in cases:
        lay = analyze_page(Image.open(c["png"]))
        layouts[c["id"]] = lay
        print(f"{c['id']}: {len(lay.lines)} segments in {lay.diagnostics['rows']} rows")

    need_gpu = any(r in args.readers for r in ("qaari", "route_qaari_tesseng", "route_urdnaw_tesseng"))
    engine = None
    if need_gpu:
        from ..services.ocr_pipeline import DocumentOCRPipeline
        engine = DocumentOCRPipeline().qaari

    # Script routing (shared by the route_* readers)
    is_urdu: dict[str, list[bool]] = {}
    if engine is not None:
        for c in cases:
            is_urdu[c["id"]] = engine.detect_urdu_script([ln.image for ln in layouts[c["id"]].lines])

    results, dump = [], {}
    for reader in args.readers:
        for c in cases:
            lay = layouts[c["id"]]
            crops = [ln.image for ln in lay.lines]
            t0 = time.time()
            th = lay.text_height
            tess = lambda ims, lang: tesseract_lines(
                [prep_for_tesseract(im, th, args.tess_height) for im in ims], lang)
            if reader.startswith("tess_"):
                texts = tess(crops, reader[len("tess_"):])
            elif reader == "qaari":
                texts = engine.ocr_images(crops, language_hint="mixed")
            elif reader in ("route_qaari_tesseng", "route_urdnaw_tesseng"):
                flags = is_urdu[c["id"]]
                u_idx = [k for k, f in enumerate(flags) if f]
                e_idx = [k for k, f in enumerate(flags) if not f]
                texts = [""] * len(crops)
                if reader == "route_qaari_tesseng":
                    u_txt = engine.ocr_images([crops[k] for k in u_idx], language_hint="mixed")
                else:
                    u_txt = tess([crops[k] for k in u_idx], "urd_naw")
                for k, t in zip(u_idx, u_txt):
                    texts[k] = t
                for k, t in zip(e_idx, tess([crops[k] for k in e_idx], "eng")):
                    texts[k] = t
            else:
                raise SystemExit(f"unknown reader {reader}")
            secs = time.time() - t0
            # rebuild rows (segments are right-to-left within a row)
            rows: dict[int, list[str]] = {}
            for ln, t in zip(lay.lines, texts):
                rows.setdefault(ln.row, []).append(t.strip())
            page_text = "\n".join("  ".join(p for p in parts if p) for _, parts in sorted(rows.items()))
            s = score(c["ref"], page_text)
            results.append((c["id"], reader, s["cer"], s["wer"], secs))
            dump.setdefault(c["id"], {})[reader] = {"text": page_text, **s}
            if args.show:
                print(f"\n--- {c['id']} / {reader} CER {s['cer']:.1%}\n{page_text}")

    print("\n" + "=" * 84)
    print(f"{'case':34} {'reader':24} {'CER':>8} {'WER':>8} {'time':>7}")
    for cid, reader, cer, wer, secs in results:
        print(f"{cid:34} {reader:24} {cer:>8.1%} {wer:>8.1%} {secs:>6.1f}s")
    out = LOCAL_DIR / f"line_readers_{time.strftime('%Y%m%d_%H%M%S')}.json"
    out.write_text(json.dumps(dump, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\nFull outputs: {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
