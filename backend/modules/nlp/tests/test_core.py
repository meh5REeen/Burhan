"""Tests for the parts that run without trained models: CLI, merging, features, rules, parsers."""
import json

from backend.modules.nlp.adapters import ocr_adapter
from backend.modules.nlp.cli import main, missing_models, validate
from backend.modules.nlp.ner import numwords_en, resolve
from backend.modules.nlp.ner.regex_layer import Ent, extract
from backend.modules.nlp.ner.tagger import BIO, word_pieces
from backend.modules.nlp.segment import merge, rules, sat_fallback
from backend.modules.nlp.segment.features import FEAT_DIM, line_features
from backend.modules.nlp.segment.line_tagger import encode_triplets

DOC = {"doc_id": "D", "pages": [{"page_no": 3, "width": 1000, "height": 1400, "lines": [
    {"text": "RENT AGREEMENT", "bbox": [100, 50, 500, 80]},
    {"text": "1. The Tenant shall pay rent of Rs. 5,000/- monthly.", "bbox": [100, 150, 900, 180]},
    {"text": "2. Either party may leave with 30 days notice.", "bbox": [100, 200, 900, 230]}]}]}


def write(tmp_path, obj, name="in.json"):
    p = tmp_path / name
    p.write_text(json.dumps(obj, ensure_ascii=False), encoding="utf-8")
    return p


def test_cli_two_stages_equal_one(tmp_path):
    inp = write(tmp_path, DOC)
    clauses, two, one = tmp_path / "c.json", tmp_path / "two.json", tmp_path / "out" / "one.json"
    assert main(["segment", str(inp), "-o", str(clauses), "--rules-only"]) == 0
    assert main(["ner", str(clauses), "-o", str(two), "--rules-only"]) == 0
    assert main(["run", str(inp), "-o", str(one), "--rules-only"]) == 0
    a, b = json.loads(two.read_text("utf-8")), json.loads(one.read_text("utf-8"))
    validate(a)
    assert a == b and a["slots"]["notice_period"]["value"] == {"amount": 30, "unit": "day"}


def test_cli_prints_to_stdout(tmp_path, capsysbinary):
    assert main(["segment", str(write(tmp_path, DOC)), "--rules-only"]) == 0
    assert json.loads(capsysbinary.readouterr().out)["stage"] == "segmentation"


def test_cli_refuses_to_run_without_models(tmp_path, capsys):
    inp = write(tmp_path, DOC)
    assert main(["run", str(inp), "--models-dir", str(tmp_path)]) == 2
    assert "trained model files are missing" in capsys.readouterr().err


def test_each_stage_needs_only_its_own_model(tmp_path):
    (tmp_path / "line_tagger").mkdir()
    for f in ("model.pt", "config.json"):
        (tmp_path / "line_tagger" / f).write_text("{}")
    assert missing_models(tmp_path, "segment") == []
    assert len(missing_models(tmp_path, "ner")) == 2
    assert len(missing_models(tmp_path, "run")) == 2


def test_adapter_reads_page_no_and_directory(tmp_path):
    write(tmp_path, DOC)
    doc = ocr_adapter.load_dir(tmp_path)[0]
    assert doc.has_layout and doc.lines[0].line_id == "p3_l1" and doc.lines[0].page == 3
    assert ocr_adapter.detect_lang("یہ معاہدہ") == "ur" and ocr_adapter.detect_lang("123") == "en"


def probs(*rows):
    return [dict(zip("BIHO", r)) for r in rows]


def test_merge_follows_model_and_keeps_every_line():
    lines = ["PAYMENT", "The tenant pays rent", "every month.", "stamp text", "", "The owner repairs."]
    p = probs((0, 0, 1, 0), (.1, .9, 0, 0), (0, 1, 0, 0), (0, 0, 0, 1), (0, 0, 0, 1), (.95, .05, 0, 0))
    segs = merge.build_segments(lines, rules.detect(lines), p)
    assert merge.check_partition(segs, len(lines))
    assert [s.kind for s in segs] == ["clause", "noise", "clause"]
    assert segs[0].heading == "PAYMENT" and segs[2].seg_source == "model"


def test_merge_heading_then_number_and_two_heading_lines():
    lines = ["TERMS OF PAYMENT", "AND DEPOSIT", "1. Rent is due monthly.", "2. The deposit is held."]
    p = probs((0, 0, 1, 0), (0, 0, 1, 0), (.9, .1, 0, 0), (.9, .1, 0, 0))
    segs = merge.build_segments(lines, rules.detect(lines), p)
    assert merge.check_partition(segs, len(lines))
    assert segs[0].number == "1" and segs[0].heading.startswith("TERMS OF PAYMENT")


