"""A local web page to try the corpus and look inside the database. Read-only. Nothing leaves your machine.

  docker compose up -d postgres
  streamlit run scripts/ui.py            # opens http://localhost:8501

Tabs: Search (keyword / meaning / combined, side by side), Browse (Act -> section -> verbatim, clean text, amendments, links, chunks),
Database (counts, flagged sections, source gaps, table sizes, a read-only SQL box).
"""
import sys
from pathlib import Path

import pandas as pd
import streamlit as st

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from backend.database.postgresql import connect  # noqa: E402
from backend.modules.legal_intelligence.corpus_indexing.pipeline.query import classify_query, search  # noqa: E402

st.set_page_config(page_title="Burhan corpus", layout="wide")


@st.cache_resource
def db():
    conn = connect(autocommit=True)
    conn.set_session(readonly=True, autocommit=True)          # this page can never change the database
    return conn


@st.cache_resource(show_spinner=False)
def embedder():
    """The shared model from ui_model: already loaded when started with scripts/start_ui.py, otherwise loaded here the first time a page opens."""
    import ui_model
    return ui_model.get()


# Load the model as soon as the page opens (before any question is asked). With scripts/start_ui.py it is already in memory, so this is instant.
with st.spinner("Loading the embedding model (first page load only) ..."):
    embedder()


def q(sql, args=None) -> pd.DataFrame:
    conn = db()
    try:
        return pd.read_sql_query(sql, conn, params=args)
    except Exception:
        conn.rollback()
        raise


def show_result(i, r):
    flags = []
    if r.get("text_flag"):
        flags.append(f"source issue: {r['text_flag']}")
    if r.get("load_status") and r["load_status"] != "complete":
        flags.append(f"Act {r['load_status']}")
    if r.get("amended"):
        flags.append("amended")
    title = f"{i}. {r['act_title']} - section {r['section_no'] or '(schedule)'}" + (f" - {r['heading']}" if r.get("heading") else "")
    if r.get("chunk_no"):
        title += f" (part {r['chunk_no']} of {r['chunk_count']})"
    with st.expander(title + (("   [!] " + "; ".join(flags)) if flags else ""), expanded=i <= 3):
        sim = r.get("vec_score")
        kw = r.get("kw_score")
        st.caption(f"{r['section_key']}  |  category: {r['category']}  |  rrf {r.get('rrf', 0):.4f}  |  "
                   + (f"meaning similarity {sim:.3f}" if sim is not None else "meaning similarity: not in the meaning list")
                   + (f"  |  keyword score {kw:.3f}" if kw is not None else "  |  no keyword match"))
        if r.get("chunk_no"):
            st.caption(f"This is ONE part of a long section ({r.get('section_chars', 0):,} characters in all), shown as clean text without amendment markers. "
                       "The model is sent this part only. The whole verbatim section is in the Browse tab.")
        elif r.get("truncated"):
            st.caption(f"Cut at the {len(r['text_verbatim']):,}-character limit; the section is {r.get('section_chars', 0):,} characters. Full text: Browse tab.")
        st.text(r["text_verbatim"])


tab_search, tab_browse, tab_db = st.tabs(["Search", "Browse", "Database"])

