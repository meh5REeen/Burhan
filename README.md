# BURHAN (برہان)

**AI-powered bilingual legal document analysis for Pakistani contracts**

BURHAN is a final-year project that aims to make legal documents more accessible to people in Pakistan. It combines optical character recognition (OCR), natural language processing (NLP), hybrid information retrieval and evidence-grounded large language model (LLM) analysis to identify potentially risky contractual clauses and explain them in English and Urdu.

Through a Flutter mobile application, users can scan or upload documents, review clause-level findings and cited legislation, ask questions through text or voice, and assess their understanding through interactive quizzes.



## Problem Statement and Objectives

Legal documents often contain complex terminology, cross-references and provisions that are difficult for non-specialists to interpret. BURHAN addresses this problem through a bilingual document analysis pipeline grounded in an indexed corpus of Pakistani legislation.

The project objectives are to:

- Extract text from English and Urdu legal documents and identify clauses and relevant entities.
- Retrieve relevant statutory provisions using semantic and keyword-based search.
- Identify potentially harmful or conflicting clauses through evidence-grounded analysis and programmatic citation verification.
- Present accessible explanations, citations and interactive document comprehension features.

## Key Features

- **Bilingual document processing:** Supports scanned pages, photographs, PDFs and DOCX files, including Urdu Nastaliq text.
- **Clause segmentation and entity extraction:** Identifies contractual clauses, parties, roles, dates, amounts and other relevant entities.
- **Legal information retrieval:** Searches 365 Pakistani Acts containing approximately 11,970 sections.
- **Evidence-grounded clause analysis:** Verifies statutory quotations against retrieved source text and derives verdicts through deterministic rules.
- **Risk assessment and explanation:** Highlights potential risks and presents plain-language explanations with citations.
- **Document interaction:** Provides text and voice-based questions, spoken answers and multiple-choice quizzes.
- **Document management:** Supports authentication, document history, folders and resumable analysis.

## System Architecture

```mermaid
flowchart TD
    A[Flutter Mobile Application] --> B[FastAPI Backend]
    B --> C[Document Intelligence / OCR]
    C --> D[Clause Segmentation]
    D --> E[Named Entity Recognition]
    E --> F[Hybrid Legal Retrieval]
    F <--> G[(PostgreSQL + pgvector)]
    F --> H[LLM Clause Analysis]
    H --> I[Statutory Quote Verification and Verdict Rules]
    I --> J[Harm Check and Risk Assessment]
    J --> K[Plain-language Explanation]
    K --> L[Analysis Results]
    L --> A
    B <--> G
    B --> M[Document Q&A and Quiz]
    M --> A
```

Intermediate pipeline results are persisted in PostgreSQL, allowing interrupted processing to resume without repeating completed stages.

## Technology Stack

| Component | Technology |
| --- | --- |
| Mobile application | Flutter, Provider |
| Backend | Python 3.11, FastAPI |
| Database | PostgreSQL 16, pgvector |
| Document intelligence | Tesseract, fine-tuned Urdu OCR model |
| Natural language processing | XLM-RoBERTa, CRF, rule-based extraction |
| Information retrieval | PostgreSQL full-text search, BGE-M3 embeddings, reciprocal rank fusion |
| LLM inference | Groq or Ollama (local/remote) |
| Development and testing | Docker Compose, Git LFS, PyTorch, Pytest |

## Methodology

| Stage | Approach |
| --- | --- |
| Document processing | Uses a PDF text layer when available; otherwise applies OCR, including a fine-tuned Urdu Tesseract model. |
| Clause segmentation | Combines an XLM-RoBERTa line tagger, layout features and structural rules without modifying extracted text. |
| Named entity recognition | Uses XLM-RoBERTa with a CRF head and pattern-based extraction for structured entities. |
| Legal corpus preparation | Parses statutory PDFs into structured sections, resolves cross-references, validates source text and generates embeddings. |
| Hybrid retrieval | Combines full-text and vector search through weighted reciprocal rank fusion, supplemented by a clause-topic map. |
| Clause analysis | An LLM evaluates each clause against retrieved provisions. Code verifies quotations and derives the verdict: `conflicts`, `compliant`, `needs_review` or `outside_corpus`. |
| Risk and explanation | Combines verified findings, rule-based risk classification and a harm check to produce clause-level explanations. |

Verbatim statutory text is preserved separately from cleaned text used for indexing. A missing or unsupported finding is not treated as evidence of compliance. Verified quotations establish correspondence with the retrieved text, not the correctness of a legal interpretation.

## Legal Corpus and Evaluation Data

The legal corpus contains 365 Pakistani Acts and approximately 11,970 sections. Source PDFs are processed into searchable statutory provisions with source validation flags and amendment information. All searchable sections have embeddings; 200 sections are flagged for source defects.

Evaluation includes team-authored retrieval and clause test sets, generated segmentation datasets, S-CUAD, WikiANN-ur, InLegalNER and hand-transcribed OCR test pages. Source law PDFs and generated evaluation data are not committed to the repository. See the [NLP documentation](docs/nlp/README.md) for model and data cards.

## Experimental Results

| Component | Metric | Reported result |
| --- | --- | --- |
| Legal retrieval (31 questions) | MRR / Recall@3 | 0.898 / 0.97 (vector / auto) |
| Section-number lookup | Recall@1 | 0.17 → 0.83 on the corresponding CSV group |
| Clause-to-statute retrieval | Correct section retrieved on holdout | 50% → 65% after adding the topic map |
| Clause segmentation | F1 | 0.845–0.958 on generated clean sets; 0.301 on S-CUAD |
| Named entity recognition | Micro F1 | 0.868 (WikiANN-ur); 0.849 (InLegalNER) |
| English OCR | Character error rate (CER) | 0.1% on an English scan |
| Urdu OCR | Character error rate (CER) | 0.2–5.7% on a small test set; 2.2% on one blind page |

