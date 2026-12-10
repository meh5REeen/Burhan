"""The harm check: is a clause the law check could not settle actually a risk to the person signing?

The law judge answers "needs review" both for clauses that may break the law and for plain statements
the law says nothing about ("Name: Kamran Siddiqui, CNIC ..."). Before such a clause is shown as
medium risk it goes through this check:

1. A rule, no model call: a short clause with none of the words that create a duty, a payment, a
   deadline or a consequence (shall, must, pay, penalty, terminate, notice, ...) is "no risk".
2. Otherwise one small model call reads the clause alone and says whether it could hurt the signer.
   When unsure the model is told to answer harmful.

If the model call fails (rate limit, no network) the caller keeps the clause's earlier risk: a risk is
never hidden because a check did not run.
"""
import hashlib
import json
import logging
import re
from pathlib import Path
from typing import Optional

from backend.services import assistant

LOG = logging.getLogger("burhan.harm")

HARM_VERSION = "harm-1"
RULE_MAX_CHARS = 400

# Word stems that can put a duty, cost, limit, deadline or consequence on someone. Any one of them sends the
# clause to the model instead of the rule. The list is wide on purpose: a wrong "no risk" is worse than a model call.
_RISK_WORDS = re.compile(
    r"\b(shall|must|will|may|can|cannot|not|never|without|agree|undertak|oblig|requir|liab|penalt|fine[sd]?|"
    r"forfeit|terminat|dismiss|deduct|withh[eo]ld|waiv|indemn|compensat|damage|refund|deposit|notice|entitl|"
    r"prohibit|restrict|compet|confidential|disclos|exclusiv|bind|breach|default|interest|fees?|pay|salar|wage|"
    r"rent|price|amount|cost|expens|charge|tax|rs|pkr|rupee|percent|days?|weeks?|months?|years?|hours?|overtime|"
    r"leave|probation|transfer|assign|arbitrat|court|jurisdiction|dispute|govern|law|claim|sue|right|responsib|"
    r"insur|warrant|guarant|secur|evict|vacat|renew|extend|expir|cancel|suspend|disciplin|loss|risk|duty|duties|"
    r"only|solely|sole|unless|except|condition|subject to)",
    re.IGNORECASE,
)
_URDU = re.compile(r"[؀-ۿ]")

HARM_SYSTEM = (
    "You screen ONE clause of a contract for the person in Pakistan who is about to sign it. Decide whether the "
    "clause could hurt that person. It is harmful if it puts on them, or lets the other side impose, any of: a duty "
    "or obligation, a payment, fee, fine, penalty, deduction or forfeiture, a restriction (non-compete, "
    "confidentiality, exclusivity), a waiver or loss of a right, a deadline or notice period, a termination right, "
    "a liability or indemnity, or any one-sided term. It is NOT harmful if it only names or identifies people, "
    "companies, places, dates, documents or signatures, or only states a fact with no duty or consequence. "
    "If you are unsure, answer harmful. Reply with the JSON object only: "
    '{"harmful": true or false, "reason": "one short plain-English sentence saying why"}'
)
HARM_SCHEMA = {
    "type": "object", "additionalProperties": False, "required": ["harmful", "reason"],
    "properties": {
        "harmful": {"type": "boolean"},
        "reason": {"type": "string", "maxLength": 300},
    },
}

RULE_REASON = "This only identifies people, dates or details. It puts no duty, cost or deadline on you."


def harmless_by_rule(text: str) -> bool:
    """True when the clause is short, in English, and has none of the words that can create a duty or consequence."""
    t = (text or "").strip()
    if not t or len(t) > RULE_MAX_CHARS or _URDU.search(t):
        return False
    return _RISK_WORDS.search(t) is None


def _cache_file(cache_dir: Optional[Path], model: str, text: str) -> Optional[Path]:
    if cache_dir is None:
        return None
    key = hashlib.sha256(f"{HARM_VERSION}\n{model}\n{text}".encode("utf-8")).hexdigest()
    return cache_dir / f"{key}.json"


def ask_model(client, text: str, heading: Optional[str], cache_dir: Optional[Path] = None) -> Optional[dict]:
    """{"harmful": bool, "reason": str} from the model, or None if the call failed or the answer was unusable."""
    model = str(getattr(client, "model", "") or "")
    path = _cache_file(cache_dir, model, text)
    if path is not None and path.exists():
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            pass
    head = f" ({heading})" if heading else ""
    try:
        raw = client.complete(HARM_SYSTEM, f"CLAUSE{head}:\n{text}", HARM_SCHEMA)
    except Exception as exc:  # rate limit, network: the caller keeps the earlier risk
        LOG.warning("harm check failed: %s", exc)
        return None
    data = assistant._json(raw)
    if not data or not isinstance(data.get("harmful"), bool):
        LOG.warning("harm check returned an unusable answer")
        return None
    out = {"harmful": data["harmful"], "reason": re.sub(r"\s+", " ", str(data.get("reason") or "")).strip()[:300]}
    if path is not None:
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(out), encoding="utf-8")
        except Exception:
            pass
    return out


def needs_check(entry: dict) -> bool:
    """Clauses the law check settled are left alone: conflicts (high/medium) and compliant (low)."""
    return entry.get("overall") not in ("conflicts", "compliant")


def check_clauses(nlp: dict, judged: list[dict], client, cache_dir: Optional[Path] = None, progress=None) -> dict:
    """clause_id -> {"harmful": bool | None, "reason": str, "by": "rule" | "model" | "failed"} for every unsettled clause."""
    texts = {c["clause_id"]: c for c in nlp.get("clauses") or []}
    targets = [j for j in judged if needs_check(j) and j["clause_id"] in texts]
    out: dict[str, dict] = {}
    for i, j in enumerate(targets, start=1):
        c = texts[j["clause_id"]]
        text = (c.get("text") or "").strip()
        if harmless_by_rule(text):
            out[j["clause_id"]] = {"harmful": False, "reason": RULE_REASON, "by": "rule"}
        elif client is not None:
            res = ask_model(client, text, c.get("heading"), cache_dir)
            out[j["clause_id"]] = ({**res, "by": "model"} if res is not None
                                   else {"harmful": None, "reason": "", "by": "failed"})
        else:
            out[j["clause_id"]] = {"harmful": None, "reason": "", "by": "failed"}
        if progress is not None:
            progress(i / max(1, len(targets)))
    return out
