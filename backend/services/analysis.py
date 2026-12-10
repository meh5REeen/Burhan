"""Pure functions that turn stage outputs into the analysis JSON the mobile app reads.

No database, no models: everything here can be unit-tested with plain dictionaries.

Risk rules (fixed, documented in INTEGRATION_PLAN.md section 3.4):
  judge overall "conflicts" + at least one verified quote  -> high
  judge overall "conflicts" without a verified quote        -> medium (the verifier downgrades these anyway)
  judge overall "needs_review" with retrieved law           -> medium
  judge overall "needs_review" with nothing retrieved        -> none
  judge overall "compliant"                                  -> low
  skipped / no judgement                                     -> none
A document's risk is the highest risk of its clauses.
"""
import re
from typing import Optional

# "safe" = checked and nothing in it can hurt the signer (shown as "No risk"); "none" = not checked (too short, no model).
RISK_ORDER = {"high": 4, "medium": 3, "low": 2, "safe": 1, "none": 0}
MIN_CLAUSE_CHARS = 40          # shorter fragments (signature lines, page numbers) are not judged
_LINE_ID = re.compile(r"^p(\d+)_l\d+$")
_KIND_LABELS = {
    "employment": "Employment letter", "nda": "NDA agreement", "tenancy": "Rental agreement",
    "sale": "Sale agreement", "service": "Service agreement", "agreement": "Agreement", "other": "Document",
}


def clause_risk(overall: Optional[str], findings: list[dict], candidates: list) -> str:
    if overall == "conflicts":
        return "high" if any(f.get("quote_verified") for f in findings) else "medium"
    if overall == "compliant":
        return "low"
    if overall == "needs_review":
        return "medium" if candidates else "none"
    return "none"


def apply_harm(judged: list[dict], harm: dict) -> list[dict]:
    """The judge entries with the harm check applied. A clause the law check left unsettled becomes medium if the
    check found it harmful and "safe" if not. A failed check keeps the earlier risk."""
    out = []
    for j in judged:
        h = (harm or {}).get(j["clause_id"])
        if h is None or h.get("harmful") is None:
            out.append(j)
            continue
        out.append({**j, "risk": "medium" if h["harmful"] else "safe", "harm": h})
    return out


def max_risk(risks) -> str:
    best = "none"
    for r in risks:
        if RISK_ORDER.get(r, 0) > RISK_ORDER[best]:
            best = r
    return best


def page_of(line_ids: list[str]) -> int:
    for lid in line_ids or []:
        m = _LINE_ID.match(lid)
        if m:
            return int(m.group(1))
    return 1


# "4.2. The Employer shall ..." -> the title starts at "The"; otherwise the first "sentence" is just "4.2."
_NUM_PREFIX = re.compile(r"^\s*(?:(?:clause|section|article)\s+)?\d+(?:\.\d+){0,3}[.):]?\s+", re.I)


def _first_sentence(text: str, limit: int = 110) -> str:
    text = " ".join((text or "").split())
    cut = re.split(r"(?<=[.;:])\s", text, maxsplit=1)[0]
    return cut if len(cut) <= limit else cut[: limit - 1].rstrip() + "…"


def subtitle_for(kind: str, parties: list[str]) -> str:
    label = _KIND_LABELS.get(kind, "Document")
    return f"{label} · {parties[0]}" if parties else label


def party_names(summary: dict) -> list[str]:
    names = []
    for p in summary.get("parties") or []:
        if isinstance(p, dict):
            members = p.get("members") or []
            for m in members:
                name = m.get("name") if isinstance(m, dict) else m
                if name and name not in names:
                    names.append(str(name))
            if not members and p.get("name"):
                names.append(str(p["name"]))
        elif p and str(p) not in names:
            names.append(str(p))
    return names


