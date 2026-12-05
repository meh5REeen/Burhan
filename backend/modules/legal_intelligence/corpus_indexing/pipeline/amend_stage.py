"""Stage 6 driver: links markers to footnotes by (page, number), builds amendment records, section
version chains and hashes for one Act. Pure functions over the JSON that earlier stages wrote.

Order of the version chain follows the plan: effective_from, then enacted_on, then marker number
(footnote numbers follow page position, not chronology). Intervals are half-open [valid_from, valid_to).
"""
import re

from . import config
from .amendments import (
    MONTHS, Node, _iso, build_amendment, canonical, clean, content_hash, parse_brackets, section_hash, tidy)

_AMENDMENT_TYPES = {"substituted", "inserted", "omitted", "repealed", "mixed", "renumbered"}
_CHILD_LINE = re.compile(r"^\(\s*(\d{1,3}[A-Z]?|[a-z]{1,3}|[ivxl]{1,5}|[A-Z])\s*\)|^(Provided|Explanation|Illustration)", re.I)
_ASSENT = re.compile(r"(\d{1,2})(?:st|nd|rd|th)?\s+([A-Z][a-z]+),?\s+(\d{4})")
_MARK = re.compile(r"⟦(\d{1,3})⟧")


def act_id_for(ingest: dict) -> str:
    stem = re.sub(r"\.pdf$", "", ingest["file"], flags=re.I)
    return re.sub(r"[^A-Za-z0-9]+", "_", stem).strip("_").upper()


def _fn_index(fn_report: dict) -> tuple[dict, dict]:
    by_key: dict[tuple[int, int], dict] = {}
    dups: dict[tuple[int, int], int] = {}
    for p in fn_report["pages"]:
        for f in p["footnotes"]:
            k = (p["page"], f["number"])
            if k in by_key:
                dups[k] = dups.get(k, 1) + 1
                continue
            by_key[k] = f
    return by_key, dups


def _resolve(page: int, n: int, by_key: dict, alias: dict | None = None):
    if (page, n) in by_key:
        return (page, n), by_key[(page, n)]
    if alias and (page, n) in alias:                         # footnote printed on the neighbouring page (see _adjacent_aliases)
        return alias[(page, n)], by_key[alias[(page, n)]]
    nxt = by_key.get((page + 1, n))
    if nxt and nxt.get("overflow_from_previous_page"):        # the footnote spills onto the next page
        return (page + 1, n), nxt
    return None, None


def _line_labels(text: str) -> list[tuple[int, str]]:
    out, off = [], 0
    for line in text.split("\n"):
        m = _CHILD_LINE.match(line)
        if m:
            out.append((off, (m.group(1) or m.group(2)).strip()))
        off += len(line) + 1
    return out


def _label_at(labels, pos):
    cur = None
    for off, lab in labels:
        if off <= pos:
            cur = lab
        else:
            break
    return cur


def _collect(node: Node, out: list) -> None:
    for c in node.children:
        if isinstance(c, Node):
            out.append((c, node))
            _collect(c, out)


def process_unit(unit_key: str, label: str, text: str, refs: list, default_page: int, by_key: dict,
                 whole_wrapped: bool = False, alias: dict | None = None) -> dict:
    root, issues = parse_brackets(text, refs, default_page)
    pairs: list = []
    _collect(root, pairs)
    labels = _line_labels(text)
    nodes, omit, used_fn = [], set(), []
    for i, (n, parent) in enumerate(pairs):
        if n.kind == "plain":
            continue                                           # editorial bracket: text only, not an amendment
        key, fn = _resolve(n.page, n.marker, by_key, alias)
        lab = _label_at(labels, n.start)
        rec = {
            "id": f"{unit_key}#{i}", "unit": unit_key, "marker": n.marker, "page": n.page, "kind": n.kind,
            "depth": n.depth, "parent_marker": parent.marker if parent.kind != "root" and parent.marker else None,
            "span_start": n.start, "span_end": n.end, "span_text": text[n.start:n.end][:300], "closed": n.closed,
            "applies_to": label + (f"({lab})" if lab else ""),
            "scope": ("whole_section" if (whole_wrapped and n.start == 0 and n.end == len(text))
                      else ("point" if n.kind == "point" else "span" if n.closed else "span_open_end")),   # span_open_end: the source never closes it
            "linked": fn is not None, "footnote_page": key[0] if key else None,
        }
        if fn is not None:
            used_fn.append(key)
            if key != (n.page, n.marker):
                rec["footnote_found_on_adjacent_page"] = True
            rec["footnote_text"] = fn["text"]
            rec["footnote_verbatim"] = fn["verbatim"]
            rec.update(build_amendment(fn["text"]))
            if rec["removes_content"] and n.kind == "amend":
                omit.add((n.page, n.marker))
        else:
            rec["type"] = "unlinked"
            issues.append({"kind": "marker_without_footnote", "marker": n.marker, "page": n.page})
        nodes.append(rec)
    last_auth: dict[int, dict] = {}                            # 'ibid' inherits the previous authority on the same page
    for rec in sorted(nodes, key=lambda r: (r["page"], r["marker"] or 0)):
        if not rec.get("linked"):
            continue
        if rec.get("ibid") and rec["page"] in last_auth:
            src = last_auth[rec["page"]]
            for f in ("authority", "instrument_year", "enacted_on", "enacted_precision"):
                if rec.get(f) is None:
                    rec[f] = src.get(f)
            rec["authority_inherited"] = True
        elif rec.get("authority"):
            last_auth[rec["page"]] = rec
    return {"key": unit_key, "verbatim": text, "clean": tidy(clean(root, omit)), "clean_keep": tidy(clean(root, omit, True)), "nodes": nodes, "issues": issues,
            "brackets_ok": not any(i["kind"] in ("unbalanced_close", "unclosed_bracket") for i in issues),
            "footnotes_used": sorted(set(used_fn))}


