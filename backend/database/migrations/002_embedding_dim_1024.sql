-- Embedding model: BAAI/bge-m3 (dense vectors are 1024-dimensional).
-- Safe only while section_versions.embedding is still empty; the ALTER fails loudly otherwise.
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM section_versions WHERE embedding IS NOT NULL) THEN
        RAISE EXCEPTION 'embeddings already loaded; re-embed instead of altering the dimension';
    END IF;
END $$;

DROP INDEX IF EXISTS section_versions_embedding_idx;
ALTER TABLE section_versions ALTER COLUMN embedding TYPE vector(1024);
CREATE INDEX section_versions_embedding_idx ON section_versions
    USING hnsw (embedding vector_cosine_ops) WHERE is_current;