# ------------------------------------------------------------------ Search
with tab_search:
    cats = ["(all)"] + q("SELECT DISTINCT category FROM acts ORDER BY 1")["category"].tolist()
    c1, c2, c3 = st.columns([4, 2, 1])
    query = c1.text_input("Ask a question or type a heading, phrase or section topic", placeholder="e.g. punishment for an act of terrorism")
    cat = c2.selectbox("Category", cats)
    limit = c3.number_input("Results", 1, 30, 8)
    mode = st.radio("Method", ["auto (recommended)", "side by side: keyword | meaning | combined", "keyword only", "meaning only", "combined (equal weight)"], horizontal=True)
    if query.strip():
        cat_arg = None if cat == "(all)" else cat
        emb = None if mode == "keyword only" else embedder()
        if query.strip():
            st.caption(f"The page treats this as a '{classify_query(query)}' (a question gets meaning-first ranking, a lookup gets keyword-and-meaning equally).")
        if mode.startswith("side by side"):
            cols = st.columns(3)
            for col, (name, m) in zip(cols, (("Keyword", "fts"), ("Meaning", "vector"), ("Combined", "hybrid"))):
                with col:
                    st.subheader(name)
                    for i, r in enumerate(search(db(), query, embedder(), category=cat_arg, limit=int(limit), mode=m), 1):
                        show_result(i, r)
        else:
            m = {"auto (recommended)": "auto", "keyword only": "fts", "meaning only": "vector", "combined (equal weight)": "hybrid"}[mode]
            res = search(db(), query, emb, category=cat_arg, limit=int(limit), mode=m)
            st.write(f"{len(res)} result(s)")
            for i, r in enumerate(res, 1):
                show_result(i, r)
    else:
        st.info("Type something above. Results show the verbatim law text; [!] marks sections whose source PDF has a broken bracket or footnote.")

# ------------------------------------------------------------------ Browse
with tab_browse:
    acts = q("SELECT act_id, title, category, load_status FROM acts ORDER BY category, title")
    b1, b2 = st.columns(2)
    cat_b = b1.selectbox("Category ", sorted(acts["category"].unique()), key="bcat")
    sub = acts[acts["category"] == cat_b]
    title = b2.selectbox("Act", sub["title"].tolist())
    act = sub[sub["title"] == title].iloc[0]
    notes = q("SELECT load_notes FROM acts WHERE act_id=%s", (act["act_id"],))["load_notes"][0]
    st.caption(f"{act['act_id']}  |  load status: {act['load_status']}")
    if notes:
        st.warning("Notes on this Act: " + str(notes))
    pre = q("SELECT preamble_verbatim FROM acts WHERE act_id=%s", (act["act_id"],))["preamble_verbatim"][0]
    if pre:
        with st.expander("Title, long title and preamble (the text before section 1)"):
            st.text(pre)
    secs = q("""SELECT s.section_key, s.section_no, s.heading, s.is_schedule, s.is_omitted_stub, s.amended, s.quarantined, s.text_flag, v.chunked,
                       (v.embedding IS NOT NULL OR v.chunked) AS has_vector, length(v.text_verbatim) AS chars
                FROM sections s JOIN section_versions v USING (section_key) WHERE s.act_id=%s AND v.is_current ORDER BY s.ordinal""", (act["act_id"],))
    st.dataframe(secs.drop(columns=["section_key"]), use_container_width=True, height=260)
    labels = [f"{r.section_no or 'SCH'} - {r.heading or ''}" for r in secs.itertuples()]
    pick = st.selectbox("Open a section", range(len(secs)), format_func=lambda i: labels[i]) if len(secs) else None
    if pick is not None:
        key = secs.iloc[pick]["section_key"]
        v = q("""SELECT v.version_id, v.version_no, v.text_verbatim, v.text_clean, v.valid_from, v.valid_from_precision, v.valid_to, v.change_type, v.text_known,
                        v.chunked, s.text_flag, s.quarantine_reason FROM section_versions v JOIN sections s USING (section_key) WHERE v.section_key=%s ORDER BY v.version_no""", (key,))
        cur_v = v[v["text_verbatim"].notna()].iloc[-1]
        if cur_v["text_flag"]:
            st.warning("Source issue: " + cur_v["text_flag"] + " (the words are all there; the PDF has a broken bracket or a missing footnote)")
        t1, t2, t3, t4, t5, t6 = st.tabs(["Verbatim", "Clean (used for search)", "Versions", "Amendments", "Links", "Chunks"])
        t1.text(cur_v["text_verbatim"])
        t2.text(cur_v["text_clean"] or "(none: not searchable)")
        t3.dataframe(v.drop(columns=["text_verbatim", "text_clean", "text_flag", "quarantine_reason"]), use_container_width=True)
        t3.caption("Only the current version's text is known (a consolidated PDF carries only the current text). Dates are never guessed: a missing date is empty.")
        t4.dataframe(q("""SELECT a.marker, a.type, a.scope, a.authority, a.enacted_on, a.effective_from, a.effective_source, f.text_clean AS footnote
                          FROM amendments a LEFT JOIN footnotes f USING (footnote_id) WHERE a.amendment_id LIKE %s ORDER BY a.span_start""", (key + "#%",)), use_container_width=True)
        t5.write("Cross-references found in this section")
        t5.dataframe(q("SELECT matched_text, target_kind, target_key, resolved, superseded_warning FROM xrefs WHERE section_key=%s", (key,)), use_container_width=True)
        t5.write("Defined terms")
        t5.dataframe(q("SELECT term, text_verbatim FROM definitions WHERE section_key=%s", (key,)), use_container_width=True)
        ch = q("SELECT chunk_no, method, tokens, lead_in, body FROM section_chunks WHERE section_key=%s ORDER BY chunk_no", (key,))
        t6.write("A long section has no whole-section vector; each chunk below has its own. A hit on any chunk returns the whole section." if len(ch) else "Not chunked: this section has one whole-section vector.")
        t6.dataframe(ch, use_container_width=True)

