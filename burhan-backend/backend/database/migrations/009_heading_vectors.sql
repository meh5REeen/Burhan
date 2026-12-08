-- Clause retrieval: a second, much shorter embedding per section. A heading such as "Agreement in restraint of
-- trade, void" is a topic label; a contract clause about the same subject is closer to that label than to the
-- statute's long body text. The body embeddings in section_versions / section_chunks are not touched.
-- Filled by scripts/build_heading_index.py (resumable). Rows for superseded versions are harmless: search joins
-- section_versions and keeps only is_current.
CREATE TABLE IF NOT EXISTS section_heading_vectors (
    version_id text PRIMARY KEY REFERENCES section_versions(version_id) ON DELETE CASCADE,
    embedding  vector(1024)
);
CREATE INDEX IF NOT EXISTS section_heading_vectors_embedding_idx
    ON section_heading_vectors USING hnsw (embedding vector_cosine_ops);
