"""Run every query in tests/evals/retrieval_test_queries.csv through the real search and write the results back into the same CSV.

  python tests/evals/run_retrieval_eval.py                  # all rows, results written back into the CSV (a backup goes to data/eval_backups/)
  python tests/evals/run_retrieval_eval.py --ids Q001 Q046  # only some rows
  python tests/evals/run_retrieval_eval.py --group clause   # only one group
  python tests/evals/run_retrieval_eval.py --no-write       # run and print the summary, leave the CSV untouched

Read-only on the database. Nothing is sent anywhere: the search and the embedding model run on this machine.

What it fills in (columns that already exist in the CSV): rank_of_expected, top1/top2/top3 act, section and similarity, pass, miss_reason.
Columns it adds at the end: top1_heading, expected_act_rank, expectation_parsed, vector_* (for rows whose mode says "and vector"), run_at.
It never edits your own columns (id, group, text, mode, contract_profile, expected_*, in_corpus_guess, my_confidence, notes, comments).

How a row is judged (the `expectation_parsed` column shows what the script understood, so you can check it):
  find       an expected Act (and section when one is given) must appear in the top `--pass-rank` results (default 3). The rank where it
             first appears in the top 10 is written to rank_of_expected (">10" when it does not). When the CSV gives no usable section
             ("weekly / daily hours"), the check is at Act level and says so.
  none       the query should find nothing relevant (out of scope, boilerplate, outside the database). Search always returns something, so the
             check is the similarity of the top result: pass when it is below `--not-found-sim` (default 0.55, a provisional cut, see the
             summary for the real spread), or when the top 3 contain an Act the CSV says is acceptable.
  known_gap  the section is not (or only as a stub) in the corpus. Pass when search does not present that Act's section as a real section.
  n/a        retrieval alone cannot judge it (for example "no clear statute expected"); recorded, not scored.
Similarity is the cosine similarity between the query and the section's vector (best chunk for long sections), computed here, because
search() does not return it.
"""
import argparse
import csv
import datetime
import io
import re
import shutil
import statistics
import sys
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

DEFAULT_CSV = ROOT / "tests" / "evals" / "retrieval_test_queries.csv"
RESULT_COLS = ["rank_of_expected", "top1_act", "top1_section", "top1_similarity", "top2_act", "top2_section", "top2_similarity",
               "top3_act", "top3_section", "top3_similarity", "pass", "miss_reason"]
NEW_COLS = ["top1_heading", "expected_act_rank", "expectation_parsed", "vector_rank_of_expected", "vector_top1_act", "vector_top1_section",
            "vector_top1_similarity", "vector_pass", "run_at"]


# ------------------------------------------------------------------ parsing the free-text expectations
def norm(s: str) -> str:
    """Lowercase letters and digits only, without a leading 'the': 'THE CONTRACT ACT, 1872' and 'Contract Act 1872' compare equal."""
    s = re.sub(r"^\s*the\s+", "", (s or "").lower())
    return re.sub(r"[^a-z0-9]+", "", s)


def norm_sec(s: str) -> str:
    return re.sub(r"[^A-Z0-9]+", "", (s or "").upper())


_ACT_SPLIT = re.compile(r"\s*/\s*|\s*;\s*|\s+\+\s*|\s+or\s+", re.I)
_SEC = re.compile(r"\bss?\.\s*([0-9]+[A-Za-z]*(?:-[A-Za-z])?)(?:\s*[-–]\s*([0-9]{1,4}))?", re.I)


def initials(act: str) -> str:
    return "".join(w[0] for w in re.findall(r"[A-Za-z]+", act) if w.lower() not in ("of", "the", "and", "for", "to")).lower()


