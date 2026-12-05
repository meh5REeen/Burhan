"""
Tests for ocr/number_repair.py (Surya text + Tesseract numbers).

    pytest backend/modules/document_intelligence/tests/test_number_repair.py

The "fix" cases are real Surya errors from our benchmark pages; the "keep"
cases guard against Tesseract's own mistakes overwriting a correct Surya number.
"""

from __future__ import annotations

import pytest

from ..ocr.number_repair import choose, repair_numbers

# --------------------------------------------------- single pair decisions
FIX = [
    ("196-1995", "1995-96", "1995-96"),   # groups reversed + stray digit
    ("30:20", "2:30", "2:30"),            # time reversed
    ("%150", "50", "50%"),                # % in front + stray digit; keep Surya's %
    ("-4,000", "-/4,000", "-/4,000"),     # rupee notation, slash dropped
    ("96-1995", "1995-96", "1995-96"),    # pure reorder
]
KEEP = [
    ("1995", "195", "1995"),              # Tesseract dropped a digit
    ("14,000", "4,000", "14,000"),        # same, groups in the same order -> not RTL damage
    ("2017", "2071", "2017"),             # plain integer: no reorder evidence
    ("187", "18", "187"),
    ("505", "5O5", "505"),                # Tesseract token not a clean number
    ("1995-96", "1995-96", "1995-96"),
]


@pytest.mark.parametrize("surya,tess,want", FIX + KEEP)
def test_choose(surya, tess, want):
    assert choose(surya, tess) == want


def test_percent_moved_without_partner():
    assert choose("%50", None) == "50%"
    assert choose("%50", ":50") == "50%"   # Tesseract misread % as ':' -> keep Surya, fix order


# ------------------------------------------------------- whole-text repair
def test_repair_in_context():
    surya = "جمعبندی سال 196-1995 میں خسرہ نمبر اور دو پہر 30:20 بجے کھولے جائیں"
    tess = "جمعبندی سال 1995-96 میں خحسرہ نمبر اور دوپہر 2:30 بے کھولے جائیں"
    fixed, changes = repair_numbers(surya, tess)
    assert "1995-96" in fixed and "2:30" in fixed
    assert len(changes) == 2


def test_no_pairing_without_matching_context():
    # Same numbers but nothing around them matches: must not swap anything
    surya = "الف ب ج 30:20 د"
    tess = "ک ل م 2:30 ن"
    fixed, changes = repair_numbers(surya, tess)
    assert fixed == surya and not changes


def test_untouched_when_numbers_agree():
    text = "کھتونی نمبر 505 تا 510، فون: 021-99243945"
    assert repair_numbers(text, text) == (text, [])
