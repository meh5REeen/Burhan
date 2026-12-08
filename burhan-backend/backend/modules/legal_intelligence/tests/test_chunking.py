"""Structure-aware chunking. A fake tokenizer (1 token per word) keeps the rules exact and fast."""
from backend.modules.legal_intelligence.corpus_indexing.pipeline.chunking import (LEAD_CAP, chunk_embedding_text, is_lossless,
                                                                                split_section)


def count(texts):
    return [len(t.split()) for t in texts]


def words(n, tag="w"):
    return " ".join(f"{tag}{i}" for i in range(n))


SECTION = ("(1) A person is guilty of an offence if,—\n"
           f"(a) {words(70, 'a')};\n(b) {words(70, 'b')};\n(c) {words(70, 'c')}.\n"
           f"(2) {words(60, 'd')}.\n(3) {words(60, 'e')}.")


def test_chunks_follow_the_sub_clause_structure():
    ch = split_section(SECTION, count, prefix_tokens=5, limit=150)
    assert len(ch) >= 3 and all(c["method"] == "structure" for c in ch)
    starts = [c["body"].split("\n")[0][:3] for c in ch]
    assert any(s in ("(a)", "(b)", "(c)", "(2)", "(3)") for s in starts)          # cut at item boundaries, not mid-sentence


def test_nothing_is_lost_or_repeated():
    for limit in (150, 200, 400):
        assert is_lossless(SECTION, split_section(SECTION, count, 5, limit=limit)), limit
    assert not is_lossless(SECTION, [{"body": "just some of it"}])


def test_every_chunk_fits_the_limit_with_its_prefix_and_lead_in():
    prefix = "THE TEST ACT, 1900. Section 9. Penalty"
    for c in split_section(SECTION, count, count([prefix])[0], limit=150):
        assert count([chunk_embedding_text(prefix, c)])[0] <= 150


def test_an_item_carries_the_line_above_it_as_lead_in():
    ch = split_section(SECTION, count, 5, limit=150)
    item = next(c for c in ch if c["body"].startswith("(b)") or c["body"].startswith("(c)"))
    assert item["lead_in"] and "A person is guilty" in item["lead_in"]
    assert count([item["lead_in"]])[0] <= LEAD_CAP
    assert "A person is guilty" not in item["body"]                               # context only: not duplicated into the body


def test_text_without_structure_is_cut_between_sentences_with_the_previous_sentence_as_lead_in():
    text = " ".join(f"This is sentence number {i} and it has a few extra words in it." for i in range(60))
    ch = split_section(text, count, 5, limit=150)
    assert len(ch) > 2 and all(c["method"] == "window" for c in ch)
    assert is_lossless(text, ch)
    assert ch[1]["lead_in"] and ch[1]["lead_in"].startswith("This is sentence number")
    assert all(c["body"].rstrip().endswith(".") for c in ch)                      # never cut mid-sentence


def test_one_huge_sentence_is_cut_into_word_groups_not_dropped():
    text = words(900)
    ch = split_section(text, count, 5, limit=150)
    assert is_lossless(text, ch) and all(c["tokens"] <= 150 for c in ch)


def test_flat_definition_lists_use_the_letter_and_roman_level():
    text = "In this Ordinance, unless there is anything repugnant,—\n" + "\n".join(f"({r}) {words(40, r)};" for r in ("i", "ii", "iii", "iv", "v", "vi", "vii", "viii"))
    ch = split_section(text, count, 5, limit=150)
    assert is_lossless(text, ch) and len(ch) >= 2
    assert any(c["lead_in"] and "unless there is anything repugnant" in c["lead_in"] for c in ch[1:])


def test_a_tiny_last_piece_is_merged_back_not_left_as_a_fragment():
    text = f"(1) {words(100, 'p')}.\n(2) {words(100, 'q')}.\n(3) short tail here."
    ch = split_section(text, count, 5, limit=230, min_body=20)
    assert all(c["tokens"] >= 10 for c in ch)
    assert is_lossless(text, ch)


def test_chunk_numbers_are_sequential_from_one():
    assert [c["chunk_no"] for c in split_section(SECTION, count, 5, limit=150)] == list(range(1, len(split_section(SECTION, count, 5, limit=150)) + 1))


def test_a_long_lead_in_keeps_its_end_where_it_introduces_the_items():
    lead = " ".join(f"filler{i}" for i in range(200)) + " such rules may,—"
    text = lead + "\n" + "\n".join(f"({r}) {words(50, r)};" for r in ("a", "b", "c", "d", "e", "f"))
    ch = split_section(text, count, 5, limit=200)
    later = [c for c in ch if c["body"].startswith("(") and c["lead_in"]]
    assert later and all(c["lead_in"].endswith("such rules may,—") and count([c["lead_in"]])[0] <= LEAD_CAP + 1 for c in later)
    assert is_lossless(text, ch)
