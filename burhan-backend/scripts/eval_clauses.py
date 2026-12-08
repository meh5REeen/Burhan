"""Score the clause judge on data/clause_eval.json.

Numbers from one model do not transfer to another. The deployment target is qwen3.5:9b on Ollama.
"""
import argparse
import csv
import json
import re
import statistics
import sys
import time
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.stdout.reconfigure(encoding="utf-8")

BANNER = (
    "These numbers do NOT transfer between models. The deployment target is qwen3.5:9b on Ollama; the\n"
    "evaluation must be re-run on the deployed model before any number here is trusted or quoted."
)
ROOT = Path(__file__).resolve().parents[1]
_STOP = frozenset(
    "the and for that with this shall from are was were not but its into than then such any all per may "
    "can has have had been being which their there these those will would should must each other under over "
    "only also more less when where what who how why you your our his her she him they them employee employer "
    "shall".split()
)
_WORD = re.compile(r"[a-z]{3,}")


def miss_cause(*, act_in_db, data_problem, retrieved, in_top_n, shared_words, shown, words_in_parts) -> str:
    """First matching cause wins: law_not_in_db, data_problem, ranking, wording_gap, wrong_chunk."""
    if not act_in_db:
        return "law_not_in_db"
    if data_problem:
        return "data_problem"
    if retrieved and not in_top_n:
        return "ranking"
    if (not retrieved) and shared_words < 2:
        return "wording_gap"
    if shown and not words_in_parts:
        return "wrong_chunk"
    if not retrieved:
        return "wording_gap"
    return "ranking"


def refuse_report_name(path, provider: str) -> None:
    """A report whose name contains 'final' is only written for an Ollama provider."""
    if "final" in Path(path).name.lower() and provider not in {"ollama_local", "ollama_remote"}:
        raise SystemExit(f"refusing to write {path}: a report named final is only for an Ollama provider")


def content_words(text: str) -> set[str]:
    return {word for word in _WORD.findall((text or "").lower()) if word not in _STOP}


def main(argv=None) -> int:
    args = _args(argv)
    refuse_report_name(args.report, args.provider)
    from backend.modules.legal_intelligence.compliance.config import JudgeConfig
    from backend.modules.legal_intelligence.compliance.llm.factory import get_client
    from backend.modules.legal_intelligence.compliance.prompt import PROMPT_VERSION
    from backend.modules.legal_intelligence.compliance.retrieval import build, decide
    from backend.modules.legal_intelligence.compliance.types import ClauseInput
    from backend.modules.legal_intelligence.corpus_indexing.pipeline.embed import Embedder
    from backend.database.postgresql import connect
    from backend.modules.legal_intelligence.compliance.judge import judge_clause

    payload = json.loads(Path(args.input).read_text(encoding="utf-8"))
    rows = payload["clauses"]
    config = JudgeConfig.from_env(provider=args.provider, model=args.model or "")
    client = _Timed(get_client(config))
    conn = connect()
    embedder = Embedder()
    scored = []
    misses = []
    for index, row in enumerate(rows):
        if index and args.pause:
            time.sleep(args.pause)
        clause = ClauseInput(row["id"], row["text"], (row.get("profile") or {}).get("heading"))
        profile = _profile(row)
        started = time.perf_counter()
        found = _search(conn, clause, embedder, config)
        shown = build(found, config)
        decision, _best = decide(shown, config)
        result = judge_clause(
            conn, clause, profile, embedder, client=client, config=config, use_cache=not args.no_cache,
        )
        e2e = int((time.perf_counter() - started) * 1000)
        blocks = _blocks_for(conn, shown, embedder, config, result)
        hit10, hit3, threshold = _recall(row, found, shown, decision)
        scored.append(_score_row(row, result, hit10, hit3, threshold, e2e))
        misses.extend(_misses(conn, row, clause.text, found, shown, blocks, config))
    report = _report(args, config, PROMPT_VERSION, scored, client.llm_ms)
    Path(args.report).parent.mkdir(parents=True, exist_ok=True)
    Path(args.report).write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    _write_misses(args.misses, misses)
    print(BANNER)
    print(json.dumps({k: report[k] for k in (
        "provider", "model", "prompt_version", "date", "recall_at_10", "recall_at_3", "quote_validity",
        "false_conflict_rate", "missed_conflict_rate", "needs_review_correct", "out_of_corpus_refusal",
        "threshold_cost", "latency_e2e_ms", "latency_llm_ms",
    )}, indent=2))
    return 0


