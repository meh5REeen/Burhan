"""Judge one contract clause against the indexed laws.

  python scripts/check_clause.py --text "The Employee shall work 60 hours per week." --type employment
  python scripts/check_clause.py --text "..." --type employment --show-prompt
  python scripts/check_clause.py --file clause.txt --type employment --provider fake --json
"""
import argparse
import hashlib
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.stdout.reconfigure(encoding="utf-8")


def main(argv=None) -> int:
    args = _args(argv)
    text = _text(args)
    from backend.modules.legal_intelligence.compliance.config import JudgeConfig
    from backend.modules.legal_intelligence.compliance.types import ClauseInput, ContractProfile

    overrides = {}
    if args.provider:
        overrides["provider"] = args.provider
    if args.model:
        overrides["model"] = args.model
    if args.top_n:
        overrides["top_n"] = args.top_n
    config = JudgeConfig.from_env(**overrides)
    if not args.show_prompt:
        from backend.modules.legal_intelligence.compliance.llm.base import LLMError
        from backend.modules.legal_intelligence.compliance.llm.guard import check
        try:
            check(config)
        except LLMError as exc:
            print(str(exc), file=sys.stderr)
            return 2
    try:
        from backend.database.postgresql import connect
        conn = connect()
    except Exception:
        print("the database is not reachable: run `docker compose up -d postgres`", file=sys.stderr)
        return 2
    from backend.modules.legal_intelligence.corpus_indexing.pipeline.embed import Embedder
    embedder = Embedder()
    clause = ClauseInput(hashlib.sha256(text.encode("utf-8")).hexdigest()[:12], text, args.heading)
    profile = ContractProfile(args.type, (), args.jurisdiction, args.summary)
    if args.show_prompt:
        from backend.modules.legal_intelligence.compliance.judge import preview_prompt
        _print_prompt(preview_prompt(conn, clause, profile, embedder, config))
        return 0
    from backend.modules.legal_intelligence.compliance.judge import judge_clause
    from backend.modules.legal_intelligence.compliance.llm.factory import get_client
    result = judge_clause(conn, clause, profile, embedder, client=get_client(config), config=config, use_cache=not args.no_cache)
    if args.json:
        from backend.modules.legal_intelligence.compliance.cache import to_dict
        print(json.dumps(to_dict(result), ensure_ascii=False, indent=2))
    else:
        _print_result(conn, result)
    if result.error and result.error.split(":", 1)[0] == "config":
        return 2
    return 0


def _args(argv):
    parser = argparse.ArgumentParser(description="Judge one contract clause against the indexed laws.")
    parser.add_argument("--text")
    parser.add_argument("--file")
    parser.add_argument("--type", required=True)
    parser.add_argument("--heading")
    parser.add_argument("--jurisdiction")
    parser.add_argument("--summary")
    parser.add_argument("--provider")
    parser.add_argument("--model")
    parser.add_argument("--show-prompt", action="store_true")
    parser.add_argument("--no-cache", action="store_true")
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--top-n", type=int)
    args = parser.parse_args(argv)
    if bool(args.text) == bool(args.file):
        parser.error("give exactly one of --text or --file")
    return args


def _text(args) -> str:
    if args.text:
        return args.text
    return Path(args.file).read_text(encoding="utf-8")


def _print_prompt(view: dict) -> None:
    print(view["system"])
    print(view["user"])
    print(f"decision: {view['decision']}")
    if view.get("message"):
        print(view["message"])
    for candidate in view["candidates"]:
        cosine = "none" if candidate.cosine is None else f"{candidate.cosine:.3f}"
        number = candidate.section_no or "(schedule)"
        print(f"{candidate.section_key}  {candidate.act_title} §{number}  cosine={cosine}")
    print(f"law-text tokens: {view['law_tokens']}")


def _print_result(conn, result) -> None:
    labels = _labels(conn, result.candidates_shown)
    for finding in result.findings:
        label = labels.get(finding.section_key, finding.section_key)
        print(finding.verdict)
        print(label)
        print(finding.verbatim_quote or finding.quote)
        print(finding.explanation)
        if finding.warnings:
            print("warnings: " + "; ".join(finding.warnings))
    print(result.overall)
    print(result.status_message)
    print(f"provider={result.provider} model={result.model} cached={str(result.cached).lower()} latency_ms={result.latency_ms}")


def _labels(conn, keys) -> dict:
    if not keys:
        return {}
    cur = conn.cursor()
    cur.execute(
        "SELECT s.section_key, a.title, s.section_no, s.heading FROM sections s "
        "JOIN acts a ON a.act_id = s.act_id WHERE s.section_key = ANY(%s)",
        (list(keys),),
    )
    out = {}
    for key, title, number, heading in cur.fetchall():
        shown = number or "(schedule)"
        out[key] = f"{title} §{shown}" + (f" {heading}" if heading else "")
    return out


if __name__ == "__main__":
    raise SystemExit(main())
