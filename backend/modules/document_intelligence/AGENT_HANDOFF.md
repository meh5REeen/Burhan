# AI Agent Handoff -- Document Intelligence Module

> **PURPOSE:** This file contains everything an AI agent needs to continue development of the Document Intelligence module from where the previous agent left off.

---

## LOCATION CHANGE (2026-11-17)

The module now lives in the team repo: `D:\burhan\burhan-backend\backend\modules\document_intelligence`
on branch `feature/document-intelligence-ocr`. The old folder `D:\Cyber Job Prep\` is no longer the
working copy, **but its venv (`D:\Cyber Job Prep\.venv`) is still used** to run the code (torch+CUDA
already installed there). Always run commands from the repo root `D:\burhan\burhan-backend`.

## STATUS (2026-11-18): WORKING OCR MODULE + DEMO

See **DEMO.md** for how to run and present it. Entry point: `service.extract_document(path)`.

What was built (all tested on GPU against real SMEDA templates in `D:\burhan\smeda_contracts`):
- `services/ocr_pipeline.py`: PDF/image/DOCX -> per-page text. PDF pages use the PyMuPDF text layer
  when it is real text; junk layers (SMEDA Urdu PDFs use legacy InPage-style fonts, so the text layer
  is control characters) and scans are rendered at 200 DPI and OCR'd.
- `ocr/layout.py`: projection-profile line segmentation; splits columns at wide gaps (`row` index rejoins them).
- `ocr/text_extractor.py`: text-layer quality check + dependency-free DOCX reader.
- `ocr/qaari_engine.py`: `ocr_images()` batched line OCR (width-sorted, token budget by width),
  `detect_urdu_script()` (base model, "Latin or Arabic?"). LoRA is **kept unmerged** so English lines
  run with `disable_adapter()`: the Urdu LoRA "keeps writing" past the end of English lines.
- `router.py` (FastAPI, mountable), `demo_server.py` + `static/index.html` (upload UI), `demo.py` (CLI).
- `tests/benchmark_ocr.py` + `tests/fixtures/ground_truth.json`: CER/WER benchmark.

Benchmark (tests/benchmark_ocr.py): Urdu Nastaliq CER 26.7%; English scanned page CER 18.4% / WER 22.8%.

Findings worth knowing:
- Full-page OCR on Qaari is unusable (repetition loops, 228 s/page); line-level is fast and better.
- Custom OCR prompt + repetition_penalty 1.05 beat Qaari's training prompt on real pages (CER 29.6 vs 35.8).
- 300 DPI and upscaling small lines did not improve CER.
- Qwen2-VL emits box coordinates `(x,y),(x,y)` for logos -> stripped.
- Windows "paging file too small" on model load = other apps (Chrome) using RAM; needs ~4.5 GB free.

Next ideas: more ground-truth pages; fine-tune on Pakistani legal docs or try Qwen2.5-VL-7B (4-bit);
mixed lines routed as Latin lose their Urdu part; table/stamp handling.

## STATUS (2026-11-17)

- **Smoke test PASSES on GPU (RTX 4050):** load 25.4s, VRAM 4.22 GB allocated / 6.0 GB (1.77 GB
  headroom), inference **8.7s** for the synthetic page. Urdu + English both extracted.
- CPU fallback also works (~13s load, ~120s inference).
- If torch reports "No CUDA GPUs are available": the RTX 4050 is probably switched off (MSI Eco /
  iGPU-only mode, Device Manager shows `CM_PROB_PHANTOM`). Turn the dGPU back on.
- **Next:** run on real scanned Pakistani Nastaliq documents (`--image` / `--dir`) to measure WER.
- Fixed bugs found during the first real run:
  1. **Qaari LoRA weights were silently NOT loaded.** The adapter uses transformers-4.x Qwen2-VL key
     names (`model.layers.*`, `visual.blocks.*`); transformers 5.x uses
     `model.language_model.layers.*` / `model.visual.blocks.*`. All 648 LoRA tensors were reported as
     "missing adapter keys" and the base model ran un-fine-tuned. `qaari_engine.py` now remaps the keys
     (`_load_adapter_weights_remapped`) and raises if any LoRA weight is still missing.
  2. `get_device_properties(0).total_mem` -> `total_memory` (config.py, model_manager.py, test).
  3. `device_map="auto"` replaced by an explicit `cuda:0` / `cpu` map; "auto" was offloading to disk and
     the process died with no traceback.
- Known test weakness: the synthetic image renders Urdu with Pillow **without shaping** (no libraqm), so
  letters come out disconnected and in reverse order. Qaari faithfully reads that reversed text. Real
  scanned Nastaliq documents are needed for meaningful WER numbers.

## HOW TO RUN THE SMOKE TEST

### Step-by-Step Instructions

```bash
# Run from the repo root, using the existing venv (system Python 3.14 is incompatible with PyTorch)
cd D:\burhan\burhan-backend
$env:PYTHONIOENCODING="utf-8"
$env:HF_HUB_DISABLE_XET="1"
& "D:\Cyber Job Prep\.venv\Scripts\python.exe" -m backend.modules.document_intelligence.tests.test_qaari_ocr --smoke-test
```

### What the Smoke Test Does
1. Loads the Qwen2-VL-2B base model (~4.4GB, already cached)
2. Applies the Qaari LoRA adapter (~0.11GB, already cached)
3. Creates a synthetic image with Urdu+English text
4. Runs OCR inference on it
5. Reports: extracted text, confidence, VRAM usage, processing time

### Expected Output (if successful)
```
TEST 1: Model Loading
  [PASS] Model loaded successfully in XXs
  [PASS] VRAM usage: ~3.5-4.5 GB / 6.0 GB

