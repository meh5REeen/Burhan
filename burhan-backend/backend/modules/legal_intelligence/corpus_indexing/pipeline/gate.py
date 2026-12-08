"""Stage 8: validation gate. Pure function over one Act's stage outputs.

Two tiers (the plan's fix for a flooded review queue):
  BLOCKING : structure or integrity is in doubt. The Act is NOT loaded; it goes to the review queue.
  WARNING  : the Act loads, flagged, because verbatim text is intact.
Every finding has a reason_code so the parser can be fixed by the biggest code, then the queue reprocessed.

Deviation from the plan, on purpose: a footnote that no marker points to (footnote_without_marker) is a
WARNING, not blocking. Across the corpus it is almost always a typo in the source (a number skipped),
the verbatim text is intact and no amendment is lost. A marker with NO footnote stays blocking, because
the amendment it announces would be unknown.
A reviewed exception is recorded in gate_waivers.json (reason code + note), never by editing code.
"""
import json
import re
from pathlib import Path

BLOCKING = "blocking"
WARNING = "warning"
INFO = "info"

_NOISE = re.compile(
    r"\bPage\s+\d+\s+of\s+\d+\b|THE\s+PAKISTAN\s+CODE|(?:^|\s)(?:RGN\s+)?Date:\s*\d{1,2}[-./]\d{1,2}[-./]\d{4}|"
    r"(?:Last\s+)?Uploaded\s+on\s*:?\s*\d|Updated\s+(?:till|on|upto)\s*:?\s*\d", re.I)
_BAD_CHAR = re.compile("[�\x00-\x08\x0b\x0c\x0e-\x1f-]")
_UNDERSCORE = re.compile(r"(?<!_)_{2,4}(?!_)")
SHORT_CHARS = 12
LONG_CHARS = 60000
_NUM = re.compile(r"^(\d+)([A-Z]*)$")

WAIVERS_FILE = Path(__file__).resolve().parent / "gate_waivers.json"


def load_waivers(path: Path = WAIVERS_FILE) -> dict:
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def _f(code, severity, msg, **detail):
    return {"reason_code": code, "severity": severity, "message": msg, **detail}


def norm(t: str | None) -> str:
    t = re.sub(r"\s+", " ", (t or "").lower())
    return re.sub(r"[^a-z0-9 ]+", "", re.sub(r"^the\s+", "", t.strip())).strip()


# Section-level faults whose clean text is still trustworthy. A missing "]" or a stray one, or a marker whose footnote is absent from
# the source, changes only WHERE an amendment span ends (or what the footnote said); the words are all there, and the clean text only
# ever drops markers and brackets. Such a section loads WITH its clean text and a visible flag instead of being quarantined.
FLAG_CODES = {"bracket_mismatch_in_source": "a bracket is not closed (or closes with no opener) in the source",
              "marker_footnote_missing": "an amendment marker has no footnote in the source"}
MIN_FLAGGED_CHARS = 40


def flaggable(unit: dict, is_stub: bool) -> bool:
    """True when the section's clean text can still be trusted although a bracket or footnote is broken. An unclosed span whose
    footnote says 'omitted' no longer drops text (the printed words are kept: see amend_stage). Not trusted: a fragment too short to
    be a section (usually a footnote or page remnant that landed in the body)."""
    return is_stub or len(unit["clean"].strip()) >= MIN_FLAGGED_CHARS


# Codes whose damage is confined to named sections: the rest of the Act is unaffected by them.
SECTION_LOCAL = {"unbalanced_brackets", "marker_without_footnote", "section_text_empty", "page_furniture_in_section", "bad_characters"}


def quarantine_plan(blocking: list[dict]) -> dict | None:
    """If EVERY blocking finding is section-local and names its sections (and none is the preamble), return which
    sections would be quarantined and why. Otherwise None: the Act stays blocked as a whole.
    This only describes what is possible; loading quarantined Acts is an explicit opt-in (--allow-quarantine)."""
    if not blocking or any(f["reason_code"] not in SECTION_LOCAL for f in blocking):
        return None
    reasons: dict[str, list[str]] = {}
    for f in blocking:
        keys = f.get("unit_keys") or []
        if not keys or "PREAMBLE" in keys:
            return None
        for k in keys:
            reasons.setdefault(k, []).append(f["reason_code"])
    return {"units": sorted(reasons), "reasons": {k: sorted(set(v)) for k, v in reasons.items()}}


ACT_LEVEL = {"contents_section_not_found", "section_not_in_contents", "scanned_or_garbled_pages"}
# Sections whose text a known-unreadable page would have changed: they are quarantined so that stale text is never served.
# (Anti-Terrorism Act p.6 is a Gazette notice of 22 Aug 2020 amending sections 19 and 21EE.)
MANUAL_QUARANTINE = {"Criminal Laws/Anti Terrorism Act 1997.pdf": {"S19": "amended_by_unreadable_page", "S21EE": "amended_by_unreadable_page"}}


