"""One clause, one model call. Retrieval below the cosine floor never calls the model."""
import logging
import time

from backend.modules.legal_intelligence.compliance import cache
from backend.modules.legal_intelligence.compliance.config import JudgeConfig
from backend.modules.legal_intelligence.compliance.context import applicability_blocks, build_blocks
from backend.modules.legal_intelligence.compliance.llm.base import LLMError
from backend.modules.legal_intelligence.compliance.llm.factory import get_client
from backend.modules.legal_intelligence.compliance.llm.guard import redact
from backend.modules.legal_intelligence.compliance.messages import status_for
from backend.modules.legal_intelligence.compliance.prompt import PROMPT_VERSION, SYSTEM_PROMPT, render_user_prompt
from backend.modules.legal_intelligence.compliance.quantities import extract as extract_quantities
from backend.modules.legal_intelligence.compliance.retrieval import build, clause_search, decide
from backend.modules.legal_intelligence.compliance.schema import OUTPUT_SCHEMA
from backend.modules.legal_intelligence.compliance.types import ClauseInput, ClauseResult
from backend.modules.legal_intelligence.compliance.verify import verify

LOG = logging.getLogger("backend.modules.legal_intelligence.compliance.judge")


def judge_clause(conn, clause, profile, embedder, client=None, config=None, use_cache=True) -> ClauseResult:
    """Judge one clause. A provider failure becomes needs_review. It does not raise."""
    config = config or JudgeConfig.from_env()
    started = time.perf_counter()
    clause = _with_quantities(clause)
    found = clause_search(conn, clause, embedder, config, profile=profile)
    shown = build(found, config)
    decision, best = decide(shown, config)
    provider, model = config.provider, config.model or (getattr(client, "model", "") if client is not None else "")
    if decision == "nothing_matched":
        _, message = status_for(clause.text, decision, "needs_review", candidates=found)
        result = _make(clause, "needs_review", message, (), shown, best, provider, model, False, False, None, _ms(started))
        _log(result, _digest(provider, model, "", ""), False, False)
        return result
    law, context, user = _prompt(conn, clause, profile, embedder, config, shown, decision)
    digest = _digest(provider, model, SYSTEM_PROMPT, user)
    if use_cache:
        hit = cache.get(config.cache_dir, digest)
        if hit is not None:
            result = cache.from_dict(hit, cached=True, latency_ms=_ms(started))
            _log(result, digest, True, False)
            return result
    if client is None:
        try:
            client = get_client(config)
        except LLMError as exc:
            result = _failed(clause, shown, best, provider, model, exc, _ms(started), decision)
            _log(result, digest, False, True)
            return result
    try:
        raw = client.complete(SYSTEM_PROMPT, user, OUTPUT_SCHEMA)
    except LLMError as exc:
        result = _failed(clause, shown, best, provider, model, exc, _ms(started), decision)
        _log(result, digest, False, True)
        return result
    findings, overall, error = verify(raw, list(law) + list(context), shown, decision == "weak")
    _, message = status_for(clause.text, decision, overall, candidates=shown, findings=findings, error=error)
    result = _make(clause, overall, message, findings, shown, best, provider, model, True, False, error, _ms(started))
    if use_cache and _cacheable(result):
        cache.put(config.cache_dir, digest, result)
    _log(result, digest, False, True)
    return result


def judge_clauses(conn, clauses, profile, embedder, **kw) -> list[ClauseResult]:
    """Judge each clause on its own. Clauses are never batched into one prompt."""
    return [judge_clause(conn, clause, profile, embedder, **kw) for clause in clauses]


def preview_prompt(conn, clause, profile, embedder, config=None) -> dict:
    """Search and render the prompt. Does not construct a client and does not call a model."""
    config = config or JudgeConfig.from_env()
    clause = _with_quantities(clause)
    found = clause_search(conn, clause, embedder, config, profile=profile)
    shown = build(found, config)
    decision, best = decide(shown, config)
    if decision == "nothing_matched":
        _, message = status_for(clause.text, decision, "needs_review", candidates=found)
        return {"system": SYSTEM_PROMPT, "user": "", "candidates": shown, "searched": found, "law_tokens": 0,
                "decision": decision, "message": message, "best_cosine": best}
    law, context, user = _prompt(conn, clause, profile, embedder, config, shown, decision)
    return {"system": SYSTEM_PROMPT, "user": user, "candidates": shown, "searched": found,
            "law_tokens": sum(block.tokens for block in law), "decision": decision, "message": "", "best_cosine": best,
            "context_blocks": context}


def _prompt(conn, clause, profile, embedder, config, shown, decision):
    law = build_blocks(conn, shown, embedder, config)
    context = applicability_blocks(conn, shown, clause, embedder, config)
    user = render_user_prompt(clause, profile, law, context, decision == "weak", candidates=shown)
    return law, context, user


def _with_quantities(clause: ClauseInput) -> ClauseInput:
    if clause.quantities:
        return clause
    items = extract_quantities(clause.text or "")
    if not items:
        return clause
    return ClauseInput(clause.clause_id, clause.text, clause.heading, items)


def _digest(provider: str, model: str, system: str, user: str) -> str:
    return cache.key(provider, model, PROMPT_VERSION, system, user)


def _cacheable(result: ClauseResult) -> bool:
    if result.error is not None or not result.llm_called:
        return False
    return all(item.quote_verified for item in result.findings)


def _failed(clause, shown, best, provider, model, exc: LLMError, latency: int, decision: str) -> ClauseResult:
    _, message = status_for(clause.text, decision, "needs_review", candidates=shown, error=f"{exc.kind}: {exc}")
    return _make(clause, "needs_review", message, (), shown, best, provider, model, True, False, f"{exc.kind}: {exc}", latency)


def _make(clause, overall, message, findings, shown, best, provider, model, llm_called, cached, error, latency) -> ClauseResult:
    return ClauseResult(
        clause_id=clause.clause_id, overall=overall, status_message=message, findings=tuple(findings),
        candidates_shown=tuple(item.section_key for item in shown), best_cosine=best, provider=provider, model=model,
        prompt_version=PROMPT_VERSION, llm_called=llm_called, cached=cached, error=error, latency_ms=latency,
    )


def _ms(started: float) -> int:
    return int((time.perf_counter() - started) * 1000)


def _log(result: ClauseResult, digest: str, cached: bool, llm: bool) -> None:
    sections = ",".join(result.candidates_shown)
    line = (
        f"clause={result.clause_id} hash={digest[:12]} provider={result.provider} model={result.model} "
        f"cached={str(cached).lower()} llm={str(llm).lower()} overall={result.overall} "
        f"findings={len(result.findings)} sections={sections} latency_ms={result.latency_ms}"
    )
    LOG.info("%s", redact(line))
