-- Retrieval quality: a section's heading ("Penalty for causing disaffection") is the most informative few
-- words about it. Index it as a high-weight field next to the clean text, and keep a copy on the version row
-- (a generated column cannot read another table).
ALTER TABLE section_versions ADD COLUMN heading text;
UPDATE section_versions v SET heading = s.heading FROM sections s WHERE s.section_key = v.section_key;

DROP INDEX IF EXISTS section_versions_tsv_idx;
ALTER TABLE section_versions DROP COLUMN tsv;
ALTER TABLE section_versions ADD COLUMN tsv tsvector GENERATED ALWAYS AS (
    setweight(to_tsvector('english', coalesce(heading, '')), 'A') ||
    setweight(to_tsvector('english', coalesce(text_clean, '')), 'B')) STORED;
CREATE INDEX section_versions_tsv_idx ON section_versions USING gin (tsv);

-- Embeddings computed so far used the section text alone. The embedding input now carries the Act title and
-- heading as context, so every vector is recomputed (cheap now, costly to redo after the full run).
UPDATE section_versions SET embedding = NULL WHERE embedding IS NOT NULL;
