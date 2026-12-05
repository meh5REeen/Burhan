"""
Fine-tuning Tesseract's Urdu Nastaliq model (urd_naw) for Pakistani legal documents.

    python -m backend.modules.document_intelligence.training.build_corpus
    python -m backend.modules.document_intelligence.training.render_lines
    python -m backend.modules.document_intelligence.training.train
    (evaluate: tests/compare_ocr_engines.py with OCR_URDU_MODEL=<model>)

All generated data lives in data/document_intelligence/training/ (git-ignored).
"""
