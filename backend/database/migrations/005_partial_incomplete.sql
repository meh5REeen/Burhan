-- Opt-in Act-level completeness exception: an Act whose parsed sections disagree with its own contents page
-- (a section listed but not found, or found but not listed) or that has an unreadable scanned page can be loaded,
-- but it is marked 'partial_incomplete' and the exact gaps are recorded in load_notes so nobody mistakes it for complete.
ALTER TABLE acts DROP CONSTRAINT IF EXISTS acts_load_status_check;
ALTER TABLE acts ADD CONSTRAINT acts_load_status_check CHECK (load_status IN ('complete', 'partial_quarantine', 'partial_incomplete'));
ALTER TABLE acts ADD COLUMN IF NOT EXISTS load_notes jsonb;
