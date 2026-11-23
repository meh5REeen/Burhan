"""
Helper for compare_ocr_engines.py: runs Surya OCR in Surya's own Python env.

    <surya-env>/python.exe _surya_runner.py img1.png img2.png ...

Prints one JSON line: {image_path: {"text": ..., "seconds": ...}}.
Supports both the newer (FoundationPredictor) and older Surya APIs.
"""

import json
import sys
import time

from PIL import Image


def load_predictors():
    from surya.detection import DetectionPredictor
    from surya.recognition import RecognitionPredictor
    try:  # surya >= 0.15
        from surya.foundation import FoundationPredictor
        return RecognitionPredictor(FoundationPredictor()), DetectionPredictor(), False
    except ImportError:  # older surya took language codes
        return RecognitionPredictor(), DetectionPredictor(), True


def to_text(lines) -> str:
    """Order Surya's text lines top-to-bottom, right-to-left within a row (Urdu)."""
    items = []
    for ln in lines:
        x0, y0, x1, y1 = ln.bbox
        items.append(((y0 + y1) / 2, y1 - y0, (x0 + x1) / 2, ln.text))
    if not items:
        return ""
    heights = sorted(h for _, h, _, _ in items)
    row_h = max(1.0, heights[len(heights) // 2] * 0.6)
    items.sort(key=lambda it: (round(it[0] / row_h), -it[2]))
    rows, last_key = [], None
    for yc, _, _, text in items:
        key = round(yc / row_h)
        if key != last_key:
            rows.append([])
            last_key = key
        rows[-1].append(text.strip())
    return "\n".join("  ".join(r) for r in rows)


def main():
    rec, det, needs_langs = load_predictors()
    out = {}
    for path in sys.argv[1:]:
        image = Image.open(path).convert("RGB")
        t0 = time.time()
        if needs_langs:
            preds = rec([image], [["ur", "en"]], det)
        else:
            preds = rec([image], det_predictor=det)
        out[path] = {"text": to_text(preds[0].text_lines), "seconds": time.time() - t0}
    print(json.dumps(out, ensure_ascii=False))


if __name__ == "__main__":
    main()
