"""Compare human-verified golden entries with what the pipeline produced.

  python scripts/golden_check.py                 every golden file
  python scripts/golden_check.py Contract        only golden files whose name contains 'Contract'
  python scripts/golden_check.py --db            also check the text actually stored in PostgreSQL

Only entries with "verified": true are checked (the rest are counted as pending). Text is compared after collapsing
whitespace and dropping footnote markers (the ⟦n⟧ tags the pipeline adds); letters, digits, brackets and punctuation must match.
Exit code 0 = everything verified agrees, 1 = at least one mismatch. A mismatch is not automatically a parser bug: the
golden entry may have a typo. Open the PDF page named in the report and look.
"""
import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.stdout.reconfigure(encoding="utf-8")
OUT = ROOT / "data" / "pipeline"
GOLDEN = ROOT / "backend" / "modules" / "legal_intelligence" / "corpus_indexing" / "golden"


def norm(t: str | None) -> str:
    t = re.sub(r"⟦\d+⟧", "", t or "")
    return " ".join(t.replace("–", "-").replace("—", "-").split()).strip().rstrip(".-: ").lower()


def pipeline_dir(relative_path: str) -> Path | None:
    for d in OUT.iterdir():
        p = d / "ingest.json"
        if p.exists() and json.loads(p.read_text(encoding="utf-8")).get("relative_path") == relative_path:
            return d
    return None


def check_file(g: dict, conn=None) -> dict:
    res = {"file": g["file"], "checked": 0, "pending": 0, "failures": []}
    d = pipeline_dir(g["relative_path"])
    if d is None:
        res["failures"].append("no pipeline output for this Act (run run_phase1.py first)")
        return res
    st = json.loads((d / "structure.json").read_text(encoding="utf-8"))
    secs = {s["section_no"]: s for s in st["sections"]}
    if g.get("expected_section_count"):
        res["checked"] += 1
        if len(secs) != g["expected_section_count"]:
            res["failures"].append(f"section count: golden {g['expected_section_count']}, parsed {len(secs)}")
    for e in g.get("sections", []):
        if not e.get("verified"):
            res["pending"] += 1
            continue
        no, s = e["section_no"], secs.get(e["section_no"])
        res["checked"] += 1
        if s is None:
            res["failures"].append(f"section {no}: not found in the parsed Act (parsed: {sorted(secs)[:8]}...)")
            continue
        text = norm(s["text_verbatim"])
        if e.get("heading") and norm(s["heading"]) != norm(e["heading"]):
            res["failures"].append(f"section {no} heading: golden {e['heading']!r} vs parsed {s['heading']!r}")
        if e.get("page") and s["page_start"] != e["page"]:
            res["failures"].append(f"section {no} page: golden {e['page']} vs parsed {s['page_start']}")
        if e.get("starts_with") and not text.startswith(norm(e["starts_with"])):
            res["failures"].append(f"section {no} starts: golden {e['starts_with']!r} vs parsed {text[:len(e['starts_with']) + 10]!r}")
        if e.get("ends_with") and not text.endswith(norm(e["ends_with"])):
            res["failures"].append(f"section {no} ends: golden {e['ends_with']!r} vs parsed ...{text[-len(e['ends_with']) - 10:]!r}")
        if bool(e.get("is_omitted_or_repealed")) != bool(s["is_omitted_stub"]):
            res["failures"].append(f"section {no} omitted/repealed: golden {e.get('is_omitted_or_repealed')} vs parsed {s['is_omitted_stub']}")
    for m in g.get("must_contain", []):
        if not m.get("text"):
            continue
        res["checked"] += 1
        s = secs.get(m.get("section_no"))
        if s is None or norm(m["text"]) not in norm(s["text_verbatim"]):
            res["failures"].append(f"section {m.get('section_no')}: text {m['text']!r} not found in the parsed section")
    fn = json.loads((d / "footnotes.json").read_text(encoding="utf-8"))
    pages = {p["page"]: {f["number"]: f for f in p["footnotes"]} for p in fn["pages"]}
    for f in g.get("footnotes", []):
        if not f.get("verified"):
            res["pending"] += 1 if f.get("number") else 0
            continue
        res["checked"] += 1
        got = pages.get(f["page"], {}).get(f["number"])
        if got is None or not norm(got["text"]).startswith(norm(f.get("starts_with", ""))):
            res["failures"].append(f"footnote {f['number']} on page {f['page']}: golden {f.get('starts_with')!r} vs parsed {got and got['text'][:50]!r}")
    if conn is not None:
        am = json.loads((d / "amendments.json").read_text(encoding="utf-8"))
        cur = conn.cursor()
        for e in g.get("sections", []):
            if not e.get("verified"):
                continue
            cur.execute("SELECT text_verbatim, quarantined FROM section_versions v JOIN sections s USING (section_key) "
                        "WHERE v.section_key=%s AND v.is_current", (f"{am['act_id']}:S{e['section_no']}",))
            row = cur.fetchone()
            res["checked"] += 1
            if row is None:
                res["failures"].append(f"DB: section {e['section_no']} is not in the database")
            elif e.get("starts_with") and not norm(row[0]).startswith(norm(e["starts_with"])):
                res["failures"].append(f"DB: section {e['section_no']} stored text does not start with the golden text")
    return res


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("name", nargs="?", default="")
    ap.add_argument("--db", action="store_true")
    a = ap.parse_args()
    files = sorted(p for p in GOLDEN.glob("*.json") if a.name.lower() in p.name.lower()) if GOLDEN.exists() else []
    if not files:
        print("no golden files yet. Create one:  python scripts/golden_new.py --pick   then   golden_new.py \"<Act>\" --blank 5")
        return 0
    conn = None
    if a.db:
        from backend.database.postgresql import connect
        conn = connect()
    bad = checked = pending = 0
    for p in files:
        r = check_file(json.loads(p.read_text(encoding="utf-8")), conn)
        checked += r["checked"]; pending += r["pending"]; bad += len(r["failures"])
        print(f"{'FAIL' if r['failures'] else 'ok  '} {r['file']}: {r['checked']} checked, {r['pending']} pending, {len(r['failures'])} mismatches")
        for f in r["failures"]:
            print("      -", f)
    print(f"\nTOTAL: {checked} facts checked, {pending} not yet verified by a human, {bad} mismatches")
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
