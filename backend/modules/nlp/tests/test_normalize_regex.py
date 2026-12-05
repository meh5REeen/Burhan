import random
import string

from backend.modules.nlp.normalize import normalize, span_to_original
from backend.modules.nlp.ner import regex_layer as rl
from backend.modules.nlp.ner import numwords_ur as nur


def test_cnic_digits():
    n, _ = normalize("۳۵۲۰۲-۱۲۳۴۵۶۷-۱")
    assert n == "35202-1234567-1"


def test_roundtrip_random():
    rnd = random.Random(42)
    alphabet = string.ascii_letters + " \n\tيىكـ۱۲۳٤٥ہ۔" + "ه"
    for _ in range(1000):
        s = "".join(rnd.choice(alphabet) for _ in range(rnd.randint(0, 60)))
        n, omap = normalize(s)
        assert len(omap) == len(n) + 1 and omap[-1] == len(s)
        assert all(0 <= omap[i] < len(s) for i in range(len(n)))
        assert omap == sorted(omap)
        for i, ch in enumerate(n):
            o = s[omap[i]]
            assert ch == o or o in "يىكـ۱۲۳٤٥ه\t" or ch.isdigit()
        if n:
            a, b = span_to_original(omap, 0, len(n))
            assert 0 <= a <= b <= len(s)


def ents(text):
    n, _ = normalize(text)
    return rl.extract(n)


def first(text, typ):
    return next(e for e in ents(text) if e.type == typ)


def test_urdu_money_words():
    assert first("پانچ لاکھ پچاس ہزار روپے", "MONEY").value == 550000


def test_en_money():
    assert first("Rs. 2 lakh", "MONEY").value == 200000
    assert first("Rs. 50,000/-", "MONEY").value == 50000


def test_duration():
    assert first("sixty (60) days", "DURATION").value == {"amount": 60, "unit": "day"}
    assert first("تین ماہ", "DURATION").value == {"amount": 3, "unit": "month"}


def test_date():
    assert first("مورخہ 5 مارچ 2026", "DATE").value == "2026-03-05"
    assert first("on 5th March 2026", "DATE").value == "2026-03-05"
    assert first("12/03/2025", "DATE").value == "2025-03-12"
    assert first("5 Mareh 2026", "DATE").value == "2026-03-05"  # OCR typo


def test_cnic_phone_pct():
    assert first("CNIC 35202-1234567-1.", "CNIC").value == "35202-1234567-1"
    assert first("call 0300-1234567", "PHONE").value == "03001234567"
    assert first("5% per annum", "PERCENT").value == 5.0
    assert not [e for e in ents("12345-123456-1") if e.type == "CNIC"]


def test_urdu_numwords():
    assert nur.parse("دو ہزار پانچ سو") == 2500
    assert nur.parse("ایک کروڑ") == 10**7
    assert nur.parse("پچاس") == 50
