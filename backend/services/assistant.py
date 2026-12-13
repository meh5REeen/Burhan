"""LLM-backed steps: plain-language explanation, document Q&A and the quiz.

Every step works from the document's own clauses and from the law excerpts the judge retrieved. Quotes the
model returns are checked against the excerpt they cite; a quote that does not appear there is dropped.
If no LLM is configured (LLM_PROVIDER unset, none or fake), the callers get an honest fallback, never invented text.
"""
import json
import os
import re
from typing import Optional

from backend.modules.legal_intelligence.compliance.llm.base import extract_json

NO_LLM_PROVIDERS = {"", "none", "fake"}

EXPLAIN_SYSTEM = (
    "You explain one clause of a contract to a non-lawyer in Pakistan. Use only the clause text and the notes given. "
    "Never invent facts, amounts, dates or parties. Plain English, at most three sentences. "
    "Give two short questions the reader could ask the other party. "
    "If an Urdu translation of the meaning is requested, give a faithful one; otherwise return an empty string."
)
EXPLAIN_SCHEMA = {
    "type": "object", "additionalProperties": False, "required": ["meaning", "questions", "urdu"],
    "properties": {
        "meaning": {"type": "string", "maxLength": 600},
        "questions": {"type": "array", "maxItems": 2, "items": {"type": "string", "maxLength": 200}},
        "urdu": {"type": "string", "maxLength": 1200},
    },
}

ANSWER_SYSTEM = (
    "You answer a reader's question about their contract. Use ONLY the numbered excerpts: D = the reader's own "
    "contract, L = Pakistani law. If the excerpts do not answer it, say so and do not guess. "
    "quote_source names the one excerpt your answer rests on (D1..D3, L1..L3) or 'none'; quote must be copied "
    "word for word from that excerpt. Plain English, at most four sentences."
)
ANSWER_SCHEMA = {
    "type": "object", "additionalProperties": False,
    "required": ["headline", "body", "quote_source", "quote", "followups"],
    "properties": {
        "headline": {"type": "string", "maxLength": 120},
        "body": {"type": "string", "maxLength": 800},
        "quote_source": {"type": "string", "enum": ["D1", "D2", "D3", "L1", "L2", "L3", "none"]},
        "quote": {"type": "string", "maxLength": 600},
        "followups": {"type": "array", "maxItems": 3, "items": {"type": "string", "maxLength": 120}},
    },
}

QUIZ_SYSTEM = (
    "You write multiple-choice questions that test whether a reader understood their own contract. "
    "Each question must be answerable from the clauses given, cite the clause reference, and have exactly one correct option."
)
QUIZ_SCHEMA = {
    "type": "object", "additionalProperties": False, "required": ["questions"],
    "properties": {"questions": {"type": "array", "maxItems": 5, "items": {
        "type": "object", "additionalProperties": False,
        "required": ["question", "options", "correct", "explanation", "ref"],
        "properties": {
            "question": {"type": "string", "maxLength": 240},
            "options": {"type": "array", "minItems": 4, "maxItems": 4, "items": {"type": "string", "maxLength": 120}},
            "correct": {"type": "integer", "minimum": 0, "maximum": 3},
            "explanation": {"type": "string", "maxLength": 300},
            "ref": {"type": "string", "maxLength": 40},
        },
    }}},
}


def llm_client():
    """The configured LLM client, or None when no real provider is set up."""
    if os.environ.get("LLM_PROVIDER", "").strip().lower() in NO_LLM_PROVIDERS:
        return None
    from backend.modules.legal_intelligence.compliance.config import JudgeConfig
    from backend.modules.legal_intelligence.compliance.llm.factory import get_client
    try:
        return get_client(JudgeConfig.from_env())
    except Exception:
        return None


def _json(raw: str) -> Optional[dict]:
    try:
        data = json.loads(extract_json(raw))
    except Exception:
        return None
    return data if isinstance(data, dict) else None


def _norm(text: str) -> str:
    text = (text or "").replace("\u2019", "'").replace("\u2018", "'").replace("\u201c", '"').replace("\u201d", '"')
    return re.sub(r"\s+", " ", text).strip().lower()


def quote_in(quote: str, source: str) -> bool:
    q = _norm(quote)
    return len(q) >= 10 and q in _norm(source)


