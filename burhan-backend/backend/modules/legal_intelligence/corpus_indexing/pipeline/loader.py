"""Stage 9 (load): write PASSED Acts into PostgreSQL. Idempotent; one SAVEPOINT per Act so one bad Act
never poisons the batch.

Re-ingest decision table (from the plan, keyed on CONTENT hash, never on the file hash):
  same file,    same content -> skip                      (action 'skipped_same')
  new file,     same content -> skip load, update last_seen   ('cosmetic_redownload')
  new file,     new content  -> candidate new version     ('new_version'): unchanged sections keep their
                                 version, changed sections get a new current version
  same file,    new content  -> the PARSER changed: reload in place under the new parser_version,
                                 not a new law version                  ('reparsed')
Legal time (valid_from / valid_to) and observation time (first_seen / last_seen) are separate columns.
"""
import json
import re
from pathlib import Path

from psycopg2.extras import Json, execute_values

from . import config
from .amendments import canonical, sha256

_MARK = re.compile(r"⟦\d{1,3}⟧")


def _rj(p: Path):
    return json.loads(p.read_text(encoding="utf-8"))


def _clean_schedule(text: str) -> str:
    return re.sub(r"[ \t]+", " ", _MARK.sub("", text)).strip()


def read_act(d: Path) -> dict:
    return {"dir": d, "ingest": _rj(d / "ingest.json"), "meta": _rj(d / "metadata.json"), "structure": _rj(d / "structure.json"),
            "footnotes": _rj(d / "footnotes.json"), "amend": _rj(d / "amendments.json"), "xrefs": _rj(d / "xrefs.json"),
            "gate": _rj(d / "gate.json"), "status": _rj(d / "stage_status.json")}


def decide(existing: list[dict], file_sha: str, content_sha: str) -> str:
    """existing = act_versions rows for this act, newest first."""
    if not existing:
        return "new_act"
    if any(r["content_sha256"] == content_sha for r in existing):
        return "skipped_same" if any(r["file_sha256"] == file_sha and r["content_sha256"] == content_sha for r in existing) else "cosmetic_redownload"
    if existing[0]["file_sha256"] == file_sha:
        return "reparsed"
    return "new_version"


def flag_map(gate: dict) -> dict[str, str]:
    """unit key ('S12') -> text_flag, from the gate's warnings (see gate.FLAG_CODES). The caveat is stored with the section."""
    from .gate import FLAG_CODES
    out: dict[str, list[str]] = {}
    for f in gate.get("warnings", []):
        if f["reason_code"] in FLAG_CODES:
            for k in f.get("unit_keys") or []:
                out.setdefault(k, []).append(f["reason_code"])
    return {k: ", ".join(sorted(set(v))) for k, v in out.items()}


def load_notes(gate: dict, quarantine: dict | None) -> dict | None:
    """What is missing or uncertain at Act level, stored in acts.load_notes: Act-level gaps (incomplete Acts), sections the contents
    page lists but the PDF does not contain (source gaps), and a preamble whose bracket or footnote is broken in the source."""
    notes = dict((quarantine or {}).get("act_level") or {})
    for f in gate.get("warnings", []):
        if f["reason_code"] == "contents_section_absent_from_pdf":
            notes["source_gaps"] = {"numbers": f.get("numbers", []), "count": f.get("count"), "meaning": "listed in the contents page, not present in the PDF body"}
        elif f["reason_code"] in ("bracket_mismatch_in_source", "marker_footnote_missing") and "PREAMBLE" in (f.get("unit_keys") or []):
            notes.setdefault("preamble_flag", []).append(f["reason_code"])
    return notes or None


def _rows(cur, sql, args=()):
    cur.execute(sql, args)
    cols = [c[0] for c in cur.description]
    return [dict(zip(cols, r)) for r in cur.fetchall()]


def _status(quarantine: dict | None) -> str:
    if not quarantine:
        return "complete"
    return "partial_incomplete" if quarantine.get("act_level") else "partial_quarantine"


