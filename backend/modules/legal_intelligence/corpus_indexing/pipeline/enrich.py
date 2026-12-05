"""Retrieval enrichment (optional, separate from ingestion): plain-language "situations" per section and a
one-paragraph summary per Act, written by an LLM from the CLEAN text.

Rules from the plan:
  * The LLM may DESCRIBE the law. It must not reword, correct or extend it, and its output never replaces verbatim text.
  * Cached by (section_sha256, prompt_version): unchanged text and prompt cost nothing on a re-run. Resumable.
  * Off by default. Nothing is sent anywhere unless a provider is chosen explicitly; `estimate()` and dry runs
    call nothing.
  * Output is validated before it is stored: shape, length, and a number guard (a figure that is not in the source
    text means the model invented it, so the whole answer is rejected).
Providers are pluggable (`complete(prompt) -> str`). Only a minimal OpenAI-compatible client is included, using the
standard library, so no new dependency is needed.
"""
import json
import os
import re
import urllib.request
from dataclasses import dataclass

from psycopg2.extras import Json

SITUATIONS_PROMPT_VERSION = "situations-v1"
SUMMARY_PROMPT_VERSION = "act-summary-v1"
MIN_CLEAN_CHARS = 120               # shorter sections (stubs, one-line definitions) are skipped
MAX_INPUT_CHARS = 6000              # longer sections are cut for the prompt; the stored text is untouched

SITUATIONS_PROMPT = """You help people find the right section of Pakistani law. Below is ONE section, exactly as printed.

Write 3 to 5 short lines, each describing a real-life situation this section covers, in plain everyday words, the way a
person would describe their problem. Rules:
- Describe only what the section says. Do not add, correct, soften or extend it. Do not give advice.
- Do not invent numbers, dates, amounts or section numbers. Use only figures that appear in the section.
- One situation per line, at most 25 words each. No numbering, no quotation of long passages.
Return ONLY a JSON array of strings.

Act: {act}
Section {no}: {heading}
Text:
{text}
"""

SUMMARY_PROMPT = """Below are the title and the section headings of one Pakistani Act. Write ONE paragraph (60 to 120 words)
saying what the Act is about, who it applies to, and the kinds of situations it covers. Use only what the headings show.
Do not invent numbers, dates or section numbers. Return ONLY the paragraph.

Act: {act}
Section headings:
{headings}
"""


class Provider:
    name = "none"

    def complete(self, prompt: str) -> str:                         # pragma: no cover - interface
        raise NotImplementedError


class OpenAICompatProvider(Provider):
    """Any OpenAI-compatible chat endpoint (Groq, OpenAI, a local server). The key is read from an environment
    variable that the CALLER names; nothing is read implicitly."""

    def __init__(self, base_url: str, model: str, api_key_env: str, timeout: int = 60):
        self.base_url, self.model, self.timeout = base_url.rstrip("/"), model, timeout
        self.key = os.environ.get(api_key_env)
        self.name = f"{base_url.split('//')[-1].split('/')[0]}:{model}"
        if not self.key:
            raise RuntimeError(f"environment variable {api_key_env} is not set")

    def complete(self, prompt: str) -> str:
        body = json.dumps({"model": self.model, "temperature": 0, "messages": [{"role": "user", "content": prompt}]}).encode()
        req = urllib.request.Request(f"{self.base_url}/chat/completions", data=body, method="POST",
                                     headers={"Content-Type": "application/json", "Authorization": f"Bearer {self.key}"})
        with urllib.request.urlopen(req, timeout=self.timeout) as r:
            return json.loads(r.read())["choices"][0]["message"]["content"]


# ------------------------------------------------------------------ validation
_NUM = re.compile(r"\d[\d,.]*")


def _numbers(s: str) -> set[str]:
    return {n.strip(".,") for n in _NUM.findall(s)}


def parse_situations(raw: str, source_text: str) -> tuple[list[str] | None, str | None]:
    """Returns (lines, None) when valid, else (None, reason). Never repairs an answer: a bad answer is rejected."""
    m = re.search(r"\[.*\]", raw, re.S)
    if not m:
        return None, "no_json_array"
    try:
        lines = json.loads(m.group(0))
    except ValueError:
        return None, "invalid_json"
    if not isinstance(lines, list) or not all(isinstance(x, str) for x in lines):
        return None, "not_a_list_of_strings"
    lines = [re.sub(r"\s+", " ", x).strip() for x in lines if x.strip()]
    if not 3 <= len(lines) <= 5:
        return None, f"wrong_count_{len(lines)}"
    if any(len(x.split()) > 30 for x in lines):
        return None, "line_too_long"
    invented = _numbers(" ".join(lines)) - _numbers(source_text)
    if invented:
        return None, f"invented_numbers_{sorted(invented)[:3]}"
    return lines, None


def parse_summary(raw: str, source_text: str) -> tuple[str | None, str | None]:
    text = re.sub(r"\s+", " ", raw).strip().strip('"')
    if not 40 <= len(text.split()) <= 160:
        return None, f"wrong_length_{len(text.split())}"
    invented = _numbers(text) - _numbers(source_text)
    if invented:
        return None, f"invented_numbers_{sorted(invented)[:3]}"
    return text, None