def incomplete_plan(blocking: list[dict], relative_path: str = "") -> dict | None:
    """Wider opt-in than quarantine_plan: every blocker is either section-local (and names its sections) or one of the
    Act-level completeness codes. The Act loads as 'partial_incomplete'; what is missing is recorded, never hidden."""
    if not blocking or any(f["reason_code"] not in SECTION_LOCAL | ACT_LEVEL for f in blocking):
        return None
    reasons: dict[str, list[str]] = {}
    act_level: dict[str, dict] = {}
    for f in blocking:
        if f["reason_code"] in ACT_LEVEL:
            act_level[f["reason_code"]] = {k: f[k] for k in ("numbers", "count", "pages", "ocr_reason") if k in f}
            continue
        keys = f.get("unit_keys") or []
        if not keys:
            return None
        for k in keys:
            reasons.setdefault(k, []).append(f["reason_code"])
    if "PREAMBLE" in reasons:       # the preamble is not a numbered section: its amendments are skipped and the gap is recorded
        act_level["preamble_not_processed"] = {"reasons": sorted(set(reasons["PREAMBLE"]))}
    if "scanned_or_garbled_pages" in act_level:
        for k, why in MANUAL_QUARANTINE.get(relative_path, {}).items():
            reasons.setdefault(k, []).append(why)
    return {"units": sorted(reasons), "reasons": {k: sorted(set(v)) for k, v in reasons.items()}, "act_level": act_level}