def load_act(conn, a: dict, quarantine: dict | None = None) -> dict:
    cur = conn.cursor()
    ing, am, st = a["ingest"], a["amend"], a["structure"]
    aid = am["act_id"]
    title = st.get("title") or re.sub(r"\.pdf$", "", ing["file"], flags=re.I)
    existing = _rows(cur, "SELECT version_no, file_sha256, content_sha256 FROM act_versions WHERE act_id=%s ORDER BY version_no DESC", (aid,))
    action = decide(existing, ing["file_sha256"], am["content_sha256"])
    detail: dict = {}

    if action in ("skipped_same", "cosmetic_redownload"):
        cur.execute("UPDATE acts SET last_seen=now() WHERE act_id=%s", (aid,))
        cur.execute("UPDATE act_versions SET last_seen=now() WHERE act_id=%s AND content_sha256=%s", (aid, am["content_sha256"]))
        cur.execute("UPDATE section_versions SET last_seen=now() WHERE section_key LIKE %s AND is_current", (aid + ":%",))
    else:
        if action == "reparsed":
            version_no = existing[0]["version_no"]
            _delete_act_content(cur, aid)
            cur.execute("UPDATE act_versions SET content_sha256=%s, parser_version=%s, hash_spec=%s, last_seen=now() WHERE act_id=%s AND version_no=%s",
                        (am["content_sha256"], config.PARSER_VERSION, am["hash_spec"], aid, version_no))
            prior_hashes: dict[str, str] = {}
        else:
            version_no = (existing[0]["version_no"] + 1) if existing else 1
            prior_hashes = {}
            if existing:
                prior_hashes = {r["section_key"]: r["section_sha256"] for r in _rows(
                    cur, "SELECT section_key, section_sha256 FROM section_versions WHERE section_key LIKE %s AND is_current", (aid + ":%",))}
            cur.execute("""INSERT INTO acts (act_id,title,category,source,authority,current_version,load_status) VALUES (%s,%s,%s,%s,%s,%s,%s)
                           ON CONFLICT (act_id) DO UPDATE SET title=EXCLUDED.title, category=EXCLUDED.category, last_seen=now(),
                             current_version=EXCLUDED.current_version, load_status=EXCLUDED.load_status""",
                        (aid, title, ing["category"], ing["source"], ing["authority"], version_no, _status(quarantine)))
            pd = (a["meta"].get("printed_date") or {}).get("iso")
            cur.execute("""INSERT INTO act_versions (act_id,version_no,file_sha256,content_sha256,hash_spec,parser_version,retrieved_on,printed_date,
                             printed_date_meaning,pdf_creation_date,current_as_of,current_as_of_kind,prev_version,pages,relative_path)
                           VALUES (%s,%s,%s,%s,%s,%s,%s,%s,'unconfirmed',%s,%s,%s,%s,%s,%s)""",
                        (aid, version_no, ing["file_sha256"], am["content_sha256"], am["hash_spec"], config.PARSER_VERSION, ing["retrieved_on"], pd,
                         ing.get("pdf_creation_date"), am.get("current_as_of"), am.get("current_as_of_kind"),
                         existing[0]["version_no"] if existing else None, ing["pages"], ing["relative_path"]))
            if existing:
                cur.execute("UPDATE act_versions SET superseded_on=now() WHERE act_id=%s AND version_no=%s", (aid, existing[0]["version_no"]))
        cur.execute("UPDATE acts SET current_version=%s, last_seen=now(), load_status=%s, load_notes=%s WHERE act_id=%s",
                    (version_no, _status(quarantine), Json(load_notes(a["gate"], quarantine)), aid))
        pre = am.get("preamble") or {}
        cur.execute("UPDATE acts SET preamble_verbatim=%s, preamble_clean=%s WHERE act_id=%s", (pre.get("verbatim") or None, pre.get("clean") or None, aid))
        detail = _load_content(cur, a, aid, prior_hashes if action == "new_version" else {}, action, quarantine)
        if action == "new_version":
            cur.execute("UPDATE act_versions SET changed_sections=%s WHERE act_id=%s AND version_no=%s", (detail["changed_sections"], aid, version_no))

    cur.execute("""INSERT INTO ingest_log (act_id,file,file_sha256,content_sha256,action,parser_version,detail) VALUES (%s,%s,%s,%s,%s,%s,%s)""",
                (aid, ing["file"], ing["file_sha256"], am["content_sha256"], action, config.PARSER_VERSION, Json(detail or None)))
    _stage_status(cur, a)
    _review_rows(cur, a, aid, loaded=True)
    return {"act_id": aid, "action": action, **detail}