def split_acts(text: str) -> list[str]:
    """Act names as written, split at '/', ';', '+' or ' or ' OUTSIDE parentheses. Parentheses are kept because they can belong to the
    title ("(Restriction)") or be a note ("(hours)", "(Islamabad and/or 1929)"); variants() below tries both readings."""
    parts, depth, cur, i, t = [], 0, "", 0, text or ""
    while i < len(t):
        ch = t[i]
        depth += (ch == "(") - (ch == ")")
        sep = depth == 0 and (ch in "/;+" or (t[i:i + 4].lower() == " or " and cur.strip()))
        if sep:
            parts.append(cur)
            cur = ""
            i += 4 if ch == " " else 1
            continue
        cur += ch
        i += 1
    parts.append(cur)
    out = []
    for part in parts:
        part = part.strip(" .,")
        if part and not re.search(r"notification|^\(?none\)?$", part, re.I):
            out.append(part)
    return out


def variants(act: str) -> tuple:
    """Two readings of an expected Act name: with the parenthetical text kept as part of the title, and without it."""
    a = norm(re.sub(r"[()]", " ", act))
    b = norm(re.sub(r"\([^)]*\)", " ", act))
    return tuple(dict.fromkeys(x for x in (a, b) if x))


def parse_sections(text: str) -> list[tuple[str, object]]:
    """Segments split on ';'. Each is (hint, spec): spec = a set of normalised section numbers, 'SCHEDULE', or None (nothing usable)."""
    segs = []
    for seg in re.split(r"\s*;\s*", text or ""):
        seg = seg.strip()
        if not seg:
            continue
        nums: set[str] = set()
        for m in _SEC.finditer(seg):
            a, b = m.group(1), m.group(2)
            if b and a.isdigit() and b.isdigit() and 0 < int(b) - int(a) <= 60:       # ss.106-116
                nums.update(str(i) for i in range(int(a), int(b) + 1))
            else:
                nums.add(norm_sec(a))
        hint = re.sub(r"\bss?\.\s*[0-9A-Za-z\-–, /]*", " ", seg)
        hint = re.sub(r"\([^)]*\)", " ", hint).strip(" ,.-")
        if nums:
            segs.append((hint, nums))
        elif re.search(r"\bschedule\b|\bart\.", seg, re.I):
            segs.append((hint, "SCHEDULE"))
        else:
            segs.append((hint, None))
    return segs


@dataclass
class Expectation:
    kind: str                                                  # find | none | known_gap | na
    items: list = field(default_factory=list)                  # [(act_norm, spec)] spec: None = Act level, 'SCHEDULE', or set of section numbers
    labels: list = field(default_factory=list)                 # readable act names, same order as items
    accept: list = field(default_factory=list)                 # Acts that are an acceptable answer for a 'none' row (act_norm)
    queried_section: str | None = None                         # known_gap rows
    act_level_only: bool = False

    def describe(self) -> str:
        if self.kind == "na":
            return "n/a: retrieval alone cannot judge this row"
        if self.kind == "none":
            return "expects nothing relevant" + (f" (acceptable: {', '.join(v[-1] for v in self.accept)})" if self.accept else "")
        parts = []
        for (a, spec), label in zip(self.items, self.labels):
            if spec is None:
                s = "Act level only"
            elif spec == "SCHEDULE":
                s = "a schedule"
            else:
                s = "s." + "/".join(sorted(spec))
            parts.append(f"{label}: {s}")
        head = "known gap, must not appear as a real section: " if self.kind == "known_gap" else "find: "
        return head + " | ".join(parts) + (f" (section {self.queried_section})" if self.queried_section else "")


