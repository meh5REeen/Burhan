"""
Document OCR pipeline: any document in, clean text out.

    from backend.modules.document_intelligence.services.ocr_pipeline import DocumentOCRPipeline
    result = DocumentOCRPipeline().extract("contract.pdf")
    print(result.full_text)

Routing per page:
  - PDF page with a trustworthy text layer  -> PyMuPDF text (instant)
  - PDF page with junk / no text (scans, legacy Urdu fonts) -> render -> OCR
  - Images (PNG/JPG/TIFF/...)              -> OCR
  - DOCX                                    -> XML text extraction

OCR = line segmentation + batched Qaari (Qwen2-VL-2B + Urdu LoRA), which
reads English, Urdu Nastaliq and mixed lines.
"""

import re
import time
from dataclasses import dataclass, field, asdict
from pathlib import Path
from typing import Callable, Optional

from PIL import Image, ImageSequence

from ..ocr.gemini_engine import GeminiError, GeminiOCREngine
from ..ocr.layout import segment_lines
from ..ocr.text_extractor import extract_docx_text, is_usable_text
from ..utils.urdu_utils import detect_script, normalize_urdu_text

IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp", ".webp"}
SUPPORTED_EXTENSIONS = IMAGE_EXTENSIONS | {".pdf", ".docx"}
OCR_ENGINES = ("qaari", "gemini")

ProgressCallback = Callable[[str], None]

# Qwen2-VL sometimes answers a logo/picture crop with bounding boxes: "(103,125),(896,874)"
_BOX_COORDS = re.compile(r"\(\s*\d+\s*,\s*\d+\s*\)\s*,?\s*\(\s*\d+\s*,\s*\d+\s*\)")
_MIN_CROP_HEIGHT = 44
# Scripts that never occur in Pakistani contracts; the model emits them for
# signatures, seals and noise (e.g. a signature read as "张三").
_FOREIGN_SCRIPTS = re.compile(
    r"[Ͱ-ϿЀ-ӿ֐-׿ऀ-෿฀-࿿"
    r"ᄀ-ᇿ぀-ヿ㐀-䶿一-鿿가-힯]+"
)


_CHATTY_PREFIX = re.compile(
    r"^\s*(the\s+)?text\s+in\s+(the|this)\s+image\s+(is|says|reads)?\s*:?\s*", re.IGNORECASE
)


def _clean_chatty(text: str) -> str:
    """Strip 'The text in the image is: "..."' wrappers from base-model answers."""
    stripped = _CHATTY_PREFIX.sub("", text, count=1)
    if stripped != text:
        stripped = stripped.strip().strip('"“”').rstrip(".").strip()
    return stripped


# Average glyph width as a fraction of text-line height, measured on SMEDA
# pages: Latin ~0.48, Nastaliq (compact, stacked) ~0.22.
_GLYPH_WIDTH_RATIO = {"english": 0.48, "urdu": 0.22, "mixed": 0.30}


def _truncate_to_line(text: str, width_px: int, height_px: int, slack: float = 1.15) -> str:
    """
    Cut output that is longer than the line could physically hold. Stops the
    model from "finishing the sentence" beyond the edge of the line.
    """
    ratio = _GLYPH_WIDTH_RATIO.get(detect_script(text), 0.22)
    max_chars = int(slack * width_px / max(1.0, ratio * height_px)) + 5
    if len(text) <= max_chars:
        return text
    cut = text[:max_chars]
    return cut[: cut.rfind(" ")] if " " in cut else cut


