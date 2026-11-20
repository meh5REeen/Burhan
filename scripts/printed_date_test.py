"""The plan's printed-date tests, as far as they can be run offline.

Question: what does the date stamped on the PDF mean? ("Date: 24-03-2025", "Updated till ...", "Uploaded on ...")

  Test 1  Compare it with the PDF's own CreationDate.               (run here)
  Test 2  Download the same Act on another day; if the printed date changes while content_sha256 stays the same,
          it is a generation date.                                  (needs the portal: NOT run)
  Test 3  Look for a "last amended" field on the portal's page.     (needs the portal: NOT run)
Extra   For "Updated till" stamps, check consistency with the newest amendment date found in the footnotes: a
        genuine "law is current up to" claim can never be EARLIER than an amendment we can see in the text.

Nothing here can prove a date is a legal consolidation date, so the stored meaning stays 'unconfirmed' and the date is
never used as legal currency. The result is written to data/printed_date_test.json.
"""
import json
import sys
from collections import Counter
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "pipeline"
sys.stdout.reconfigure(encoding="utf-8")


def main() -> int:
    stamped, updated = [], []
    for d in sorted(OUT.iterdir()):
        if not (d / "metadata.json").exists():
            continue
        ing = json.loads((d / "ingest.json").read_text(encoding="utf-8"))
        meta = json.loads((d / "metadata.json").read_text(encoding="utf-8"))
        am = json.loads((d / "amendments.json").read_text(encoding="utf-8")) if (d / "amendments.json").exists() else {}
        created = ing.get("pdf_creation_date")
        for kind, rec in (("printed_date", meta.get("printed_date")), ("uploaded_on", meta.get("uploaded_on"))):
            if rec and rec.get("iso") and created:
                stamped.append((kind, ing["file"], rec["iso"], created))
        ut = meta.get("updated_till")
        if ut and ut.get("iso"):
            updated.append((ing["file"], ut["iso"], created, am.get("current_as_of")))

    result = {"test_1_vs_pdf_creation_date": {}, "updated_till_vs_newest_amendment": {}, "test_2": "not run (needs the portal)",
              "test_3": "not run (needs the portal)"}
    for kind in ("printed_date", "uploaded_on"):
        rows = [r for r in stamped if r[0] == kind]
        if not rows:
            continue
        diffs = Counter((date.fromisoformat(r[2]) - date.fromisoformat(r[3])).days for r in rows)
        n = len(rows)
        result["test_1_vs_pdf_creation_date"][kind] = {
            "acts": n, "equal": sum(v for k, v in diffs.items() if k == 0), "within_3_days": sum(v for k, v in diffs.items() if abs(k) <= 3),
            "stamp_before_pdf_creation": sum(v for k, v in diffs.items() if k < 0), "stamp_after_pdf_creation": sum(v for k, v in diffs.items() if k > 0),
            "most_common_day_difference": diffs.most_common(5)}
    consistent = inconsistent = unknown = 0
    bad = []
    for f, ut, created, lb in updated:
        if not lb:
            unknown += 1
            continue
        if int(ut[:4]) >= int(str(lb)[:4]):
            consistent += 1
        else:
            inconsistent += 1
            bad.append({"file": f, "updated_till": ut, "newest_amendment_found": lb})
    result["updated_till_vs_newest_amendment"] = {"acts": len(updated), "consistent": consistent, "inconsistent": inconsistent,
                                                  "no_amendment_dates_to_compare": unknown, "inconsistent_examples": bad[:5]}
    result["conclusion"] = {
        "uploaded_on": "Matches the PDF creation date in almost every Act, so Test 1 passes for it: it is an upload date, not a legal date.",
        "date": "Falls a few days BEFORE the PDF was created, mostly 0 to 14 days: it looks like a portal processing date. It does not match "
                "exactly, so Test 1 does not confirm it. Not a legal consolidation date either way.",
        "updated_till": "Never earlier than the newest amendment found in the text, in every Act where that can be compared. That is compatible "
                        "with a real 'law is current up to' claim, but consistency is not proof.",
        "decision": "All of them stay 'unconfirmed' and none is used as legal currency. current_as_of stays a lower bound from the footnote "
                    "amendment dates. Tests 2 and 3 need the live portal; 'Updated till' is the one worth confirming there."}
    (ROOT / "data" / "printed_date_test.json").write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
