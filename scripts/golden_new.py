"""Create a golden file: the facts about an Act that A HUMAN has checked against the PDF.

  python scripts/golden_new.py --pick                               suggest a mixed set of Acts worth checking
  python scripts/golden_new.py "Contract Act, 1872" --blank 5       5 empty entries: YOU type what the PDF says (recommended)
  python scripts/golden_new.py "Contract Act, 1872" --blank 5 --sections 1,11,25
  python scripts/golden_new.py "Contract Act, 1872" --prefill 8     entries pre-filled from the parser, verified=false

Why --blank is the better way: if the parser's answer is already filled in, it is easy to glance at the PDF and tick it.
Typing the heading and the first words yourself, from the PDF, is what makes a mismatch visible.

The file is written to  backend/modules/legal_intelligence/corpus_indexing/golden/<act>.json . An entry only counts once you
set "verified": true. Then `python scripts/golden_check.py` compares every verified entry with what the pipeline produced.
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


def find_dir(name: str) -> Path | None:
    key = re.sub(r"[^a-z0-9]+", "", name.lower())
    hits = [d for d in OUT.iterdir() if d.is_dir() and key in re.sub(r"[^a-z0-9]+", "", d.name.lower())]
    return hits[0] if len(hits) == 1 else (print(f"{len(hits)} matches for {name!r}: {[h.name for h in hits[:5]]}") or None)


def rj(p: Path):
    return json.loads(p.read_text(encoding="utf-8"))


def pick() -> None:
    """A mixed review set: every category once, plus the hard cases (incomplete, quarantined, amendment-heavy, schedules)."""
    from backend.database.postgresql import connect
    cur = connect().cursor()
    cur.execute("""SELECT a.title, a.category, a.load_status, count(s.*) AS secs, count(*) FILTER (WHERE s.amended) AS amended,
                          count(*) FILTER (WHERE s.is_schedule) AS sched, count(*) FILTER (WHERE s.quarantined) AS quar
                   FROM acts a JOIN sections s USING (act_id) GROUP BY 1,2,3 ORDER BY 2, secs""")
    rows = cur.fetchall()
    chosen: dict[str, tuple] = {}
    for r in rows:                                        # smallest Act per category: quick to check end to end
        if r[3] >= 8:
            chosen.setdefault(r[1], r)
    for label, key in (("partial_incomplete", lambda r: r[2] == "partial_incomplete" and 10 <= r[3] <= 60),
                       ("has quarantined sections", lambda r: r[6] > 0 and r[3] <= 80),
                       ("amendment-heavy", lambda r: r[4] >= 25 and r[3] <= 90),
                       ("has schedules", lambda r: r[5] >= 2 and r[3] <= 80)):
        r = next((x for x in rows if key(x) and x[0] not in {c[0] for c in chosen.values()}), None)
        if r:
            chosen[f"* {label}"] = r
    print(f"{'why chosen':28} {'Act':58} secs amended quar")
    for why, r in chosen.items():
        print(f"{why[:28]:28} {r[0][:58]:58} {r[3]:4} {r[4]:7} {r[6]:4}")
    print("\nThen:  python scripts/golden_new.py \"<Act title>\" --blank 5")


def sections_of(d: Path) -> list[dict]:
    return rj(d / "structure.json")["sections"]


def entries(d: Path, n: int, wanted: list[str] | None, blank: bool) -> list[dict]:
    secs = sections_of(d)
    if wanted:
        pool = [s for s in secs if s["section_no"] in wanted]
    else:                                               # spread evenly: first, last and the middle, not just the opening ones
        step = max(len(secs) // max(n, 1), 1)
        pool = secs[::step][:n]
    out = []
    for s in pool:
        e = {"section_no": s["section_no"], "verified": False,
             "heading": "" if blank else s["heading"], "page": None if blank else s["page_start"],
             "starts_with": "" if blank else " ".join(re.sub(r"⟦\d+⟧", "", s["text_verbatim"]).split())[:80],
             "ends_with": "" if blank else " ".join(re.sub(r"⟦\d+⟧", "", s["text_verbatim"]).split())[-60:],
             "is_omitted_or_repealed": False if blank else bool(s["is_omitted_stub"]), "note": ""}
        out.append(e)
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("act", nargs="?")
    ap.add_argument("--pick", action="store_true")
    ap.add_argument("--blank", type=int, metavar="N")
    ap.add_argument("--prefill", type=int, metavar="N")
    ap.add_argument("--sections", help="comma-separated section numbers to include")
    a = ap.parse_args()
    if a.pick:
        pick()
        return 0
    if not a.act or not (a.blank or a.prefill):
        ap.error("give an Act name and --blank N or --prefill N (or use --pick)")
    d = find_dir(a.act)
    if d is None:
        return 1
    ing = rj(d / "ingest.json")
    n = a.blank or a.prefill
    wanted = [x.strip() for x in a.sections.split(",")] if a.sections else None
    GOLDEN.mkdir(parents=True, exist_ok=True)
    dest = GOLDEN / (re.sub(r"[^A-Za-z0-9]+", "_", Path(ing["file"]).stem).strip("_") + ".json")
    if dest.exists():
        print(f"{dest.name} already exists; refusing to overwrite your work. Edit it, or delete it first.")
        return 1
    doc = {"file": ing["file"], "relative_path": ing["relative_path"], "pages": ing["pages"],
           "how_to": "Open the PDF. For each entry type what the PDF shows (page = the PDF page number, starts_with / ends_with = the "
                     "first and last words of the section text; ignore footnote numbers). Then set verified to true. Add 'must_contain' "
                     "strings for anything the parser must not lose (a figure, a date, a bracketed amendment).",
           "verified_by": "", "verified_on": "",
           "expected_section_count": None,
           "sections": entries(d, n, wanted, bool(a.blank)),
           "must_contain": [{"section_no": "", "text": ""}],
           "footnotes": [{"page": None, "number": None, "starts_with": "", "verified": False}]}
    dest.write_text(json.dumps(doc, ensure_ascii=False, indent=1), encoding="utf-8")
    print("wrote", dest, f"\nOpen datasets/{ing['relative_path']} ({ing['pages']} pages) and fill it in.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
