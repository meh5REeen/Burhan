"""
Synthetic test pages with exact ground truth (text AND which pixel belongs
to which line), for measuring segmentation and recognition without
hand-labelling.

Pages are typeset with PyMuPDF (HarfBuzz shaping, so Nastaliq joins
correctly) using OFL Nastaliq fonts in data/document_intelligence/fonts/.
Each line is also rendered alone to build a per-pixel line-label map.

    python -m backend.modules.document_intelligence.tests.synth_pages   # writes the set

Output: data/document_intelligence/synthetic/<page_id>.png, <page_id>_labels.npy, <page_id>.json
"""

from __future__ import annotations

import io
import json
import random
from pathlib import Path

import cv2
import numpy as np
import pymupdf
from PIL import Image, ImageFilter

ROOT = Path(__file__).resolve().parents[4]
FONT_DIR = ROOT / "data" / "document_intelligence" / "fonts"
OUT_DIR = ROOT / "data" / "document_intelligence" / "synthetic"
LOCAL_GT = ROOT / "data" / "document_intelligence" / "benchmark" / "local_ground_truth.json"
REPO_GT = Path(__file__).parent / "fixtures" / "ground_truth.json"

URDU_FONTS = ["NotoNastaliqUrdu.ttf", "Gulzar-Regular.ttf"]

# Extra legal-style lines (public-domain style phrasing, written for this test set)
EXTRA_URDU = [
    "یہ معاہدہ کرایہ داری فریق اول اور فریق دوم کے درمیان طے پایا ہے۔",
    "کرایہ دار ہر ماہ کی دس تاریخ تک مبلغ پچاس ہزار روپے کرایہ ادا کرے گا۔",
    "زر ضمانت مبلغ ایک لاکھ پچاس ہزار روپے معاہدہ ختم ہونے پر واپس کیا جائے گا۔",
    "کسی بھی تنازعہ کی صورت میں فریقین عدالت سے رجوع کرنے کا حق رکھتے ہیں۔",
    "شناختی کارڈ نمبر 35202-1234567-1 کے حامل محمد اسلم ولد عبدالرشید ساکن راولپنڈی",
    "مالک مکان تین ماہ کا تحریری نوٹس دیے بغیر کرایہ دار کو بے دخل نہیں کر سکے گا۔",
    "معاہدہ کی مدت گیارہ ماہ ہوگی جو یکم جنوری 2025 سے شروع ہوگی۔",
    "گواہان کی موجودگی میں فریقین نے اس اقرار نامہ پر دستخط کیے ہیں۔",
]
EXTRA_MIXED = [
    "آرائش (Repair & Maintenance) کے کاموں کے سلسلے میں N.T.N سرٹیفکیٹ",
    "فریق اول (Landlord) اور فریق دوم (Tenant) کے مابین معاہدہ",
    "رقم کی ادائیگی بذریعہ چیک نمبر 004512 بینک (HBL) کی جائے گی۔",
    "دفعہ 27 کنٹریکٹ ایکٹ 1872 (Contract Act) کے تحت یہ شق کالعدم ہے۔",
]
EXTRA_ENGLISH = [
    "This agreement is made between the Landlord and the Tenant on 15 March 2024.",
    "The monthly rent shall be Rs. 50,000 payable on or before the 10th of each month.",
    "Either party may terminate this agreement by giving three months written notice.",
    "CNIC No. 35202-1234567-1, resident of House 45, Street 7, Gulberg III, Lahore.",
    "The security deposit of Rs. 150,000 shall be refunded upon vacating the premises.",
    "Any dispute arising out of this agreement shall be subject to the courts of Lahore.",
]


def _corpus() -> dict[str, list[str]]:
    urdu, english = list(EXTRA_URDU), list(EXTRA_ENGLISH)
    sources = []
    if LOCAL_GT.exists():
        sources += json.loads(LOCAL_GT.read_text(encoding="utf-8"))
    sources += [c for c in json.loads(REPO_GT.read_text(encoding="utf-8")) if "text" in c]
    for c in sources:
        for line in c["text"].splitlines():
            line = line.strip()
            if len(line) > 12 and any("؀" <= ch <= "ۿ" for ch in line):
                urdu.append(line)
    return {"urdu": urdu, "mixed": list(EXTRA_MIXED), "english": english}


