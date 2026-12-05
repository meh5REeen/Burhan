-- Opt-in section-level quarantine: an Act whose ONLY blockers are local to specific sections can be loaded
-- with those sections flagged. Quarantined sections keep their verbatim text but have no clean text,
-- amendments, cross-references or embedding, so they never reach search results.
ALTER TABLE acts     ADD COLUMN load_status text NOT NULL DEFAULT 'complete'
    CHECK (load_status IN ('complete', 'partial_quarantine'));
ALTER TABLE sections ADD COLUMN quarantined boolean NOT NULL DEFAULT false;
ALTER TABLE sections ADD COLUMN quarantine_reason text;
CREATE INDEX sections_quarantined_idx ON sections (act_id) WHERE quarantined;