# ------------------------------------------------------------------ Database
with tab_db:
    m = q("""SELECT (SELECT count(*) FROM acts) acts, (SELECT count(*) FROM sections) sections,
                    (SELECT count(*) FROM section_versions WHERE is_current AND (embedding IS NOT NULL OR chunked)) searchable_by_meaning,
                    (SELECT count(*) FROM section_chunks) chunks, (SELECT count(*) FROM sections WHERE quarantined) quarantined,
                    (SELECT count(*) FROM sections WHERE text_flag IS NOT NULL) flagged, (SELECT count(*) FROM amendments) amendments,
                    (SELECT count(*) FROM footnotes) footnotes, (SELECT count(*) FROM xrefs) xrefs""").iloc[0]
    cols = st.columns(len(m))
    for col, (k, val) in zip(cols, m.items()):
        col.metric(k.replace("_", " "), int(val))
    d1, d2 = st.columns(2)
    d1.write("Acts by load status")
    d1.dataframe(q("SELECT load_status, count(*) AS acts FROM acts GROUP BY 1 ORDER BY 2 DESC"), use_container_width=True)
    d2.write("Acts by category")
    d2.dataframe(q("SELECT category, count(*) AS acts FROM acts GROUP BY 1 ORDER BY 2 DESC"), use_container_width=True)
    st.write("Flagged sections (searchable; the source PDF has a broken bracket or a missing footnote)")
    st.dataframe(q("""SELECT a.title, s.section_no, s.heading, s.text_flag FROM sections s JOIN acts a USING (act_id) WHERE s.text_flag IS NOT NULL ORDER BY a.title, s.ordinal"""),
                 use_container_width=True, height=260)
    st.write("Acts with notes (source gaps: listed in the contents page but not in the PDF; incomplete Acts)")
    st.dataframe(q("SELECT title, load_status, load_notes::text AS notes FROM acts WHERE load_notes IS NOT NULL ORDER BY title"), use_container_width=True, height=260)
    st.write("Review queue (open items from the gate)")
    st.dataframe(q("SELECT reason_code, severity, count(*) AS n FROM review_queue WHERE status='open' GROUP BY 1,2 ORDER BY 3 DESC"), use_container_width=True)
    st.write("Run your own read-only SQL (SELECT only; this connection cannot change anything)")
    sql = st.text_area("SQL", "SELECT a.title, count(*) AS sections FROM sections s JOIN acts a USING (act_id) GROUP BY 1 ORDER BY 2 DESC LIMIT 20", height=100)
    if st.button("Run"):
        try:
            st.dataframe(q(sql), use_container_width=True)
        except Exception as e:  # noqa: BLE001
            st.error(str(e).splitlines()[0])
