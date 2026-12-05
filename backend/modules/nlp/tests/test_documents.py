"""Whole documents through both stages with rules only (no trained models). Every document in tests/data is made up."""
from functools import lru_cache
from pathlib import Path

import pytest

from backend.modules.nlp.adapters import ocr_adapter
from backend.modules.nlp.cli import validate
from backend.modules.nlp.ner import duties, parties, property_layer, textutil
from backend.modules.nlp.ner.lexicon import find_roles
from backend.modules.nlp.normalize import normalize, span_to_original
from backend.modules.nlp.pipeline import Pipeline

DATA = Path(__file__).parent / "data"
FILES = sorted(p.stem for p in DATA.glob("*.json"))


@lru_cache(maxsize=None)
def run(name):
    doc = ocr_adapter.load(DATA / f"{name}.json")
    pipe = Pipeline(models_dir="no_models")
    s1 = pipe.segment(doc)
    return doc, s1, pipe.extract(s1)


def member(name, i, j=0):
    return run(name)[2]["summary"]["parties"][i]["members"][j]


def who(name, piece, key="obligations"):
    d = next(x for x in run(name)[2]["summary"][key] if piece in x["statement"])
    return d["kind"], [w["party_id"] for w in d["who"]]


@pytest.mark.parametrize("name", FILES)
def test_valid_output_and_exact_positions(name):
    doc, s1, s2 = run(name)
    validate(s2)
    segs = sorted(s1["clauses"] + s1["noise_segments"], key=lambda s: s["start"])
    assert "".join("".join(s["text"].split()) for s in segs) == "".join(doc.doc_text.split())
    ents = sorted(s2["entities"], key=lambda e: e["start"])
    assert all(doc.doc_text[e["start"]:e["end"]] == e["text"] for e in ents)
    assert all(a["end"] <= b["start"] for a, b in zip(ents, ents[1:]))
    ids = {e["ent_id"] for e in ents}
    assert all(r[k] is None or r[k] in ids for r in s2["relations"] for k in ("head", "tail"))


@pytest.mark.parametrize("name,i,name_,alias,parent,address", [
    ("h1_en_lease", 0, "Nasreen Akhtar", None, "Rashid Mahmood", "Bungalow No. 9-C, Khayaban-e-Seher, Phase VI, DHA, Karachi"),
    ("h2_ur_land", 0, "چوہدری اکرم علی", None, "چوہدری رحمت علی", "موضع کوٹ لکھا تحصیل و ضلع قصور"),
    ("h2_ur_land", 1, "رخسانہ بی بی", None, "عبدالغفور", "گلی نمبر 12، محلہ فاروق آباد، شیخوپورہ"),
    ("h3_en_partnership", 0, "Kashif Nawaz", "Kashi", "Haq Nawaz", "House No. 88, Gulgasht Colony, Multan"),
    ("h4_ur_loan_service", 1, "نعیم اللہ", "نومی", "حبیب اللہ", "گاؤں بڈھ بیر، ضلع پشاور"),
    ("k1_en_labels", 1, "Hina Pervaiz", None, "Pervaiz Akhtar", "Flat 12, Bahria Heights, Rawalpindi"),
    ("k2_ur_inline", 1, "محمد رمضان", "جانی", "محمد بخش", "بستی ملوک، ضلع ملتان"),
    ("k3_en_loan", 1, "Waqas Anjum", None, "Anjum Saeed", "Mohalla Islamabad, Sialkot"),
    ("k4_ur_labels", 0, "کامران یوسف", None, "محمد یوسف", "مکان نمبر 31، گلی نمبر 5، سمن آباد، لاہور")])
def test_people(name, i, name_, alias, parent, address):
    m = member(name, i)
    assert (m["name"], m["alias"], m["parent_or_spouse"], m["address"]) == (name_, alias, parent, address)


@pytest.mark.parametrize("name,roles", [
    ("h2_ur_land", [["بائع"], ["مشتری"]]), ("h3_en_partnership", [["First Partner"], ["Second Partner"]]),
    ("h4_ur_loan_service", [["فریق اول", "آجر"], ["فریق دوم", "ملازم"]]), ("k1_en_labels", [["First Party", "Seller"], ["Second Party", "Buyer"]]),
    ("k2_ur_inline", [["مالک زمین"], ["ٹھیکیدار"]]), ("k3_en_loan", [["Lender"], ["Borrower"]])])
def test_each_person_is_under_the_right_party(name, roles):
    assert [p["roles"] for p in run(name)[2]["summary"]["parties"]] == roles


