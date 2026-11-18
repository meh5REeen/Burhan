"""
OCR accuracy benchmark against hand-transcribed ground truth.

    python -m backend.modules.document_intelligence.tests.benchmark_ocr
    python -m backend.modules.document_intelligence.tests.benchmark_ocr --dpi 200 300

Metrics (after identical normalization of reference and hypothesis:
Arabic->Urdu chars, diacritics stripped, Urdu digits -> Western,
punctuation removed):
  - CER        character error rate, ignoring spaces (Urdu spacing is
               inconsistent even in correct text, so this is the fairest)
  - WER        word error rate
"""

import argparse
import json
import re
import sys
import warnings
from pathlib import Path

warnings.filterwarnings("ignore")

import jiwer
from PIL import Image

from ..services.ocr_pipeline import DocumentOCRPipeline
from ..utils.urdu_utils import normalize_urdu_text, urdu_numerals_to_western

FIXTURES = Path(__file__).parent / "fixtures" / "ground_truth.json"
DEFAULT_SMEDA_DIR = Path(r"D:\burhan\smeda_contracts")

_PUNCT = re.compile(r"[^\w\s]|_", re.UNICODE)


def normalize_for_scoring(text: str) -> str:
    text = normalize_urdu_text(text, strip_diacritics=True)
    text = urdu_numerals_to_western(text)
    text = _PUNCT.sub(" ", text)
    return re.sub(r"\s+", " ", text).strip().lower()


def score(reference: str, hypothesis: str) -> dict:
    ref, hyp = normalize_for_scoring(reference), normalize_for_scoring(hypothesis)
    return {
        "cer": round(jiwer.cer(ref.replace(" ", ""), hyp.replace(" ", "")), 4),
        "wer": round(jiwer.wer(ref, hyp), 4),
    }


def render_clip(pdf: Path, page: int, clip_y: list[float], dpi: int) -> tuple[Image.Image, str]:
    """Render part of a PDF page; also return that region's embedded text."""
    import pymupdf
    with pymupdf.open(pdf) as doc:
        p = doc[page - 1]
        r = p.rect
        clip = pymupdf.Rect(0, r.height * clip_y[0], r.width, r.height * clip_y[1])
        pix = p.get_pixmap(dpi=dpi, clip=clip)
        image = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
        return image, p.get_text(clip=clip)


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description="OCR accuracy benchmark")
    ap.add_argument("--smeda-dir", type=Path, default=DEFAULT_SMEDA_DIR)
    ap.add_argument("--dpi", type=int, nargs="+", default=[200])
    ap.add_argument("--show", action="store_true", help="Print OCR output")
    ap.add_argument("--compare-prompts", action="store_true",
                    help="Also run with the old custom prompt / repetition penalty")
    ap.add_argument("--min-line-height", type=int, nargs="+", default=None,
                    help="Try several minimum line-crop heights (px) for upscaling")
    args = ap.parse_args()

    cases = json.loads(FIXTURES.read_text(encoding="utf-8"))
    pipeline = DocumentOCRPipeline()
    pipeline.warm_up()
    engine = pipeline.engine

    configs = [("default", engine.use_training_prompt, engine.repetition_penalty)]
    if args.compare_prompts:
        configs += [("training-prompt", True, 1.0), ("training-prompt+rp1.05", True, 1.05)]

    from ..services import ocr_pipeline as op
    if args.min_line_height:
        configs = [(f"min-h={h}", engine.use_training_prompt, engine.repetition_penalty, h)
                   for h in args.min_line_height]
    else:
        configs = [c + (op._MIN_CROP_HEIGHT,) for c in configs]

    summary = []
    for label, use_tp, rp, min_h in configs:
        engine.use_training_prompt, engine.repetition_penalty = use_tp, rp
        op._MIN_CROP_HEIGHT = min_h
        _run(cases, args, pipeline, label, summary)

    print("\n" + "=" * 70)
    print(f"{'case':32} {'config':24} {'dpi':>4} {'CER':>7} {'WER':>7} {'time':>7}")
    for cid, label, dpi, s, t in summary:
        print(f"{cid:32} {label:24} {dpi:>4} {s['cer']:>7.1%} {s['wer']:>7.1%} {t:>6.1f}s")
    return 0


def _run(cases, args, pipeline, label, summary):
    for dpi in args.dpi:
        for case in cases:
            pdf = args.smeda_dir / case["pdf"]
            image, pdf_text = render_clip(pdf, case["page"], case["clip_y"], dpi)
            reference = pdf_text if case.get("text_from_pdf") else case["text"]
            result = pipeline.ocr_image(image)
            s = score(reference, result.text)
            summary.append((case["id"], label, dpi, s, result.processing_time_seconds))
            print(f"\n[{case['id']}] {label} dpi={dpi}  CER={s['cer']:.1%}  WER={s['wer']:.1%}  "
                  f"time={result.processing_time_seconds}s  lines={result.line_count}")
            if args.show:
                print(result.text)


if __name__ == "__main__":
    raise SystemExit(main())