# ------------------------------------------------------------------ selection, estimate, run
@dataclass
class Eligible:
    version_id: str
    section_key: str
    section_sha256: str
    act: str
    no: str | None
    heading: str
    text: str


def eligible_sections(conn, act_like: str | None = None, limit: int | None = None, redo: bool = False) -> list[Eligible]:
    """Current, non-quarantined sections long enough to describe, that have no cached answer for this prompt version."""
    cur = conn.cursor()
    cache = "" if redo else """AND NOT EXISTS (SELECT 1 FROM situations x WHERE x.section_key = v.section_key
                                              AND x.section_sha256 = v.section_sha256 AND x.prompt_version = %s)"""
    args: list = [] if redo else [SITUATIONS_PROMPT_VERSION]
    act_sql = ""
    if act_like:
        act_sql, args = "AND a.title ILIKE %s", args + [f"%{act_like}%"]
    cur.execute(f"""SELECT v.version_id, v.section_key, v.section_sha256, a.title, s.section_no, coalesce(v.heading, s.heading, ''), v.text_clean
                    FROM section_versions v JOIN sections s USING (section_key) JOIN acts a ON a.act_id = s.act_id
                    WHERE v.is_current AND NOT s.quarantined AND NOT s.is_omitted_stub AND NOT s.is_schedule
                      AND v.text_clean IS NOT NULL AND length(btrim(v.text_clean)) >= %s AND v.section_sha256 IS NOT NULL
                      AND coalesce(v.heading, s.heading, '') !~* '^(short title|title and|extent|commencement|interpretation clause)'
                      {cache} {act_sql} ORDER BY v.section_key {('LIMIT ' + str(int(limit))) if limit else ''}""", [MIN_CLEAN_CHARS] + args)
    return [Eligible(*r) for r in cur.fetchall()]


def build_prompt(e: Eligible) -> str:
    return SITUATIONS_PROMPT.format(act=e.act, no=e.no or "", heading=e.heading, text=e.text[:MAX_INPUT_CHARS])


def estimate(items: list[Eligible], usd_per_m_input: float | None = None, usd_per_m_output: float | None = None) -> dict:
    """Calls nothing. Tokens are approximated as characters / 4; output is about 110 tokens per section."""
    tin = sum(len(build_prompt(e)) for e in items) // 4
    tout = 110 * len(items)
    out = {"sections": len(items), "input_tokens": tin, "output_tokens": tout}
    if usd_per_m_input is not None and usd_per_m_output is not None:
        out["estimated_usd"] = round(tin / 1e6 * usd_per_m_input + tout / 1e6 * usd_per_m_output, 2)
    return out


def run_situations(conn, provider: Provider, items: list[Eligible], max_errors: int = 5) -> dict:
    """One call per section; each result is stored as soon as it validates (resumable). Stops early when the
    provider keeps failing, so a bad key or an outage does not burn through the whole queue."""
    cur = conn.cursor()
    stats = {"stored": 0, "rejected": 0, "errors": 0, "reasons": {}}
    for e in items:
        try:
            raw = provider.complete(build_prompt(e))
        except Exception as exc:                                    # noqa: BLE001 - network / quota problems
            stats["errors"] += 1
            stats["reasons"]["provider_error"] = str(exc)[:120]
            if stats["errors"] >= max_errors:
                break
            continue
        lines, why = parse_situations(raw, f"{e.heading}\n{e.text}")
        if lines is None:
            stats["rejected"] += 1
            stats["reasons"][why] = stats["reasons"].get(why, 0) + 1
            continue
        cur.execute("""INSERT INTO situations (section_key, section_sha256, prompt_version, lines) VALUES (%s,%s,%s,%s)
                       ON CONFLICT DO NOTHING""", (e.section_key, e.section_sha256, SITUATIONS_PROMPT_VERSION, lines))
        conn.commit()
        stats["stored"] += 1
    return stats


def run_summary(conn, provider: Provider, act_id: str) -> tuple[str | None, str | None]:
    cur = conn.cursor()
    cur.execute("SELECT a.title, v.content_sha256 FROM acts a JOIN act_versions v USING (act_id) WHERE a.act_id=%s AND v.version_no=a.current_version", (act_id,))
    row = cur.fetchone()
    if not row:
        return None, "act_not_found"
    title, content_sha = row
    cur.execute("SELECT 1 FROM act_summaries WHERE act_id=%s AND content_sha256=%s AND prompt_version=%s", (act_id, content_sha, SUMMARY_PROMPT_VERSION))
    if cur.fetchone():
        return None, "cached"
    cur.execute("""SELECT s.section_no, s.heading FROM sections s WHERE s.act_id=%s AND NOT s.is_schedule AND NOT s.is_omitted_stub
                   AND s.heading <> '' ORDER BY s.ordinal LIMIT 80""", (act_id,))
    heads = "\n".join(f"{n}. {h}" for n, h in cur.fetchall())
    summary, why = parse_summary(provider.complete(SUMMARY_PROMPT.format(act=title, headings=heads)), f"{title}\n{heads}")
    if summary is None:
        return None, why
    cur.execute("INSERT INTO act_summaries (act_id,content_sha256,prompt_version,summary) VALUES (%s,%s,%s,%s) ON CONFLICT DO NOTHING",
                (act_id, content_sha, SUMMARY_PROMPT_VERSION, summary))
    conn.commit()
    return summary, None
