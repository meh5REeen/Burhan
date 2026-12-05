"""Disk cache of verified clause results. The key is a hash of the prompt, never the stored file."""
import hashlib
import json
from pathlib import Path

from backend.modules.legal_intelligence.compliance.types import ClauseResult, Finding


def key(provider: str, model: str, prompt_version: str, system: str, user: str) -> str:
    """sha256 of provider, model, prompt version, system prompt, and the rendered user prompt."""
    blob = "\x00".join((provider or "", model or "", prompt_version or "", system or "", user or ""))
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def path_for(cache_dir, digest: str) -> Path:
    root = Path(cache_dir)
    return root / digest[:2] / f"{digest}.json"


def get(cache_dir, digest: str) -> dict | None:
    """Load a cached result. A file that is not JSON is deleted and treated as a miss."""
    path = path_for(cache_dir, digest)
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        path.unlink(missing_ok=True)
        return None
    if not isinstance(data, dict) or "overall" not in data or "findings" not in data:
        path.unlink(missing_ok=True)
        return None
    return data


def put(cache_dir, digest: str, result: ClauseResult) -> None:
    path = path_for(cache_dir, digest)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(to_dict(result), ensure_ascii=False), encoding="utf-8")


def to_dict(result: ClauseResult) -> dict:
    """ClauseResult fields only. No prompt, no clause text, no URL, no header."""
    return {
        "clause_id": result.clause_id,
        "overall": result.overall,
        "status_message": result.status_message,
        "findings": [_finding(item) for item in result.findings],
        "candidates_shown": list(result.candidates_shown),
        "best_cosine": result.best_cosine,
        "provider": result.provider,
        "model": result.model,
        "prompt_version": result.prompt_version,
        "llm_called": result.llm_called,
        "cached": result.cached,
        "error": result.error,
        "latency_ms": result.latency_ms,
    }


def from_dict(data: dict, *, cached: bool, latency_ms: int | None) -> ClauseResult:
    findings = tuple(_load_finding(item) for item in data.get("findings") or [])
    return ClauseResult(
        clause_id=data.get("clause_id") or "",
        overall=data.get("overall") or "needs_review",
        status_message=data.get("status_message") or "",
        findings=findings,
        candidates_shown=tuple(data.get("candidates_shown") or ()),
        best_cosine=data.get("best_cosine"),
        provider=data.get("provider") or "",
        model=data.get("model") or "",
        prompt_version=data.get("prompt_version") or "",
        llm_called=bool(data.get("llm_called")),
        cached=cached,
        error=data.get("error"),
        latency_ms=latency_ms,
    )


def _finding(item: Finding) -> dict:
    return {
        "quote": item.quote,
        "section_key": item.section_key,
        "verdict": item.verdict,
        "explanation": item.explanation,
        "quote_verified": item.quote_verified,
        "quote_location": item.quote_location,
        "verbatim_quote": item.verbatim_quote,
        "downgraded_from": item.downgraded_from,
        "warnings": list(item.warnings),
    }


def _load_finding(item: dict) -> Finding:
    return Finding(
        quote=item.get("quote") or "",
        section_key=item.get("section_key") or "",
        verdict=item.get("verdict") or "needs_review",
        explanation=item.get("explanation") or "",
        quote_verified=bool(item.get("quote_verified")),
        quote_location=item.get("quote_location") or "unverified",
        verbatim_quote=item.get("verbatim_quote"),
        downgraded_from=item.get("downgraded_from"),
        warnings=tuple(item.get("warnings") or ()),
    )
