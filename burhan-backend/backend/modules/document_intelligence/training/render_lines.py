"""
Render training lines (image + exact transcription + Tesseract training files).

Shaping: Pillow's libraqm layout (HarfBuzz + FriBiDi). On Windows Pillow needs
a FriBiDi DLL at runtime; Tesseract's install folder ships one, so it is
added to the DLL search path. (PyMuPDF was NOT used: it drops the stroke of
ک in some joins, which would teach wrong letter shapes.)

Fonts (data/document_intelligence/fonts/): Jameel Noori Nastaleeq (the style
of most Pakistani typed documents, weighted highest), Noto Nastaliq Urdu,
Gulzar.

Per line, a random mix of scan-like degradations: blur, low resolution,
noise, JPEG, slight rotation, stroke weight, grey paper / uneven light,
occasional binarisation.

Then `tesseract <img> <base> --psm 13 lstm.train` turns each line into the
.lstmf file lstmtraining consumes (needs a line .box file with the
transcription, written here like tesstrain's generate_line_box.py).

    python -m backend.modules.document_intelligence.training.render_lines --train 16000 --eval 800
"""

from __future__ import annotations

import argparse
import io
import os
import random
import subprocess
import sys
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

TESS_DIR = Path(r"C:\Program Files\Tesseract-OCR")
if hasattr(os, "add_dll_directory") and TESS_DIR.exists():
    os.add_dll_directory(str(TESS_DIR))
    os.environ["PATH"] = str(TESS_DIR) + os.pathsep + os.environ.get("PATH", "")

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont, features

ROOT = Path(__file__).resolve().parents[4]
TRAIN_DIR = ROOT / "data" / "document_intelligence" / "training"
FONT_DIR = ROOT / "data" / "document_intelligence" / "fonts"
CORPUS = TRAIN_DIR / "corpus" / "lines.txt"
OUT = TRAIN_DIR / "lines"

FONTS = [  # (file, weight, size range in px)
    ("Jameel Noori Nastaleeq Regular.ttf", 0.6, (34, 64)),
    ("NotoNastaliqUrdu.ttf", 0.2, (26, 50)),
    ("Gulzar-Regular.ttf", 0.2, (26, 50)),
]


def _normalize(text: str) -> str:
    sys.path.insert(0, str(ROOT))
    from backend.modules.document_intelligence.utils.urdu_utils import normalize_urdu_text
    return unicodedata.normalize("NFC", normalize_urdu_text(text)).strip()


def _box_lines(text: str, w: int, h: int) -> str:
    """
    Line-level box file: every character gets the full-line box (tesstrain style).

    Characters are written in VISUAL order with mirrored brackets: Tesseract's
    LSTM emits left-to-right image order and the glyph it sees ("(" is drawn
    as ")" in a right-to-left line). Measured on urd_naw's raw output for our
    eval lines: logical-order labels CER 81%, plain reversal 33%, bidi visual
    order 28.0%, visual + mirrored 27.9% (the rest is the base model's error).
    """
    sys.path.insert(0, str(ROOT))
    from backend.modules.document_intelligence.training.bidi import visual_order
    out = [f"{c} 0 0 {w} {h} 0" for c in visual_order(text, rtl=True, mirror=True)]
    out.append(f"\t 0 0 {w} {h} 0")
    return "\n".join(out) + "\n"


def render_one(args) -> tuple[str, bool]:
    idx, text, seed, out_dir = args
    rng = random.Random(seed)
    font_file, _, (lo, hi) = rng.choices(FONTS, weights=[f[1] for f in FONTS])[0]
    font = ImageFont.truetype(str(FONT_DIR / font_file), rng.randint(lo, hi),
                              layout_engine=ImageFont.Layout.RAQM)
    l, t, r, b = font.getbbox(text, direction="rtl", language="ur")
    mx, my = rng.randint(6, 24), rng.randint(6, 18)
    w, h = (r - l) + 2 * mx, (b - t) + 2 * my
    if w > 6000 or w < 20:
        return text, False
    paper = rng.randint(232, 255) if rng.random() < 0.3 else 255
    ink = rng.randint(0, 50)
    img = Image.new("L", (w, h), paper)
    ImageDraw.Draw(img).text((mx - l, my - t), text, font=font, fill=ink, direction="rtl", language="ur")

    # --- degradations -------------------------------------------------
    if rng.random() < 0.12:
        img = img.filter(ImageFilter.MinFilter(3))            # bolder strokes
    elif rng.random() < 0.06 and h > 60:
        img = img.filter(ImageFilter.MaxFilter(3))            # thinner strokes
    if rng.random() < 0.25:
        img = img.rotate(rng.uniform(-0.7, 0.7), resample=Image.BICUBIC, expand=True, fillcolor=paper)
    if rng.random() < 0.4:                                    # low-resolution scan
        s = rng.uniform(0.35, 0.8)
        small = img.resize((max(8, int(img.width * s)), max(8, int(img.height * s))), Image.BILINEAR)
        img = small.resize(img.size, Image.BICUBIC)
    if rng.random() < 0.55:
        img = img.filter(ImageFilter.GaussianBlur(rng.uniform(0.2, 1.1)))
    arr = np.asarray(img).astype(np.float32)
    if rng.random() < 0.2:                                    # uneven light
        grad = np.linspace(0, rng.uniform(15, 50), arr.shape[1])[None, :]
        arr = np.clip(arr - grad * (arr > 150), 0, 255)
    if rng.random() < 0.4:
        arr = np.clip(arr + np.random.default_rng(seed).normal(0, rng.uniform(3, 14), arr.shape), 0, 255)
    img = Image.fromarray(arr.astype(np.uint8))
    if rng.random() < 0.4:
        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=rng.randint(35, 90))
        img = Image.open(io.BytesIO(buf.getvalue())).convert("L")
    if rng.random() < 0.08:
        img = img.point(lambda v: 255 if v > 150 else 0)

    base = out_dir / f"l{idx:06d}"
    img.save(base.with_suffix(".png"))
    base.with_suffix(".gt.txt").write_text(text + "\n", encoding="utf-8")
    base.with_suffix(".box").write_text(_box_lines(text, img.width, img.height), encoding="utf-8", newline="\n")
    return text, True