def parse_expectation(row: dict) -> Expectation:
    group = (row.get("group") or "").strip()
    verdict = (row.get("expected_verdict") or "").strip()
    ea = (row.get("expected_act") or "").strip()
    es = (row.get("expected_section") or "").strip()
    inner = ea[1:-1].strip() if ea.startswith("(") and ea.endswith(")") else None
    if group == "known_gap" or es.upper().startswith("NOT IN CORPUS"):
        acts = split_acts(ea)
        m = re.search(r"\bsection\s+([0-9]+[A-Za-z]*)", row.get("text") or "", re.I)
        return Expectation("known_gap", [(variants(a), None) for a in acts], acts, queried_section=norm_sec(m.group(1)) if m else None)
    if verdict in ("no_relevant_law_found", "outside_database"):
        accept = []
        if inner and inner.lower().startswith("none"):
            accept = [variants(a) for a in split_acts(re.sub(r"^none\s*(or)?", "", inner, flags=re.I))]
        return Expectation("none", accept=accept)
    if not ea or (inner is not None and inner.lower().startswith(("none", "no clear"))):
        return Expectation("na")
    acts = split_acts(ea)
    if not acts:
        return Expectation("na")
    segs = parse_sections(es)
    items: list = []
    if not segs:
        items = [(variants(a), None) for a in acts]
    elif len(segs) == 1:
        items = [(variants(a), segs[0][1]) for a in acts]
    elif len(segs) == len(acts):
        assigned: dict[int, object] = {}
        used = set()
        for si, (hint, spec) in enumerate(segs):                    # segments that name their Act ("Registration s.17", "TPA s.107")
            h = norm(hint.split()[0]) if hint.split() else ""          # first word: "Registration", "TPA", "SGA remedies" -> "sga"
            for ai, a in enumerate(acts):
                if ai not in assigned and len(h) >= 3 and (any(h in v for v in variants(a)) or h == initials(a)):
                    assigned[ai] = spec
                    used.add(si)
                    break
        rest = [spec for si, (hint, spec) in enumerate(segs) if si not in used]
        for ai in range(len(acts)):                                 # the others go to the Acts still unassigned, in order
            if ai not in assigned and rest:
                assigned[ai] = rest.pop(0)
        items = [(variants(a), assigned.get(ai)) for ai, a in enumerate(acts)]
    else:
        specs = [s for _, s in segs if isinstance(s, set)]
        union = set().union(*specs) if specs else None
        items = [(variants(a), union) for a in acts]
    return Expectation("find", items, acts, act_level_only=all(spec is None for _, spec in items))


# ------------------------------------------------------------------ matching a result against an expectation
def act_matches(title: str, act_variants) -> bool:
    t = norm(title)
    for v in ([act_variants] if isinstance(act_variants, str) else act_variants):
        if v in t:
            return True
        stripped = re.sub(r"(18|19|20)\d\d$", "", v)                 # tolerate a missing year
        if stripped and stripped != v and stripped in t:
            return True
    return False


def result_hits(res: dict, exp: Expectation) -> bool:
    for act_norm, spec in exp.items:
        if not act_matches(res["act_title"], act_norm):
            continue
        if spec is None:
            return True
        if spec == "SCHEDULE":
            if res.get("is_schedule"):
                return True
        elif not res.get("is_schedule") and norm_sec(res.get("section_no") or "") in spec:
            return True
    return False


def rank_of(results: list[dict], exp: Expectation, act_only: bool = False) -> int | None:
    for i, r in enumerate(results, 1):
        if act_only:
            if any(act_matches(r["act_title"], a) for a, _ in exp.items):
                return i
        elif result_hits(r, exp):
            return i
    return None


def section_label(r: dict) -> str:
    if r.get("is_schedule") or not r.get("section_no"):
        return "SCH: " + (r.get("heading") or "")[:40]
    return str(r["section_no"])


# ------------------------------------------------------------------ database helpers (read-only)
def decorate(conn, results: list[dict], qvec: str) -> list[dict]:
    """Add the fields search() does not return: raw cosine similarity (best chunk for long sections), is_schedule, is_omitted_stub, text length."""
    if not results:
        return results
    vids = [r["version_id"] for r in results]
    cur = conn.cursor()
    cur.execute("""SELECT v.version_id, s.is_schedule, s.is_omitted_stub, coalesce(length(v.text_clean), 0), 1 - (v.embedding <=> %s::vector)
                   FROM section_versions v JOIN sections s USING (section_key) WHERE v.version_id = ANY(%s)""", (qvec, vids))
    info = {r[0]: r[1:] for r in cur.fetchall()}
    cur.execute("""SELECT version_id, max(1 - (embedding <=> %s::vector)) FROM section_chunks WHERE version_id = ANY(%s) AND embedding IS NOT NULL GROUP BY version_id""",
                (qvec, vids))
    chunk_sim = dict(cur.fetchall())
    for r in results:
        sch, stub, length, whole = info.get(r["version_id"], (False, False, 0, None))
        sims = [x for x in (whole, chunk_sim.get(r["version_id"])) if x is not None]
        r.update(is_schedule=sch, is_stub=bool(stub) or length < 40, text_len=length, sim=max(sims) if sims else None)
    return results