def _assent_date(preamble: list[dict]):
    for b in preamble:
        if b["kind"] == "ASSENT_DATE":
            m = _ASSENT.search(b["text"])
            if m and m.group(2).lower() in MONTHS:
                iso = _iso(int(m.group(3)), MONTHS[m.group(2).lower()], int(m.group(1)))
                if iso:
                    return {"date": iso, "precision": "day", "source": "assent_date"}
    return None


def _version_chain(section_key: str, unit: dict, assent, clean_text: str) -> list[dict]:
    events: dict = {}
    for r in unit["nodes"]:
        if r.get("type") in _AMENDMENT_TYPES:
            events.setdefault((r["page"], r["marker"]), r)             # one event per footnote
    def start_of(ev):
        """The date that becomes the version's valid_from, and where it came from."""
        if ev["effective_from"]:
            return ev["effective_from"], "day", "effective_from"
        if ev["enacted_on"]:
            return ev["enacted_on"], ev["enacted_precision"], "enacted_on_fallback"
        return None, None, "unknown"

    def before_enactment(ev) -> bool:
        """A footnote can cite an OLDER instrument (e.g. the Act it replaced). An amendment cannot predate
        the Act, so such a date is kept on the amendment record but not used to place a version."""
        d, _, _ = start_of(ev)
        return bool(d and assent and d[:4] < assent["date"][:4])

    def sort_key(ev):
        d, _, _ = start_of(ev)
        if d is None or before_enactment(ev):
            return ("9999", ev["page"], ev["marker"])                  # unknown position: after the dated ones
        # one timeline for everything: the date that starts the version (effective, else enacted);
        # year-only dates compare by the start of the year; ties fall back to enacted_on, then marker
        return (d if len(d) > 4 else d + "-01-01", ev["enacted_on"] or "", ev["page"], ev["marker"])

    ordered = sorted(events.values(), key=sort_key)
    total = len(ordered) + 1
    versions = []
    for i in range(total):
        cur = i == total - 1
        if i == 0:
            vf, vp, vs = (assent["date"], assent["precision"], assent["source"]) if assent else (None, None, "unknown")
            change, amend_id = "as_enacted", None
        else:
            ev = ordered[i - 1]
            vf, vp, vs = start_of(ev)
            if before_enactment(ev):
                vf, vp, vs = None, None, "date_before_enactment_not_used"
            change, amend_id = ev["type"], ev["id"]
        versions.append({
            "version_id": f"{section_key}:v{i + 1}", "version_no": i + 1, "valid_from": vf, "valid_from_precision": vp,
            "valid_from_source": vs, "valid_to": None, "valid_to_precision": None, "change_type": change,
            "amendment_id": amend_id, "supersedes": f"{section_key}:v{i}" if i else None,
            "superseded_by": None if cur else f"{section_key}:v{i + 2}",
            "text_known": cur,                       # a consolidated PDF only carries the current text
            "text_clean": clean_text if cur else None, "replaced_text": None, "is_current": cur,
            "interval_uncertain": False})
    for i in range(len(versions) - 1):               # half-open [valid_from, valid_to)
        nxt = versions[i + 1]
        versions[i]["valid_to"], versions[i]["valid_to_precision"] = nxt["valid_from"], nxt["valid_from_precision"]
        versions[i]["interval_uncertain"] = nxt["valid_from"] is None or versions[i]["valid_from"] is None
        if ordered[i].get("replaced_text"):
            versions[i]["replaced_text"] = ordered[i]["replaced_text"]   # words the footnote says were replaced
    return versions


