"""List the sections that are searchable but flagged (the source PDF has a broken bracket or a missing footnote), with where to look.

  python scripts/flagged_report.py                 # summary + a CSV at data/flagged_sections.csv
  python scripts/flagged_report.py --act CONTRACT  # only Acts whose id contains this text
For each section: the Act, section number, PDF file and page, the flag, and the exact spot (the text around the unclosed '[' or the
marker without a footnote). Open the PDF at that page and compare; nothing here changes the database.
"""
import argparse
import csv
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from backend.database.postgresql import connect  # noqa: E402
from backend.modules.legal_intelligence.corpus_indexing.pipeline import config  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--act")
    a = ap.parse_args()
    dirs = {}
    for d in config.OUTPUT_DIR.iterdir():
        if d.is_dir() and (d / "amendments.json").exists():
            am = json.loads((d / "amendments.json").read_text(encoding="utf-8"))
            dirs[am["act_id"]] = (d, am)
    conn = connect()
    cur = conn.cursor()
    cur.execute("""SELECT s.section_key, s.act_id, s.section_no, s.heading, s.text_flag, v.text_verbatim
                   FROM sections s LEFT JOIN section_versions v ON v.section_key = s.section_key AND v.is_current
                   WHERE s.text_flag IS NOT NULL ORDER BY s.act_id, s.ordinal""")
    rows, by_flag = [], {}
    for key, aid, no, heading, flag, content in cur.fetchall():
        if a.act and a.act.upper() not in aid:
            continue
        d, am = dirs.get(aid, (None, None))
        unit = next((u for u in (am or {}).get("sections", []) if u["section_key"] == key), None)
        page, spot, footnote_check = "", "", ""
        if unit:
            ing = json.loads((d / "ingest.json").read_text(encoding="utf-8"))
            st = json.loads((d / "structure.json").read_text(encoding="utf-8"))
            sec = next((s for s in st["sections"] if s["section_no"] == no), None)
            page = sec["page_start"] if sec else ""
            t = unit["verbatim"]
            issue = next((i for i in unit["issues"] if i["kind"] in ("unclosed_bracket", "unbalanced_close", "marker_without_footnote")), None)
            pos = (issue or {}).get("pos")
            if pos is None and issue and issue["kind"] == "marker_without_footnote":
                pos = max(t.find("⟦%d⟧" % issue["marker"]), 0)
            spot = t[max(0, (pos or 0) - 40):(pos or 0) + 80].replace("\n", " ") if issue else ""
            kind = issue["kind"] if issue else ""
            if issue and issue["kind"] == "marker_without_footnote":
                # footnote numbers restart on every page, so list what each nearby page has: the one the marker sits on, and its neighbours
                page = issue["page"]
                fr = json.loads((d / "footnotes.json").read_text(encoding="utf-8"))
                nums = {p["page"]: sorted(f["number"] for f in p["footnotes"]) for p in fr["pages"]}
                footnote_check = "marker %s on p.%s | footnotes on p.%s: %s | p.%s: %s | p.%s: %s" % (
                    issue["marker"], page, page - 1, nums.get(page - 1, []), page, nums.get(page, []), page + 1, nums.get(page + 1, []))
        else:
            ing, kind = {"relative_path": ""}, ""
        rows.append({"section_key": key, "act_id": aid, "section_no": no, "heading": heading, "flag": flag, "issue": kind, "pdf": ing["relative_path"], "page": page, "spot": spot, "footnote_check": footnote_check, "content": content or ""})
        by_flag[flag] = by_flag.get(flag, 0) + 1
    out = config.REPO_ROOT / "data" / "flagged_sections.csv"
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]) if rows else ["section_key"])
        w.writeheader()
        w.writerows(rows)
    print("flagged sections:", len(rows), by_flag)
    print("written:", out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