class _Timed:
    """Records complete() time. judge_clause still records its own end-to-end latency."""

    def __init__(self, inner):
        self.inner = inner
        self.name = inner.name
        self.model = getattr(inner, "model", "")
        self.llm_ms = []

    def complete(self, system, user, schema):
        started = time.perf_counter()
        try:
            return self.inner.complete(system, user, schema)
        finally:
            self.llm_ms.append(int((time.perf_counter() - started) * 1000))


def _args(argv):
    parser = argparse.ArgumentParser(description="Evaluate the clause judge.")
    parser.add_argument("--provider", default="fake")
    parser.add_argument("--model", default="")
    parser.add_argument("--input", default=str(ROOT / "data" / "clause_eval.json"))
    parser.add_argument("--report", default=str(ROOT / "data" / "clause_eval_report.json"))
    parser.add_argument("--misses", default=str(ROOT / "data" / "clause_eval_misses.csv"))
    parser.add_argument("--no-cache", action="store_true")
    parser.add_argument("--pause", type=float, default=0, help="Seconds to wait between clauses.")
    return parser.parse_args(argv)


def _profile(row):
    from backend.modules.legal_intelligence.compliance.types import ContractProfile
    raw = row.get("profile") or {}
    parties = tuple(raw.get("parties") or ())
    return ContractProfile(raw.get("contract_type") or "unspecified", parties, raw.get("jurisdiction"), raw.get("summary"))


def _search(conn, clause, embedder, config):
    from backend.modules.legal_intelligence.compliance.retrieval import clause_search
    return clause_search(conn, clause, embedder, config)


def _blocks_for(conn, shown, embedder, config, result):
    if not shown:
        return []
    from backend.modules.legal_intelligence.compliance.context import build_blocks
    return build_blocks(conn, shown, embedder, config)


def _matches(candidate, spec) -> bool:
    title = (getattr(candidate, "act_title", "") or "").lower()
    if spec["act_like"].lower() not in title:
        return False
    want = str(spec["section_no"]).strip().lower().lstrip("s")
    got = (getattr(candidate, "section_no", None) or "").strip().lower().lstrip("s")
    return got == want


def _recall(row, found, shown, decision):
    specs = row.get("expect_sections") or []
    if not specs:
        return None, None, False
    hit10 = all(any(_matches(item, spec) for index, item in enumerate(found, 1) if index <= 10) for spec in specs)
    hit3 = all(any(_matches(item, spec) for item in shown[:3]) for spec in specs)
    retrievable = any(any(_matches(item, spec) for item in found) for spec in specs)
    return hit10, hit3, decision == "nothing_matched" and retrievable


def _score_row(row, result, hit10, hit3, threshold, e2e):
    quotes = [item for item in result.findings]
    verified = sum(1 for item in quotes if item.quote_verified)
    return {
        "id": row["id"],
        "kind": row["kind"],
        "expect_overall": row["expect_overall"],
        "overall": result.overall,
        "matched": result.overall == row["expect_overall"],
        "status_message": result.status_message,
        "look_for": row.get("look_for") or "",
        "error": result.error,
        "best_cosine": result.best_cosine,
        "candidates_shown": list(result.candidates_shown),
        "hit10": hit10,
        "hit3": hit3,
        "threshold_cost": threshold,
        "quotes": len(quotes),
        "verified_quotes": verified,
        "findings": [
            {
                "verdict": item.verdict,
                "section_key": item.section_key,
                "quote": item.quote,
                "explanation": item.explanation,
                "quote_verified": item.quote_verified,
                "quote_location": item.quote_location,
                "warnings": list(item.warnings),
                "downgraded_from": item.downgraded_from,
            }
            for item in quotes
        ],
        "e2e_ms": e2e,
        "latency_ms": result.latency_ms,
        "cached": result.cached,
        "llm_called": result.llm_called,
    }


def _misses(conn, row, text, found, shown, blocks, config):
    out = []
    for spec in row.get("expect_sections") or []:
        in_top3 = any(_matches(item, spec) for item in shown[:3])
        if in_top3:
            continue
        cause = _cause(conn, spec, text, found, shown, blocks, config.top_n)
        out.append({
            "id": row["id"], "kind": row["kind"], "cause": cause,
            "act_like": spec["act_like"], "section_no": spec["section_no"],
        })
    return out


def _cause(conn, spec, text, found, shown, blocks, top_n):
    act_in_db, problem, full_text, key = _lookup(conn, spec)
    retrieved = any(_matches(item, spec) for item in found)
    rank = next((index for index, item in enumerate(found, 1) if _matches(item, spec)), None)
    in_top_n = rank is not None and rank <= top_n
    shown_hit = any(_matches(item, spec) for item in shown)
    shared = len(content_words(text) & content_words(full_text))
    block = next((item for item in blocks if item.section_key == key), None)
    words_in_parts = bool(block) and len(content_words(text) & content_words(block.shown_text)) >= 2
    return miss_cause(
        act_in_db=act_in_db, data_problem=problem, retrieved=retrieved, in_top_n=in_top_n,
        shared_words=shared, shown=shown_hit, words_in_parts=words_in_parts,
    )