def build_analysis(*, title: str, kind: str, page_count: int, nlp: dict, judged: list[dict],
                   explained: dict[str, dict]) -> dict:
    """nlp: output of the NLP extract stage. judged: one entry per clause from the judge stage (see judge_entry).
    explained: clause_id -> {meaning, questions, urdu} from the explain stage (may be empty)."""
    by_id = {j["clause_id"]: j for j in judged}
    entities = nlp.get("entities") or []
    summary = nlp.get("summary") or {}
    clauses_out, findings_out, pages = [], [], {}
    seg_confs = []

    for index, c in enumerate(nlp.get("clauses") or [], start=1):
        cid = c["clause_id"]
        j = by_id.get(cid, {"risk": "none", "findings": [], "overall": None, "candidates": []})
        ex = explained.get(cid, {})
        number = c.get("number") or str(index)
        ref = number if c.get("number") else cid
        heading = c.get("heading")
        verified = [f for f in j["findings"] if f.get("quote_verified")]
        money = next((e["text"] for e in entities if e.get("clause_id") == cid and e.get("type") == "MONEY"), None)
        risk = j["risk"]
        harm = j.get("harm") or {}
        meaning = (ex.get("meaning") or (j["findings"][0]["explanation"] if j["findings"] and risk != "safe" else None)
                   or harm.get("reason") or None)
        clause = {
            "number": number,
            "ref": ref,
            "title": heading or _first_sentence(_NUM_PREFIX.sub("", c["text"] or "", count=1), 48),
            "summary": _first_sentence(ex.get("meaning") or c["text"]),
            "risk": risk,
            "original": c["text"],
            "page": page_of(c.get("line_ids") or []),
            "atStake": money,
            "atStakeNote": None,
            "meaning": meaning,
            "questions": list(ex.get("questions") or []),
            "source": (verified or j["findings"] or [{}])[0].get("section_key") if j["findings"] else None,
            "sourceVerified": bool(verified),
            "urdu": ex.get("urdu"),
        }
        clauses_out.append(clause)
        seg_confs.append(float(c.get("seg_conf") or 0))
        pages.setdefault(str(clause["page"]), []).append({
            "number": clause["number"], "heading": f"{number}. {heading}" if heading else None,
            "text": c["text"], "simple": clause["meaning"] or clause["summary"], "risk": risk,
        })
        if harm.get("harmful") is True:
            # Medium because the clause itself can hurt the signer; the law check had nothing definite to say.
            reason = harm.get("reason") or "This clause puts a duty, cost or limit on you."
            findings_out.append({"title": _first_sentence(reason, 80), "detail": reason, "ref": ref,
                                 "risk": "medium", "missing": False})
        elif risk in ("high", "medium"):
            for f in j["findings"]:
                if f["verdict"] in ("conflicts", "needs_review"):
                    findings_out.append({
                        "title": _first_sentence(f["explanation"], 80),
                        "detail": f["explanation"],
                        "ref": ref,
                        "risk": "high" if (f["verdict"] == "conflicts" and f.get("quote_verified")) else "medium",
                        "missing": False,
                    })

    blank = summary.get("blank_fields") or []
    for b in blank:
        findings_out.append({"title": f"Blank field: {b.get('field')}", "detail": "This field is left blank in the document.",
                             "ref": None, "risk": "medium", "missing": True})
    missing = [f for f in findings_out if f["missing"]]
    overall = max_risk(c["risk"] for c in clauses_out)
    parties = party_names(summary)
    high = sum(1 for c in clauses_out if c["risk"] == "high")
    med = sum(1 for c in clauses_out if c["risk"] == "medium")
    headline = (f"{len(clauses_out)} clauses checked against the indexed Pakistani laws: "
                f"{high} high-risk and {med} medium-risk.") if clauses_out else "No clauses could be read."
    return {
        "title": title,
        "kind": kind,
        "subtitle": subtitle_for(kind, parties),
        "summary": headline,
        "missingTitle": missing[0]["title"] if missing else "Nothing obvious is missing",
        "missingNote": missing[0]["detail"] if missing else "",
        "confidence": round(sum(seg_confs) / len(seg_confs), 2) if seg_confs else 0.0,
        "risk": overall,
        "pageCount": page_count,
        "clauses": clauses_out,
        "findings": findings_out,
        "pages": pages,
    }


def judge_entry(clause_id: str, result: dict) -> dict:
    """Flatten one judge ClauseResult (asdict form) into what the analysis and the explain step need."""
    findings = [{
        "quote": f.get("quote"), "section_key": f.get("section_key"), "verdict": f.get("verdict"),
        "explanation": f.get("explanation") or "", "quote_verified": bool(f.get("quote_verified")),
    } for f in result.get("findings", [])]
    candidates = list(result.get("candidates_shown") or [])
    overall = result.get("overall")
    return {
        "clause_id": clause_id, "overall": overall, "status_message": result.get("status_message", ""),
        "findings": findings, "candidates": candidates,
        "risk": clause_risk(overall, findings, candidates),
    }


def skipped_entry(clause_id: str, reason: str) -> dict:
    return {"clause_id": clause_id, "overall": None, "status_message": reason, "findings": [],
            "candidates": [], "risk": "none"}
