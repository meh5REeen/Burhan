-- Table statistics for the law corpus. They had never been gathered, so PostgreSQL planned every law search as if the
-- tables were empty. Only the planner's numbers change, no data. Checked on the stored documents: the law search
-- returns exactly the same sections for every clause with these statistics in place.
ANALYZE acts;
ANALYZE sections;
ANALYZE section_versions;
ANALYZE section_chunks;
ANALYZE section_heading_vectors;
