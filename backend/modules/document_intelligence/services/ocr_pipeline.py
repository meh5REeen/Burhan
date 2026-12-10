"""
Document OCR pipeline: any document in, clean text out.

    from backend.modules.document_intelligence.services.ocr_pipeline import DocumentOCRPipeline
    result = DocumentOCRPipeline().extract("contract.pdf")
    print(result.full_text)

Routing per page:
  - PDF page with a trustworthy text layer  -> PyMuPDF text (instant, exact)
  - PDF page with junk / no text (scans, legacy InPage-style Urdu fonts),
    images (PNG/JPG/TIFF/...)               -> OCR
  - DOCX                                    -> XML text extraction

OCR (default, local):
  1. ocr/layout.py      line segmentation -- measured on 290 synthetic lines
                        with pixel ground truth: 0 merges/splits/misses.
  2. ocr/tesseract_engine.py
                        English lines: Tesseract `eng`        (CER ~0.1-0.2%)
                        Urdu lines:    Tesseract `urd_naw`, multi-size
                                       ensemble by confidence (CER ~8-16%)
  "surya" (best, local, GPU): pages with Urdu are read by Surya 2.5 (Urdu
                        CER 0.2-6%); the Tesseract reading above only repairs
                        Surya's right-to-left number errors (ocr/number_repair.py).
                        English-only pages keep the Tesseract reading (same
                        accuracy, faster). Falls back to Tesseract if the Surya
                        server is unavailable.
Other engines: "qaari" (local VLM, GPU; measured worse), "gemini" (cloud, opt-in).
"""

from __future__ import annotations

import re
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Callable, Optional

from PIL import Image, ImageSequence

from ..ocr.gemini_engine import GeminiError, GeminiOCREngine
from ..ocr.layout import PageLayout, analyze_page
from ..ocr.text_extractor import extract_docx_text, is_usable_text
from ..utils.urdu_utils import detect_script, normalize_urdu_text

IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp", ".webp"}
SUPPORTED_EXTENSIONS = IMAGE_EXTENSIONS | {".pdf", ".docx"}
OCR_ENGINES = ("tesseract", "surya", "qaari", "gemini")
LANGUAGES = ("auto", "english", "urdu")
DEFAULT_OCR_ENGINE = "tesseract"

ProgressCallback = Callable[[str], None]

# Scripts that never occur in Pakistani contracts; VLMs emit them for
# signatures, seals and noise (e.g. a signature read as "张三").
_FOREIGN_SCRIPTS = re.compile(
    r"[Ͱ-ϿЀ-ӿ֐-׿ऀ-෿฀-࿿"
    r"ᄀ-ᇿ぀-ヿ㐀-䶿一-鿿가-힯]+"
)
_ALNUM = re.compile(r"[0-9A-Za-z؀-ۿݐ-ݿ]")
# Qwen2-VL sometimes answers a logo/picture crop with bounding boxes: "(103,125),(896,874)"
_BOX_COORDS = re.compile(r"\(\s*\d+\s*,\s*\d+\s*\)\s*,?\s*\(\s*\d+\s*,\s*\d+\s*\)")

LOW_CONFIDENCE = 40.0   # Tesseract mean word confidence below this -> warn
UNREADABLE_FRAGMENT = 30.0  # orphan-mark segments below this confidence are skipped