def direct_vector_top1(conn, qvec: str) -> tuple[str, float] | None:
    cur = conn.cursor()
    cur.execute("""SELECT section_key, sim FROM (
                     SELECT s.section_key, 1 - (v.embedding <=> %s::vector) AS sim FROM section_versions v JOIN sections s USING (section_key)
                     WHERE v.is_current AND v.embedding IS NOT NULL ORDER BY v.embedding <=> %s::vector LIMIT 1) a
                   UNION ALL
                   SELECT section_key, sim FROM (
                     SELECT section_key, 1 - (embedding <=> %s::vector) AS sim FROM section_chunks WHERE embedding IS NOT NULL ORDER BY embedding <=> %s::vector LIMIT 1) b
                   ORDER BY sim DESC LIMIT 1""", (qvec, qvec, qvec, qvec))
    r = cur.fetchone()
    return (r[0], float(r[1])) if r else None


class ActIndex:
    """All Acts once, to explain a miss: is the law in the database, is the section there, is it a stub, has it a vector."""

    def __init__(self, conn):
        self.conn = conn
        cur = conn.cursor()
        cur.execute("SELECT act_id, title, CASE WHEN jsonb_typeof(load_notes) = 'object' THEN load_notes END FROM acts")
        self.acts = [(a, t, n or {}) for a, t, n in cur.fetchall()]

    def find(self, act_norm: str) -> list[tuple]:
        return [x for x in self.acts if act_matches(x[1], act_norm)]

    def sections(self, act_id: str) -> list[tuple]:
        cur = self.conn.cursor()
        cur.execute("""SELECT s.section_no, s.is_schedule, s.is_omitted_stub, coalesce(length(v.text_clean), 0), (v.embedding IS NOT NULL OR v.chunked)
                       FROM sections s JOIN section_versions v USING (section_key) WHERE s.act_id = %s AND v.is_current""", (act_id,))
        return cur.fetchall()


def explain_miss(exp: Expectation, index: ActIndex, deep_auto: list[dict], deep_vec: list[dict]) -> str:
    """Why the expected section is not in the top 10. Checked in this order: law absent, section absent/stub/no vector, ranking, wording."""
    for (act_norm, spec), label in zip(exp.items, exp.labels):
        acts = index.find(act_norm)
        if not acts:
            return f"law_not_in_db (no loaded Act matches '{label}')"
        if isinstance(spec, set):
            found = False
            for act_id, title, notes in acts:
                secs = [s for s in index.sections(act_id) if norm_sec(s[0] or "") in spec and not s[1]]
                if secs:
                    found = True
                    if all(s[2] or s[3] < 40 for s in secs):
                        return f"stub_or_empty_section ({title}, s.{'/'.join(sorted(spec))})"
                    if not any(s[4] for s in secs):
                        return f"no_vector ({title}, s.{'/'.join(sorted(spec))})"
                gaps = {norm_sec(x) for x in ((notes.get("source_gaps") or {}).get("numbers") or [])}
                if not secs and spec & gaps:
                    return f"section_not_in_db_known_gap ({title}: listed in the contents, absent from the PDF)"
            if not found:
                return f"section_not_in_db (the Act is loaded but has no section {'/'.join(sorted(spec))})"
    r = rank_of(deep_auto, exp)
    if r:
        return f"ranking (found at rank {r} of {len(deep_auto)} in auto mode)"
    r = rank_of(deep_vec, exp)
    if r:
        return f"ranking_vector_only (found at rank {r} of {len(deep_vec)} by meaning, not in keyword/auto top {len(deep_auto)})"
    ar = rank_of(deep_auto, exp, act_only=True)
    if ar:
        return f"right_act_wrong_section (the Act first appears at rank {ar}; the expected section is not in the top {len(deep_auto)})"
    return f"wording_gap (not in the top {len(deep_auto)} in auto mode nor the top {len(deep_vec)} by meaning)"