These are component-level engineering measurements, not independently validated legal accuracy results. No evaluation set has been lawyer-reviewed, and the production clause judge has not undergone end-to-end evaluation. Some NLP training data is synthetic or machine-translated, with reported train/test overlap. See [detailed evaluation results](docs/nlp/RESULTS.md) for methodology and caveats.

## Repository Structure

```text
backend/
├── main.py                  # FastAPI application
├── api/                     # Authentication and document endpoints
├── services/                # Pipeline, persistence, Q&A and risk analysis
├── database/                # Database migrations and schema
└── modules/
    ├── document_intelligence/ # OCR and document extraction
    ├── nlp/                   # Clause segmentation and entity recognition
    └── legal_intelligence/    # Corpus, retrieval and clause analysis
mobile-app/                  # Flutter client
scripts/                     # Corpus processing and evaluation utilities
tests/                       # API and integration tests
docs/                        # Technical documentation
datasets/                   # Source law PDFs (not committed)
```

## Getting Started

**Prerequisites:** Python 3.11, Docker Desktop with WSL 2, Git LFS and Flutter SDK (for the mobile client). Approximately 15 GB of free disk space is required; a GPU is optional.

The commands below use Windows PowerShell from the repository root. Clone the repository before proceeding.

### 1. Start the backend

```powershell
git lfs pull
Copy-Item .env.example .env
# Edit .env before starting the service.
docker compose up -d --build
Invoke-RestMethod http://localhost:8000/health
```

Review the database and model settings in `.env`. For an initial local run without external AI processing, set:

```dotenv
LLM_PROVIDER=none
ALLOW_EXTERNAL_LLM=0
```

This disables LLM-dependent functionality and uses fallbacks. A configured local Ollama model can be used for full local LLM processing. The supplied `.env.example` enables Groq and external processing; review and override these settings before uploading sensitive documents.

The backend runs at `http://localhost:8000`. The [interactive API documentation](http://localhost:8000/docs) provides the endpoint reference. The health response should report `"database": true`.

### 2. Initialize the legal corpus

The source PDFs must be available in `datasets/` before corpus initialization. Without the corpus, statutory retrieval will not return matching legislation. Run the following from the repository root to initialize the corpus:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install torch --index-url https://download.pytorch.org/whl/cpu
pip install -r requirements-dev.txt
python scripts/migrate.py
python scripts/run_phase1.py --all
python scripts/run_phase4.py --load --embed
python scripts/build_heading_index.py
docker compose restart api
```

Corpus ingestion and embedding generation are resumable. See [SETUP.md](SETUP.md) for additional setup guidance.

### 3. Run the mobile application

```powershell
cd mobile-app
# Generate Android/iOS platform files if they are not already present.
flutter create --platforms=android,ios --project-name burhan .
flutter pub get
flutter run --dart-define=BURHAN_API_URL=http://10.0.2.2:8000
```

The URL above is for the Android emulator. On a physical device, use the backend host's LAN IP address. See the [mobile application documentation](mobile-app/README.md) for platform setup and permissions.

## Testing

With the Python development dependencies installed and the required services and models available, run the following from the repository root:

```powershell
python -m pytest tests -q
python -m pytest backend/modules/legal_intelligence/tests
python -m pytest backend/modules/nlp/tests
```

Database-dependent tests can be skipped when Docker is unavailable. Verify service status and skipped-test counts before interpreting results. End-to-end pipeline tests require the models and a sample document.

## Privacy and Limitations

Document OCR, segmentation, entity recognition and embeddings run locally by default. Remote LLM providers receive document content and retrieved legal text when explicitly enabled. API keys and `.env` files must not be committed.

The prototype has the following limitations:

- The corpus covers selected current Acts, not all Pakistani legislation, rules, notifications or historical versions. Province, jurisdiction and contract-date filtering are not implemented.
- Retrieval may miss relevant statutes when contractual wording differs from statutory language. Urdu retrieval is weaker than English, particularly for Roman Urdu.
- Clauses are evaluated individually without resolving contract-defined terms or internal cross-references.
- The production clause judge has not been evaluated end to end on lawyer-reviewed contracts; real-world legal accuracy remains unknown.
- Source PDFs contain missing or incorrectly structured sections, and model/data licensing requires review before commercial use.

## Future Work

- Develop a lawyer-reviewed benchmark of real English and Urdu Pakistani contracts.
- Improve statute retrieval through query rewriting, reranking and stronger Urdu retrieval.
- Evaluate the complete pipeline on independent test data and address training/test overlap.
- Extend statutory coverage and introduce jurisdiction-aware and date-aware analysis.
- Incorporate cross-clause reasoning and contract-defined terms.

## Documentation

| Resource | Description |
| --- | --- |
| [Setup guide](SETUP.md) | Installation, configuration and troubleshooting |
| [Mobile application](mobile-app/README.md) | Flutter architecture and platform setup |
| [NLP documentation](docs/nlp/README.md) | Model cards, datasets and evaluation |
| [Database schema](backend/database/ERD.md) | Entity-relationship diagram |
| [OCR evaluation](backend/modules/document_intelligence/DEMO.md) | OCR engines, benchmarks and demonstration |

## Licensing

A project-wide license is not specified in the supplied documentation. Third-party models and datasets remain subject to their respective licensing terms; some training components have non-commercial restrictions. Commercial use requires a licensing review.