def run_gate(ingest: dict, triage: dict, meta: dict, structure: dict, fnotes: dict, amend: dict,
             xrefs: list[dict] | None = None, waivers: dict | None = None) -> dict:
    out: list[dict] = []
    secs = structure["sections"]
    cc = structure["contents_check"]

    # ---- structure vs the Act's own contents page ----
    if not secs:
        out.append(_f("no_sections_found", BLOCKING, "the parser found no sections"))
    if cc["status"] == "no_contents":
        out.append(_f("no_contents_page", WARNING, "no contents page, so the section count cannot be cross-checked"))
    if cc["missing_from_parse"]:
        out.append(_f("contents_section_not_found", BLOCKING, "sections listed in the contents were not found in the body",
                      numbers=cc["missing_from_parse"][:30], count=len(cc["missing_from_parse"])))
    if cc["unexplained_extra"]:
        out.append(_f("section_not_in_contents", BLOCKING, "sections found in the body are not listed in the contents",
                      numbers=cc["unexplained_extra"][:30], count=len(cc["unexplained_extra"])))
    if cc.get("absent_from_pdf"):
        out.append(_f("contents_section_absent_from_pdf", WARNING, "the contents page lists these sections but the PDF body does not contain them (a gap in the source, not a parser miss)",
                      numbers=cc["absent_from_pdf"][:60], count=len(cc["absent_from_pdf"])))
    if cc.get("index_gap_extra"):
        out.append(_f("section_missing_from_contents_index", WARNING, "the contents page skips a number that the body has with a proper heading",
                      numbers=cc["index_gap_extra"][:30], count=len(cc["index_gap_extra"])))
    if cc["inserted_not_in_contents"]:
        out.append(_f("inserted_section_not_in_contents", INFO, "inserted sections (e.g. 3A) are not in the contents index",
                      numbers=cc["inserted_not_in_contents"][:30]))
    if structure.get("title") and cc["status"] != "no_contents":
        body_title = next((p["text"] for p in structure["preamble"] if p["kind"] == "TITLE"), None)
        if body_title and norm(body_title) != norm(structure["title"]):
            out.append(_f("title_mismatch", WARNING, "title in the contents differs from the title in the body",
                          contents=structure["title"], body=body_title))

    # ---- strictly increasing, and gaps need an omitted stub ----
    covered = [n for s in secs for n in s["covers"]]
    ints = [int(_NUM.match(n).group(1)) for n in covered if _NUM.match(n)]
    gaps = []
    for a, b in zip(ints, ints[1:]):
        if b - a > 1:
            gaps.extend(range(a + 1, b))
    if gaps and cc["status"] == "no_contents":
        out.append(_f("numbering_gap", WARNING, "section numbers skip values with no omitted stub", numbers=gaps[:30], count=len(gaps)))
    ooo = [x["section_no"] for x in secs if x.get("out_of_order")]
    if ooo:
        out.append(_f("section_out_of_order", WARNING, "listed sections are printed out of sequence in the source (kept, in print order)", numbers=ooo[:30], count=len(ooo)))
    dup = [r for r in structure.get("rejected_candidates", []) if r.get("duplicate")]
    if dup:
        out.append(_f("duplicate_section_number", INFO, "a section number is printed twice; the second hit was not treated as a section", count=len(dup)))

    # ---- section text sanity ----
    empty, short, long_, noise, badc, unders = [], [], [], [], [], 0
    for s in secs:
        t = s["text_verbatim"]
        if not s["is_omitted_stub"]:
            if not t.strip():
                empty.append(s["section_no"])
            elif len(t.strip()) < SHORT_CHARS:
                short.append(s["section_no"])
            elif len(t) > LONG_CHARS:
                long_.append(s["section_no"])
        if _NOISE.search(t):
            noise.append(s["section_no"])
        if _BAD_CHAR.search(t) or _BAD_CHAR.search(s.get("heading") or ""):
            badc.append(s["section_no"])
        unders += len(_UNDERSCORE.findall(t))
    if empty:
        out.append(_f("section_text_empty", BLOCKING, "a section has no text", numbers=empty[:30], count=len(empty), unit_keys=[f"S{n}" for n in empty]))
    if noise:
        out.append(_f("page_furniture_in_section", BLOCKING, "watermark / page label / date stamp inside section text", numbers=noise[:30], count=len(noise), unit_keys=[f"S{n}" for n in noise]))
    if badc:
        out.append(_f("bad_characters", BLOCKING, "replacement, control or private-use characters in section text", numbers=badc[:30], count=len(badc), unit_keys=[f"S{n}" for n in badc]))
    if short:
        out.append(_f("section_very_short", WARNING, f"under {SHORT_CHARS} characters", numbers=short[:30], count=len(short)))
    if long_:
        out.append(_f("section_very_long", WARNING, f"over {LONG_CHARS} characters", numbers=long_[:30], count=len(long_)))
    if unders:
        out.append(_f("ambiguous_underscore_runs", WARNING, "short underscore runs that may be a dash artefact or a form blank", count=unders))

    # ---- extraction quality ----
    ocr_pages = (triage.get("ocr") or {}).get("pages", [])
    accepted = [p["page"] for p in ocr_pages if p["status"] == "accepted"]
    unresolved = [p for p in triage["needs_ocr_pages"] if p not in accepted]
    if unresolved:
        why = {p["page"]: p.get("reason") for p in ocr_pages if p["page"] in unresolved}
        out.append(_f("scanned_or_garbled_pages", BLOCKING, "pages could not be read reliably by OCR; they need a human transcription",
                      pages=unresolved, ocr_reason=why))
    if accepted:
        out.append(_f("ocr_pages_need_spot_check", WARNING, "these pages were read by OCR (two engines agreed, numbers matched); "
                      "a human should spot-check section numbers against the original", pages=accepted))
    if meta["front_matter"]["confidence"] == "low":
        out.append(_f("front_matter_uncertain", WARNING, "cover / contents boundary is uncertain", method=meta["front_matter"]["method"]))
    if meta["page_labels"]["mismatches"] or meta["page_labels"]["total_matches_pdf"] is False:
        out.append(_f("page_label_mismatch", WARNING, "'Page n of m' labels disagree with the PDF", detail=meta["page_labels"]["mismatches"][:3]))

    # ---- brackets, markers and footnotes ----
    am = amend["summary"]
    stub_of = {"S" + s["section_no"]: s["is_omitted_stub"] for s in secs}
    by_key = {u["key"]: u for u in amend["sections"]}
    ok_unit = {k for k, u in by_key.items() if flaggable(u, stub_of.get(k, False))} | {"PREAMBLE"}
    stubs = {k for k, v in stub_of.items() if v}            # an omitted/repealed stub holds only the omission note: there is no live law text to caveat, so it is not flagged   # the preamble keeps its words; only its amendment spans are uncertain
    bad_units = [u["key"] for u in [amend["preamble"]] + amend["sections"] if not u["brackets_ok"]]
    if bad_units:
        flag = [k for k in bad_units if k in ok_unit and k not in stubs]
        hard = [k for k in bad_units if k not in ok_unit]
        if flag:
            out.append(_f("bracket_mismatch_in_source", WARNING, FLAG_CODES["bracket_mismatch_in_source"] + "; the clean text is unaffected",
                          units=flag[:30], count=len(flag), unit_keys=flag))
        if hard:
            out.append(_f("unbalanced_brackets", BLOCKING, "a bracket is not closed (or closes with no opener)", units=hard[:30], count=len(hard), unit_keys=list(hard)))
    unlinked = [i for i in amend["issues"] if i["kind"] == "marker_without_footnote"]
    if unlinked:
        flag = [i for i in unlinked if i.get("unit") in ok_unit and i.get("unit") not in stubs]
        hard = [i for i in unlinked if i.get("unit") not in ok_unit]
        if flag:
            out.append(_f("marker_footnote_missing", WARNING, FLAG_CODES["marker_footnote_missing"] + "; the clean text is unaffected, the amendment is unknown",
                          items=[{"unit": i.get("unit"), "marker": i["marker"], "page": i["page"]} for i in flag[:20]], count=len(flag),
                          unit_keys=sorted({i["unit"] for i in flag})))
        if hard:
            out.append(_f("marker_without_footnote", BLOCKING, "an amendment marker has no footnote on its page",
                          items=[{"unit": i.get("unit"), "marker": i["marker"], "page": i["page"]} for i in hard[:20]], count=len(hard),
                          unit_keys=sorted({i.get("unit") for i in hard if i.get("unit")})))
    orphans = [i for i in amend["issues"] if i["kind"] == "footnote_without_node"]
    if orphans:
        out.append(_f("footnote_without_marker", WARNING, "a footnote has no marker pointing to it (usually a numbering slip in the source)",
                      items=[{"page": i["page"], "number": i["number"]} for i in orphans[:20]], count=len(orphans)))
    dups = [i for i in amend["issues"] if i["kind"] == "duplicate_footnote_number"]
    if dups:
        out.append(_f("duplicate_footnote_number", WARNING, "the same footnote number appears twice on a page", count=len(dups)))

    # ---- amendments and dates ----
    recs = [r for u in [amend["preamble"]] + amend["sections"] for r in u["nodes"]
            if r.get("type") in ("substituted", "inserted", "omitted", "repealed", "mixed", "renumbered")]
    no_enacted = [r["id"] for r in recs if not r.get("enacted_on")]
    if no_enacted:
        out.append(_f("amendment_without_enacted_on", WARNING, "no instrument year could be read from the footnote", count=len(no_enacted), ids=no_enacted[:10]))
    unparsed = [r["id"] for r in recs if r.get("effective_source") == "stated_unparsed"]
    if unparsed:
        out.append(_f("effective_date_unparsed", WARNING, "a date is printed but cannot be read safely (e.g. two-digit year)", count=len(unparsed)))
    out.append(_f("effective_date_not_stated", INFO, "amendments with no printed effective date (never guessed)",
                  count=sum(1 for r in recs if r.get("effective_source") == "not_stated")))

    # ---- version chains: no overlaps, no inversions ----
    inverted, uncertain = [], []
    for u in amend["sections"]:
        vs = u["versions"]
        for a, b in zip(vs, vs[1:]):
            if a["valid_to"] != b["valid_from"]:
                inverted.append(u["section_key"])
                break
            if a["valid_from"] and b["valid_from"] and b["valid_from"][:4] < a["valid_from"][:4]:
                inverted.append(u["section_key"])
                break
        if any(v["interval_uncertain"] for v in vs):
            uncertain.append(u["section_key"])
    if inverted:
        out.append(_f("version_interval_overlap", BLOCKING, "a later version starts before an earlier one (overlap)", sections=inverted[:20], count=len(inverted)))
    if uncertain:
        out.append(_f("version_interval_uncertain", INFO, "a version boundary date is unknown, so the interval is uncertain", count=len(uncertain)))

    # ---- cross-references ----
    if xrefs is not None:
        un_int = [x for x in xrefs if x["target_kind"] == "section" and not x["resolved"]]
        if un_int:
            out.append(_f("xref_unresolved_internal", WARNING, "a section reference names a section this Act does not contain",
                          count=len(un_int), items=[{"text": x["matched_text"], "missing": x.get("missing_sections")} for x in un_int[:10]]))
        sup = [x for x in xrefs if x.get("superseded_warning")]
        if sup:
            out.append(_f("xref_may_be_superseded", INFO, "referenced instrument may be superseded, verify (heuristic, not a legal conclusion)",
                          count=len(sup), items=[x["target_title"] for x in sup[:5]]))

    # ---- waivers: a recorded, reviewed exception ----
    waived_codes = set((waivers or {}).get(ingest["relative_path"], {}).get("waive", []))
    for f in out:
        if f["reason_code"] in waived_codes and f["severity"] == BLOCKING:
            f["severity"] = WARNING
            f["waived"] = True
    blocking = [f for f in out if f["severity"] == BLOCKING]
    quarantine = quarantine_plan(blocking) or incomplete_plan(blocking, ingest["relative_path"].replace("\\", "/"))
    return {"act": ingest["file"], "relative_path": ingest["relative_path"], "category": ingest["category"],
            "status": "blocked" if blocking else "passed", "quarantine": quarantine,
            "blocking": blocking, "warnings": [f for f in out if f["severity"] == WARNING],
            "info": [f for f in out if f["severity"] == INFO]}