def test_is_boundary_sources():
    hit = rules.RuleHit("num", "1", 0, 0.95)
    assert merge.is_boundary(hit, probs((.9, .1, 0, 0))[0])[1] == "rule+model"
    assert merge.is_boundary(hit, probs((0, 1, 0, 0))[0])[1] == "rule"
    assert merge.is_boundary(rules.RuleHit(), probs((.9, .1, 0, 0))[0])[1] == "model"
    weak = rules.RuleHit("num", "7", 0, 0.70)
    assert merge.is_boundary(weak, probs((.4, .6, 0, 0))[0])[0]
    assert not merge.is_boundary(weak, probs((.1, .9, 0, 0))[0])[0]
    assert not merge.check_partition([merge.Segment("clause", 1, 1)], 2)


def test_layout_features_only_when_boxes_given():
    lines = ["TITLE:", "1. First clause"]
    hits = rules.detect(lines)
    plain = line_features(lines, hits)
    boxed = line_features(lines, hits, [[100, 0, 400, 20], [100, 60, 900, 80]], 1000)
    assert plain.shape == (2, FEAT_DIM) and plain[:, 5:].sum() == 0
    assert plain[0, 3] == 1 and plain[0, 4] == 1 and plain[1, 1] == 1
    assert boxed[1, 8] == 1 and boxed[1, 6] == 3.0
    urdu = line_features(["یہ معاہدہ"], rules.detect(["یہ معاہدہ"]), [[100, 0, 900, 20]], 1000, "ur")
    assert abs(urdu[0, 5] - 0.1) < 1e-6   # Urdu indent is measured from the right edge


def test_rule_numbering_styles():
    hits = rules.detect(["ARTICLE IV. Term", "(a) first", "(b) second", "(i) one", "(ii) two",
                         "(الف) پہلی شرط", "(ب) دوسری شرط", "1. One", "1.1 Sub one", "1.2 Sub two", "ATTESTED",
                         "5 days are allowed", ""])
    assert [h.kind for h in hits[:5]] == ["head", "alpha", "alpha", "roman", "roman"]
    assert hits[5].kind == hits[6].kind == "alpha" and hits[6].conf == 0.80
    assert hits[8].level == 1 and hits[9].conf == 0.95
    assert hits[10].is_noise and hits[12].kind == "none"
    assert rules.roman_to_int("xiv") == 14 and rules.roman_to_int("abc") is None


def test_english_number_words():
    assert numwords_en.parse("fifty thousand") == 50000
    assert numwords_en.parse("five hundred and twenty") == 520
    assert numwords_en.parse("two lakh") == 200000
    assert numwords_en.parse("banana") is None and numwords_en.parse("") is None


def test_amounts_dates_and_phone():
    types = {e.type: e.value for e in extract("Pay fifty thousand rupees by 05/03/2026, call 0300-1234567.")}
    assert types == {"MONEY": 50000, "DATE": "2026-03-05", "PHONE": "03001234567"}
    assert [e.value for e in extract("paid on 3 Janury 2024")] == ["2024-01-03"]


def test_conflicts_regex_wins_and_low_confidence_dropped():
    rx = [Ent("MONEY", 0, 7, "Rs. 500", 500)]
    model = [Ent("PERSON", 0, 7, "Rs. 500", source="model", conf=0.99),
             Ent("ORG", 10, 14, "Acme", source="model", conf=0.2),
             Ent("MONEY", 20, 27, "Rs. 900", source="model", conf=0.9),
             Ent("ORG", 30, 40, "Acme Group", source="model", conf=0.9)]
    out = resolve.resolve(rx, model, [Ent("ROLE", 30, 34, "Acme", source="rule", conf=0.7)])
    assert [(e.type, e.start) for e in out] == [("MONEY", 0), ("MONEY", 20), ("ORG", 30)]


def test_punctuation_splitter_keeps_abbreviations():
    t = "Pay Rs. 500 now. Then leave."
    assert [t[a:b] for a, b in sat_fallback.split(t)] == ["Pay Rs. 500 now.", "Then leave."]
    assert sat_fallback.needs_split("word " * 121, 1, True) and not sat_fallback.needs_split("short", 2, False)


class CharTokenizer:
    cls_token_id, sep_token_id, pad_token_id, unk_token_id = 1, 2, 0, 3

    def __call__(self, text, add_special_tokens=False, truncation=False, max_length=None):
        ids = [ord(c) for c in text]
        return {"input_ids": ids[:max_length] if truncation else ids}


def test_model_input_windows_cover_every_word():
    words = ["abcd"] * 30
    wins = word_pieces(CharTokenizer(), words, max_len=32, stride=8)
    assert len(wins) > 1 and all(len(ids) <= 32 for ids, _, _ in wins)
    assert {w for _, widx, _ in wins for w in widx if w >= 0} == set(range(30))
    assert BIO[0] == "O" and len(BIO) == 21


def test_line_triplets_include_neighbours():
    seqs, pad = encode_triplets(CharTokenizer(), ["a", "b", "c"])
    assert pad == 0 and seqs[1] == [1, ord("a"), 2, ord("b"), 2, ord("c"), 2]
    assert seqs[0] == [1, 2, ord("a"), 2, ord("b"), 2]