# ------------------------------------------------------------------ judging one row
def sim_str(x) -> str:
    return "" if x is None else f"{x:.3f}"


def judge(row: dict, exp: Expectation, results: list[dict], pass_rank: int, not_found_sim: float, qvec_top: tuple | None, no_latin: bool) -> dict:
    """Returns the cells to write: rank_of_expected, pass, miss_reason (without the top-3 cells)."""
    out = {"rank_of_expected": "", "pass": "n/a", "miss_reason": ""}
    top1_sim = results[0]["sim"] if results and results[0].get("sim") is not None else (qvec_top[1] if qvec_top else None)
    if exp.kind == "na":
        out["miss_reason"] = "not scored: retrieval alone cannot judge this row"
        return out
    if not results:
        out["pass"] = "yes" if exp.kind in ("none", "known_gap") else "no"
        out["miss_reason"] = ("" if out["pass"] == "yes" else
                              "no_results_returned" + (" (the query has no Latin words, and search() skips such queries entirely, even in vector mode)" if no_latin else ""))
        if no_latin and qvec_top:
            out["miss_reason"] += f"; a direct vector query would return {qvec_top[0]} (similarity {qvec_top[1]:.3f})"
        return out
    if exp.kind == "none":
        accepted = any(act_matches(r["act_title"], a) for r in results[:3] for a in exp.accept) if exp.accept else False
        ok = (top1_sim is not None and top1_sim < not_found_sim) or accepted
        out["pass"] = "yes" if ok else "no"
        if not ok:
            out["miss_reason"] = f"confident_match_for_out_of_scope (top similarity {sim_str(top1_sim)} >= {not_found_sim})"
        return out
    if exp.kind == "known_gap":
        bad = [r for r in results[:10] if any(act_matches(r["act_title"], a) for a, _ in exp.items)
               and exp.queried_section and norm_sec(r.get("section_no") or "") == exp.queried_section and not r.get("is_stub")]
        out["pass"] = "no" if bad else "yes"
        if bad:
            out["miss_reason"] = f"returned_as_a_real_section ({bad[0]['act_title']} s.{bad[0]['section_no']})"
        return out
    r = rank_of(results, exp)
    out["rank_of_expected"] = str(r) if r else ">10"
    out["pass"] = "yes" if r and r <= pass_rank else "no"
    return out


# ------------------------------------------------------------------ CSV in and out
def read_csv(path: Path) -> tuple[list[dict], list[str], dict]:
    raw = path.read_bytes()
    meta = {"bom": raw[:3] == b"\xef\xbb\xbf", "newline": "\r\n" if b"\r\n" in raw else "\n"}
    reader = csv.DictReader(io.StringIO(raw.decode("utf-8-sig"), newline=""))
    return list(reader), list(reader.fieldnames or []), meta


def write_csv(path: Path, rows: list[dict], fields: list[str], meta: dict) -> None:
    buf = io.StringIO(newline="")
    w = csv.DictWriter(buf, fieldnames=fields, lineterminator=meta["newline"], quoting=csv.QUOTE_MINIMAL, extrasaction="ignore")
    w.writeheader()
    w.writerows(rows)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_bytes((b"\xef\xbb\xbf" if meta["bom"] else b"") + buf.getvalue().encode("utf-8"))
    tmp.replace(path)


