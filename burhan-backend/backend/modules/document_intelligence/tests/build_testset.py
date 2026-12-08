"""
Build the OCR test set from the SMEDA contract library.

    python -m backend.modules.document_intelligence.tests.build_testset            # build / refresh
    python -m backend.modules.document_intelligence.tests.build_testset --drafts   # + Urdu draft text (GPU)

What it makes (in data/document_intelligence/testset/, git-ignored):
  images/<id>.png         full contract pages rendered at 200 DPI ("clean")
  images/<id>__scan.png   the same page made to look scanned: tilt, lower resolution,
                          blur, noise, JPEG, uneven light ("scan"), same reference text
  photos/<id>__photo.jpg  OPTIONAL: your own phone photo / scan of a printed page;
                          dropped here, it is picked up with the reference text of <id>
  manifest.json           one entry per image: id, image, lang, condition, split, source,
                          text (reference), verified

Reference text:
  English pages  the PDF's own text layer (exact, verified automatically)
  Urdu pages     SMEDA Urdu PDFs use old fonts, so their text layer is useless. A draft is
                 made by OCR (--drafts) and must be corrected by a person in label_tool.py.
                 Only corrected (verified) pages are scored.

Split (by document, so pages of one contract never sit on both sides):
  dev   may be used while tuning. All documents already used for tuning are here.
  test  held out: never look at its errors while tuning; report its numbers.

Existing entries (and any corrected text) are kept when the script is re-run.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import random
import re
import sys
import warnings
from pathlib import Path

warnings.filterwarnings("ignore")

import cv2
import numpy as np
import pymupdf
from PIL import Image

from .benchmark_ocr import DEFAULT_SMEDA_DIR

ROOT = Path(__file__).resolve().parents[4]
OUT = ROOT / "data" / "document_intelligence" / "testset"
IMAGES, PHOTOS = OUT / "images", OUT / "photos"
MANIFEST = OUT / "manifest.json"
DPI = 200

# Documents whose pages were already used while tuning: always "dev".
TUNED_DOCS = {"Non Compete Agreement - Urdu.pdf", "Notice to Tenant for Rent - Urdu.pdf",
              "Commission Agreement.pdf"}
N_ENGLISH_DOCS = 24
URDU_PAGES_PER_DOC = 2
TEST_SHARE = 0.65
# SMEDA PDFs: p1 = cover, p2 = the same "Legal Services, SMEDA" intro in every document
FIRST_CONTRACT_PAGE = 2  # 0-based: page 3
BOILERPLATE = re.compile(r"LEGAL SERVICES, SMEDA|Disclaimer", re.I)


def doc_id(pdf: Path) -> str:
    stem = re.sub(r"[^A-Za-z0-9]+", "_", pdf.stem).strip("_").lower()[:40]
    return f"{stem}_{hashlib.md5(str(pdf).encode()).hexdigest()[:4]}"


def split_for(pdf: Path) -> str:
    if pdf.name in TUNED_DOCS:
        return "dev"
    h = int(hashlib.md5(pdf.name.encode()).hexdigest(), 16) % 1000
    return "test" if h < TEST_SHARE * 1000 else "dev"


def is_urdu_pdf(pdf: Path) -> bool:
    return "urdu" in pdf.name.lower() or bool(re.search(r"[؀-ۿ]", str(pdf.parent)))


def text_amount(page) -> int:
    return len(page.get_text().strip())


def render(page) -> Image.Image:
    pix = page.get_pixmap(dpi=DPI)
    return Image.frombytes("RGB", (pix.width, pix.height), pix.samples)


def scanify(img: Image.Image, seed: int) -> Image.Image:
    """Make a clean render look like an office scan / flat phone photo. Deterministic per seed."""
    rng = random.Random(seed)
    a = np.asarray(img.convert("L")).astype(np.float32)
    h, w = a.shape
    # 1. lower capture resolution (150 or 120 DPI equivalent), then back up
    f = rng.choice([0.75, 0.6])
    a = cv2.resize(cv2.resize(a, (int(w * f), int(h * f)), interpolation=cv2.INTER_AREA), (w, h),
                   interpolation=cv2.INTER_LINEAR)
    # 2. slight tilt
    ang = rng.uniform(-1.5, 1.5)
    m = cv2.getRotationMatrix2D((w / 2, h / 2), ang, 1.0)
    a = cv2.warpAffine(a, m, (w, h), borderValue=255)
    # 3. blur
    a = cv2.GaussianBlur(a, (0, 0), rng.uniform(0.6, 1.1))
    # 4. uneven light + grey paper
    gx = np.linspace(rng.uniform(0.82, 0.95), 1.0, w)[None, :]
    gy = np.linspace(1.0, rng.uniform(0.85, 0.97), h)[:, None]
    a = a * gx * gy * rng.uniform(0.93, 0.98) + rng.uniform(0, 12)
    # 5. sensor noise
    a = a + np.random.default_rng(seed).normal(0, rng.uniform(4, 8), a.shape)
    out = Image.fromarray(np.clip(a, 0, 255).astype(np.uint8))
    # 6. JPEG compression
    buf = io.BytesIO()
    out.save(buf, "JPEG", quality=rng.randint(45, 70))
    return Image.open(io.BytesIO(buf.getvalue())).convert("RGB")


def load_manifest() -> dict[str, dict]:
    if MANIFEST.exists():
        return {e["id"]: e for e in json.loads(MANIFEST.read_text(encoding="utf-8"))}
    return {}


def save_manifest(entries: dict[str, dict]) -> None:
    MANIFEST.write_text(json.dumps(sorted(entries.values(), key=lambda e: e["id"]),
                                   ensure_ascii=False, indent=1), encoding="utf-8")


def add_page(entries, pdf, page_no, page, lang, text, verified, smeda_dir):
    pid = f"{'ur' if lang == 'urdu' else 'en'}_{doc_id(pdf)}_p{page_no}"
    base = {"lang": lang, "split": split_for(pdf), "source": f"{pdf.relative_to(smeda_dir)} p{page_no}"}
    clean_png = IMAGES / f"{pid}.png"
    if not clean_png.exists():
        render(page).save(clean_png)
    scan_png = IMAGES / f"{pid}__scan.png"
    if not scan_png.exists():
        scanify(Image.open(clean_png), int(hashlib.md5(pid.encode()).hexdigest(), 16) % 2**31).save(scan_png)
    for eid, img, cond in ((pid, clean_png, "clean"), (f"{pid}__scan", scan_png, "scan")):
        old = entries.get(eid, {})
        entries[eid] = {"id": eid, "page_id": pid, "image": str(img.relative_to(OUT)).replace("\\", "/"),
                        "condition": cond, **base,
                        "text": old.get("text", text), "verified": old.get("verified", verified)}


def build(smeda_dir: Path) -> dict[str, dict]:
    IMAGES.mkdir(parents=True, exist_ok=True)
    PHOTOS.mkdir(parents=True, exist_ok=True)
    entries = load_manifest()
    pdfs = sorted(smeda_dir.rglob("*.pdf"))
    urdu = [p for p in pdfs if is_urdu_pdf(p)]
    english = [p for p in pdfs if not is_urdu_pdf(p)]

    # English: one page per document, spread over categories (round-robin by folder)
    by_cat: dict[str, list[Path]] = {}
    for p in english:
        by_cat.setdefault(p.parent.name, []).append(p)
    rng = random.Random(7)
    for v in by_cat.values():
        rng.shuffle(v)
    chosen, cats = [], sorted(by_cat)
    while len(chosen) < N_ENGLISH_DOCS and any(by_cat.values()):
        for c in cats:
            if by_cat[c] and len(chosen) < N_ENGLISH_DOCS:
                chosen.append(by_cat[c].pop())
    for pdf in chosen:
        with pymupdf.open(pdf) as doc:
            # a contract page: skip the cover (p1) and SMEDA's standard intro page (p2),
            # which is the same in every document; take the page with the most text
            body = [i for i in range(FIRST_CONTRACT_PAGE, doc.page_count)
                    if not BOILERPLATE.search(doc[i].get_text())]
            if not body:
                continue
            k = max(body, key=lambda i: text_amount(doc[i]))
            text = doc[k].get_text().strip()
            if len(text) < 400:
                continue
            add_page(entries, pdf, k + 1, doc[k], "english", text, True, smeda_dir)

    # Urdu: the two densest contract pages of every Urdu document (by ink: the text layer is junk)
    for pdf in urdu:
        with pymupdf.open(pdf) as doc:
            ink = []
            for i in range(FIRST_CONTRACT_PAGE, doc.page_count):
                pix = doc[i].get_pixmap(dpi=40, colorspace=pymupdf.csGRAY)
                g = np.frombuffer(pix.samples, np.uint8)
                ink.append(((g < 128).mean(), i))
            for _, i in sorted(ink, reverse=True)[:URDU_PAGES_PER_DOC]:
                add_page(entries, pdf, i + 1, doc[i], "urdu", "", False, smeda_dir)

    # Your own photos / scans of printed pages: photos/<page_id>__photo.jpg
    pages = {e["page_id"]: e for e in entries.values() if e["condition"] == "clean"}
    for ph in sorted(PHOTOS.glob("*__photo.*")):
        pid = ph.stem.split("__photo")[0]
        if pid not in pages:
            print(f"[skip] {ph.name}: no page called {pid}")
            continue
        src = pages[pid]
        eid = f"{pid}__photo"
        entries[eid] = {**src, "id": eid, "image": str(ph.relative_to(OUT)).replace("\\", "/"),
                        "condition": "photo"}
    # photos inherit text and verification from their clean page every run
    for e in entries.values():
        if e["condition"] != "clean":
            src = pages.get(e["page_id"])
            if src:
                e["text"], e["verified"] = src["text"], src["verified"]
    save_manifest(entries)
    return entries


def make_drafts(entries: dict[str, dict]) -> None:
    """Draft Urdu reference text with the best engine, for a person to correct (never scored as-is)."""
    from ..services.ocr_pipeline import DocumentOCRPipeline
    todo = [e for e in entries.values() if e["lang"] == "urdu" and e["condition"] == "clean"
            and not e["verified"] and not e["text"]]
    if not todo:
        print("No Urdu pages need a draft.")
        return
    pipe = DocumentOCRPipeline()
    pipe.warm_up("surya")
    for n, e in enumerate(todo, 1):
        e["text"] = pipe.ocr_image(Image.open(OUT / e["image"]), ocr_engine="surya").text
        e["draft_engine"] = "surya"
        print(f"draft {n}/{len(todo)}: {e['id']}", flush=True)
        save_manifest(entries)
    if pipe._surya is not None:
        pipe._surya.close()


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description="Build the OCR test set")
    ap.add_argument("--smeda-dir", type=Path, default=DEFAULT_SMEDA_DIR)
    ap.add_argument("--drafts", action="store_true", help="Draft Urdu reference text with Surya (GPU)")
    args = ap.parse_args()
    entries = build(args.smeda_dir)
    if args.drafts:
        make_drafts(entries)
    from collections import Counter
    c = Counter((e["lang"], e["condition"], e["split"], "verified" if e["verified"] else "to check")
                for e in entries.values())
    for k, v in sorted(c.items()):
        print(f"{' / '.join(k):40} {v}")
    print(f"\nManifest: {MANIFEST}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
