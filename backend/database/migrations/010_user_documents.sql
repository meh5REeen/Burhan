-- User documents uploaded from the mobile app, and the output of each pipeline stage.
-- The law corpus tables (acts, sections, ...) are separate and are not touched here.

CREATE TABLE IF NOT EXISTS user_documents (
    id           text PRIMARY KEY,                    -- chosen by the client (UUID-like), so a retry never creates a duplicate
    device_id    text NOT NULL DEFAULT 'anonymous',   -- anonymous installation id sent as X-Device-Id
    title        text NOT NULL,
    kind         text NOT NULL DEFAULT 'other',       -- employment | nda | tenancy | sale | service | agreement | other
    subtitle     text NOT NULL DEFAULT '',
    status       text NOT NULL DEFAULT 'queued',      -- queued | analyzing | ready | failed
    stage        text NOT NULL DEFAULT 'queued',      -- ocr | nlp | judge | explain | analysis | done
    progress     double precision NOT NULL DEFAULT 0, -- 0..1
    risk         text NOT NULL DEFAULT 'none',        -- high | medium | low | none
    page_count   integer NOT NULL DEFAULT 0,
    error        text,
    created_at   timestamptz NOT NULL DEFAULT now(),
    updated_at   timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT user_documents_status_chk CHECK (status IN ('queued', 'analyzing', 'ready', 'failed'))
);
CREATE INDEX IF NOT EXISTS user_documents_device_idx ON user_documents (device_id, created_at DESC);

CREATE TABLE IF NOT EXISTS user_document_files (
    document_id  text NOT NULL REFERENCES user_documents(id) ON DELETE CASCADE,
    position     integer NOT NULL,
    path         text NOT NULL,
    original_name text NOT NULL,
    PRIMARY KEY (document_id, position)
);

CREATE TABLE IF NOT EXISTS user_document_results (
    document_id  text NOT NULL REFERENCES user_documents(id) ON DELETE CASCADE,
    stage        text NOT NULL,                       -- ocr | nlp | judge | explain | analysis | quiz
    data         jsonb NOT NULL,
    created_at   timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (document_id, stage)
);

CREATE TABLE IF NOT EXISTS user_document_chat (
    id           bigserial PRIMARY KEY,
    document_id  text NOT NULL REFERENCES user_documents(id) ON DELETE CASCADE,
    question     text NOT NULL,
    answer       jsonb NOT NULL,
    created_at   timestamptz NOT NULL DEFAULT now()
);
