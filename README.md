# Burhan Backend

Legal-intelligence backend for Pakistani law: PDFs in `datasets/` are ingested, cleaned, validated, loaded into PostgreSQL + pgvector, embedded with `BAAI/bge-m3` (1024-d), and searched (keyword + vector hybrid). A clause judge checks contract clauses against the indexed laws.

Commands below are for **PowerShell on Windows**, run from the repo root. (`python` = the project venv.)

## 1. Prerequisites

- Python 3.11+ 
- Docker Desktop (for PostgreSQL + pgvector)
- The law PDFs under `datasets/`

## 2. Setup

```powershell
# create + activate the virtual environment
python -m venv .venv
.\.venv\Scripts\Activate.ps1

# install CPU-only torch first (avoids the CUDA download), then the rest
pip install torch --index-url https://download.pytorch.org/whl/cpu
pip install -r requirements-dev.txt

# environment file
Copy-Item .env.example .env
```

Edit `.env` as needed:

| Variable | Meaning |
|---|---|
| `POSTGRES_USER / PASSWORD / DB / HOST / PORT` | DB connection (host port **5433**) |
| `LLM_PROVIDER` | clause judge provider: `fake`, `groq`, `ollama_remote`, `ollama_local` |
| `LLM_MODEL` | model name served by the provider |
| `ALLOW_EXTERNAL_LLM` | set `1` to allow Groq / remote Ollama |
| `GROQ_API_KEY` | needed for `LLM_PROVIDER=groq` |
| `OLLAMA_REMOTE_URL`, `OLLAMA_REMOTE_TOKEN` | needed for `LLM_PROVIDER=ollama_remote` |

## 3. Database

```powershell
docker compose up -d postgres        # start PostgreSQL + pgvector
docker compose ps                    # check it is healthy
python scripts/migrate.py            # apply pending migrations
python scripts/migrate.py --status   # list applied / pending
docker compose stop postgres         # stop (data kept in the burhan_pgdata volume)
docker compose down -v               # stop AND wipe all data
```

## 4. Ingestion pipeline

```powershell
python scripts/inventory.py                 # inventory of PDFs + pilot set (data/inventory.csv, pilot_set.txt)

# Phases 0-3: ingest, triage, extract, denoise
python scripts/run_phase1.py --pilot        # pilot set (default)
python scripts/run_phase1.py --all          # every PDF under datasets/
python scripts/run_phase1.py --file "datasets/Electricity Act, 1910.pdf"

# Phase 4: cross-references -> validation gate -> reports
python scripts/run_phase4.py                # link xrefs, run gate, write reports
python scripts/run_phase4.py --load         # also load PASSED Acts into PostgreSQL
python scripts/run_phase4.py --load --embed # ...and embed sections with BAAI/bge-m3 (CPU, resumable)
```

Typical first full run:

```powershell
docker compose up -d postgres
python scripts/migrate.py
python scripts/run_phase1.py --all
python scripts/run_phase4.py --load --embed
python scripts/build_heading_index.py       # heading vectors (needs migration 009)
```

### Maintenance / repair

```powershell
python scripts/refresh_clean.py --dry       # sections whose clean text would change
python scripts/refresh_clean.py             # update text_clean, drop stale vectors/chunks
python scripts/refresh_clean.py --embed     # ...and re-embed straight away

python scripts/repair_quarantine.py --dry   # what quarantined sections would be released
python scripts/repair_quarantine.py         # re-process + re-gate (needs migration 007)
python scripts/repair_quarantine.py --embed # ...then embed what became searchable

python scripts/flagged_report.py                 # searchable-but-flagged sections -> data/flagged_sections.csv
python scripts/flagged_report.py --act CONTRACT  # only Acts whose id contains this text

python scripts/build_heading_index.py [--limit N]   # embed section headings (resumable)
```

Run offline once the model is cached:

```powershell
$env:HF_HUB_OFFLINE=1; $env:TRANSFORMERS_OFFLINE=1; $env:TQDM_DISABLE=1
```

### Optional LLM enrichment (safe by default: estimates only)

