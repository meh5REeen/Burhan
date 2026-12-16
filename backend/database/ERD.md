# BURHAN database schema (PostgreSQL 16 + pgvector)

Built from migrations `001`–`012` in `backend/database/migrations/`. Render the diagrams with any Mermaid viewer
(VS Code "Markdown Preview Mermaid Support", GitHub, mermaid.live).

The database has three groups of tables:

1. **Law corpus**: Acts, sections, versions, vectors (loaded by the ingestion pipeline).
2. **Ingestion bookkeeping**: logs, stage status, review queue (no foreign keys to the rest).
3. **Users and their contracts**: accounts, sessions, uploaded documents and their analysis results.

There is **no foreign key between the user tables and the law tables**. A clause finding stores the law
section it cites (`section_key`, `version_id`) inside JSON in `user_document_results.data`.

## 1. Law corpus

```mermaid
erDiagram
    acts ||--o{ act_versions : "has versions"
    acts ||--o{ sections : contains
    acts ||--o{ footnotes : has
    acts ||--o{ amendments : has
    acts ||--o{ act_summaries : "LLM summary"
    sections ||--o{ section_versions : "version history"
    sections ||--o{ xrefs : "cross-references"
    sections ||--o{ definitions : defines
    sections ||--o{ situations : "LLM situations"
    section_versions ||--o{ section_chunks : "split into"
    section_versions ||--o| section_heading_vectors : "heading vector"
    footnotes ||--o{ amendments : "source of"

    acts {
        text act_id PK
        text title
        text category
        text source
        text authority
        int current_version
        text load_status "complete | partial_quarantine | partial_incomplete"
        jsonb load_notes
        text preamble_verbatim
        text preamble_clean
        timestamptz first_seen
        timestamptz last_seen
        timestamptz created_at
    }
    act_versions {
        text act_id PK,FK
        int version_no PK
        text file_sha256
        text content_sha256
        text hash_spec
        text parser_version
        date retrieved_on
        date printed_date
        text printed_date_meaning
        date pdf_creation_date
        text current_as_of
        text current_as_of_kind "lower_bound | stated"
        int prev_version
        timestamptz superseded_on
        text_array changed_sections
        int pages
        text relative_path
    }
    sections {
        text section_key PK "e.g. GTTA1926:S2"
        text act_id FK
        text section_no
        text heading
        text_array hierarchy_path
        int ordinal
        bool is_schedule
        bool is_omitted_stub
        bool amended
        bool wholly_wrapped
        bool quarantined
        text quarantine_reason
        text text_flag
    }
    section_versions {
        text version_id PK "e.g. GTTA1926:S2:v2"
        text section_key FK
        int version_no
        text text_verbatim "exactly as printed"
        text text_clean "for search"
        text section_sha256
        text valid_from
        text valid_to
        text change_type
        text amendment_id
        text supersedes
        text superseded_by
        bool text_known
        bool is_current
        bool chunked
        vector_1024 embedding
        tsvector tsv "generated, full text search"
    }
    section_chunks {
        text chunk_id PK
        text version_id FK
        text section_key
        int chunk_no
        text lead_in
        text body
        text method "structure | window"
        int tokens
        vector_1024 embedding
    }
    section_heading_vectors {
        text version_id PK,FK
        vector_1024 embedding
    }
    footnotes {
        bigserial footnote_id PK
        text act_id FK
        int page
        int number
        text text_verbatim
        text text_clean
        text style
        bool overflow_from_previous_page
        text content_sha256
    }
    amendments {
        text amendment_id PK
        text act_id FK
        bigint footnote_id FK
        int marker
        int depth
        int parent_marker
        int span_start
        int span_end
        text applies_to
        text scope
        text type
        text authority
        text enacted_on
        text effective_from
        text effective_source
        bool retrospective
    }
    xrefs {
        bigserial xref_id PK
        text section_key FK
        text matched_text
        int span_start
        int span_end
        text target_kind
        text target_key
        text method "exact_internal | exact_title_year | unresolved"
        bool resolved
        bool superseded_warning
    }
    definitions {
        bigserial definition_id PK
        text section_key FK
        text term
        text text_verbatim
    }
    situations {
        text section_key PK,FK
        text section_sha256 PK
        text prompt_version PK
        text_array lines
        timestamptz created_at
    }
    act_summaries {
        text act_id PK,FK
        text content_sha256 PK
        text prompt_version PK
        text summary
        timestamptz created_at
    }
```

Notes:
- `act_versions` is keyed by `(act_id, version_no)`, and `acts.current_version` points at the live one. It is a plain
  number, not a declared foreign key.
- `section_versions.embedding` is only filled for current versions. Retrieval searches `section_chunks.embedding`
  (long sections), `section_heading_vectors.embedding` (headings) and `section_versions.tsv` (keywords),
  combined in `compliance/retrieval.py`.
- Vector indexes are HNSW with cosine distance. Extensions: `vector`, `pg_trgm`.
- `act_versions.prev_version`, `section_versions.supersedes` and `superseded_by` are plain values, not foreign keys.

## 2. Ingestion bookkeeping (standalone tables)

```mermaid
erDiagram
    ingest_log {
        bigserial log_id PK
        text act_id
        text file
        text file_sha256
        text content_sha256
        text action "loaded | skipped_same | cosmetic_redownload | new_version | reparsed | failed"
        text parser_version
        timestamptz at
        jsonb detail
    }
    stage_status {
        text file_sha256 PK
        text parser_version PK
        text stage PK
        text status "pending | done | failed"
        timestamptz finished_at
        text error
    }
    review_queue {
        bigserial review_id PK
        text act_id
        text file
        text severity "blocking | warning"
        text reason_code
        int page
        text snippet
        jsonb detail
        text status "open | resolved | wont_fix"
        timestamptz created_at
    }
```

## 3. Users and their contracts

```mermaid
erDiagram
    users ||--o{ user_sessions : "logs in with"
    users ||--o{ user_documents : owns
    user_documents ||--o{ user_document_files : "uploaded files"
    user_documents ||--o{ user_document_results : "stage outputs"
    user_documents ||--o{ user_document_chat : "Ask history"

    users {
        text id PK
        text name
        text email "unique, case-insensitive"
        text password_hash "scrypt, never the password"
        timestamptz created_at
        timestamptz last_login_at
    }
    user_sessions {
        text token_hash PK "hash of the bearer token"
        text user_id FK
        text device_id
        timestamptz created_at
        timestamptz last_used_at
    }
    user_documents {
        text id PK "chosen by the client, so retries do not duplicate"
        text user_id FK
        text device_id "anonymous id from before accounts existed"
        text title
        text kind "employment | nda | tenancy | sale | service | agreement | other"
        text subtitle
        text status "queued | analyzing | ready | failed"
        text stage "ocr | nlp | judge | explain | analysis | done"
        double progress "0..1"
        text risk "high | medium | low | none"
        int page_count
        text error
        timestamptz created_at
        timestamptz updated_at
    }
    user_document_files {
        text document_id PK,FK
        int position PK
        text path "file under data/user_documents/ID"
        text original_name
    }
    user_document_results {
        text document_id PK,FK
        text stage PK "ocr | nlp | judge | explain | analysis | quiz"
        jsonb data
        timestamptz created_at
    }
    user_document_chat {
        bigserial id PK
        text document_id FK
        text question
        jsonb answer
        timestamptz created_at
    }
```

Deleting a user cascades to their sessions and documents. Deleting a document cascades to its files rows, results
and chat. The uploaded files on disk are not removed by the database cascade.