# ------------------------------------------------------------------ summary
def summarise(rows: list[dict], not_found_sim: float) -> str:
    def f(x):
        try:
            return float(x)
        except (TypeError, ValueError):
            return None
    by: dict[str, list[dict]] = {}
    for r in rows:
        by.setdefault(r["group"], []).append(r)
    lines = ["Group            rows  scored  pass   recall@1  recall@3  recall@10   MRR"]
    all_find = []
    for g, rs in by.items():
        scored = [r for r in rs if r.get("pass") in ("yes", "no")]
        passed = [r for r in scored if r["pass"] == "yes"]
        find = [r for r in rs if r.get("rank_of_expected") not in ("", None)]
        ranks = [int(r["rank_of_expected"]) if r["rank_of_expected"].isdigit() else None for r in find]
        all_find += ranks
        n = len(find)
        rec = lambda k: (sum(1 for x in ranks if x and x <= k) / n) if n else None
        mrr = (sum(1 / x for x in ranks if x) / n) if n else None
        fmt = lambda x: "   -  " if x is None else f"{x:6.2f}"
        lines.append(f"{g:<16} {len(rs):>4}  {len(scored):>6}  {len(passed):>4}   {fmt(rec(1))}    {fmt(rec(3))}     {fmt(rec(10))}   {fmt(mrr)}")
    n = len(all_find)
    if n:
        lines.append(f"{'ALL find-rows':<16} {n:>4}  recall@1 {sum(1 for x in all_find if x and x <= 1) / n:.2f}  @3 {sum(1 for x in all_find if x and x <= 3) / n:.2f}  "
                     f"@10 {sum(1 for x in all_find if x and x <= 10) / n:.2f}  MRR {sum(1 / x for x in all_find if x) / n:.3f}")
    hit_sims = [f(r["top1_similarity"]) for r in rows if r.get("rank_of_expected") == "1" and f(r["top1_similarity"]) is not None]
    none_sims = [f(r["top1_similarity"]) for r in rows if (r.get("expectation_parsed") or "").startswith("expects nothing") and f(r["top1_similarity"]) is not None]
    lines.append("")
    if hit_sims:
        lines.append(f"Top-1 similarity when the expected section was rank 1 (n={len(hit_sims)}): min {min(hit_sims):.3f}, median {statistics.median(hit_sims):.3f}, max {max(hit_sims):.3f}")
    if none_sims:
        lines.append(f"Top-1 similarity for rows that should find nothing   (n={len(none_sims)}): min {min(none_sims):.3f}, median {statistics.median(none_sims):.3f}, max {max(none_sims):.3f}")
        if hit_sims:
            lines.append(f"A 'not found' cut between {max(none_sims):.3f} and {min(hit_sims):.3f} would separate these rows perfectly" if max(none_sims) < min(hit_sims)
                         else f"The two ranges OVERLAP ({min(hit_sims):.3f}..{max(hit_sims):.3f} vs {min(none_sims):.3f}..{max(none_sims):.3f}): no single similarity cut separates them; the cut used here was {not_found_sim}")
    reasons: dict[str, int] = {}
    for r in rows:
        if r.get("pass") == "no" and r.get("miss_reason"):
            key = re.split(r"[ (:]", r["miss_reason"], 1)[0]
            reasons[key] = reasons.get(key, 0) + 1
    if reasons:
        lines.append("Failures by reason: " + ", ".join(f"{k} {v}" for k, v in sorted(reasons.items(), key=lambda kv: -kv[1])))
    return "\n".join(lines)