def _delete_act_content(cur, aid: str) -> None:
    like = aid + ":%"
    cur.execute("DELETE FROM xrefs WHERE section_key LIKE %s", (like,))
    cur.execute("DELETE FROM definitions WHERE section_key LIKE %s", (like,))
    cur.execute("DELETE FROM situations WHERE section_key LIKE %s", (like,))
    cur.execute("DELETE FROM section_versions WHERE section_key LIKE %s", (like,))
    cur.execute("DELETE FROM sections WHERE act_id=%s", (aid,))
    cur.execute("DELETE FROM amendments WHERE act_id=%s", (aid,))
    cur.execute("DELETE FROM footnotes WHERE act_id=%s", (aid,))


def _load_content(cur, a: dict, aid: str, prior_hashes: dict, action: str, quarantine: dict | None = None) -> dict:
    st, am, fnr = a["structure"], a["amend"], a["footnotes"]
    qmap = (quarantine or {}).get("reasons", {})                 # unit key -> reason codes
    flags = flag_map(a["gate"])
    if action == "new_version":                   # keep history: old rows stay, only changed sections get a new current row
        cur.execute("DELETE FROM amendments WHERE act_id=%s", (aid,))      # amendments reference footnotes: delete them first
        cur.execute("DELETE FROM footnotes WHERE act_id=%s", (aid,))       # footnote rows are per-extraction, replaced wholesale
        cur.execute("DELETE FROM xrefs WHERE section_key LIKE %s", (aid + ":%",))
        cur.execute("DELETE FROM definitions WHERE section_key LIKE %s", (aid + ":%",))
    fn_ids: dict[tuple[int, int], int] = {}
    for p in fnr["pages"]:
        for f in p["footnotes"]:
            cur.execute("""INSERT INTO footnotes (act_id,page,number,text_verbatim,text_clean,style,overflow_from_previous_page,content_sha256)
                           VALUES (%s,%s,%s,%s,%s,%s,%s,%s) RETURNING footnote_id""",
                        (aid, p["page"], f["number"], f["verbatim"], f["text"], f["style"], f["overflow_from_previous_page"], sha256(canonical(f["text"]))))
            fn_ids.setdefault((p["page"], f["number"]), cur.fetchone()[0])

    changed, added = [], []
    by_no = {s["section_no"]: s for s in st["sections"]}
    for u in am["sections"]:
        s = by_no[u["section_no"]]
        key = u["section_key"]
        q = u["key"] in qmap
        cur.execute("""INSERT INTO sections (section_key,act_id,section_no,heading,hierarchy_path,ordinal,is_schedule,is_omitted_stub,amended,wholly_wrapped,
                         quarantined,quarantine_reason,text_flag)
                       VALUES (%s,%s,%s,%s,%s,%s,false,%s,%s,%s,%s,%s,%s)
                       ON CONFLICT (section_key) DO UPDATE SET heading=EXCLUDED.heading, hierarchy_path=EXCLUDED.hierarchy_path, ordinal=EXCLUDED.ordinal,
                         is_omitted_stub=EXCLUDED.is_omitted_stub, amended=EXCLUDED.amended, wholly_wrapped=EXCLUDED.wholly_wrapped,
                         quarantined=EXCLUDED.quarantined, quarantine_reason=EXCLUDED.quarantine_reason, text_flag=EXCLUDED.text_flag""",
                    (key, aid, s["section_no"], s["heading"], s["hierarchy_path"], s["ordinal"], s["is_omitted_stub"], u["amended"] and not q,
                     bool(s["wholly_wrapped"]), q, ", ".join(qmap[u["key"]]) if q else None, None if q else flags.get(u["key"])))
        if q:
            # verbatim only: no clean text, no version chain, no amendments, no links, never embedded
            only = {**u, "clean": "", "versions": [{**u["versions"][-1], "version_no": 1, "is_current": True, "valid_from": None,
                                                    "valid_from_precision": None, "valid_to": None, "valid_to_precision": None,
                                                    "change_type": "quarantined", "amendment_id": None, "text_known": True}]}
            cur.execute("SELECT coalesce(max(version_no),0) FROM section_versions WHERE section_key=%s", (key,))
            base = cur.fetchone()[0]
            if action == "new_version":
                cur.execute("UPDATE section_versions SET is_current=false WHERE section_key=%s AND is_current", (key,))
            _insert_versions(cur, only, aid, offset=base, only_current=True, heading=s["heading"])
            continue
        old = prior_hashes.get(key)
        if action == "new_version" and old == u["section_sha256"]:
            cur.execute("UPDATE section_versions SET last_seen=now() WHERE section_key=%s AND is_current", (key,))   # unchanged: keep version
            continue
        if action == "new_version":
            (changed if old else added).append(key)
            cur.execute("SELECT coalesce(max(version_no),0) FROM section_versions WHERE section_key=%s", (key,))
            base = cur.fetchone()[0]
            cur.execute("UPDATE section_versions SET is_current=false, superseded_by=%s WHERE section_key=%s AND is_current", (f"{key}:v{base + 1}", key))
            _insert_versions(cur, u, aid, offset=base, only_current=True, heading=s["heading"])
        else:
            _insert_versions(cur, u, aid, heading=s["heading"])
    for i, sc in enumerate(st["schedules"], 1):
        key = f"{aid}:SCH{i}"
        text = sc["text_verbatim"]
        h = sha256(key + "\n" + canonical(text))
        cur.execute("""INSERT INTO sections (section_key,act_id,section_no,heading,hierarchy_path,ordinal,is_schedule) VALUES (%s,%s,NULL,%s,'{}',%s,true)
                       ON CONFLICT (section_key) DO UPDATE SET heading=EXCLUDED.heading""", (key, aid, sc["heading"], 100000 + i))
        if action == "new_version" and prior_hashes.get(key) == h:
            continue
        cur.execute("SELECT coalesce(max(version_no),0) FROM section_versions WHERE section_key=%s", (key,))
        base = cur.fetchone()[0]
        cur.execute("UPDATE section_versions SET is_current=false WHERE section_key=%s AND is_current", (key,))
        cur.execute("""INSERT INTO section_versions (version_id,section_key,version_no,text_verbatim,text_clean,section_sha256,hash_spec,text_known,is_current,change_type,heading)
                       VALUES (%s,%s,%s,%s,%s,%s,%s,true,true,'as_enacted',%s)""",
                    (f"{key}:v{base + 1}", key, base + 1, text, _clean_schedule(text), h, am["hash_spec"], sc["heading"]))
    n_am = _insert_amendments(cur, am, aid, fn_ids, set(qmap))
    n_x = _insert_xrefs(cur, a["xrefs"], aid, {f"{aid}:{k}" for k in qmap})
    n_d = 0
    for d in st.get("definitions", []):
        if "S" + str(d["section_no"]) in qmap:
            continue
        cur.execute("INSERT INTO definitions (section_key,term,text_verbatim) VALUES (%s,%s,%s)", (f"{aid}:S{d['section_no']}", d["term"], d["text_verbatim"]))
        n_d += 1
    return {"sections": len(am["sections"]), "schedules": len(st["schedules"]), "footnotes": len(fn_ids), "amendments": n_am,
            "xrefs": n_x, "definitions": n_d, "changed_sections": changed, "added_sections": added,
            "quarantined_sections": sorted(qmap)}


