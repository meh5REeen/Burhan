"""Resumable, idempotent stage runner (file-based until the database phase).

Per Act, outputs live in data/pipeline/<slug>/ :
  ingest.json  triage.json  raw_spans.json.gz  lines.json  denoised.json
  removed.json  metadata.json  classified.json  footnotes.json  stage_status.json  review.json
A stage is skipped when it is marked done for the same file hash and parser version.
"""
import gzip
import json
import re
import traceback
from datetime import datetime, timezone
from pathlib import Path

from . import config
from .denoise import denoise
from .extract import extract
from .footnotes import classify_footnotes
from .amend_stage import process_act
from .sections import parse_structure
from .ingest import ingest, sha256_file
from .ocr import ocr_flagged_pages
from .triage import triage

STAGES = ["ingest", "triage", "extract", "ocr", "denoise", "footnotes", "structure", "amendments"]


def slug_for(pdf_path: Path, datasets_dir: Path, sha: str) -> str:
    rel = pdf_path.resolve().relative_to(datasets_dir.resolve())
    cat = rel.parts[0] if len(rel.parts) > 1 else "uncategorized"
    stem = re.sub(r"[^A-Za-z0-9]+", "_", pdf_path.stem).strip("_")[:80]
    cat = re.sub(r"[^A-Za-z0-9]+", "_", cat).strip("_")
    return f"{cat}__{stem}__{sha[:8]}"


def _write_json(path: Path, obj) -> None:
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=1), encoding="utf-8")


def _read_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def run_act(pdf_path: Path, datasets_dir: Path = config.DATASETS_DIR,
            output_dir: Path = config.OUTPUT_DIR, force: bool = False) -> dict:
    """Run stages 0-3 for one PDF. Never raises; failures are recorded in stage_status."""
    pdf_path = Path(pdf_path)
    sha = sha256_file(pdf_path)
    out = output_dir / slug_for(pdf_path, datasets_dir, sha)
    out.mkdir(parents=True, exist_ok=True)
    status_path = out / "stage_status.json"

    status = {"file": pdf_path.name, "file_sha256": sha, "parser_version": config.PARSER_VERSION, "stages": {}}
    if status_path.exists() and not force:
        old = _read_json(status_path)
        if old.get("file_sha256") == sha and old.get("parser_version") == config.PARSER_VERSION:
            status = old

    rerun = force
    for stage in STAGES:
        if status["stages"].get(stage, {}).get("status") == "done" and not rerun:
            continue
        rerun = True                       # anything downstream of a re-run stage must re-run too
        try:
            _run_stage(stage, pdf_path, datasets_dir, out)
            status["stages"][stage] = {"status": "done", "finished_at": _now()}
        except Exception as e:             # noqa: BLE001 - one bad PDF must not stop the batch
            status["stages"][stage] = {"status": "failed", "finished_at": _now(),
                                       "error": f"{type(e).__name__}: {e}",
                                       "trace": traceback.format_exc(limit=4)}
            _write_json(status_path, status)
            _write_json(out / "review.json", [{"reason": f"{stage}_failed", "detail": str(e)}])
            return _summary(status, out)
    _write_json(status_path, status)
    _write_json(out / "review.json", _review_reasons(out))
    return _summary(status, out)


