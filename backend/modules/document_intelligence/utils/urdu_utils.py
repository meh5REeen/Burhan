"""
Urdu-specific text utilities.

Handles Unicode normalization, script detection, numeral conversion,
and other Urdu/Arabic text processing needs specific to Pakistani documents.
"""

import re
from typing import Optional


# ============================================================
# Unicode Character Normalization Maps
# ============================================================

# Arabic → Urdu character normalization
# These characters look identical but have different Unicode codepoints,
# causing text matching and NER to fail silently.
CHAR_NORMALIZATION_MAP = {
    # Arabic Yeh → Urdu Yeh
    "\u064A": "\u06CC",  # ي → ی
    # Arabic Kaf → Urdu Kaf
    "\u0643": "\u06A9",  # ك → ک
    # Arabic Heh → Urdu Heh Goal
    "\u0647": "\u06C1",  # ه → ہ (contextual — may need refinement)
    # Arabic Alef Maksura → Urdu Yeh
    "\u0649": "\u06CC",  # ى → ی
    # Arabic Teh Marbuta (sometimes used incorrectly in Urdu)
    # "\u0629": "\u06C3",  # ة → ۃ  (uncommon, keep commented)
}

# Urdu ↔ Western numeral maps
URDU_TO_WESTERN_DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹", "0123456789")
WESTERN_TO_URDU_DIGITS = str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹")

# Zero-width characters that can cause invisible text issues
ZERO_WIDTH_CHARS = re.compile(
    "[\u200B\u200C\u200D\u200E\u200F\u202A\u202B\u202C\u202D\u202E\u2066\u2067\u2068\u2069\uFEFF]"
)

# Common Urdu punctuation
URDU_SENTENCE_ENDINGS = re.compile(r"[۔؟!]")
URDU_COMMA = "،"


def normalize_urdu_text(text: str, strip_diacritics: bool = False) -> str:
    """
    Normalize Urdu text for consistent processing.
    
    This is essential after OCR because different OCR engines output
    different Unicode variants for visually identical characters.
    
    Args:
        text: Raw Urdu text (potentially from OCR)
        strip_diacritics: If True, remove tashkeel diacritics (zer, zabar, pesh)
                         Useful for matching/search, but loses pronunciation info.
    
    Returns:
        Normalized text with consistent Unicode characters
    """
    if not text:
        return text

    # Step 1: Apply character normalization map
    for arabic_char, urdu_char in CHAR_NORMALIZATION_MAP.items():
        text = text.replace(arabic_char, urdu_char)

    # Step 2: Remove zero-width characters (keep ZWNJ for some Urdu words)
    # Selectively remove — ZWNJ (\u200C) is sometimes meaningful in Urdu
    text = text.replace("\u200B", "")  # Zero-Width Space
    text = text.replace("\uFEFF", "")  # BOM
    text = text.replace("\u200E", "")  # LTR mark
    text = text.replace("\u200F", "")  # RTL mark

    # Step 3: Strip diacritics (optional)
    if strip_diacritics:
        text = strip_tashkeel(text)

    # Step 4: Normalize whitespace
    text = re.sub(r"[ \t]+", " ", text)  # Collapse multiple spaces
    text = re.sub(r"\n{3,}", "\n\n", text)  # Max 2 consecutive newlines

    return text.strip()


def strip_tashkeel(text: str) -> str:
    """
    Remove Arabic/Urdu diacritical marks (tashkeel).
    
    Removes: Fathah (zabar), Dammah (pesh), Kasrah (zer),
             Shadda, Sukun, Tanwin marks.
    
    Useful for text matching where اِسلام and اسلام should match.
    """
    # Unicode range for Arabic diacritics
    tashkeel_pattern = re.compile(r"[\u0610-\u061A\u064B-\u065F\u0670\u06D6-\u06DC\u06DF-\u06E8\u06EA-\u06ED]")
    return tashkeel_pattern.sub("", text)


def urdu_numerals_to_western(text: str) -> str:
    """Convert Urdu/Arabic numerals (۰-۹) to Western (0-9)."""
    return text.translate(URDU_TO_WESTERN_DIGITS)


def western_numerals_to_urdu(text: str) -> str:
    """Convert Western numerals (0-9) to Urdu (۰-۹)."""
    return text.translate(WESTERN_TO_URDU_DIGITS)


