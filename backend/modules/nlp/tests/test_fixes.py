"""Regression tests for errors seen in real-model outputs."""
from backend.modules.nlp.ner import filters, postrules, regex_layer
from backend.modules.nlp.ner.regex_layer import Ent
from backend.modules.nlp.pipeline import Pipeline


def ent(text, frag, typ, value=None):
    i = text.index(frag)
    return Ent(typ, i, i + len(frag), frag, value)


def found(text, typ):
    return [(e.text, e.value) for e in regex_layer.extract(text) if e.type == typ]


def slot_values(text):
    sl = postrules.slots(text, regex_layer.extract(text), [("C1", 0, len(text))])
    return {k: v["value"] for k, v in sl.items() if v}


def test_percent_sign_before_or_after_number():
    assert [v for _, v in found("اخراجات میں %50 احمد اور %50 سلیم", "PERCENT")] == [50.0, 50.0]
    assert [v for _, v in found("منافع 99% 50% فیصد تقسیم", "PERCENT")] == [99.0, 50.0]


def test_hyphenated_and_hour_durations():
    assert found("with a two-month notice.", "DURATION") == [("two-month", {"amount": 2, "unit": "month"})]
    assert found("a maximum of 8 hours per day", "DURATION") == [("8 hours", {"amount": 8, "unit": "hour"})]


def test_notice_period():
    assert slot_values("The Tenant must vacate with a two-month notice.")["notice_period"]["amount"] == 2
    assert slot_values("Either party provides written notice not less than 30 days prior to expiry.")[
        "notice_period"]["amount"] == 30
    assert slot_values("Either party may leave upon thirty (30) days’ prior written notice.")[
        "notice_period"]["amount"] == 30


def test_notice_delivery_rule_is_not_a_notice_period():
    assert "notice_period" not in slot_values("Notices sent by mail are deemed received three business days after mailing.")
    assert "notice_period" not in slot_values(
        "A notice is given (c) five (5) Business Days after having been sent by registered mail.")
    assert "notice_period" not in slot_values("On written notice of breach, it must be cured within a period of 15 days.")


def test_one_date_is_never_both_start_and_end():
    s = slot_values("The term commencing as of the Effective Date and ending on December 31, 2020, shall renew.")
    assert s == {"end_date": "2020-12-31"}
    s = slot_values("Employment shall become effective on March 13, 2019 and continue until terminated.")
    assert s == {"start_date": "2019-03-13"}
    s = slot_values("The lease starts on 1 May 2024 and expires on 30 April 2025.")
    assert s == {"start_date": "2024-05-01", "end_date": "2025-04-30"}
    assert slot_values("The plan shall take effect on January 16, 2019.") == {"start_date": "2019-01-16"}
    assert slot_values("The parties attend the meeting of 3 June 2022.") == {}


def test_cue_word_must_be_a_whole_word():
    assert slot_values("The amendment of 3 June 2022 is attached.") == {}


def test_false_names_and_amounts_are_dropped_real_ones_kept():
    bad = [Ent("PERSON", 0, 1, t) for t in ("Mr", "A. / I", "Father Name", "users", "PUNJAB SINDH",
                                            "Executive’s", "representative assignees", "The Property Owner")]
    bad += [Ent("MONEY", 0, 1, t) for t in ("Rs", "Rs._____", "Monthly Pay", "travel expenses")]
    bad += [Ent("DURATION", 0, 1, "rental period")]
    assert [e for e in filters.clean(bad) if e.type != "ROLE"] == []
    good = [Ent("PERSON", 0, 1, t) for t in ("Ali Khan", "Mr. Ahmed", "کامران احمد خان")]
    good += [Ent("MONEY", 0, 1, t) for t in ("fifty thousand rupees", "پچاس ہزار روپے", "Rs. 500")]
    assert len(filters.clean(good)) == len(good)


def test_party_word_tagged_as_organisation_becomes_role():
    assert [e.type for e in filters.clean([Ent("ORG", 0, 1, "فریقین دوئم")])] == ["ROLE"]
    assert [e.type for e in filters.clean([Ent("ORG", 0, 1, "National Police Foundation")])] == ["ORG"]


def test_address_belongs_to_the_child_not_the_parent():
    t = "علی احمد ولد سلیم احمد ساکن لاہور"
    ents = [ent(t, "علی احمد", "PERSON"), ent(t, "سلیم احمد", "PERSON"), ent(t, "لاہور", "LOCATION")]
    rels = postrules.relations(t, ents, 0, len(t))
    assert [(r["type"], r["head"].text) for r in rels] == [("CHILD_OF", "علی احمد"), ("RESIDES_AT", "علی احمد")]


def test_definitions():
    t = 'Acme Ltd (hereinafter referred to as the “Employer”)'
    d = postrules.definitions(t, [ent(t, "Acme Ltd", "ORG")], 0, len(t))
    assert [(x["head"].text, x["alias"]) for x in d] == [("Acme Ltd", "Employer")]
    assert postrules.definitions(t, [], 0, len(t)) == []


def test_long_clause_is_not_split_by_default():
    line = "The tenant agrees to this. " * 40
    doc = {"doc_id": "L", "pages": [{"lines": [{"text": "1. " + line}]}]}
    assert len(Pipeline(models_dir="no_models").segment(doc)["clauses"]) == 1