def _remove_underlines(image: Image.Image) -> Image.Image:
    """
    Erase long thin horizontal rules (underlined headings like "فریق اول:",
    form lines, table borders). The OCR model reads underlined Nastaliq
    badly and tends to invent text for those lines.
    """
    import cv2
    import numpy as np

    gray = np.asarray(image.convert("L"))
    ink = (gray < 160).astype(np.uint8) * 255
    # A rule is a horizontal run much longer than any letter stroke
    kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (max(40, image.width // 25), 1))
    rules = cv2.morphologyEx(ink, cv2.MORPH_OPEN, kernel)
    if not rules.any():
        return image
    # Thicken slightly to cover anti-aliased edges, then paint white
    rules = cv2.dilate(rules, np.ones((3, 1), np.uint8))
    out = np.asarray(image).copy()
    out[rules > 0] = 255
    return Image.fromarray(out)


def _upscale_small(crop: Image.Image) -> Image.Image:
    """Small print (headers, footers) reads far better when enlarged first."""
    if crop.height >= _MIN_CROP_HEIGHT:
        return crop
    scale = _MIN_CROP_HEIGHT / max(1, crop.height)
    return crop.resize((int(crop.width * scale), _MIN_CROP_HEIGHT), Image.LANCZOS)


def collapse_repeats(text: str, max_n: int = 40) -> str:
    """
    Remove generation loops, keeping the phrase once:
      - short phrases (1-3 words) repeated 3+ times in a row
        ("456 ہی ٹون 456 ہی ٹون 456 ..." -> once)
      - longer phrases (4+ words) repeated 2+ times in a row
        (the model re-reading a whole line)
    Normal Urdu repeats like "کے ... کے" are never consecutive phrases, so are kept.
    """
    words = text.split()
    out: list[str] = []
    i = 0
    while i < len(words):
        collapsed = False
        for n in range(1, min(max_n, len(words) - i) + 1):
            unit = words[i:i + n]
            reps = 1
            while words[i + reps * n:i + (reps + 1) * n] == unit:
                reps += 1
            if reps >= (2 if n >= 4 else 3):
                out.extend(unit)
                i += reps * n
                collapsed = True
                break
        if not collapsed:
            out.append(words[i])
            i += 1
    return " ".join(out)


@dataclass
class PageResult:
    page_number: int
    method: str                 # "digital_text" | "ocr" (Qaari) | "ocr_gemini" | "docx"
    text: str
    language: str               # "english" | "urdu" | "mixed" | "unknown"
    processing_time_seconds: float
    line_count: int = 0
    warnings: list[str] = field(default_factory=list)


@dataclass
class DocumentResult:
    filename: str
    file_type: str
    pages: list[PageResult]
    processing_time_seconds: float = 0.0

    @property
    def page_count(self) -> int:
        return len(self.pages)

    @property
    def full_text(self) -> str:
        return "\n\n".join(
            f"--- Page {p.page_number} ---\n{p.text}" for p in self.pages
        )

    @property
    def language(self) -> str:
        return detect_script(" ".join(p.text for p in self.pages))

    def to_dict(self) -> dict:
        d = asdict(self)
        d.update(page_count=self.page_count, language=self.language, full_text=self.full_text)
        return d


class DocumentOCRPipeline:
    """Extract text from PDF / image / DOCX documents in English and Urdu."""

    def __init__(
        self,
        dpi: int = 200,
        batch_size: int = 6,
        force_ocr: bool = False,
        engine=None,
    ):
        self.dpi = dpi
        self.batch_size = batch_size
        self.force_ocr = force_ocr
        self._engine = engine
        self._gemini = None

    # ------------------------------------------------------------------ engine
    @property
    def engine(self):
        """Qaari engine, created lazily so digital-only docs never load the model."""
        if self._engine is None:
            from ..ocr.qaari_engine import QaariOCREngine
            self._engine = QaariOCREngine(max_pixels=512 * 28 * 28)
        if not self._engine.is_loaded():
            self._engine.load_model()
        return self._engine

    def warm_up(self) -> None:
        """Load the OCR model ahead of the first request."""
        _ = self.engine

    # ------------------------------------------------------------------ public
    def extract(
        self,
        path: str | Path,
        progress: Optional[ProgressCallback] = None,
        ocr_engine: str = "qaari",
        gemini_api_key: Optional[str] = None,
    ) -> DocumentResult:
        """
        ocr_engine: "qaari" (default, local/private) or "gemini" (cloud, opt-in).
        Only pages that need OCR use the engine; digital text layers never do.
        gemini_api_key: per-request key; otherwise GEMINI_API_KEY from env/.env.
        """
        if ocr_engine not in OCR_ENGINES:
            raise ValueError(f"Unknown ocr_engine '{ocr_engine}'. Use one of: {', '.join(OCR_ENGINES)}")
        gemini_api_key = (gemini_api_key or "").strip() or None
        if ocr_engine == "gemini" and not (gemini_api_key or GeminiOCREngine.is_configured()):
            raise ValueError("Gemini OCR requested but no API key was given "
                             "(enter one on the page, or set GEMINI_API_KEY in the repo-root .env).")
        # Request-scoped engine: a per-request key must not outlive this call
        self._gemini = GeminiOCREngine(api_key=gemini_api_key) if ocr_engine == "gemini" else None
        try:
            return self._extract(path, progress, ocr_engine)
        finally:
            self._gemini = None

    def _extract(self, path: str | Path, progress: Optional[ProgressCallback], ocr_engine: str) -> DocumentResult:
        path = Path(path)
        if not path.exists():
            raise FileNotFoundError(path)
        ext = path.suffix.lower()
        if ext not in SUPPORTED_EXTENSIONS:
            raise ValueError(
                f"Unsupported file type '{ext}'. Supported: {', '.join(sorted(SUPPORTED_EXTENSIONS))}"
            )

        log = progress or (lambda msg: None)
        start = time.time()

        if ext == ".pdf":
            pages = self._extract_pdf(path, log, ocr_engine)
        elif ext == ".docx":
            pages = self._extract_docx(path)
        else:
            pages = self._extract_image_file(path, log, ocr_engine)

        return DocumentResult(
            filename=path.name,
            file_type=ext.lstrip("."),
            pages=pages,
            processing_time_seconds=round(time.time() - start, 2),
        )

    def _ocr_page(self, image: Image.Image, page_number: int, ocr_engine: str) -> PageResult:
        if ocr_engine == "gemini":
            try:
                return self.ocr_image_gemini(image, page_number)
            except GeminiError as e:
                # Quota / network trouble mid-document: finish locally rather than fail
                result = self.ocr_image(image, page_number)
                result.warnings.insert(0, f"Gemini failed ({e}); this page was read with local Qaari")
                return result
        return self.ocr_image(image, page_number)

    def ocr_image_gemini(self, image: Image.Image, page_number: int = 1) -> PageResult:
        """Whole-page OCR via Gemini (cloud). Raises GeminiError on failure."""
        start = time.time()
        if self._gemini is None:
            self._gemini = GeminiOCREngine()
        text = normalize_urdu_text(self._gemini.extract_page(image))
        return PageResult(
            page_number=page_number,
            method="ocr_gemini",
            text=text,
            language=detect_script(text),
            processing_time_seconds=round(time.time() - start, 2),
            line_count=text.count("\n") + 1 if text else 0,
        )

    def ocr_image(self, image: Image.Image, page_number: int = 1) -> PageResult:
        """OCR a single page image: segment into lines, batch through Qaari."""
        start = time.time()
        image = _remove_underlines(image.convert("RGB"))
        boxes = segment_lines(image)
        # Low-resolution scans/photos: enlarge so text lines are ~55 px tall,
        # the size Qaari reads best (measured on SMEDA pages).
        if boxes:
            median_h = sorted(b.height for b in boxes)[len(boxes) // 2]
            if median_h < 45:
                scale = 55 / median_h
                image = image.resize((int(image.width * scale), int(image.height * scale)), Image.LANCZOS)
                boxes = segment_lines(image)
        warnings: list[str] = []
        if not boxes:
            return PageResult(page_number, "ocr", "", "unknown", round(time.time() - start, 2),
                              warnings=["No text lines detected on page"])

        crops = [_upscale_small(b.crop(image)) for b in boxes]
        raw = self._ocr_crops(crops, boxes)

        # Re-join column segments that belong to the same text row
        rows: dict[int, list[str]] = {}
        for box, t in zip(boxes, raw):
            t = _FOREIGN_SCRIPTS.sub("", t)  # signatures/stamps -> "张三", Greek, etc.
            t = collapse_repeats(normalize_urdu_text(t))
            if t:
                rows.setdefault(box.row, []).append(t)
        lines = ["    ".join(parts) for _, parts in sorted(rows.items())]
        text = "\n".join(lines)
        n_rows = len({b.row for b in boxes})
        if len(lines) < n_rows * 0.5:
            warnings.append("Many detected lines produced no text; check scan quality")

        return PageResult(
            page_number=page_number,
            method="ocr",
            text=text,
            language=detect_script(text),
            processing_time_seconds=round(time.time() - start, 2),
            line_count=len(lines),
            warnings=warnings,
        )

    def _ocr_crops(self, crops: list[Image.Image], boxes: list) -> list[str]:
        """
        Route each line crop to the right reader:
          - Urdu / mixed lines -> Qaari (Urdu LoRA on)
          - Latin-only lines   -> base Qwen2-VL (LoRA off). The Urdu fine-tune
            tends to keep "writing" past the end of English lines.
        """
        engine = self.engine
        is_urdu = engine.detect_urdu_script(crops)
        out = [""] * len(crops)

        urdu_idx = [i for i, u in enumerate(is_urdu) if u]
        latin_idx = [i for i, u in enumerate(is_urdu) if not u]

        texts = engine.ocr_images([crops[i] for i in urdu_idx], language_hint="mixed",
                                  batch_size=self.batch_size)
        for i, t in zip(urdu_idx, texts):
            out[i] = _BOX_COORDS.sub("", t).strip()

        texts = engine.ocr_images([crops[i] for i in latin_idx], prompt=engine.ENGLISH_LINE_PROMPT,
                                  use_adapter=False, batch_size=self.batch_size)
        retry = []
        for i, t in zip(latin_idx, texts):
            out[i] = _clean_chatty(_BOX_COORDS.sub("", t).strip())
            if not out[i]:
                retry.append(i)

        # Base model answered with coordinates / nothing: let Qaari try
        for i, t in zip(retry, engine.ocr_images([crops[i] for i in retry], language_hint="mixed")):
            out[i] = _BOX_COORDS.sub("", t).strip()

        # Length cap for every line, by the script actually read
        return [_truncate_to_line(t, b.width, b.height) for t, b in zip(out, boxes)]

    # ----------------------------------------------------------------- formats
    def _extract_pdf(self, path: Path, log: ProgressCallback, ocr_engine: str) -> list[PageResult]:
        import pymupdf

        results = []
        with pymupdf.open(path) as doc:
            if doc.needs_pass:
                raise ValueError("PDF is password-protected")
            for i, page in enumerate(doc, start=1):
                t0 = time.time()
                text = page.get_text()
                if not self.force_ocr and is_usable_text(text):
                    log(f"Page {i}/{doc.page_count}: digital text layer")
                    clean = normalize_urdu_text(text)
                    results.append(PageResult(i, "digital_text", clean, detect_script(clean),
                                              round(time.time() - t0, 2),
                                              line_count=clean.count("\n") + 1))
                    continue

                log(f"Page {i}/{doc.page_count}: no usable text layer -> OCR")
                pix = page.get_pixmap(dpi=self.dpi)
                image = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
                results.append(self._ocr_page(image, i, ocr_engine))
                log(f"Page {i}/{doc.page_count}: done in {results[-1].processing_time_seconds}s")
        return results

    def _extract_image_file(self, path: Path, log: ProgressCallback, ocr_engine: str) -> list[PageResult]:
        results = []
        with Image.open(path) as img:
            frames = [f.copy() for f in ImageSequence.Iterator(img)]  # multi-page TIFF
        for i, frame in enumerate(frames, start=1):
            log(f"Image page {i}/{len(frames)} -> OCR")
            results.append(self._ocr_page(frame, i, ocr_engine))
        return results

    def _extract_docx(self, path: Path) -> list[PageResult]:
        t0 = time.time()
        text = normalize_urdu_text(extract_docx_text(path))
        return [PageResult(1, "docx", text, detect_script(text), round(time.time() - t0, 2),
                           line_count=text.count("\n") + 1)]
