-- The text before section 1 (title block, Act number, assent date, long title, "WHEREAS ... It is hereby enacted as follows") is law text.
-- It was parsed and its footnotes/amendments were stored, but the words themselves were not. Store them on the Act, verbatim and clean.
-- Not embedded and not part of search: nothing about how sections are retrieved changes.
ALTER TABLE acts ADD COLUMN IF NOT EXISTS preamble_verbatim text;
ALTER TABLE acts ADD COLUMN IF NOT EXISTS preamble_clean text;