def _lookup(conn, spec):
    cur = conn.cursor()
    cur.execute("SELECT act_id, title, load_notes FROM acts WHERE title ILIKE %s", (f"%{spec['act_like']}%",))
    acts = cur.fetchall()
    if not acts:
        return False, False, "", None
    number = str(spec["section_no"])
    for act_id, _title, notes in acts:
        cur.execute(
            "SELECT s.section_key, s.section_no, s.quarantined, s.is_omitted_stub, "
            "v.text_clean, (v.embedding IS NOT NULL OR v.chunked) "
            "FROM sections s JOIN section_versions v ON v.section_key = s.section_key AND v.is_current "
            "WHERE s.act_id = %s AND s.section_no = %s",
            (act_id, number),
        )
        row = cur.fetchone()
        if row is None:
            continue
        key, _no, quarantined, stub, clean, has_vector = row
        gaps = _gap_numbers(notes)
        problem = bool(quarantined or stub or not (clean or "").strip() or not has_vector or number in gaps)
        return True, problem, clean or "", key
    gap_hit = any(number in _gap_numbers(notes) for _act_id, _title, notes in acts)
    return True, gap_hit, "", None


def _gap_numbers(notes) -> set[str]:
    if isinstance(notes, str):
        try:
            notes = json.loads(notes)
        except json.JSONDecodeError:
            return set()
    if not isinstance(notes, dict):
        return set()
    gaps = notes.get("source_gaps") or notes.get("missing") or []
    if isinstance(gaps, dict):
        gaps = gaps.get("numbers") or []
    return {str(item) for item in gaps}


def _report(args, config, prompt_version, scored, llm_ms):
    recall_rows = [row for row in scored if row["hit10"] is not None]
    review_rows = [row for row in scored if row["expect_overall"] == "needs_review"]
    conflict_rows = [row for row in scored if row["expect_overall"] == "conflicts"]
    quotes = sum(row["quotes"] for row in scored)
    verified = sum(row["verified_quotes"] for row in scored)
    corpus = [row for row in scored if row["kind"] == "out_of_corpus"]
    refused = sum(1 for row in corpus if _refused(row["status_message"]))
    return {
        "provider": args.provider,
        "model": config.model or args.model,
        "prompt_version": prompt_version,
        "date": date.today().isoformat(),
        "banner": BANNER,
        "lawyer_reviewed": False,
        "recall_at_10": _rate(sum(1 for row in recall_rows if row["hit10"]), len(recall_rows)),
        "recall_at_3": _rate(sum(1 for row in recall_rows if row["hit3"]), len(recall_rows)),
        "quote_validity": 1.0 if quotes == 0 else verified / quotes,
        "false_conflict_rate": _rate(
            sum(1 for row in scored if row["overall"] == "conflicts" and row["expect_overall"] != "conflicts"),
            len(scored),
        ),
        "missed_conflict_rate": _rate(
            sum(1 for row in conflict_rows if row["overall"] != "conflicts"),
            len(conflict_rows),
        ),
        "needs_review_correct": _rate(
            sum(1 for row in review_rows if row["overall"] == "needs_review"),
            len(review_rows),
        ),
        "out_of_corpus_refusal": _rate(refused, len(corpus)),
        "threshold_cost": sum(1 for row in scored if row["threshold_cost"]),
        "latency_e2e_ms": _latency([row["e2e_ms"] for row in scored]),
        "latency_llm_ms": _latency(llm_ms),
        "rows": scored,
    }


def _refused(message: str) -> bool:
    from backend.modules.legal_intelligence.compliance.messages import KNOWN_GAP, NOTHING_MATCHED, OUTSIDE_CORPUS
    return message.startswith(OUTSIDE_CORPUS) or message.startswith(NOTHING_MATCHED) or message.startswith(KNOWN_GAP)


def _rate(hit, total):
    return None if total == 0 else hit / total


def _latency(values):
    if not values:
        return {"median": None, "p90": None}
    ordered = sorted(values)
    index = min(len(ordered) - 1, max(0, int(round(0.9 * (len(ordered) - 1)))))
    return {"median": statistics.median(ordered), "p90": ordered[index]}


def _write_misses(path, misses):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with Path(path).open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=["id", "kind", "cause", "act_like", "section_no"])
        writer.writeheader()
        writer.writerows(misses)


if __name__ == "__main__":
    raise SystemExit(main())
