# Document Intelligence Module -- Project Status

> **Last Updated:** 2026-11-17  
> **Repo location:** `D:/burhan/burhan-backend/backend/modules/document_intelligence` (branch `feature/document-intelligence-ocr`) -- see AGENT_HANDOFF.md "STATUS" for the latest  
> **Module Path:** `backend/modules/document_intelligence/`  
> **Full Architecture:** See [implementation_plan.md](file:///C:/Users/Abdul/.gemini/antigravity/brain/f6db72ed-ba1c-4878-9f38-3d8902582bda/implementation_plan.md)

---

## What This Module Does

A document intelligence backend for a Pakistani contract analysis app. It handles:
- **OCR** on English and Nastaliq Urdu documents (scanned images, PDFs, DOCX)
- **Text normalization** (Unicode fixes for Urdu)
- **Clause-aware segmentation** (for efficient RAG retrieval)
- **Risk flagging** (clauses that violate Pakistani law or are exploitative)
- **Entity extraction** (people, orgs, CNICs, dates, amounts -- Neo4j-ready)
- **Corpus preparation** (embeddings + FAISS for downstream RAG module)

---

## Current Phase: Phase 1 -- Qaari OCR Validation

### What Has Been Done

#### 1. Research (COMPLETE)
- Evaluated OCR engines: Tesseract (30-50% on Nastaliq), EasyOCR (<30%), PaddleOCR (60%), Qaari 0.1 (WER 0.048 -- best)
- Evaluated NER models: `mirfan899/urdu-bert-ner`, `MuRIL`, `xlm-roberta-wikiann`
- Found `cheemasohail/Urdu-Legal_ner_corpora` (117,500 Pakistani legal docs, 12 entity types)
- Found `BAAI/bge-m3` as best multilingual embedding model
- Found that `mDeBERTa-v3-base-xnli` is needed (NOT BART-MNLI which is English-only)
- Detailed analysis of Pakistani contract law (Contract Act 1872, Standing Orders 1968, etc.)

#### 2. Implementation Plan (COMPLETE & APPROVED)
- Full 881-line plan covering all 8 phases
- Located at the artifact path above

#### 3. Project Scaffolding (COMPLETE)
All directories and `__init__.py` files created:

```
backend/modules/document_intelligence/
    config.py                    # Settings with GPU auto-detect, model IDs, env vars
    requirements-phase1.txt      # Phase 1 dependencies
    ocr/
        __init__.py              # Package exports
        base.py                  # Abstract BaseOCREngine + OCRResult dataclass
        preprocessor.py          # ImagePreprocessor (Sauvola, deskew, CLAHE, denoise)
        qaari_engine.py          # QaariOCREngine (LoRA adapter on Qwen2-VL-2B)
    models/
        model_manager.py         # LRU model cache with GPU memory tracking
    utils/
        urdu_utils.py            # Unicode normalization, CNIC/date/money extraction
    tests/
        test_qaari_ocr.py        # CLI smoke test + real document testing
        fixtures/                # (empty -- needs test images)
    corpus/                      # (empty -- Phase 7)
    extraction/                  # (empty -- Phase 2)
    llm/                         # (empty -- Phase 6)
    processing/                  # (empty -- Phase 3-5)
    services/                    # (empty -- Phase 8)
    tasks/                       # (empty -- Phase 8)
```

#### 4. Environment Setup (COMPLETE)
- Python 3.12 venv at `d:\Cyber Job Prep\.venv` (created with `uv`)
- All Phase 1 packages installed:

| Package | Version | Notes |
|---------|---------|-------|
| torch | 2.6.0+cu124 | CUDA enabled, RTX 4050 confirmed working |
| transformers | 5.20.2 | |
| peft | 0.21.2 | Required for LoRA adapter loading |
| pydantic | 2.14.1 | |
| opencv-python-headless | 5.0.0 | |
| accelerate | 1.15.0 | |
| numpy | 2.5.2 | |
| Pillow | 12.3.0 | |
| qwen-vl-utils | 0.0.14 | |
| aiofiles | installed | |

#### 5. Model Downloads (COMPLETE)
Both models are cached in HuggingFace's default cache directory:
- `Qwen/Qwen2-VL-2B-Instruct`: **4.43 GB** (base VLM)
- `oddadmix/Qaari-0.1-Urdu-OCR-VL-2B-Instruct`: **0.11 GB** (LoRA adapter)

#### 6. Key Bug Fixes Applied
1. **LoRA adapter loading**: Qaari is NOT a standalone model -- it's a PEFT LoRA adapter. Fixed `qaari_engine.py` to load base model first then apply adapter via `PeftModel.from_pretrained()`.
2. **Windows Unicode**: Replaced all emoji chars (which crash on cp1252 Windows console) with ASCII equivalents in `test_qaari_ocr.py`.
3. **Sandbox networking**: HuggingFace downloads require `BypassSandbox: true` in the run_command tool.

### What Has NOT Been Done Yet

**Update 2026-11-17:** Smoke test passes on GPU (4.22 GB VRAM, 8.7s/page) after fixing silent LoRA-weight loading (see AGENT_HANDOFF.md). Next: WER on real scanned Nastaliq docs.

---

## Phase Roadmap

| Phase | Name | Status | Description |
|-------|------|--------|-------------|
| 1 | Qaari OCR Validation | **IN PROGRESS** | GPU smoke test passes; real-doc WER pending |
| 2 | Text Extraction Pipeline | Not started | PDF/DOCX extractors, PaddleOCR, document classifier |
| 3 | Text Normalization & Segmentation | Not started | Unicode normalizer, clause-aware chunker |
| 4 | Entity Extraction (NER) | Not started | spaCy + urdu-bert-ner + regex extractors |
| 5 | Risk Flagging | Not started | Regex rules + mDeBERTa zero-shot |
| 6 | LLM Integration | Not started | Ollama/Groq wrappers (optional) |
| 7 | Corpus Builder & Embeddings | Not started | bge-m3 + FAISS + BM25 |
| 8 | FastAPI Integration | Not started | API endpoints, pipeline orchestrator, Celery |

---

## Hardware & Environment

- **GPU:** NVIDIA RTX 4050 Laptop, 6GB VRAM, 8GB shared, 16GB total RAM
- **OS:** Windows
- **Python:** 3.12.12 (via `uv venv` -- NOT the system Python 3.14 which is incompatible with PyTorch)
- **Venv:** `d:\Cyber Job Prep\.venv`
- **Package manager:** `uv` (user preference -- do NOT use `py -m venv`)

---

## Key Technical Decisions

1. **Sauvola binarization** (not Otsu) -- preserves Nastaliq nuqta dots
2. **Margin-based Hough deskew** (not text-line) -- avoids "correcting" Nastaliq's natural diagonal slope
3. **Arabic->Urdu Unicode normalization** -- ي→ی, ك→ک, ه→ہ (different codepoints, same visual)
4. **SQLite for MVP** -- SQLAlchemy abstraction allows easy migration to PostgreSQL later
5. **Neo4j for knowledge graph** -- entity output formatted as nodes/relationships
6. **Groq as free LLM fallback** -- when local Ollama isn't available
7. **BAAI/bge-m3 for embeddings** -- 8K context, multilingual, dense+sparse+ColBERT