def explain_clause(client, text: str, heading: Optional[str], findings: list[dict], want_urdu: bool) -> dict:
    notes = "\n".join(f"- {f['explanation']}" for f in findings[:3]) or "- (no law notes for this clause)"
    head = f" ({heading})" if heading else ""
    user = (f"CLAUSE{head}:\n{text}\n\nNOTES FROM THE LAW CHECK:\n{notes}\n\n"
            f"Urdu translation requested: {'yes' if want_urdu else 'no'}.")
    data = _json(client.complete(EXPLAIN_SYSTEM, user, EXPLAIN_SCHEMA)) or {}
    questions = [q for q in (data.get("questions") or []) if isinstance(q, str) and q.strip()][:2]
    return {"meaning": (data.get("meaning") or "").strip() or None, "questions": questions,
            "urdu": ((data.get("urdu") or "").strip() or None) if want_urdu else None}


def answer_question(client, question: str, clause_hits: list[dict], law_hits: list[dict]) -> dict:
    """clause_hits / law_hits: [{"label", "text", "ref"}] (already ranked). Returns the AskAnswer JSON shape."""
    excerpts = {}
    lines = []
    for i, h in enumerate(clause_hits, start=1):
        key = f"D{i}"
        excerpts[key] = h
        lines.append(f"[{key}] Reader's contract, {h['label']}:\n{h['text']}")
    for i, h in enumerate(law_hits, start=1):
        key = f"L{i}"
        excerpts[key] = h
        lines.append(f"[{key}] {h['label']}:\n{h['text']}")
    user = f"QUESTION: {question}\n\nEXCERPTS:\n\n" + "\n\n".join(lines)
    try:
        data = _json(client.complete(ANSWER_SYSTEM, user, ANSWER_SCHEMA))
    except Exception:  # provider failure (the error is already logged): show the matching clause, not a server error
        return fallback_answer(question, clause_hits, unavailable=True)
    if data is None:
        return fallback_answer(question, clause_hits, unavailable=True)
    key = data.get("quote_source", "none")
    source = excerpts.get(key)
    quote = (data.get("quote") or "").strip()
    verified = bool(source) and quote_in(quote, source["text"])
    return {
        "headline": (data.get("headline") or "").strip() or "Answer",
        "body": (data.get("body") or "").strip(),
        "citations": [{"label": source["label"], "verified": verified}] if source else [],
        "quoteRef": source["label"] if verified else None,
        "quote": f"“{quote}”" if verified else None,
        "followUps": [f for f in (data.get("followups") or []) if isinstance(f, str)][:3],
    }


def fallback_answer(question: str, clause_hits: list[dict], unavailable: bool = False) -> dict:
    """No LLM: show the clause that matches best, quoted exactly from the document. Says plainly that no answer was written."""
    if not clause_hits:
        return {"headline": "Nothing found", "body": "No clause in this document matches that question.",
                "citations": [], "quoteRef": None, "quote": None, "followUps": []}
    best = clause_hits[0]
    snippet = best["text"] if len(best["text"]) <= 400 else best["text"][:397] + "…"
    body = ("The AI answer service is not set up on this server, so no written answer is given. "
            "This is the clause that matches your question most closely.") if not unavailable else (
            "The AI answer could not be read. This is the clause that matches your question most closely.")
    return {"headline": "Most relevant clause", "body": body,
            "citations": [{"label": best["label"], "verified": True}],
            "quoteRef": best["label"], "quote": f"“{snippet}”", "followUps": []}


def make_quiz(client, clauses: list[dict]) -> list[dict]:
    """clauses: [{"ref", "text"}]. Returns QuizQuestion JSON shapes; invalid items are dropped."""
    body = "\n\n".join(f"[{c['ref']}] {c['text']}" for c in clauses[:25])
    try:
        data = _json(client.complete(QUIZ_SYSTEM, f"CLAUSES:\n\n{body}", QUIZ_SCHEMA)) or {}
    except Exception:  # provider failure (already logged): no quiz now, retried the next time it is opened
        return []
    out = []
    for q in data.get("questions") or []:
        opts = q.get("options") or []
        correct = q.get("correct")
        if len(opts) == 4 and isinstance(correct, int) and 0 <= correct <= 3 and q.get("question"):
            out.append({"question": q["question"], "options": opts, "correct": correct,
                        "explanation": q.get("explanation", ""), "ref": str(q.get("ref", ""))})
    return out