```powershell
python scripts/run_enrichment.py                                # dry run: sections, tokens, cost
python scripts/run_enrichment.py --usd-in 0.05 --usd-out 0.08   # with your prices (USD per million tokens)
python scripts/run_enrichment.py --show-prompt                  # print one real prompt, send nothing
python scripts/run_enrichment.py --run --base-url https://api.groq.com/openai/v1 --model <model> --key-env GROQ_API_KEY --act "Dowry" --limit 20
```

## 5. Search

```powershell
python scripts/search.py "can a minor enter into a contract"          # auto mode
python scripts/search.py "dowry" --mode fts                           # keyword
python scripts/search.py "punishment for theft" --mode hybrid --limit 5
python scripts/search.py "bail" --category "Criminal Laws"
python scripts/search.py --status                                     # what is loaded / incomplete
python scripts/search.py --section "<act_id>:S5"                      # one section, verbatim
```

## 6. Test UI (Streamlit, read-only, local)

```powershell
python scripts/start_ui.py                  # preloads model, serves http://localhost:8501
python scripts/start_ui.py --port 8600      # another port
python scripts/start_ui.py --no-browser     # don't open a browser tab
```

## 7. Clause judge

```powershell
python scripts/check_clause.py --text "The Employee shall work 60 hours per week." --type employment
python scripts/check_clause.py --text "..." --type employment --show-prompt
python scripts/check_clause.py --file clause.txt --type employment --provider fake --json
```

Use `--provider fake` for offline testing; set `LLM_PROVIDER` / keys in `.env` for real providers.

## 8. Evaluation

```powershell
python scripts/eval_retrieval.py                       # fts, vector, hybrid
python scripts/eval_retrieval.py --modes fts           # keyword only, no model needed
python scripts/eval_retrieval.py --questions my.json   # custom questions

python scripts/eval_clauses.py                         # score clause judge on data/clause_eval.json
python scripts/eval_clause_retrieval.py --split tune
python scripts/tune_clause_threshold.py
python scripts/fusion_ceiling.py

python scripts/golden_check.py                         # golden entries vs pipeline output
python scripts/golden_check.py Contract                # only files matching 'Contract'
python scripts/golden_check.py --db                    # also check text stored in PostgreSQL
```

## 9. Tests

```powershell
python -m pytest                                        # everything
python -m pytest backend/modules/legal_intelligence/tests   # legal-intelligence unit tests
python -m pytest tests                                  # api / integration / evals
python -m pytest -k clause -q                           # clause-related tests only
```

## 10. Project layout

```
backend/        application code (api, config, database/migrations, modules, workers)
scripts/        CLI tools for ingestion, search, UI, evaluation
datasets/       source law PDFs
data/           generated outputs and eval sets
tests/          api, integration, evals, fixtures
docs/, plans/   documentation and plans
```

## 11. Run the API (integrated system)

The FastAPI service in `backend/main.py` runs the whole pipeline for the mobile app:
OCR -> clause segmentation -> NER -> law-grounded clause checks -> explanation, plus Q&A and quiz.

```powershell
docker compose up -d --build        # PostgreSQL + API on http://localhost:8000
Invoke-RestMethod http://localhost:8000/health
```

Interactive documentation: http://localhost:8000/docs

| Endpoint | Purpose |
|---|---|
| `POST /api/v1/documents` | Upload pages (multipart `files`) and start the analysis |
| `GET /api/v1/documents` | This device's documents |
| `GET /api/v1/documents/{id}/status` | Progress (the app polls this) |
| `GET /api/v1/documents/{id}/analysis` | Clauses, risks, findings (ready documents) |
| `GET /api/v1/documents/{id}/pages`, `/pages/{n}` | Page-by-page text |
| `POST /api/v1/documents/{id}/ask` | Question about the document, with citations |
| `GET /api/v1/documents/{id}/quiz` | Multiple-choice questions |
| `PATCH /api/v1/documents/{id}`, `DELETE ...`, `POST .../retry` | Rename, delete, retry a failed analysis |
| `POST /api/v1/documents/extract` | OCR only (debugging) |

Documents are scoped to the `X-Device-Id` header sent by the app.

Pipeline and stage outputs are stored per document in `user_document_results`, so a retry resumes from the failed stage.
Setup for a laptop: see `SETUP.md`. The Flutter client lives in `mobile-app/`.