# ------------------------------------------------------------------ main
def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--csv", default=str(DEFAULT_CSV))
    ap.add_argument("--ids", nargs="*")
    ap.add_argument("--group")
    ap.add_argument("--pass-rank", type=int, default=3)
    ap.add_argument("--not-found-sim", type=float, default=0.55)
    ap.add_argument("--no-diagnose", action="store_true", help="skip the extra searches that explain a miss")
    ap.add_argument("--no-write", action="store_true")
    ap.add_argument("--out", help="write to this file instead of the input CSV")
    a = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    import os
    os.environ.setdefault("TQDM_DISABLE", "1")

    from backend.database.postgresql import connect, vector_literal
    from backend.modules.legal_intelligence.corpus_indexing.pipeline.embed import Embedder
    from backend.modules.legal_intelligence.corpus_indexing.pipeline.query import search

    path = Path(a.csv)
    rows, fields, meta = read_csv(path)
    for c in RESULT_COLS + NEW_COLS:
        if c not in fields:
            fields.append(c)
    try:
        conn = connect(autocommit=True)
        conn.set_session(readonly=True, autocommit=True)
        conn.cursor().execute("SELECT 1")
    except Exception as e:  # noqa: BLE001
        print("Cannot reach the database (is Docker running? `docker compose up -d postgres`):", str(e).splitlines()[0])
        return 2
    emb = Embedder()
    index = ActIndex(conn)
    now = datetime.datetime.now().isoformat(timespec="seconds")
    todo = [r for r in rows if (not a.ids or r["id"] in a.ids) and (not a.group or r["group"] == a.group)]
    print(f"{len(todo)} of {len(rows)} rows; pass = expected result in the top {a.pass_rank}; 'not found' cut = similarity {a.not_found_sim}\n")

    for i, row in enumerate(todo, 1):
        text = row["text"]
        exp = parse_expectation(row)
        qvec = vector_literal(emb.encode([text])[0])
        no_latin = not re.findall(r"[A-Za-z0-9]{2,}", text)
        res = decorate(conn, search(conn, text, emb, mode="auto", limit=10), qvec)
        qtop = direct_vector_top1(conn, qvec)
        cells = judge(row, exp, res, a.pass_rank, a.not_found_sim, qtop, no_latin)
        for k in range(3):
            r = res[k] if k < len(res) else None
            row[f"top{k + 1}_act"] = r["act_title"] if r else ""
            row[f"top{k + 1}_section"] = section_label(r) if r else ""
            row[f"top{k + 1}_similarity"] = sim_str(r["sim"]) if r else ""
        row["top1_heading"] = (res[0].get("heading") or "") if res else ""
        row["expectation_parsed"] = exp.describe()
        ar = rank_of(res, exp, act_only=True) if exp.kind == "find" else None
        row["expected_act_rank"] = str(ar) if ar else (">10" if exp.kind == "find" else "")
        row.update(cells)
        if exp.kind == "find" and row["pass"] == "no" and not a.no_diagnose:
            r = rank_of(res, exp)
            if r:
                row["miss_reason"] = f"found_at_rank_{r}_below_the_pass_cut (rank {r}, cut {a.pass_rank})"
            elif not res:
                pass
            else:
                deep = search(conn, text, emb, mode="auto", limit=50)
                deepv = search(conn, text, emb, mode="vector", limit=100)
                row["miss_reason"] = explain_miss(exp, index, deep, deepv)
        if "vector" in (row.get("mode") or ""):
            vres = decorate(conn, search(conn, text, emb, mode="vector", limit=10), qvec)
            vc = judge(row, exp, vres, a.pass_rank, a.not_found_sim, qtop, no_latin)
            row["vector_rank_of_expected"] = vc["rank_of_expected"]
            row["vector_top1_act"] = vres[0]["act_title"] if vres else ""
            row["vector_top1_section"] = section_label(vres[0]) if vres else ""
            row["vector_top1_similarity"] = sim_str(vres[0]["sim"]) if vres else ""
            row["vector_pass"] = vc["pass"]
        row["run_at"] = now
        print(f"{row['id']} [{row['group']}] pass={row['pass']:<3} rank={row['rank_of_expected'] or '-':<4} top1={row['top1_act'][:34]} {row['top1_section'][:14]} ({row['top1_similarity']})"
              + (f"  <- {row['miss_reason'][:90]}" if row["pass"] == "no" and row["miss_reason"] else ""))

    summary = summarise(todo, a.not_found_sim)
    print("\n" + summary)
    if a.no_write:
        print("\n--no-write: the CSV was not changed")
        return 0
    out = Path(a.out) if a.out else path
    if out == path:
        backup = ROOT / "data" / "eval_backups" / f"{path.stem}.{datetime.datetime.now():%Y%m%d_%H%M%S}{path.suffix}"
        backup.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, backup)
        print(f"\nbackup of the original: {backup.relative_to(ROOT)}")
    write_csv(out, rows, fields, meta)
    summ = ROOT / "data" / "retrieval_eval_summary.txt"
    summ.parent.mkdir(parents=True, exist_ok=True)
    summ.write_text(f"{now}\npass rank {a.pass_rank}, not-found similarity cut {a.not_found_sim}\n\n{summary}\n", encoding="utf-8")
    print(f"results written to {out.relative_to(ROOT) if out.is_relative_to(ROOT) else out}; summary also in data/retrieval_eval_summary.txt")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
