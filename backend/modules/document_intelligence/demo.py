"""
Command-line demo: extract text from documents.

    python -m backend.modules.document_intelligence.demo path/to/file.pdf [more files...]
    python -m backend.modules.document_intelligence.demo file.pdf --pages 2   # first N pages only
    python -m backend.modules.document_intelligence.demo file.pdf --force-ocr

Writes <name>.txt and <name>.json next to data/document_intelligence/output/.
"""

import argparse
import json
import sys
import tempfile
import warnings
from pathlib import Path

warnings.filterwarnings("ignore")

from .service import extract_document

OUTPUT_DIR = Path(__file__).resolve().parents[3] / "data" / "document_intelligence" / "output"


def _first_pages(pdf: Path, n: int) -> Path:
    """Copy the first n pages of a PDF to a temp file (for quick demos)."""
    import pymupdf
    src = pymupdf.open(pdf)
    if src.page_count <= n:
        return pdf
    dst = pymupdf.open()
    dst.insert_pdf(src, from_page=0, to_page=n - 1)
    out = Path(tempfile.gettempdir()) / f"{pdf.stem}__first{n}.pdf"
    dst.save(out)
    return out


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    ap = argparse.ArgumentParser(description="Document Intelligence OCR demo")
    ap.add_argument("files", nargs="+", help="PDF / image / DOCX files")
    ap.add_argument("--pages", type=int, default=0, help="Only process the first N pages of PDFs")
    ap.add_argument("--force-ocr", action="store_true", help="OCR even if the PDF has a text layer")
    ap.add_argument("--engine", choices=["tesseract", "surya", "qaari", "gemini"], default="tesseract",
                    help="OCR engine: tesseract (local, CPU, default), surya (local, GPU, most "
                         "accurate: Surya text + Tesseract numbers), qaari (local VLM, GPU) "
                         "or gemini (cloud, needs GEMINI_API_KEY)")
    ap.add_argument("--language", choices=["auto", "english", "urdu"], default="auto",
                    help="auto (default: route each line, handles mixed documents), english or urdu")
    args = ap.parse_args()

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    for f in args.files:
        path = Path(f)
        src = _first_pages(path, args.pages) if args.pages and path.suffix.lower() == ".pdf" else path
        print(f"\n{'=' * 70}\n{path.name}\n{'=' * 70}")
        result = extract_document(src, force_ocr=args.force_ocr, ocr_engine=args.engine,
                                  language=args.language,
                                  progress=lambda m: print(f"  [..] {m}"))

        for p in result.pages:
            print(f"\n--- Page {p.page_number}  [{p.method}, {p.language}, "
                  f"{p.processing_time_seconds}s, {p.line_count} lines] ---")
            print(p.text)
            for w in p.warnings:
                print(f"  [WARN] {w}")

        stem = path.stem
        (OUTPUT_DIR / f"{stem}.txt").write_text(result.full_text, encoding="utf-8")
        data = result.to_dict()
        data["filename"] = path.name
        (OUTPUT_DIR / f"{stem}.json").write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"\n[DONE] {result.page_count} pages, language={result.language}, "
              f"{result.processing_time_seconds}s -> {OUTPUT_DIR / (stem + '.txt')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