def collapse_repeats(text: str, max_n: int = 40) -> str:
    """
    Remove VLM generation loops, keeping the phrase once:
      - short phrases (1-3 words) repeated 3+ times in a row
      - longer phrases (4+ words) repeated 2+ times in a row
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
    method: str                 # "digital_text" | "ocr_tesseract" | "ocr_qaari" | "ocr_gemini" | "docx"
    text: str
    language: str               # "english" | "urdu" | "mixed" | "unknown"
    processing_time_seconds: float
    line_count: int = 0
    warnings: list[str] = field(default_factory=list)
    confidence: float = -1.0    # mean OCR confidence 0-100 (Tesseract only; -1 = n/a)
    diagnostics: dict = field(default_factory=dict)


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
        return "\n\n".join(f"--- Page {p.page_number} ---\n{p.text}" for p in self.pages)

    @property
    def language(self) -> str:
        return detect_script(" ".join(p.text for p in self.pages))

    def to_dict(self) -> dict:
        d = asdict(self)
        d.update(page_count=self.page_count, language=self.language, full_text=self.full_text)
        return d


class DocumentOCRPipeline:
    """Extract text from PDF / image / DOCX documents in English and Urdu."""

    def __init__(self, dpi: int = 200, force_ocr: bool = False, batch_size: int = 6):
        self.dpi = dpi
        self.force_ocr = force_ocr
        self.batch_size = batch_size
        self._tesseract = None
        self._qaari = None
        self._surya = None
        self._gemini: Optional[GeminiOCREngine] = None
        self._language = "auto"  # request-scoped, set by extract()

    # ----------------------------------------------------------------- engines
    @property
    def tesseract(self):
        if self._tesseract is None:
            from ..ocr.tesseract_engine import TesseractLineReader
            self._tesseract = TesseractLineReader()
        return self._tesseract

    @property
    def qaari(self):
        """Qaari VLM (optional engine), loaded lazily: needs a GPU and ~4.5 GB."""
        if self._qaari is None:
            from ..ocr.qaari_engine import QaariOCREngine
            self._qaari = QaariOCREngine(max_pixels=512 * 28 * 28)
        if not self._qaari.is_loaded():
            self._qaari.load_model()
        return self._qaari

    @property
    def surya(self):
        """Surya 2.5 page reader (llama-server is started on first use if needed)."""
        if self._surya is None:
            from ..ocr.surya_engine import SuryaPageReader
            self._surya = SuryaPageReader()
        return self._surya

    def warm_up(self, ocr_engine: str = DEFAULT_OCR_ENGINE) -> None:
        """Check / load the OCR engine ahead of the first request."""
        if ocr_engine == "qaari":
            _ = self.qaari
        else:
            _ = self.tesseract
            if ocr_engine == "surya":
                self.surya.ensure_ready()

    # ------------------------------------------------------------------ public
    def extract(
        self,
        path: str | Path,
        progress: Optional[ProgressCallback] = None,
        ocr_engine: str = DEFAULT_OCR_ENGINE,
        gemini_api_key: Optional[str] = None,
        language: str = "auto",
        known_pages: Optional[dict[int, PageResult]] = None,
        on_page: Optional[Callable[[int, int, PageResult], None]] = None,
    ) -> DocumentResult:
        """
        known_pages: pages already read in an earlier, interrupted run (page number -> result); they are not read again.
        on_page(page_number, page_total, result): called after each page of a PDF or image file, e.g. to show
        progress and keep the page in case the run is interrupted.
        ocr_engine: "tesseract" (default, local), "qaari" (local VLM) or
        "gemini" (cloud, opt-in). Only pages that need OCR use the engine;
        digital text layers never do.
        gemini_api_key: per-request key; otherwise GEMINI_API_KEY from env/.env.
        language: "auto" (route each line; best for mixed documents), "english"
        or "urdu" (every line to that reader). Local engines only; Gemini reads
        whole pages in any language.
        """
        if ocr_engine not in OCR_ENGINES:
            raise ValueError(f"Unknown ocr_engine '{ocr_engine}'. Use one of: {', '.join(OCR_ENGINES)}")
        if language not in LANGUAGES:
            raise ValueError(f"Unknown language '{language}'. Use one of: {', '.join(LANGUAGES)}")
        self._language = language
        gemini_api_key = (gemini_api_key or "").strip() or None
        if ocr_engine == "gemini" and not (gemini_api_key or GeminiOCREngine.is_configured()):
            raise ValueError("Gemini OCR requested but no API key was given "
                             "(enter one on the page, or set GEMINI_API_KEY in the repo-root .env).")
        # Request-scoped engine: a per-request key must not outlive this call
        self._gemini = GeminiOCREngine(api_key=gemini_api_key) if ocr_engine == "gemini" else None
        try:
            return self._extract(Path(path), progress, ocr_engine, known_pages or {}, on_page)
        finally:
            self._gemini = None
            self._language = "auto"

    def ocr_image(self, image: Image.Image, page_number: int = 1,
                  ocr_engine: str = DEFAULT_OCR_ENGINE, language: Optional[str] = None) -> PageResult:
        """OCR one page image with a local engine (segmentation + line reading)."""
        language = language or self._language
        if ocr_engine == "surya":
            return self.ocr_image_surya(image, page_number, language)
        start = time.time()
        layout = analyze_page(image.convert("RGB"))
        if not layout.lines:
            return PageResult(page_number, f"ocr_{ocr_engine}", "", "unknown",
                              round(time.time() - start, 2),
                              warnings=["No text lines detected on page"], diagnostics=layout.diagnostics)
        if ocr_engine == "qaari":
            texts, confs, scripts = self._read_qaari(layout, language)
        else:
            texts, confs, scripts = self._read_tesseract(layout, language)
        result = self._assemble(layout, texts, confs, scripts, page_number, f"ocr_{ocr_engine}", start)
        result.diagnostics["language_mode"] = language
        return result

    def ocr_image_surya(self, image: Image.Image, page_number: int = 1,
                        language: Optional[str] = None) -> PageResult:
        """
        Tesseract reads the page first. English pages (language "english", or
        "auto" with no Urdu found) keep that reading: Tesseract is as accurate
        as Surya on English (0.1% CER both) and ~2-3x faster. Pages with Urdu
        are then read by Surya, and the Tesseract reading is used only to
        repair Surya's numbers. If Surya is unavailable the Tesseract reading
        is returned, with a warning.
        """
        from ..ocr.number_repair import repair_numbers
        from ..ocr.surya_engine import SuryaError

        start = time.time()
        language = language or self._language
        image = image.convert("RGB")
        tess = self.ocr_image(image, page_number, "tesseract", language)
        if language == "english" or (language == "auto" and tess.language in ("english", "unknown")):
            tess.diagnostics["engine_note"] = "No Urdu on this page: read with Tesseract (faster, same accuracy)"
            return tess
        try:
            surya_text = normalize_urdu_text(self.surya.read_page(image))
        except SuryaError as e:
            tess.warnings.insert(0, f"Surya unavailable ({e}); this page was read with Tesseract")
            return tess
        text, repairs = repair_numbers(surya_text, tess.text)
        return PageResult(
            page_number=page_number,
            method="ocr_surya",
            text=text,
            language=detect_script(text),
            processing_time_seconds=round(time.time() - start, 2),
            line_count=text.count("\n") + 1 if text else 0,
            diagnostics={"language_mode": language, "number_repairs": repairs,
                         "tesseract_confidence": tess.confidence},
        )

    # -------------------------------------------------------------- readers
    def _read_tesseract(self, layout: PageLayout, language: str = "auto"):
        readings = self.tesseract.read_lines([ln.image for ln in layout.lines], layout.text_height, language)
        return ([r.text for r in readings], [r.confidence for r in readings], [r.script for r in readings])

    def _read_qaari(self, layout: PageLayout, language: str = "auto"):
        """Qaari for Urdu/mixed lines, base Qwen2-VL (LoRA off) for Latin lines."""
        engine = self.qaari
        scale = max(1.0, 24.0 / max(1.0, layout.text_height))
        crops = [ln.image if scale == 1.0 else
                 ln.image.resize((int(ln.image.width * scale), int(ln.image.height * scale)), Image.LANCZOS)
                 for ln in layout.lines]
        if language == "auto":
            is_urdu = engine.detect_urdu_script(crops)
        else:
            is_urdu = [language == "urdu"] * len(crops)
        texts = [""] * len(crops)
        u_idx = [i for i, u in enumerate(is_urdu) if u]
        e_idx = [i for i, u in enumerate(is_urdu) if not u]
        for i, t in zip(u_idx, engine.ocr_images([crops[i] for i in u_idx], language_hint="mixed",
                                                 batch_size=self.batch_size)):
            texts[i] = collapse_repeats(_BOX_COORDS.sub("", t).strip())
        for i, t in zip(e_idx, engine.ocr_images([crops[i] for i in e_idx], prompt=engine.ENGLISH_LINE_PROMPT,
                                                 use_adapter=False, batch_size=self.batch_size)):
            texts[i] = collapse_repeats(_BOX_COORDS.sub("", t).strip())
        scripts = ["urdu" if u else "english" for u in is_urdu]
        return texts, [-1.0] * len(texts), scripts

    # ------------------------------------------------------------- assembly
    def _assemble(self, layout: PageLayout, texts, confs, scripts, page_number, method, start) -> PageResult:
        rows: dict[int, list[tuple[int, str, str]]] = {}
        dropped_marks, fragments, low_rows = 0, 0, []
        weighted, weight = 0.0, 0
        for ln, t, conf, script in zip(layout.lines, texts, confs, scripts):
            t = normalize_urdu_text(_FOREIGN_SCRIPTS.sub("", t or ""))
            n_alnum = len(_ALNUM.findall(t))
            # Logos, signature strokes, stamp fragments: at most one character,
            # read with low confidence -> not text.
            if n_alnum <= 1 and (conf < 60):
                if t:
                    dropped_marks += 1
                continue
            # Marks the segmenter could not attach to any proper line (e.g. text
            # cut by the page/crop edge) that the reader cannot read either:
            # measured confidence 11-14 on such fragments vs >= 21 on real lines.
            if "orphan_marks" in ln.flags and 0 <= conf < UNREADABLE_FRAGMENT:
                fragments += 1
                continue
            if conf >= 0:
                weighted += conf * n_alnum
                weight += n_alnum
                if conf < LOW_CONFIDENCE and n_alnum >= 6:
                    low_rows.append(ln.row + 1)
            rows.setdefault(ln.row, []).append((ln.segment, t, script))

        lines = []
        for _, parts in sorted(rows.items()):
            parts.sort(key=lambda p: p[0])                    # segments are right-to-left
            if all(s == "english" for _, _, s in parts):
                parts = parts[::-1]                           # English row: left-to-right
            lines.append("    ".join(t for _, t, _ in parts))
        text = "\n".join(lines)

        warnings = []
        if fragments:
            warnings.append(f"{fragments} unreadable fragment(s) skipped (marks not on any text line, "
                            f"e.g. text cut at the page edge)")
        if low_rows:
            warnings.append(f"Low OCR confidence on line(s) {', '.join(map(str, sorted(set(low_rows))))}; "
                            f"check these against the original")
        diagnostics = dict(layout.diagnostics, ignored_marks=dropped_marks, unreadable_fragments=fragments)
        return PageResult(
            page_number=page_number,
            method=method,
            text=text,
            language=detect_script(text),
            processing_time_seconds=round(time.time() - start, 2),
            line_count=len(lines),
            warnings=warnings,
            confidence=round(weighted / weight, 1) if weight else -1.0,
            diagnostics=diagnostics,
        )

    # ------------------------------------------------------------- internals
    def _ocr_page(self, image: Image.Image, page_number: int, ocr_engine: str) -> PageResult:
        if ocr_engine == "gemini":
            try:
                return self.ocr_image_gemini(image, page_number)
            except GeminiError as e:
                # Quota / network trouble mid-document: finish locally rather than fail
                result = self.ocr_image(image, page_number, DEFAULT_OCR_ENGINE)
                result.warnings.insert(0, f"Gemini failed ({e}); this page was read with the local engine")
                return result
        return self.ocr_image(image, page_number, ocr_engine)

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

    def _extract(self, path: Path, progress: Optional[ProgressCallback], ocr_engine: str,
                 known: Optional[dict[int, PageResult]] = None,
                 on_page: Optional[Callable[[int, int, PageResult], None]] = None) -> DocumentResult:
        known = known or {}
        if not path.exists():
            raise FileNotFoundError(path)
        ext = path.suffix.lower()
        if ext not in SUPPORTED_EXTENSIONS:
            raise ValueError(f"Unsupported file type '{ext}'. Supported: {', '.join(sorted(SUPPORTED_EXTENSIONS))}")
        log = progress or (lambda msg: None)
        start = time.time()
        if ext == ".pdf":
            pages = self._extract_pdf(path, log, ocr_engine, known, on_page)
        elif ext == ".docx":
            pages = self._extract_docx(path)
        else:
            pages = self._extract_image_file(path, log, ocr_engine, known, on_page)
        return DocumentResult(filename=path.name, file_type=ext.lstrip("."), pages=pages,
                              processing_time_seconds=round(time.time() - start, 2))

    def _extract_pdf(self, path: Path, log: ProgressCallback, ocr_engine: str,
                     known: Optional[dict[int, PageResult]] = None,
                     on_page: Optional[Callable[[int, int, PageResult], None]] = None) -> list[PageResult]:
        import pymupdf

        known = known or {}
        results = []
        with pymupdf.open(path) as doc:
            if doc.needs_pass:
                raise ValueError("PDF is password-protected")
            total = doc.page_count
            for i, page in enumerate(doc, start=1):
                if i in known:
                    log(f"Page {i}/{total}: read in an earlier run")
                    results.append(known[i])
                    continue
                t0 = time.time()
                text = page.get_text()
                if not self.force_ocr and is_usable_text(text):
                    log(f"Page {i}/{total}: digital text layer")
                    clean = normalize_urdu_text(text)
                    results.append(PageResult(i, "digital_text", clean, detect_script(clean),
                                              round(time.time() - t0, 2), line_count=clean.count("\n") + 1))
                else:
                    log(f"Page {i}/{total}: no usable text layer -> OCR")
                    pix = page.get_pixmap(dpi=self.dpi)
                    image = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
                    results.append(self._ocr_page(image, i, ocr_engine))
                    log(f"Page {i}/{total}: done in {results[-1].processing_time_seconds}s")
                if on_page:
                    on_page(i, total, results[-1])
        return results

    def _extract_image_file(self, path: Path, log: ProgressCallback, ocr_engine: str,
                            known: Optional[dict[int, PageResult]] = None,
                            on_page: Optional[Callable[[int, int, PageResult], None]] = None) -> list[PageResult]:
        known = known or {}
        with Image.open(path) as img:
            frames = [f.convert("RGB") for f in ImageSequence.Iterator(img)]  # multi-page TIFF
        results = []
        for i, frame in enumerate(frames, start=1):
            if i in known:
                results.append(known[i])
                continue
            log(f"Image page {i}/{len(frames)} -> OCR")
            results.append(self._ocr_page(frame, i, ocr_engine))
            if on_page:
                on_page(i, len(frames), results[-1])
        return results

    def _extract_docx(self, path: Path) -> list[PageResult]:
        t0 = time.time()
        text = normalize_urdu_text(extract_docx_text(path))
        return [PageResult(1, "docx", text, detect_script(text), round(time.time() - t0, 2),
                           line_count=text.count("\n") + 1)]