def _render_line(page, rect, text, font, size, rtl, underline=False):
    css = (f"@font-face {{font-family: u; src: url({font});}} "
           f"p {{font-family: u; font-size: {size}px; margin: 0; "
           f"text-align: {'right' if rtl else 'left'};"
           f"{' text-decoration: underline;' if underline else ''}}}")
    align = "right" if rtl else "left"
    html = f'<p dir="{"rtl" if rtl else "ltr"}" style="text-align:{align}" align="{align}">{text}</p>'
    spare, _ = page.insert_htmlbox(rect, html, css=css, archive=pymupdf.Archive(str(FONT_DIR)), scale_low=1)
    return spare


def _fit(text, font, size, rtl, width, height):
    """Trim words until the line fits on one line of the given box."""
    words = text.split()
    while len(words) > 2:
        probe = pymupdf.open().new_page(width=width + 20, height=height * 3)
        spare = _render_line(probe, pymupdf.Rect(10, 0, 10 + width, height), " ".join(words), font, size, rtl)
        if spare >= 0:
            return " ".join(words)
        words = words[:-1]
    return " ".join(words)


def make_page(seed: int, spec: dict) -> dict:
    rng = random.Random(seed)
    corpus = _corpus()
    W, H = 595, 842
    font = spec["font"]
    size = spec["size"]
    pitch = size * spec["leading"]
    margin = 50
    lines = []
    y = 60
    kinds = spec["kinds"]
    while y + pitch < H - 50 and len(lines) < spec.get("max_lines", 40):
        kind = rng.choice(kinds)
        text = rng.choice(corpus[kind])
        rtl = kind != "english"
        f = font if kind != "english" else "Gulzar-Regular.ttf"  # Gulzar has Latin glyphs too
        # occasional short line (paragraph end) and indented heading
        width = W - 2 * margin
        if rng.random() < 0.15:
            text = " ".join(text.split()[: max(2, len(text.split()) // 3)])
        text = _fit(text, f, size, rtl, width, pitch)
        lines.append({"text": text, "kind": kind, "rtl": rtl, "font": f,
                      "rect": [margin, y, W - margin, y + pitch],
                      "underline": spec.get("underlines", False) and rng.random() < 0.15})
        y += pitch
        if rng.random() < spec.get("para_gap_p", 0.1):
            y += pitch * 0.6

    dpi = spec.get("dpi", 200)

    def render(only=None):
        doc = pymupdf.open()
        page = doc.new_page(width=W, height=H)
        if spec.get("border") and only is None:
            page.draw_rect(pymupdf.Rect(25, 25, W - 25, H - 25), color=(0, 0, 0), width=1.2)
        for k, ln in enumerate(lines):
            if only is not None and k != only:
                continue
            _render_line(page, pymupdf.Rect(*ln["rect"]), ln["text"], ln["font"], size, ln["rtl"], ln["underline"])
        pix = page.get_pixmap(dpi=dpi)
        return np.frombuffer(pix.samples, np.uint8).reshape(pix.height, pix.width, pix.n)[..., :3].copy()

    img = render()
    labels = np.zeros(img.shape[:2], np.int16)
    for k in range(len(lines)):
        alone = render(only=k)
        ink = cv2.cvtColor(alone, cv2.COLOR_RGB2GRAY) < 160
        labels[ink & (labels == 0)] = k + 1

    # ---- degradations (image and label map transformed together) ----
    if spec.get("skew"):
        h, w = labels.shape
        m = cv2.getRotationMatrix2D((w / 2, h / 2), spec["skew"], 1.0)
        img = cv2.warpAffine(img, m, (w, h), flags=cv2.INTER_CUBIC, borderValue=(255, 255, 255))
        labels = cv2.warpAffine(labels, m, (w, h), flags=cv2.INTER_NEAREST, borderValue=0)
    pil = Image.fromarray(img)
    if spec.get("blur"):
        pil = pil.filter(ImageFilter.GaussianBlur(spec["blur"]))
    if spec.get("downscale"):
        s = spec["downscale"]
        small = (int(pil.width * s), int(pil.height * s))
        pil = pil.resize(small, Image.LANCZOS)
        labels = cv2.resize(labels, small, interpolation=cv2.INTER_NEAREST)
    arr = np.asarray(pil).astype(np.float32)
    if spec.get("uneven_light"):
        h, w = arr.shape[:2]
        grad = np.linspace(0, 70, w)[None, :, None]
        arr = np.clip(arr - grad * (arr > 200), 0, 255)
    if spec.get("noise"):
        arr = np.clip(arr + np.random.default_rng(seed).normal(0, spec["noise"], arr.shape), 0, 255)
    pil = Image.fromarray(arr.astype(np.uint8))
    if spec.get("jpeg"):
        buf = io.BytesIO()
        pil.save(buf, format="JPEG", quality=spec["jpeg"])
        pil = Image.open(io.BytesIO(buf.getvalue())).convert("RGB")

    return {"image": pil, "labels": labels,
            "lines": [{"text": l["text"], "kind": l["kind"]} for l in lines]}


SPECS = {
    # clean baselines
    "s01_noto_urdu_normal":   dict(font="NotoNastaliqUrdu.ttf", size=15, leading=2.2, kinds=["urdu"]),
    "s02_gulzar_urdu_normal": dict(font="Gulzar-Regular.ttf", size=15, leading=2.2, kinds=["urdu"]),
    "s03_mixed_content":      dict(font="Gulzar-Regular.ttf", size=14, leading=2.2, kinds=["urdu", "mixed", "english"]),
    # hard layouts
    "s04_tight_leading":      dict(font="NotoNastaliqUrdu.ttf", size=15, leading=1.6, kinds=["urdu", "mixed"]),
    "s05_very_tight":         dict(font="Gulzar-Regular.ttf", size=15, leading=1.45, kinds=["urdu"]),
    "s06_border_underlines":  dict(font="Gulzar-Regular.ttf", size=14, leading=2.1, kinds=["urdu", "mixed"], border=True, underlines=True),
    "s07_small_print":        dict(font="NotoNastaliqUrdu.ttf", size=11, leading=2.0, kinds=["urdu", "english"]),
    # scan-like degradations
    "s08_skew_2deg":          dict(font="Gulzar-Regular.ttf", size=15, leading=2.0, kinds=["urdu", "mixed"], skew=2.0),
    "s09_skew_neg3_noise":    dict(font="NotoNastaliqUrdu.ttf", size=15, leading=2.0, kinds=["urdu"], skew=-3.0, noise=12),
    "s10_lowres_blur_jpeg":   dict(font="Gulzar-Regular.ttf", size=14, leading=2.0, kinds=["urdu", "mixed"], downscale=0.5, blur=0.6, jpeg=60),
    "s11_uneven_light":       dict(font="NotoNastaliqUrdu.ttf", size=15, leading=2.0, kinds=["urdu", "english"], uneven_light=True, noise=8),
    "s12_tight_skew_lowres":  dict(font="Gulzar-Regular.ttf", size=15, leading=1.6, kinds=["urdu", "mixed"], skew=1.5, downscale=0.6, noise=6),
}


def main() -> int:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    for i, (pid, spec) in enumerate(SPECS.items()):
        page = make_page(1000 + i, spec)
        page["image"].save(OUT_DIR / f"{pid}.png")
        np.save(OUT_DIR / f"{pid}_labels.npy", page["labels"])
        (OUT_DIR / f"{pid}.json").write_text(
            json.dumps({"id": pid, "spec": spec, "lines": page["lines"]}, ensure_ascii=False, indent=1),
            encoding="utf-8")
        print(f"{pid}: {len(page['lines'])} lines, {page['image'].size}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
