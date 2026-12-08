"""Number extraction for the clause judge (compliance/quantities.py). Added 2026-11-23: the old extractor only read digit + unit, so
"sixty hours", "PKR 15,000 per month", "Rs. 25,000/- per month", "one month" and "5 lakh rupees per month" all came back as
NOTHING while the prompt told the model the numbers were 'extracted by program'. Pure functions: no database, no model."""
import pytest

from backend.modules.legal_intelligence.compliance.judge import _with_quantities
from backend.modules.legal_intelligence.compliance.quantities import extract
from backend.modules.legal_intelligence.compliance.types import ClauseInput


def one(text):
    items = extract(text)
    assert len(items) == 1, items
    return items[0]


@pytest.mark.parametrize("text,value,unit,per", [
    ("The Employee shall work 60 hours per week.", 60, "hours", "week"),            # what worked before: must not change
    ("The Employee gets 14 days of leave.", 14, "days", ""),
    ("The Employee shall work sixty hours per week.", 60, "hours", "week"),
    ("A notice period of one month.", 1, "month", ""),
    ("Leave of twenty-four days.", 24, "days", ""),
    ("Leave of twenty four days.", 24, "days", ""),
    ("A period of one hundred and twenty days.", 120, "days", ""),
    ("Notice of 30 working days.", 30, "days", ""),
    ("Salary of PKR 15,000 per month.", 15000, "rupees", "month"),
    ("Salary of Rs. 25,000/- per month.", 25000, "rupees", "month"),
    ("Salary of Rs.5000 a month.", 5000, "rupees", "month"),
    ("Rent of 5 lakh rupees per month.", 500000, "rupees", "month"),
    ("A bond of PKR 2 crore.", 20000000, "rupees", ""),
    ("A fine of Rs 1,00,000.", 100000, "rupees", ""),                                # Indian digit grouping
    ("Interest at 12 percent per year.", 12, "percent", "year"),
    ("Interest at 12.5% per year.", 12.5, "%", "year"),
    ("The Company has fifty employees.", 50, "employees", ""),
])
def test_real_contract_formats_are_extracted(text, value, unit, per):
    item = one(text)
    assert item["value"] == value and item["unit"] == unit and item["per"] == per


def test_several_numbers_come_back_in_order_with_nothing_double_counted():
    items = extract("The Employee shall work sixty hours per week for PKR 15,000 per month and receive 14 days of leave.")
    assert [(i["value"], i["unit"]) for i in items] == [(60, "hours"), (15000, "rupees"), (14, "days")]


def test_a_currency_amount_is_one_item_not_two():
    items = extract("Salary of PKR 15,000 per month.")
    assert len(items) == 1 and items[0]["raw"].startswith("PKR 15,000")


@pytest.mark.parametrize("text", [
    "The tenant shall pay rent monthly.",                  # 'monthly' is not 'month'
    "Someone shall be hired.",                             # 'one' inside a word
    "This agreement is made in the year 2020.",           # a year is not a quantity
    "Subject to clause 14, the parties agree.",           # a clause number is not a quantity
    "The Employee shall be paid a fair salary.",
    "",
])
def test_text_that_only_looks_like_a_number_is_not_extracted(text):
    assert extract(text) == ()


def test_nothing_is_converted_between_units():
    item = one("The Employee shall work 8 hours per day.")
    assert item["unit"] == "hours" and item["per"] == "day" and item["value"] == 8     # not 40 hours per week


def test_the_judge_still_fills_quantities_only_when_the_caller_gave_none():
    clause = _with_quantities(ClauseInput("c1", "Salary of PKR 15,000 per month."))
    assert clause.quantities and clause.quantities[0]["value"] == 15000
    given = ({"raw": "x", "value": 1, "unit": "days", "per": ""},)
    assert _with_quantities(ClauseInput("c2", "Salary of PKR 15,000 per month.", None, given)).quantities == given
