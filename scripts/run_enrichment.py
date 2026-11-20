"""Optional retrieval enrichment (LLM). SAFE BY DEFAULT: it only estimates, and calls nothing.

  python scripts/run_enrichment.py                                  # dry run: how many sections, tokens, cost
  python scripts/run_enrichment.py --usd-in 0.05 --usd-out 0.08     # ...with prices you supply (USD per million tokens)
  python scripts/run_enrichment.py --show-prompt                    # print one real prompt, send nothing

  # a real run needs an explicit provider; law text is sent to that service:
  python scripts/run_enrichment.py --run --base-url https://api.groq.com/openai/v1 --model <model> --key-env GROQ_API_KEY --act "Dowry" --limit 20

Results go to the `situations` / `act_summaries` tables, cached by (section_sha256, prompt_version).
Pilot on 2-3 Acts first, read the output, and only then widen.
"""
import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.stdout.reconfigure(encoding="utf-8")

from backend.database.postgresql import connect  # noqa: E402
from backend.modules.legal_intelligence.corpus_indexing.pipeline import enrich  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", action="store_true", help="actually call the provider (off by default)")
    ap.add_argument("--act", help="only Acts whose title contains this text")
    ap.add_argument("--limit", type=int)
    ap.add_argument("--redo", action="store_true", help="ignore the cache")
    ap.add_argument("--show-prompt", action="store_true")
    ap.add_argument("--usd-in", type=float, help="USD per million INPUT tokens (for the estimate)")
    ap.add_argument("--usd-out", type=float, help="USD per million OUTPUT tokens (for the estimate)")
    ap.add_argument("--base-url")
    ap.add_argument("--model")
    ap.add_argument("--key-env", help="NAME of the environment variable holding the API key")
    ap.add_argument("--summaries", action="store_true", help="also write one summary per Act (needs --run)")
    a = ap.parse_args()

    conn = connect()
    items = enrich.eligible_sections(conn, a.act, a.limit, a.redo)
    est = enrich.estimate(items, a.usd_in, a.usd_out)
    print("eligible sections (current, not quarantined, long enough, not cached):", est["sections"])
    print("approx tokens: input", est["input_tokens"], "| output", est["output_tokens"], "| cost:", est.get("estimated_usd", "(pass --usd-in/--usd-out)"))
    if a.show_prompt and items:
        print("\n----- prompt for", items[0].section_key, "-----\n" + enrich.build_prompt(items[0]))
    if not a.run:
        print("\nDry run: nothing was sent anywhere.")
        return 0
    if not (a.base_url and a.model and a.key_env):
        print("--run needs --base-url, --model and --key-env (the NAME of the variable holding the key).")
        return 2
    provider = enrich.OpenAICompatProvider(a.base_url, a.model, a.key_env)
    print(f"\nsending {len(items)} sections to {provider.name} ...")
    stats = enrich.run_situations(conn, provider, items)
    print("result:", stats)
    if a.summaries:
        cur = conn.cursor()
        cur.execute("SELECT act_id FROM acts WHERE title ILIKE %s ORDER BY act_id", (f"%{a.act or ''}%",))
        for (aid,) in cur.fetchall():
            s, why = enrich.run_summary(conn, provider, aid)
            print(" summary", aid[:50], "->", "stored" if s else why)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
