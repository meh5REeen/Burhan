"""Numbered section titles and their sub-clauses must each become their own clause (rules only, no trained model)."""
from backend.modules.nlp.pipeline import Pipeline
from backend.modules.nlp.segment import merge, rules

# Shaped like a real employment agreement that was split wrongly: the preamble wraps a line that starts with a year,
# and every section is a numbered title followed by numbered sub-clauses.
EMPLOYMENT = [
    "EMPLOYMENT AGREEMENT",
    "This Employment Agreement is executed at Karachi by and between:",
    "Shamima Trading (Pvt.) Limited, a private limited company incorporated under the Companies Act,",
    "2017 of Pakistan, having its registered office at Office No. 1203, Clifton, Karachi (the \"Employer\")",
    "AND",
    "Mr. Bilal Ahmed, son of Tariq Mahmood, holding CNIC No. 42101-7845123-7 (the \"Employee\").",
    "NOW, THEREFORE, THE PARTIES AGREE AS FOLLOWS:",
    "1. Engagement & Remuneration",
    "1.1. The Employer hereby engages the Employee as Commercial Operations Officer.",
    "1.2. The Employee shall receive a gross monthly salary of PKR 110,000.",
    "2. Probation, Confirmation & Termination",
    "2.1. The Employee shall be placed on probation for a period of three (3) months.",
    "2.2. After confirmation, employment may be terminated by one (1) month's prior written notice.",
    "3. Duration & Place of Employment",
    "3.1. Employment shall commence on February 16, 2026.",
    "4. Leaves & Statutory Benefits",
    "4.1. Following confirmation, the Employee shall be entitled to paid annual leave.",
    "4.2. The Employer shall register and contribute for the Employee under the EOBI Act, 1976.",
    "5. Confidentiality, Conflict of Interest & Covenants",
    "5.1. The Employee shall not, during or after employment, disclose any confidential trade secrets.",
    "5.2. During the term of employment, the Employee shall not hold a competing financial interest.",
    "6. Entirety & Governing Law",
    "6.1. This Agreement constitutes the entire agreement between the Parties.",
    "6.2. This Agreement is governed by the laws of the Islamic Republic of Pakistan.",
]


def mkdoc(lines, doc_id="S1"):
    return {"doc_id": doc_id, "source": "docx", "pages": [{"page": 1, "lines": [{"text": t} for t in lines]}]}


def clauses(lines):
    return Pipeline(models_dir="no_models").segment(mkdoc(lines))["clauses"]


def test_a_year_at_the_start_of_a_wrapped_line_is_not_numbering():
    hits = rules.detect(EMPLOYMENT)
    assert hits[3].kind != "num"                      # "2017 of Pakistan, ..."
    assert hits[7].kind == "num" and hits[7].conf >= merge.T_RULE   # "1. Engagement ..." stays in sequence


def test_every_sub_clause_is_its_own_clause():
    numbered = [c for c in clauses(EMPLOYMENT) if c["number"]]
    assert [c["number"] for c in numbered] == [
        "1.1", "1.2", "2.1", "2.2", "3.1", "4.1", "4.2", "5.1", "5.2", "6.1", "6.2"]
    by_num = {c["number"]: c for c in numbered}
    # 4.2 no longer swallows the next section's title and first sub-clause
    assert "Confidentiality" not in by_num["4.2"]["text"] and "5.1" not in by_num["4.2"]["text"]
    assert by_num["4.2"]["text"].startswith("4.2.")


def test_section_title_becomes_heading_of_its_first_sub_clause():
    by_num = {c["number"]: c for c in clauses(EMPLOYMENT) if c["number"]}
    assert by_num["5.1"]["heading"] == "Confidentiality, Conflict of Interest & Covenants"
    assert by_num["5.1"]["text"].startswith("5. Confidentiality")
    assert by_num["3.1"]["heading"] == "Duration & Place of Employment"
    assert by_num["5.2"]["heading"] is None


def test_numbered_clause_with_a_sentence_is_not_treated_as_a_title():
    lines = [
        "1. The Tenant shall pay rent monthly.",
        "1.1. Rent is due on the fifth day of each month.",
        "2. The Landlord shall keep the premises in repair.",
    ]
    nums = [c["number"] for c in clauses(lines)]
    assert nums == ["1", "1.1", "2"]


def test_large_numbers_need_a_separator_to_count_as_numbering():
    hits = rules.detect(["1. First clause here.", "250 rupees shall be paid.", "2. Second clause here."])
    assert hits[1].kind != "num" and hits[2].conf >= merge.T_RULE
    assert rules.detect(["Section 302. Punishment for murder."])[0].kind == "num"
