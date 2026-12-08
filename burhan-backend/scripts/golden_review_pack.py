"""Write a human-review pack for golden files: parsed structure next to its source page numbers.

  python scripts/golden_review_pack.py "Electricity Act, 1910" "Government Trading Taxation Act, 1926"
Output: data/golden_review/<act>.md  (git-ignored). A reviewer opens the PDF at the stated page and ticks
each row. Only reviewed-and-corrected rows should be copied into golden/ as the expected output.
"""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "pipeline"
DEST = ROOT / "data" / "golden_review"


def main(names: list[str]) -> None:
    DEST.mkdir(parents=True, exist_ok=True)
    for name in names:
        key = re.sub(r"[^A-Za-z0-9]+", "_", name).strip("_")
        dirs = [d for d in OUT.iterdir() if key.lower() in d.name.lower()]
        if not dirs:
            print("not found:", name)
            continue
        d = dirs[0]
        s = json.loads((d / "structure.json").read_text(encoding="utf-8"))
        ing = json.loads((d / "ingest.json").read_text(encoding="utf-8"))
        fn = json.loads((d / "footnotes.json").read_text(encoding="utf-8"))
        L = [f"# Golden review: {ing['file']}", f"PDF: datasets/{ing['relative_path']}  ({ing['pages']} pages)", "",
             f"Contents check: **{s['contents_check']['status']}**  | sections parsed: {len(s['sections'])}  | schedules: {len(s['schedules'])}", "",
             "## Preamble blocks", "| kind | text |", "|---|---|"]
        L += [f"| {p['kind']} | {p['text'][:100].replace('|', '/')} |" for p in s["preamble"]]
        L += ["", "## Sections (tick each against the PDF)", "| ok | no. | heading | page | omitted | wrapped | markers | starts with |", "|---|---|---|---|---|---|---|---|"]
        for x in s["sections"]:
            L.append(f"| [ ] | {x['section_no']} | {x['heading'][:50].replace('|', '/')} | {x['page_start']} | {x['is_omitted_stub']} | "
                     f"{x['wrapper_marker'] or ''} | {x['markers']} | {x['text_verbatim'][:60].replace('|', '/')!r} |")
        L += ["", "## Footnotes per page (number: first words)"]
        for p in fn["pages"]:
            if p["footnotes"]:
                L.append(f"- p{p['page']}: " + "; ".join(f"{f['number']}: {f['text'][:45]}" for f in p["footnotes"]) +
                         (f"  **issues: {[i['kind'] for i in p['issues']]}**" if p["issues"] else ""))
        (DEST / f"{key}.md").write_text("\n".join(L), encoding="utf-8")
        print("wrote", DEST / f"{key}.md")


if __name__ == "__main__":
    main(sys.argv[1:] or ["Electricity Act, 1910", "Government Trading Taxation Act, 1926"])
