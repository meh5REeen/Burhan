-- Burhan legal corpus schema (PostgreSQL + pgvector).
-- Rules baked in: verbatim and clean text are separate columns; legal time (valid_*) and
-- observation time (first_seen/last_seen) are separate columns; every date carries a precision;
-- every hash carries its hash_spec.

CREATE EXTENSION IF NOT EXISTS vector;
CREATE EXTENSION IF NOT EXISTS pg_trgm;

-- ---------------------------------------------------------------- acts
CREATE TABLE acts (
    act_id            text PRIMARY KEY,                 -- e.g. GTTA1926
    title             text NOT NULL,
    category          text NOT NULL DEFAULT 'uncategorized',   -- from the datasets/ folder name
    source            text NOT NULL,
    authority         text,
    first_seen        timestamptz NOT NULL DEFAULT now(),
    last_seen         timestamptz NOT NULL DEFAULT now(),
    current_version   integer,
    created_at        timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE act_versions (
    act_id               text NOT NULL REFERENCES acts(act_id),
    version_no           integer NOT NULL,
    file_sha256          text NOT NULL,                 -- provenance only, never used for dedupe
    content_sha256       text,                          -- dedupe key, filled once footnotes are linked
    hash_spec            text NOT NULL,
    parser_version       text NOT NULL,
    retrieved_on         date NOT NULL,
    printed_date         date,
    printed_date_meaning text NOT NULL DEFAULT 'unconfirmed',
    pdf_creation_date    date,
    current_as_of        text,                          -- year or ISO date
    current_as_of_kind   text CHECK (current_as_of_kind IN ('lower_bound','stated')),
    prev_version         integer,
    first_seen           timestamptz NOT NULL DEFAULT now(),
    last_seen            timestamptz NOT NULL DEFAULT now(),
    superseded_on        timestamptz,
    changed_sections     text[] NOT NULL DEFAULT '{}',
    pages                integer,
    relative_path        text,
    PRIMARY KEY (act_id, version_no)
);
CREATE UNIQUE INDEX act_versions_content_uq ON act_versions (act_id, content_sha256) WHERE content_sha256 IS NOT NULL;

-- ---------------------------------------------------------------- sections
CREATE TABLE sections (
    section_key     text PRIMARY KEY,                   -- e.g. GTTA1926:S2
    act_id          text NOT NULL REFERENCES acts(act_id),
    section_no      text,                               -- 2, 3A, 12-B
    heading         text,
    hierarchy_path  text[] NOT NULL DEFAULT '{}',       -- Part / Chapter path
    ordinal         integer NOT NULL,                   -- order within the Act
    is_schedule     boolean NOT NULL DEFAULT false,
    is_omitted_stub boolean NOT NULL DEFAULT false,
    amended         boolean NOT NULL DEFAULT false,
    wholly_wrapped  boolean NOT NULL DEFAULT false
);
CREATE INDEX sections_act_idx ON sections (act_id, ordinal);

CREATE TABLE section_versions (
    version_id            text PRIMARY KEY,             -- GTTA1926:S2:v2
    section_key           text NOT NULL REFERENCES sections(section_key),
    version_no            integer NOT NULL,
    text_verbatim         text,                         -- exactly as printed; what the user sees
    text_clean            text,                         -- markers/brackets removed; for search
    section_sha256        text,
    hash_spec             text NOT NULL,
    valid_from            text,                         -- legal time, half-open [valid_from, valid_to)
    valid_from_precision  text CHECK (valid_from_precision IN ('day','month','year')),
    valid_to              text,
    valid_to_precision    text CHECK (valid_to_precision IN ('day','month','year')),
    change_type           text,
    amendment_id          text,
    supersedes            text,
    superseded_by         text,
    text_known            boolean NOT NULL DEFAULT true,
    is_current            boolean NOT NULL DEFAULT false,
    embedding             vector(384),                  -- current versions only (dimension: see note below)
    tsv                   tsvector GENERATED ALWAYS AS (to_tsvector('english', coalesce(text_clean, ''))) STORED,
    first_seen            timestamptz NOT NULL DEFAULT now(),   -- observation time: separate from legal time
    last_seen             timestamptz NOT NULL DEFAULT now(),
    UNIQUE (section_key, version_no)
);
-- one current version per section
CREATE UNIQUE INDEX section_versions_current_uq ON section_versions (section_key) WHERE is_current;
CREATE INDEX section_versions_tsv_idx ON section_versions USING gin (tsv);
-- NOTE: vector dimension 384 matches small sentence-transformer models. Change it in this file
-- before any data is loaded if a different embedding model is chosen.
CREATE INDEX section_versions_embedding_idx ON section_versions
    USING hnsw (embedding vector_cosine_ops) WHERE is_current;

-- ---------------------------------------------------------------- footnotes and amendments
CREATE TABLE footnotes (
    footnote_id   bigserial PRIMARY KEY,
    act_id        text NOT NULL REFERENCES acts(act_id),
    page          integer NOT NULL,
    number        integer NOT NULL,                     -- restarts every page
    text_verbatim text NOT NULL,
    text_clean    text,
    style         text,
    overflow_from_previous_page boolean NOT NULL DEFAULT false,
    content_sha256 text
);
CREATE INDEX footnotes_act_idx ON footnotes (act_id, page, number);

CREATE TABLE amendments (
    amendment_id     text PRIMARY KEY,                  -- GTTA1926:m2
    act_id           text NOT NULL REFERENCES acts(act_id),
    footnote_id      bigint REFERENCES footnotes(footnote_id),
    marker           integer NOT NULL,
    depth            integer NOT NULL DEFAULT 0,
    parent_marker    integer,
    span_start       integer,
    span_end         integer,
    applies_to       text,                              -- section / sub-section path
    scope            text,                              -- whole_section | span | point
    type             text,                              -- substituted | omitted | inserted | ...
    authority        text,
    enacted_on       text,
    enacted_precision text CHECK (enacted_precision IN ('day','month','year')),
    effective_from   text,                              -- never guessed: null when not printed
    effective_precision text CHECK (effective_precision IN ('day','month','year')),
    effective_source text NOT NULL DEFAULT 'not_stated',
    retrospective    boolean
);
CREATE INDEX amendments_act_idx ON amendments (act_id);

-- ---------------------------------------------------------------- derived / enrichment
CREATE TABLE xrefs (
    xref_id       bigserial PRIMARY KEY,
    section_key   text NOT NULL REFERENCES sections(section_key),
    matched_text  text NOT NULL,                        -- exact text, auditable against the source
    span_start    integer,
    span_end      integer,
    target_kind   text NOT NULL,                        -- section | this_act | schedule | external_act
    target_key    text,
    method        text NOT NULL CHECK (method IN ('exact_internal','exact_title_year','unresolved')),
    resolved      boolean NOT NULL DEFAULT false,
    superseded_warning boolean NOT NULL DEFAULT false
);
CREATE INDEX xrefs_section_idx ON xrefs (section_key);

CREATE TABLE definitions (
    definition_id bigserial PRIMARY KEY,
    section_key   text NOT NULL REFERENCES sections(section_key),
    term          text NOT NULL,
    text_verbatim text NOT NULL
);
CREATE INDEX definitions_term_idx ON definitions (lower(term));

CREATE TABLE situations (                               -- LLM output, optional, never replaces law text
    section_key    text NOT NULL REFERENCES sections(section_key),
    section_sha256 text NOT NULL,
    prompt_version text NOT NULL,
    lines          text[] NOT NULL,
    created_at     timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (section_key, section_sha256, prompt_version)
);

CREATE TABLE act_summaries (
    act_id         text NOT NULL REFERENCES acts(act_id),
    content_sha256 text NOT NULL,
    prompt_version text NOT NULL,
    summary        text NOT NULL,
    created_at     timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (act_id, content_sha256, prompt_version)
);

-- ---------------------------------------------------------------- operations
CREATE TABLE ingest_log (
    log_id         bigserial PRIMARY KEY,
    act_id         text,
    file           text NOT NULL,
    file_sha256    text NOT NULL,
    content_sha256 text,
    action         text NOT NULL,                       -- loaded | skipped_same | cosmetic_redownload | new_version | reparsed | failed
    parser_version text NOT NULL,
    at             timestamptz NOT NULL DEFAULT now(),
    detail         jsonb
);

CREATE TABLE stage_status (
    file_sha256    text NOT NULL,
    parser_version text NOT NULL,
    stage          text NOT NULL,
    status         text NOT NULL CHECK (status IN ('pending','done','failed')),
    finished_at    timestamptz,
    error          text,
    PRIMARY KEY (file_sha256, parser_version, stage)
);

CREATE TABLE review_queue (
    review_id    bigserial PRIMARY KEY,
    act_id       text,
    file         text NOT NULL,
    severity     text NOT NULL CHECK (severity IN ('blocking','warning')),
    reason_code  text NOT NULL,
    page         integer,
    snippet      text,
    detail       jsonb,
    status       text NOT NULL DEFAULT 'open' CHECK (status IN ('open','resolved','wont_fix')),
    created_at   timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX review_queue_reason_idx ON review_queue (reason_code, status);
