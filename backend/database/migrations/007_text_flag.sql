-- A section can be loaded WITH clean text although the source has a broken bracket or a missing footnote (see gate.FLAG_CODES).
-- text_flag says so, so the caveat travels with the section instead of the section being hidden.
ALTER TABLE sections ADD COLUMN IF NOT EXISTS text_flag text;
CREATE INDEX IF NOT EXISTS sections_text_flag_idx ON sections (act_id) WHERE text_flag IS NOT NULL;