@pytest.mark.parametrize("name,piece,expected", [
    ("h1_en_lease", "sublet", ("prohibition", ["P2"])), ("h2_ur_land", "بقایا رقم", ("duty", ["P2"])),
    ("h2_ur_land", "فروخت نہیں", ("prohibition", ["P1"])), ("h3_en_partnership", "maintain the accounts", ("duty", ["P2"])),
    ("h3_en_partnership", "borrow money", ("prohibition", ["ANY"])), ("h4_ur_loan_service", "تنخواہ", ("duty", ["P1"])),
    ("k1_en_labels", "utility bills", ("duty", ["P1"])), ("k4_ur_labels", "حادثے", ("duty", ["P2"])),
    ("b2_ur", "مرمت", ("duty", ["P1"])), ("b2_ur", "بجلی", ("duty", ["P2"]))])
def test_who_must_do_what(name, piece, expected):
    assert who(name, piece) == expected


def test_money_shares_property_dates():
    s = run("h2_ur_land")[2]["summary"]
    assert [(m["amount"], m["purpose"]) for m in s["money"]] == [
        (9600000, "total_price"), (2000000, "earnest_money"), (7600000, "balance"), (4000000, "penalty")]
    assert {(i["kind"], i["number"]) for i in s["property"]["identifiers"]} == {("khewat", "45"), ("khatooni", "112"), ("khasra", "201, 202, 205")}
    assert s["property"]["areas"][0]["area"] == {"parts": [{"amount": 12, "unit": "kanal"}, {"amount": 8, "unit": "marla"}]}
    s = run("h3_en_partnership")[2]["summary"]
    assert [(x["of"], list(x["quantity"].values())[0], x["holders"][0]["party_id"]) for x in s["shares"]] == [
        ("capital", 3000000, "P1"), ("capital", 2000000, "P2"), ("profit_and_loss", 60.0, "P1"), ("profit_and_loss", 40.0, "P2")]
    slots = run("h1_en_lease")[2]["slots"]
    assert slots["notice_period"]["value"] == {"amount": 60, "unit": "day"}       # not the 24 hours before an inspection
    assert (slots["start_date"]["value"], slots["end_date"]["value"]) == ("2025-08-01", "2028-07-31")
    assert run("h2_ur_land")[2]["slots"]["end_date"] is None                      # 30 June is a payment deadline


def test_deposit_is_returned_by_whoever_received_it():
    t = "فریق دوم نے رقم بطور زر ضمانت فریق اول کو ادا کر دی ہے جو مکان خالی کرنے پر واپس کی جائے گی۔"
    d = duties.extract(t, find_roles(t), [("c", 0, len(t))])
    assert [(x["kind"], x["actor"].text) for x in d] == [("duty", "فریق اول")]


def test_joined_words_are_separated_and_positions_still_fit():
    raw = "فریق اول:کامران احمدولد سلیم احمدساکن لاہور۔ متولد 1990 اور ولدیت"
    t, omap = textutil.separate_words(*normalize(raw))
    assert "اول: کامران احمد ولد سلیم احمد ساکن" in t and "متولد" in t and "ولدیت" in t
    i = t.index("کامران احمد")
    a, b = span_to_original(omap, i, i + len("کامران احمد"))
    assert raw[a:b] == "کامران احمد"


def test_urdu_full_stop_does_not_hide_a_phrase():
    assert [e.text for e in find_roles("یہ رقم فریق دوم۔")] == ["فریق دوم"]
    t = "فریق دوم رقم ادا کرے گا۔"
    assert duties.extract(t, find_roles(t), [("c", 0, len(t))])[0]["actor"].text == "فریق دوم"


@pytest.mark.parametrize("text,value", [
    ("رقبہ 6 کنال", {"amount": 6, "unit": "kanal"}), ("measuring 10 Marlas", {"amount": 10, "unit": "marla"}),
    ("دو ایکڑ", {"amount": 2, "unit": "acre"}), ("a hall of 1,250 sq. ft.", {"amount": 1250, "unit": "square_feet"})])
def test_areas(text, value):
    assert [e.value for e in property_layer.areas(text)] == [value]


def test_year_range_is_not_a_date():
    assert [e.value for e in property_layer.partial_dates("سال 1995-96 میں، مورخہ 10-08-2026")] == [{"from_year": 1995, "to_year": 1996}]


def test_one_letter_difference_is_reported_not_corrected():
    t = "1. کامران احمد خان رقم دے گا"
    p = parties.Party(["فریق اول"], [parties.Member(parties.Ent("PERSON", 0, 1, "کامران احمد جان"))])
    parties.spelling_variants([p], [parties.Ent("PERSON", 3, 17, "کامران احمد خان")])
    assert p.members[0].variants == ["کامران احمد خان"] and p.members[0].name.text == "کامران احمد جان" and t
