"""Text handling for citizen reports in Bangla, English and Banglish (Bangla in Latin script)."""

import re
import unicodedata

from rapidfuzz import fuzz

_BN_DIGITS = str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789")
_ZERO_WIDTH = re.compile("[​‌‍﻿]")
_NOT_WORD = re.compile(r"[^\wঀ-৿]+")
_BENGALI = re.compile(r"[ঀ-৿]")
_LATIN = re.compile(r"[a-z]")

# Words that mark Latin-script text as Banglish rather than English.
_BANGLISH_WORDS = {
    "pani", "paani", "nai", "nei", "kom", "matro", "chap", "chaap", "ashe", "asche", "bondho",
    "khub", "ekdom", "elakay", "elaka", "theke", "hocche", "hochhe", "korun", "amader", "lain",
    "fata", "pacchi", "pachi", "shokal", "raat", "rate",
}  # fmt: skip

# Symptom lexicon. Bangla and English entries are regular expressions on normalized text.
_SYMPTOM_PATTERNS: dict[str, list[str]] = {
    "no_water": [
        r"পানি (?:একদম |একেবারে )?(?:নেই|নাই)", r"পানি (?:আসে|আসছে|পাই|পাচ্ছি) না", r"পানি বন্ধ",
        r"লাইনে পানি (?:নেই|নাই)", r"\bno water\b", r"\bwithout water\b", r"\bdry\b",
        r"\bwater (?:is )?(?:off|gone|cut)\b", r"\bno supply\b",
    ],
    "low_pressure": [
        r"চাপ.{0,14}কম", r"পানি.{0,10}কম", r"প্রেশার.{0,10}কম", r"\blow (?:water )?pressure\b",
        r"\bpressure (?:is )?(?:low|weak|down)\b", r"\btrickle\b", r"\bweak flow\b",
    ],
    "leak_visible": [
        r"লিক", r"পাইপ.{0,8}(?:ফাটা|ফেটে|ভাঙা|ভেঙে)", r"পানি.{0,10}(?:পড়ছে|উপচে|অপচয়)",
        r"\bleak(?:ing|age|s)?\b", r"\bburst\b", r"\bbroken pipe\b", r"\bwater (?:is )?gushing\b",
    ],
    "water_quality": [
        r"ময়লা পানি", r"দুর্গন্ধ", r"ঘোলা", r"\bdirty water\b", r"\bsmell(?:s|y)?\b", r"\bmuddy\b",
    ],
    "off_topic_waterlogging": [r"জলাবদ্ধতা", r"\bwater ?logg(?:ing|ed)\b", r"\bflood(?:ed|ing)?\b"],
}  # fmt: skip
_SYMPTOM_REGEX = {
    name: [re.compile(p) for p in patterns] for name, patterns in _SYMPTOM_PATTERNS.items()
}
# Banglish phrases are matched fuzzily because their spelling is not standardised.
_BANGLISH_PHRASES: dict[str, list[str]] = {
    "no_water": ["pani nai", "pani nei", "pani ashe na", "pani asche na", "pani bondho",
                 "pani pacchi na"],
    "low_pressure": ["pani kom", "chap kom", "pressure kom", "pani khub kom"],
    "leak_visible": ["pipe fata", "pipe leak", "pani porche", "line fata"],
    "water_quality": ["moyla pani", "pani ghola", "pani te gondho"],
}  # fmt: skip


def normalize(text: str) -> str:
    """NFC, Bangla digits to ASCII, lower-case, punctuation (including the danda) to spaces."""
    text = unicodedata.normalize("NFC", text).translate(_BN_DIGITS).lower()
    text = _ZERO_WIDTH.sub("", text)
    return _NOT_WORD.sub(" ", text).strip()


def detect_language(normalized: str) -> str:
    """bn, en, banglish or mixed. The label supplied with a report is not trusted."""
    bengali = len(_BENGALI.findall(normalized))
    latin = len(_LATIN.findall(normalized))
    if bengali and latin / (bengali + latin) < 0.2:
        return "bn"
    if bengali:
        return "mixed"
    return "banglish" if set(normalized.split()) & _BANGLISH_WORDS else "en"


def tag_symptom(normalized: str, fuzzy_score: float = 85.0) -> str:
    """One symptom, or 'ambiguous' when the text points two ways, or 'vague' when it says none."""
    hits = [
        name
        for name, patterns in _SYMPTOM_REGEX.items()
        if any(p.search(normalized) for p in patterns)
    ]
    if _LATIN.search(normalized):
        for name, phrases in _BANGLISH_PHRASES.items():
            if name not in hits and any(
                fuzz.partial_ratio(phrase, normalized) >= fuzzy_score for phrase in phrases
            ):
                hits.append(name)
    if not hits:
        return "vague"
    return hits[0] if len(hits) == 1 else "ambiguous"