TEST 2: Smoke Test (Synthetic Image)
  Language detected: mixed
  Confidence: 0.XX
  [PASS] OCR produced output (XXX chars)
```

### If It Fails

| Error | Cause | Fix |
|-------|-------|-----|
| `[Errno 11001] getaddrinfo failed` | No network in sandbox | Run with `BypassSandbox: true` |
| `CUDA out of memory` | 6GB VRAM too tight | Try `torch_dtype="float16"` instead of `bfloat16`, or reduce `max_new_tokens` to 1024 |
| `RuntimeError: Failed to load Qaari model` | Model loading issue | Check the traceback -- could be corrupt cache. Delete `~/.cache/huggingface/hub/models--Qwen--Qwen2-VL-2B-Instruct` and re-download |
| `xet` download hangs | HF xet downloader issue on Windows | Set `$env:HF_HUB_DISABLE_XET="1"` before running |

### After Smoke Test Passes

Ask the user to provide **real Pakistani document images** (scanned Urdu contracts, stamp papers, etc.) and run:
```bash
.venv\Scripts\python.exe -m backend.modules.document_intelligence.tests.test_qaari_ocr --image path/to/doc.png
# or for a directory of images:
.venv\Scripts\python.exe -m backend.modules.document_intelligence.tests.test_qaari_ocr --dir path/to/test_docs/
```

**Phase 1 acceptance criteria:**
- Model loads within 6GB VRAM
- Produces readable Urdu text from scanned Nastaliq documents
- Processing time < 30s per page
- Mixed English+Urdu documents handled correctly

---

## PROJECT STRUCTURE

```
d:\Cyber Job Prep\
    .venv\                              # Python 3.12 virtual environment (uv-managed)
    backend\
        __init__.py
        modules\
            __init__.py
            document_intelligence\
                __init__.py
                config.py               # Settings: model IDs, hardware detection, paths
                requirements-phase1.txt # Phase 1 pip dependencies

                ocr\
                    __init__.py         # Package exports
                    base.py             # Abstract BaseOCREngine, OCRResult, DocumentPage
                    preprocessor.py     # ImagePreprocessor: Sauvola, deskew, CLAHE, denoise
                    qaari_engine.py     # QaariOCREngine: LoRA adapter on Qwen2-VL-2B

                models\
                    __init__.py
                    model_manager.py    # LRU model cache, GPU memory tracking

                utils\
                    __init__.py
                    urdu_utils.py       # Unicode normalization, CNIC/date/money regex extraction

                tests\
                    __init__.py
                    test_qaari_ocr.py   # CLI test: --smoke-test, --image, --dir, --no-preprocess
                    fixtures\           # Empty -- needs test images

                # Empty packages (future phases):
                corpus\                 # Phase 7: Embeddings + FAISS
                extraction\             # Phase 2: PDF/DOCX text extraction
                llm\                    # Phase 6: Ollama/Groq wrappers
                processing\             # Phase 3-5: Normalization, NER, risk flagging
                services\               # Phase 8: FastAPI service layer
                tasks\                  # Phase 8: Celery async tasks