def make_lstmf(png: Path) -> bool:
    base = png.with_suffix("")
    proc = subprocess.run([str(TESS_DIR / "tesseract.exe"), str(png), str(base), "--psm", "13", "lstm.train"],
                          capture_output=True, text=True)
    return base.with_suffix(".lstmf").exists()


def relabel(png: Path) -> bool:
    """Rewrite the box file from .gt.txt (current label convention) and rebuild the .lstmf."""
    text = png.with_suffix(".gt.txt").read_text(encoding="utf-8").strip()
    with Image.open(png) as im:
        w, h = im.size
    png.with_suffix(".box").write_text(_box_lines(text, w, h), encoding="utf-8", newline="\n")
    png.with_suffix(".lstmf").unlink(missing_ok=True)
    return make_lstmf(png)


def write_list(split: str) -> int:
    # LF line endings: Tesseract splits list files on "\n" only, so a Windows
    # "\r\n" leaves "\r" in every path and every file fails to open
    # ("Deserialize header failed").
    lst = sorted(str(p) for p in OUT.glob(f"{split}*/*.lstmf"))  # train + train_extra ...
    # Shuffled (deterministically): lstmtraining walks the list in order, so a
    # sorted list would show all lines of one folder before any of the next.
    random.Random(0).shuffle(lst)
    (TRAIN_DIR / f"list.{split}").write_text("\n".join(lst) + "\n", encoding="utf-8", newline="\n")
    return len(lst)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--train", type=int, default=16000)
    ap.add_argument("--eval", type=int, default=800)
    ap.add_argument("--seed", type=int, default=11)
    ap.add_argument("--workers", type=int, default=max(2, (os.cpu_count() or 4) - 2))
    ap.add_argument("--relabel-only", action="store_true",
                    help="Keep the rendered images; rewrite labels + .lstmf files")
    ap.add_argument("--corpus", type=Path, default=CORPUS, help="Text lines to render")
    ap.add_argument("--tag", default="", help="Suffix for the output folders (e.g. _extra)")
    args = ap.parse_args()
    if args.relabel_only:
        for split in ("train", "eval"):
            pngs = sorted((OUT / split).glob("*.png"))
            print(f"{split}: relabelling {len(pngs)} lines ...", flush=True)
            with ThreadPoolExecutor(max_workers=args.workers) as pool:
                ok = sum(pool.map(relabel, pngs))
            print(f"{split}: {ok}/{len(pngs)} ok; list has {write_list(split)}", flush=True)
        return 0
    if not features.check("raqm"):
        raise SystemExit("Pillow has no raqm layout (FriBiDi DLL not found): cannot shape Urdu correctly")

    sys.path.insert(0, str(ROOT))
    from backend.modules.document_intelligence.training.starter import charset
    allowed = charset() | {" "}

    rng = random.Random(args.seed)
    lines = [_normalize(l) for l in args.corpus.read_text(encoding="utf-8").splitlines()]
    lines = [l for l in lines if l and set(l) <= allowed]
    rng.shuffle(lines)
    need = args.train + args.eval
    if len(lines) < need:
        raise SystemExit(f"corpus has {len(lines)} usable lines, need {need}")
    jobs = []
    for split, chunk, off in (("train", lines[:args.train], 0), ("eval", lines[args.train:need], args.train)):
        d = OUT / f"{split}{args.tag}"
        d.mkdir(parents=True, exist_ok=True)
        jobs += [(off + i, text, args.seed * 1_000_003 + off + i, d) for i, text in enumerate(chunk)]

    # Threads, not processes: a multiprocessing Pool hung on Windows (spawn), and
    # Pillow's heavy work runs in C with the GIL released anyway.
    print(f"rendering {len(jobs)} lines with {args.workers} threads ...", flush=True)
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        ok = sum(1 for _, good in pool.map(render_one, jobs, chunksize=64) if good)
    print(f"rendered {ok}/{len(jobs)}", flush=True)

    for split in ("train", "eval"):
        pngs = sorted((OUT / f"{split}{args.tag}").glob("*.png"))
        todo = [p for p in pngs if not p.with_suffix(".lstmf").exists()]
        print(f"{split}: making .lstmf for {len(todo)} lines ...", flush=True)
        with ThreadPoolExecutor(max_workers=args.workers) as pool:
            made = sum(pool.map(make_lstmf, todo))
        print(f"{split}: {made}/{len(todo)} new .lstmf; list has {write_list(split)}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