def pair_cross_section_brackets(units: list[dict]) -> None:
    """A substitution can open '⟦n⟧[' in one section and close ']' at the end of a later one.
    Pair each unmatched close with the innermost still-open bracket from earlier units (LIFO).
    Only exact pairings are accepted; whatever stays unmatched remains flagged."""
    carry: list[tuple[str, int | None]] = []
    for u in units:
        closes = [i for i in u["issues"] if i["kind"] == "unbalanced_close"]
        n = min(len(closes), len(carry))
        for c in closes[:n]:
            opener_unit, marker = carry.pop()
            u["issues"].remove(c)
            u["issues"].append({"kind": "cross_section_close", "closes_marker": marker, "opened_in": opener_unit})
            op = next((x for x in units if x["key"] == opener_unit), None)
            if op:
                for i in list(op["issues"]):
                    if i["kind"] == "unclosed_bracket" and i.get("marker") == marker:
                        op["issues"].remove(i)
                        op["issues"].append({"kind": "cross_section_open", "marker": marker, "closed_in": u["key"]})
                        break
                for r in op["nodes"]:
                    if r.get("marker") == marker and not r.get("closed"):
                        r["spans_to_unit"] = u["key"]
                op["brackets_ok"] = not any(i["kind"] in ("unbalanced_close", "unclosed_bracket") for i in op["issues"])
        u["brackets_ok"] = not any(i["kind"] in ("unbalanced_close", "unclosed_bracket") for i in u["issues"])
        for i in u["issues"]:
            if i["kind"] == "unclosed_bracket":
                carry.append((u["key"], i.get("marker")))


def _opener_markers(s: dict) -> list:
    """Marker number for each unmatched heading opener (None for a plain '[')."""
    it = iter(s.get("heading_open_markers", []))
    return [next(it, None) if tok != "[" else None for tok in s.get("heading_open", [])]