def _run_stage(stage: str, pdf_path: Path, datasets_dir: Path, out: Path) -> None:
    if stage == "ingest":
        _write_json(out / "ingest.json", ingest(pdf_path, datasets_dir))
    elif stage == "triage":
        _write_json(out / "triage.json", triage(pdf_path))
    elif stage == "extract":
        raw, lines = extract(pdf_path)
        with gzip.open(out / "raw_spans.json.gz", "wt", encoding="utf-8") as f:
            json.dump(raw, f, ensure_ascii=False)
        _write_json(out / "lines.json", lines)
    elif stage == "ocr":
        # only pages flagged by triage are touched; an Act with none costs nothing here
        report, new_lines = ocr_flagged_pages(pdf_path, _read_json(out / "triage.json"), _read_json(out / "lines.json"))
        _write_json(out / "ocr.json", report)
        if report["pages"]:
            _write_json(out / "lines.json", new_lines)
    elif stage == "denoise":
        with gzip.open(out / "raw_spans.json.gz", "rt", encoding="utf-8") as f:
            raw = json.load(f)
        kept, removed, meta = denoise(raw, _read_json(out / "lines.json"))
        _write_json(out / "denoised.json", kept)
        _write_json(out / "removed.json", removed)
        _write_json(out / "metadata.json", meta)
    elif stage == "footnotes":
        classified, report = classify_footnotes(_read_json(out / "denoised.json"), _read_json(out / "metadata.json")["page_heights"])
        _write_json(out / "classified.json", classified)
        _write_json(out / "footnotes.json", report)
    elif stage == "structure":
        _write_json(out / "structure.json", parse_structure(_read_json(out / "classified.json")))
    elif stage == "amendments":
        _write_json(out / "amendments.json", process_act(_read_json(out / "structure.json"),
                                                         _read_json(out / "footnotes.json"), _read_json(out / "ingest.json")))
    else:
        raise ValueError(stage)


def _review_reasons(out: Path) -> list[dict]:
    """Phase 1 only flags what it already knows; the full gate arrives in Phase 4."""
    reasons: list[dict] = []
    tri = _read_json(out / "triage.json")
    ocr = _read_json(out / "ocr.json") if (out / "ocr.json").exists() else {"pages": []}
    done = {p["page"] for p in ocr["pages"] if p["status"] == "accepted"}
    unresolved = [p for p in tri["needs_ocr_pages"] if p not in done]
    if unresolved:
        reasons.append({"reason": "scanned_or_garbled_pages", "pages": unresolved})
    meta = _read_json(out / "metadata.json")
    if meta["page_labels"]["mismatches"]:
        reasons.append({"reason": "page_label_mismatch", "detail": meta["page_labels"]["mismatches"][:5]})
    if meta["page_labels"]["total_matches_pdf"] is False:
        reasons.append({"reason": "page_total_mismatch", "detail": meta["page_labels"]["declared_totals"][:3]})
    if meta["front_matter"]["confidence"] == "low":
        reasons.append({"reason": "front_matter_uncertain", "detail": meta["front_matter"]["method"]})
    fsum = _read_json(out / "footnotes.json")["summary"]
    link_issues = {k: v for k, v in fsum.items() if k in (
        "marker_without_footnote", "footnote_without_marker", "duplicate_footnote_number",
        "possible_footnote_continuation_from_previous_page")}
    if link_issues:                       # informational now; becomes a validation-gate check in Phase 4
        reasons.append({"reason": "footnote_link_issues", "pages_affected": link_issues})
    st = _read_json(out / "structure.json")
    cc = st["contents_check"]
    if cc["missing_from_parse"]:
        reasons.append({"reason": "contents_section_not_found", "numbers": cc["missing_from_parse"][:20]})
    if cc["unexplained_extra"]:
        reasons.append({"reason": "section_not_in_contents", "numbers": cc["unexplained_extra"][:20]})
    am = _read_json(out / "amendments.json")["summary"]
    if am["unbalanced_units"]:
        reasons.append({"reason": "unbalanced_brackets", "sections": am["unbalanced_units"]})
    if am["unlinked_markers"]:
        reasons.append({"reason": "marker_without_footnote", "markers": am["unlinked_markers"]})
    if am["footnotes_without_node"]:
        reasons.append({"reason": "footnote_without_marker", "footnotes": am["footnotes_without_node"]})
    if not st["sections"]:
        reasons.append({"reason": "no_sections_found"})
    if meta["stats"]["bad_chars"]:
        reasons.append({"reason": "bad_characters", "count": meta["stats"]["bad_chars"]})
    if meta["unmatched_margin_dates"]:
        reasons.append({"reason": "unmatched_margin_dates", "detail": meta["unmatched_margin_dates"][:3]})
    return reasons


def _summary(status: dict, out: Path) -> dict:
    failed = [s for s, v in status["stages"].items() if v["status"] == "failed"]
    review = _read_json(out / "review.json") if (out / "review.json").exists() else []
    return {"file": status["file"], "dir": out.name, "ok": not failed, "failed_stage": failed[0] if failed else None,
            "review": review}
