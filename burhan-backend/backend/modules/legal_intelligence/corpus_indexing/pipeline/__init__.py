"""Legal corpus ingestion pipeline (Phase 1: stages 0 to 3).

Stage 0 ingest -> 1 triage -> 2 extract -> 3 denoise.
Outputs are written as files under data/pipeline/<act>/ (git-ignored).
"""