def _process_act(structure: dict, fn_report: dict, ingest: dict, alias: dict | None = None) -> dict:
    aid = act_id_for(ingest)
    by_key, dup_fn = _fn_index(fn_report)
    assent = _assent_date(structure["preamble"])
    issues: list[dict] = []

    pre_text = "\n".join(b["text"] for b in structure["preamble"])
    pre_refs = [(int(n), b["page"]) for b in structure["preamble"] for n in _MARK.findall(b["text"])]
    pre_page = structure["preamble"][0]["page"] if structure["preamble"] else 1
    pre = process_unit("PREAMBLE", "preamble", pre_text, pre_refs, pre_page, by_key, alias=alias)
    off, spans = 0, []
    for b in structure["preamble"]:
        spans.append((off, off + len(b["text"]), b["kind"].lower()))
        off += len(b["text"]) + 1
    for r in pre["nodes"]:                                       # applies_to = kind of the block holding the span
        r["applies_to"] = next((k for a, z, k in spans if a <= r["span_start"] <= z), "preamble")

    units, section_hashes, used_all = [], [], set(map(tuple, pre["footnotes_used"]))
    for s in structure["sections"]:
        pref, prefrefs = "", []
        if s["wrapper_marker"]:
            pref, prefrefs = f"⟦{s['wrapper_marker']}⟧[", [(s["wrapper_marker"], s["page_start"])]
        elif s.get("number_marker"):
            pref, prefrefs = f"⟦{s['number_marker']}⟧", [(s["number_marker"], s["page_start"])]
        for tok, mk in zip(s.get("heading_open", []), _opener_markers(s)):   # '9. ⟦2⟧[* *' : opener in the heading, closer in the text
            pref += tok
            if mk is not None:
                prefrefs.append((mk, s["page_start"]))
        text = pref + s["text_verbatim"]
        refs = prefrefs + [(n, p) for n, p in s["marker_refs"]]
        u = process_unit(f"S{s['section_no']}", f"S{s['section_no']}", text, refs, s["page_start"], by_key,
                         whole_wrapped=bool(s["wholly_wrapped"]), alias=alias)
        for hi, hm in enumerate(s.get("heading_markers", [])):                  # markers printed inside the heading line
            key, fn = _resolve(s["page_start"], hm, by_key, alias)
            if fn:
                u["footnotes_used"].append(key)
                u["nodes"].append({"id": f"S{s['section_no']}#h{hi}_{hm}", "unit": u["key"], "marker": hm,
                                   "page": s["page_start"], "kind": "point", "applies_to": f"S{s['section_no']}:heading",
                                   "scope": "heading", "linked": True, "footnote_page": key[0], "depth": 0, "footnote_text": fn["text"],
                                   **build_amendment(fn["text"])})
        u.update({"section_no": s["section_no"], "section_key": f"{aid}:S{s['section_no']}", "ordinal": s["ordinal"]})
        fts = [by_key[tuple(k)]["text"] for k in sorted(set(map(tuple, u["footnotes_used"])))]
        u["section_sha256"] = section_hash(u["section_key"], text, fts)
        u["versions"] = _version_chain(u["section_key"], u, assent, u["clean"])
        u["amended"] = any(r.get("type") in _AMENDMENT_TYPES for r in u["nodes"])
        section_hashes.append((u["section_key"], u["section_sha256"]))
        used_all.update(map(tuple, u["footnotes_used"]))
        units.append(u)

    pair_cross_section_brackets(units)
    for u in units:      # an omission span the source never closes must not drop an unknown amount of text: keep the printed words
        if u["clean_keep"] != u["clean"] and any(n.get("removes_content") and not n.get("closed", True) and not n.get("spans_to_unit") for n in u["nodes"]):
            u["clean"] = u["clean_keep"]
            u["versions"][-1]["text_clean"] = u["clean_keep"]
            u["omission_unclosed_kept"] = True
    sched_page = min((sc["page"] for sc in structure["schedules"]), default=None)
    in_sched = {k for k in by_key if sched_page is not None and k[0] >= sched_page}
    unused = sorted(set(by_key) - used_all - in_sched)
    amend_nodes = [r for u in [pre] + units for r in u["nodes"] if r.get("type") in _AMENDMENT_TYPES]
    bound = None
    for r in amend_nodes:
        for cand, prec in ((r.get("enacted_on"), r.get("enacted_precision")), (r.get("effective_from"), "day")):
            if cand and (bound is None or (int(cand[:4]), len(cand)) > (int(bound["value"][:4]), len(bound["value"]))):
                bound = {"value": cand, "precision": prec}
    pre_fts = [by_key[tuple(k)]["text"] for k in sorted(set(map(tuple, pre["footnotes_used"])))]
    chash = content_hash(structure.get("title"), pre["verbatim"] + "\n" + "\n".join(pre_fts), section_hashes,
                         [sc["text_verbatim"] for sc in structure["schedules"]])
    for k, n in dup_fn.items():
        issues.append({"kind": "duplicate_footnote_number", "page": k[0], "number": k[1]})
    for k in unused:
        issues.append({"kind": "footnote_without_node", "page": k[0], "number": k[1]})
    for u in [pre] + units:
        for i in u["issues"]:
            issues.append({**i, "unit": u["key"]})
    types: dict[str, int] = {}
    for r in amend_nodes:
        types[r["type"]] = types.get(r["type"], 0) + 1
    return {
        "act_id": aid, "hash_spec": config.HASH_SPEC, "parser_version": config.PARSER_VERSION,
        "content_sha256": chash, "file_sha256": ingest["file_sha256"],
        "current_as_of": bound["value"] if bound else None,
        "current_as_of_precision": bound["precision"] if bound else None,
        "current_as_of_kind": "lower_bound" if bound else None,
        "assent_date": assent, "preamble": pre, "sections": units, "issues": issues,
        "summary": {"units": len(units), "nodes": sum(len(u["nodes"]) for u in [pre] + units),
                    "amendment_records": len(amend_nodes), "types": types,
                    "unbalanced_units": sum(not u["brackets_ok"] for u in [pre] + units),
                    "unlinked_markers": sum(1 for i in issues if i["kind"] == "marker_without_footnote"),
                    "footnotes_without_node": len(unused),
                    "with_effective_date": sum(1 for r in amend_nodes if r.get("effective_from")),
                    "with_enacted_on": sum(1 for r in amend_nodes if r.get("enacted_on"))},
    }


def _adjacent_aliases(result: dict) -> dict:
    """A marker at the foot of one page can have its footnote printed on the NEXT page (or, rarely, the previous one). Such a
    marker has no footnote on its own page. It is paired with the footnote of the same number on a neighbouring page only when
    that footnote is otherwise unused (an orphan) and the pairing is unique both ways. Anything ambiguous stays unlinked."""
    orphans = {(i["page"], i["number"]) for i in result["issues"] if i["kind"] == "footnote_without_node"}
    unlinked = {(r["page"], r["marker"]) for u in [result["preamble"]] + result["sections"] for r in u["nodes"] if r.get("type") == "unlinked"}
    cand = {k: [o for o in ((k[0] + 1, k[1]), (k[0] - 1, k[1])) if o in orphans] for k in unlinked}
    claims: dict[tuple, list] = {}
    for k, c in cand.items():
        if len(c) == 1:
            claims.setdefault(c[0], []).append(k)
    return {ks[0]: o for o, ks in claims.items() if len(ks) == 1}


def process_act(structure: dict, fn_report: dict, ingest: dict) -> dict:
    result = _process_act(structure, fn_report, ingest)
    alias = _adjacent_aliases(result)
    if alias:
        result = _process_act(structure, fn_report, ingest, alias)
        result["adjacent_page_links"] = len(alias)
    return result
