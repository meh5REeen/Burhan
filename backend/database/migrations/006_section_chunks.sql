-- Structure-aware chunks for sections too long for a single embedding (> ~500 tokens).
-- A long section keeps its row, its verbatim text and its keyword index exactly as before. It simply stops having ONE
-- (truncated) vector: section_versions.chunked = true and embedding = NULL; its vectors live here, one per chunk.
-- Search turns a chunk hit back into the WHOLE section (best chunk wins), so users always see the full verbatim section.
ALTER TABLE section_versions ADD COLUMN IF NOT EXISTS chunked boolean NOT NULL DEFAULT false;

CREATE TABLE IF NOT EXISTS section_chunks (
    chunk_id     text PRIMARY KEY,                                          -- <version_id>:c<n>, e.g. ZAKAT_AND_USHR_ORDINANCE_1980:S2:v10:c3
    version_id   text NOT NULL REFERENCES section_versions(version_id) ON DELETE CASCADE,
    section_key  text NOT NULL,
    chunk_no     integer NOT NULL,
    lead_in      text,                                                      -- context line shown to the model only (e.g. the line above (a), (b), (c))
    body         text NOT NULL,                                             -- the chunk's own slice of the clean text; bodies in order = the whole section
    method       text NOT NULL CHECK (method IN ('structure', 'window')),   -- cut at sub-clauses, or by sentences/words
    tokens       integer,
    embedding    vector(1024),
    UNIQUE (version_id, chunk_no)
);
CREATE INDEX IF NOT EXISTS section_chunks_section_idx ON section_chunks (section_key);
CREATE INDEX IF NOT EXISTS section_chunks_embedding_idx ON section_chunks USING hnsw (embedding vector_cosine_ops);