def _insert_versions(cur, u: dict, aid: str, offset: int = 0, only_current: bool = False, heading: str | None = None) -> None:
    key = u["section_key"]
    versions = u["versions"][-1:] if only_current else u["versions"]
    for v in versions:
        n = v["version_no"] + offset if not only_current else offset + 1
        cur_flag = v["is_current"]
        clean = u["clean"] if cur_flag and u["clean"].strip() else None
        cur.execute("""INSERT INTO section_versions (version_id,section_key,version_no,text_verbatim,text_clean,section_sha256,hash_spec,valid_from,valid_from_precision,
                         valid_to,valid_to_precision,change_type,amendment_id,supersedes,superseded_by,text_known,is_current,heading)
                       VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                    (f"{key}:v{n}", key, n, u["verbatim"] if cur_flag else None, clean, u["section_sha256"] if cur_flag else None, "v1",
                     v["valid_from"], v["valid_from_precision"], v["valid_to"], v["valid_to_precision"], v["change_type"],
                     f"{aid}:{v['amendment_id']}" if v["amendment_id"] else None,
                     f"{key}:v{n - 1}" if n > 1 else None, None if cur_flag else f"{key}:v{n + 1}", v["text_known"], cur_flag, heading))


def _insert_amendments(cur, am: dict, aid: str, fn_ids: dict, skip_units: set | None = None, only_units: set | None = None) -> int:
    rows = []
    for u in [am["preamble"]] + am["sections"]:
        if skip_units and u["key"] in skip_units:
            continue
        if only_units is not None and u["key"] not in only_units:
            continue
        for r in u["nodes"]:
            if not r.get("linked") or r.get("type") == "unlinked":
                continue
            rows.append((f"{aid}:{r['id']}", aid, fn_ids.get((r.get("footnote_page", r["page"]), r["marker"])), r["marker"], r.get("depth", 0),
                         r.get("parent_marker"), r.get("span_start"), r.get("span_end"), r["applies_to"], r["scope"], r["type"], r.get("authority"),
                         r.get("enacted_on"), r.get("enacted_precision"), r.get("effective_from"), r.get("effective_precision"),
                         "not_stated" if r.get("effective_source") == "not_stated" else "stated" if r.get("effective_from") else "stated_unparsed",
                         r.get("retrospective")))
    if rows:
        execute_values(cur, """INSERT INTO amendments (amendment_id,act_id,footnote_id,marker,depth,parent_marker,span_start,span_end,applies_to,scope,type,authority,
                               enacted_on,enacted_precision,effective_from,effective_precision,effective_source,retrospective) VALUES %s""", rows)
    return len(rows)


def _insert_xrefs(cur, xrefs: list[dict], aid: str, skip_sections: set | None = None) -> int:
    rows = []
    for x in xrefs:
        if skip_sections and x["section_key"] in skip_sections:
            continue
        if x["target_kind"] == "section":
            target = f"{aid}:S{x['target_key']}" if x.get("target_key") else None
        elif x["target_kind"] == "this_act":
            target = aid
        else:
            target = x.get("target_key")
        rows.append((x["section_key"], x["matched_text"], x["span_start"], x["span_end"], x["target_kind"], target, x["method"],
                     bool(x["resolved"]), bool(x.get("superseded_warning"))))
    if rows:
        execute_values(cur, """INSERT INTO xrefs (section_key,matched_text,span_start,span_end,target_kind,target_key,method,resolved,superseded_warning) VALUES %s""", rows)
    return len(rows)


def repair_act(conn, a: dict, quarantine: dict | None) -> dict:
    """Release sections that were quarantined but are now loadable (their clean text is trusted: see gate.flaggable, or the parser
    now reads their footnotes). Touches ONLY those sections: every other section keeps its row, its vector and its chunks.
    Use when the Act's file and content hash are unchanged; a changed content hash goes through load_act (reparsed) instead."""
    cur = conn.cursor()
    aid = a["amend"]["act_id"]
    qmap = (quarantine or {}).get("reasons", {})
    flags = flag_map(a["gate"])
    st = {s["section_no"]: s for s in a["structure"]["sections"]}
    units = {u["key"]: u for u in a["amend"]["sections"]}
    cur.execute("SELECT section_key, quarantined, text_flag, quarantine_reason FROM sections WHERE act_id=%s AND NOT is_schedule", (aid,))
    have = {k.split(":", 1)[1]: (q, f, r) for k, q, f, r in cur.fetchall()}
    cur.execute("SELECT page, number, min(footnote_id) FROM footnotes WHERE act_id=%s GROUP BY page, number", (aid,))
    fn_ids = {(p, n): i for p, n, i in cur.fetchall()}
    released = []
    for k, (was_q, was_flag, was_reason) in have.items():
        u = units.get(k)
        if u is None:
            continue
        now_q = k in qmap
        if was_q and not now_q:                                  # released: give it clean text, versions, amendments, links
            s = st[u["section_no"]]
            cur.execute("DELETE FROM section_versions WHERE section_key=%s", (u["section_key"],))
            cur.execute("UPDATE sections SET quarantined=false, quarantine_reason=NULL, text_flag=%s, amended=%s WHERE section_key=%s",
                        (flags.get(k), u["amended"], u["section_key"]))
            _insert_versions(cur, u, aid, heading=s["heading"])
            _insert_amendments(cur, a["amend"], aid, fn_ids, only_units={k})
            keys = {f"{aid}:{k}"}
            _insert_xrefs(cur, [x for x in a["xrefs"] if x["section_key"] in keys], aid)
            for d in a["structure"].get("definitions", []):
                if "S" + str(d["section_no"]) == k:
                    cur.execute("INSERT INTO definitions (section_key,term,text_verbatim) VALUES (%s,%s,%s)", (u["section_key"], d["term"], d["text_verbatim"]))
            released.append(k)
        elif was_q and now_q:
            cur.execute("UPDATE sections SET quarantine_reason=%s WHERE section_key=%s", (", ".join(qmap[k]), u["section_key"]))
        elif not was_q and was_flag != flags.get(k):
            cur.execute("UPDATE sections SET text_flag=%s WHERE section_key=%s", (flags.get(k), u["section_key"]))
    cur.execute("UPDATE acts SET load_status=%s, load_notes=%s WHERE act_id=%s", (_status(quarantine), Json(load_notes(a["gate"], quarantine)), aid))
    _review_rows(cur, a, aid, loaded=True)
    return {"act_id": aid, "action": "repaired", "released": released, "still_quarantined": sorted(qmap)}


def _stage_status(cur, a: dict) -> None:
    for stage, v in a["status"]["stages"].items():
        cur.execute("""INSERT INTO stage_status (file_sha256,parser_version,stage,status,finished_at,error) VALUES (%s,%s,%s,%s,%s,%s)
                       ON CONFLICT (file_sha256,parser_version,stage) DO UPDATE SET status=EXCLUDED.status, finished_at=EXCLUDED.finished_at, error=EXCLUDED.error""",
                    (a["ingest"]["file_sha256"], a["status"]["parser_version"], stage, v["status"], v.get("finished_at"), v.get("error")))


def _review_rows(cur, a: dict, aid: str | None, loaded: bool) -> None:
    """Blocked Acts and warnings of loaded Acts go to the review queue. Idempotent: open rows for the file are replaced."""
    g, ing = a["gate"], a["ingest"]
    cur.execute("DELETE FROM review_queue WHERE file=%s AND status='open'", (ing["relative_path"],))
    for f in g["blocking"] + g["warnings"]:
        detail = {k: v for k, v in f.items() if k not in ("reason_code", "severity", "message")}
        cur.execute("""INSERT INTO review_queue (act_id,file,severity,reason_code,snippet,detail) VALUES (%s,%s,%s,%s,%s,%s)""",
                    (aid if loaded else None, ing["relative_path"], "blocking" if f in g["blocking"] else "warning", f["reason_code"], f["message"][:300], Json(detail)))


def load_all(results: list, embed: bool = False, conn=None, allow_quarantine: bool = False) -> dict:
    """results = [(act_dir, gate_dict)]. Only PASSED, non-duplicate Acts are loaded."""
    from backend.database.postgresql import connect
    own = conn is None
    conn = conn or connect()
    summary = {"loaded": 0, "skipped_same": 0, "cosmetic_redownload": 0, "new_version": 0, "reparsed": 0, "new_act": 0,
               "blocked_to_queue": 0, "duplicate_skipped": 0, "loaded_with_quarantine": 0, "quarantined_sections": 0, "failed": []}
    cur = conn.cursor()
    for d, g in results:
        a = read_act(d)
        if g.get("duplicate_of"):
            summary["duplicate_skipped"] += 1
            continue
        cur.execute("SAVEPOINT act")
        try:
            if g["status"] == "blocked" and allow_quarantine and g.get("quarantine"):
                r = load_act(conn, a, quarantine=g["quarantine"])
                summary[r["action"]] = summary.get(r["action"], 0) + 1
                summary["loaded"] += 1
                summary["loaded_with_quarantine"] += 1
                summary["quarantined_sections"] += len(r.get("quarantined_sections", []))
            elif g["status"] == "blocked":
                _review_rows(cur, a, None, loaded=False)
                summary["blocked_to_queue"] += 1
            else:
                r = load_act(conn, a)
                summary[r["action"]] = summary.get(r["action"], 0) + 1
                summary["loaded"] += 1
            cur.execute("RELEASE SAVEPOINT act")
        except Exception as e:                       # noqa: BLE001 - one bad Act must not stop the batch
            cur.execute("ROLLBACK TO SAVEPOINT act")
            summary["failed"].append({"file": a["ingest"]["relative_path"], "error": f"{type(e).__name__}: {e}"})
    if own:
        conn.commit()
    print("load summary:", {k: v for k, v in summary.items() if v})
    if embed:
        from .chunking import embed_everything
        from .embed import Embedder
        stats = embed_everything(conn, Embedder())          # long sections are chunked, the rest embedded whole
        if own:
            conn.commit()
        print("embedding:", stats)
    if own:
        conn.close()
    return summary