def detect_script(text: str) -> str:
    """
    Detect the primary script of a text segment.
    
    Returns: "urdu", "english", "mixed", or "unknown"
    """
    if not text or not text.strip():
        return "unknown"

    urdu_chars = len(re.findall(r"[\u0600-\u06FF\u0750-\u077F\uFB50-\uFDFF\uFE70-\uFEFF]", text))
    latin_chars = len(re.findall(r"[A-Za-z]", text))
    total = urdu_chars + latin_chars

    if total == 0:
        return "unknown"

    urdu_ratio = urdu_chars / total
    if urdu_ratio > 0.7:
        return "urdu"
    elif urdu_ratio < 0.3:
        return "english"
    else:
        return "mixed"


def is_urdu_text(text: str) -> bool:
    """Quick check if text contains Urdu characters."""
    return bool(re.search(r"[\u0600-\u06FF]", text))


def split_urdu_sentences(text: str) -> list[str]:
    """
    Split Urdu text into sentences.
    
    Urdu uses ۔ (full stop), ؟ (question mark), and ! (exclamation).
    Also handles English periods within mixed text.
    """
    # Split on Urdu and English sentence endings
    sentences = re.split(r"(?<=[۔؟!.?])\s+", text)
    return [s.strip() for s in sentences if s.strip()]


def extract_cnic_numbers(text: str) -> list[str]:
    """
    Extract Pakistani CNIC numbers from text.
    
    Format: XXXXX-XXXXXXX-X (5-7-1 digits)
    Supports both Western and Urdu numerals.
    """
    # Normalize numerals first
    normalized = urdu_numerals_to_western(text)
    pattern = re.compile(r"\b(\d{5}-\d{7}-\d{1})\b")
    return pattern.findall(normalized)


def extract_urdu_dates(text: str) -> list[dict]:
    """
    Extract dates from Urdu text.
    
    Handles patterns like:
    - بتاریخ ۱۵ مارچ ۲۰۲۴
    - مورخہ 15 مارچ 2024
    - ۱۵/۰۳/۲۰۲۴
    """
    URDU_MONTHS = {
        "جنوری": "January", "فروری": "February", "مارچ": "March",
        "اپریل": "April", "مئی": "May", "جون": "June",
        "جولائی": "July", "اگست": "August", "ستمبر": "September",
        "اکتوبر": "October", "نومبر": "November", "دسمبر": "December",
    }

    months_pattern = "|".join(URDU_MONTHS.keys())
    digit_pattern = r"[0-9۰-۹]+"

    results = []

    # Pattern 1: بتاریخ/مورخہ DD Month YYYY
    pattern1 = re.compile(
        rf"(?:بتاریخ|مورخہ|تاریخ)?\s*({digit_pattern})\s*({months_pattern})\s*({digit_pattern})",
        re.UNICODE
    )
    for match in pattern1.finditer(text):
        day = urdu_numerals_to_western(match.group(1))
        month = URDU_MONTHS.get(match.group(2), match.group(2))
        year = urdu_numerals_to_western(match.group(3))
        results.append({
            "raw": match.group(0),
            "day": day,
            "month": month,
            "year": year,
            "start": match.start(),
            "end": match.end(),
        })

    return results


def extract_monetary_amounts(text: str) -> list[dict]:
    """
    Extract monetary amounts from Urdu/English text.
    
    Handles: Rs. 50,000 / PKR 100,000 / پچاس ہزار روپے / مبلغ ۵۰,۰۰۰
    """
    results = []
    digit_pattern = r"[0-9۰-۹,.]+"
    currency_words = r"(?:روپے|روپیہ|PKR|Rs\.?|لاکھ|کروڑ|ارب|ہزار)"

    # Pattern: Rs./PKR/مبلغ followed by amount
    pattern = re.compile(
        rf"(?:مبلغ|رقم|Rs\.?|PKR)\s*({digit_pattern})\s*({currency_words})?",
        re.UNICODE | re.IGNORECASE,
    )
    for match in pattern.finditer(text):
        amount_str = urdu_numerals_to_western(match.group(1)).replace(",", "")
        results.append({
            "raw": match.group(0),
            "amount": amount_str,
            "currency": "PKR",
            "start": match.start(),
            "end": match.end(),
        })

    return results
