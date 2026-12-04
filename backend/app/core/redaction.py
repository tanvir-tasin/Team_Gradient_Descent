"""PII redaction for logs and for rejected rows kept in the rejection log."""

import hashlib
import re
from typing import Any

_BN_DIGITS = str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789")
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
# Bangladeshi mobile numbers (+8801XXXXXXXXX, 01XXXXXXXXX) and any other run of 9+ digits,
# written with ASCII or Bangla digits, optionally separated by spaces or dashes.
_PHONE = re.compile(r"(?<![\w.])(?:\+?88)?[\s-]?(?:[0-9০-৯][\s-]?){9,13}(?![\w.])")
_FREE_TEXT_FIELDS = {"text", "notes"}
_COORD_FIELDS = {"lat", "lon"}
_DROPPED_FIELDS = {"ground_truth_tag"}  # validation labels stay out of operational tables


def mask_pii(value: str) -> str:
    value = _EMAIL.sub("<email>", value)
    return _PHONE.sub("<phone>", value)


def text_fingerprint(value: str) -> str:
    """Stands in for citizen free text: length and a short hash, never the words."""
    digest = hashlib.sha256(value.encode("utf-8")).hexdigest()[:12]
    return f"<redacted len={len(value)} sha256={digest}>"


def redact_row(raw: dict[str, Any]) -> dict[str, Any]:
    """Make a rejected input row safe to store and show."""
    out: dict[str, Any] = {}
    for key, value in raw.items():
        if key in _DROPPED_FIELDS:
            continue
        if value is None or isinstance(value, bool | int | float):
            out[str(key)] = value
            continue
        text = value if isinstance(value, str) else repr(value)
        if key in _FREE_TEXT_FIELDS and text:
            out[str(key)] = text_fingerprint(text)
        elif key in _COORD_FIELDS:
            try:
                out[str(key)] = round(float(text.translate(_BN_DIGITS)), 3)
            except ValueError:
                out[str(key)] = mask_pii(text)[:200]
        else:
            out[str(key)] = mask_pii(text)[:200]
    return out