```

---

## ENVIRONMENT DETAILS

### Critical: Use the venv, NOT system Python

```
System Python: C:\Python314\python.exe          # Python 3.14 -- INCOMPATIBLE with PyTorch
Venv Python:   d:\Cyber Job Prep\.venv\Scripts\python.exe  # Python 3.12 -- USE THIS
```

**Always prefix commands with:** `.venv\Scripts\python.exe`

### Installed Packages (Phase 1)

| Package | Version |
|---------|---------|
| torch | 2.6.0+cu124 |
| transformers | 5.20.2 |
| peft | 0.21.2 |
| pydantic | 2.14.1 |
| pydantic-settings | 2.16.1 |
| opencv-python-headless | 5.0.0 |
| accelerate | 1.15.0 |
| numpy | 2.5.2 |
| Pillow | 12.3.0 |
| qwen-vl-utils | 0.0.14 |
| aiofiles | 25.1.0 |

### Package Manager
User uses `uv` (not pip directly). To install packages:
```bash
uv pip install --python .venv\Scripts\python.exe <package-name>
```

### HuggingFace Model Cache
Models are cached in the default HF directory (`~/.cache/huggingface/hub/`):
- `Qwen/Qwen2-VL-2B-Instruct`: 4.43 GB (base VLM)
- `oddadmix/Qaari-0.1-Urdu-OCR-VL-2B-Instruct`: 0.11 GB (LoRA adapter)

### Hardware
- **GPU:** NVIDIA RTX 4050 Laptop GPU, 6GB VRAM, 8GB shared GPU memory
- **RAM:** 16GB total system memory
- **OS:** Windows
- User has previously run quantized 12B parameter models

---

## KEY ARCHITECTURAL KNOWLEDGE

### Qaari Model is a LoRA Adapter (NOT a standalone model)
The HuggingFace repo `oddadmix/Qaari-0.1-Urdu-OCR-VL-2B-Instruct` contains:
- `adapter_config.json` + `adapter_model.safetensors` (NOT `model.safetensors`)
- Base model: `unsloth/qwen2-vl-2b-instruct-unsloth-bnb-4bit`
- We load the standard `Qwen/Qwen2-VL-2B-Instruct` in bfloat16 (avoids bitsandbytes Windows issues)
- Then apply the LoRA adapter using `peft.PeftModel.from_pretrained()`

### Nastaliq-Specific Preprocessing
- **Sauvola binarization** (NOT Otsu) -- Global Otsu destroys nuqta dots (ب vs پ vs ت vs ٹ)
- **Margin-based deskew** (NOT text-line) -- Nastaliq has natural 30-45 degree diagonal slope
- **Pakistani stamp papers** have 4-6.3 inch ornate headers that must be cropped before OCR

### Unicode Normalization is ESSENTIAL
OCR engines output different Unicode variants for visually identical Urdu characters:
- Arabic Yeh `ي` (U+064A) must become Urdu Yeh `ی` (U+06CC)
- Arabic Kaf `ك` (U+0643) must become Urdu Kaf `ک` (U+06A9)
- Arabic Heh `ه` (U+0647) must become Urdu Heh `ہ` (U+06C1)
Without this, NER and text matching fail silently.

### Risk Flagging Rules (Pakistani Law)
**RED flags (void/illegal):**
- Section 27 Contract Act 1872: Restraint of trade
- Section 28: Bar on legal recourse
- Standing Order 12(3): Termination without reason
- Section 15 Punjab Rent Act: Self-help eviction
- Section 201: Post-death Power of Attorney

**YELLOW flags (exploitative):**
- 489-F PPC: Security cheque exploitation trap
- Section 74: Excessive penalties
- Asymmetric termination clauses
- Training bonds, unilateral rent increase

### Technology Stack Decisions

| Component | Tool | Why |
|-----------|------|-----|
| Urdu OCR | Qaari 0.1 (LoRA on Qwen2-VL-2B) | WER 0.048 on Nastaliq (best available free) |
| English OCR | PaddleOCR | Apache 2.0, layout detection built-in |
| Zero-shot classification | mDeBERTa-v3-base-xnli | NOT BART-MNLI (English-only, garbage on Urdu) |
| Urdu NER | mirfan899/urdu-bert-ner | Fine-tuned mBERT for Urdu |
| Embeddings | BAAI/bge-m3 | 8K tokens, multilingual, dense+sparse+ColBERT |
| Local LLM | Ollama + Qwen 2.5 7B | Best free Urdu comprehension |
| LLM fallback | Groq free tier | llama-3.3-70b-versatile, 30 RPM |
| Backend | FastAPI | User requirement |
| DB | SQLite (MVP) -> PostgreSQL | SQLAlchemy for painless migration |
| Graph | Neo4j | Entity relationships, lawyer review export |
| Async tasks | Celery + Redis | Document processing pipeline |

---

## FULL PHASE PLAN

### Phase 1: Qaari OCR Validation (CURRENT -- almost done)
- [x] Project scaffolding & directory structure
- [x] Install core dependencies
- [x] Build Qaari OCR engine wrapper (with LoRA fix)
- [x] Build image preprocessing pipeline
- [x] Create test script
- [x] Download models
- [x] Run the smoke test (passes on GPU, 2026-11-17)
- [x] Validate: Model loads on RTX 4050 (4.22 GB VRAM)
- [ ] Validate: WER on clean printed Nastaliq (needs real docs from user)
- [x] Validate: Processing speed per page (8.7s on synthetic page; confirm on real scans)
- [ ] Validate: Mixed English+Urdu extraction

### Phase 2: Complete Text Extraction Pipeline
- Document classifier (language + format detection)
- PyMuPDF digital PDF extractor
- python-docx DOCX extractor
- PaddleOCR English engine
- Stamp paper header detection
- Integration tests
- **New deps:** `pymupdf`, `python-docx`, `paddleocr`, `paddlepaddle`

### Phase 3: Text Normalization & Segmentation
- Unicode normalizer (use `urdu_utils.py` as foundation)
- Structural section parser (EN + UR headings)
- Clause-aware hierarchical chunker
- Parent-child chunk builder (for RAG context)
- Language detector per segment

### Phase 4: Entity Extraction (NER)
- spaCy English NER
- urdu-bert-ner Urdu NER
- Regex extractors (CNIC, dates, amounts, property IDs) -- partially done in `urdu_utils.py`
- Entity deduplication & resolution
- Neo4j-compatible output format (nodes + relationships)
- **New deps:** `spacy`, `en_core_web_sm`

### Phase 5: Risk Flagging
- Layer 1: Bilingual regex/keyword rules (Pakistani law constants)
- Layer 2: mDeBERTa zero-shot classification
- Risk severity scoring (RED/YELLOW/GREEN)
- **New deps:** none (transformers already installed)

### Phase 6: LLM Integration (Optional)
- Ollama client wrapper
- Groq client wrapper
- Prompt templates for contract analysis
- Auto-detection & graceful degradation
- **New deps:** `ollama`, `groq`

### Phase 7: Corpus Builder & Embeddings
- bge-m3 embedding service
- FAISS index management
- BM25 index
- Hybrid search validation
- **New deps:** `faiss-cpu` or `faiss-gpu`, `rank-bm25`, `FlagEmbedding`

### Phase 8: FastAPI Integration
- API endpoints (`router.py`)
- Pydantic request/response schemas
- Pipeline orchestrator (chains phases 1-7)
- Job manager (SQLite/SQLAlchemy)
- Celery tasks for async processing
- Docker containerization
- **New deps:** `fastapi`, `uvicorn`, `celery`, `redis`, `sqlalchemy`, `aiosqlite`

---

## EXISTING REFERENCE DOCUMENTS

1. **Full Implementation Plan (881 lines):**
   `C:\Users\Abdul\.gemini\antigravity\brain\f6db72ed-ba1c-4878-9f38-3d8902582bda\implementation_plan.md`
   Contains: problem statement, architecture diagrams, model benchmarks, Pakistani law analysis, scam patterns, preprocessing algorithms, all technology choices with rationale

2. **Task Tracker (outdated -- needs update after smoke test):**
   `C:\Users\Abdul\.gemini\antigravity\brain\f6db72ed-ba1c-4878-9f38-3d8902582bda\task.md`

3. **Project Status:**
   `d:\Cyber Job Prep\backend\modules\document_intelligence\PROJECT_STATUS.md`

---

## USER PREFERENCES & CONSTRAINTS

1. **Free only** -- no paid APIs, no paid services
2. **FastAPI** for backend framework
3. **uv** for package management (not pip, not conda)
4. **Sequential development** -- test each phase before moving to the next
5. **SQLite for MVP** -- migrate to PostgreSQL later
6. **Neo4j for knowledge graph** -- entities must be Neo4j-compatible
7. **Groq as free LLM fallback** -- `ollama` models from Groq free tier
8. **Local filesystem for storage** -- no S3/cloud for MVP
9. Pakistani documents use **Nastaliq** script (NOT Naskh)
10. User has basic ML knowledge (has run 12B quantized models before)

---

## WINDOWS-SPECIFIC GOTCHAS

1. **Never use emoji in print()** -- Windows cp1252 console crashes on Unicode emoji. Use `[PASS]`, `[FAIL]`, `[WARN]` instead.
2. **Set `$env:PYTHONIOENCODING="utf-8"`** before running scripts that output Urdu text.
3. **Set `$env:HF_HUB_DISABLE_XET="1"`** -- the xet downloader hangs on Windows. Standard HTTP works fine.
4. **PowerShell path parsing** -- `.venv\Scripts\pip.exe` gets parsed as a PowerShell module. Use `.venv\Scripts\python.exe -m pip` instead.
5. **Sandbox networking** -- HuggingFace model downloads and Groq API calls need `BypassSandbox: true`.
6. **bitsandbytes** -- has poor Windows support. We avoid it by loading models in bfloat16 instead of 4-bit quantization.
