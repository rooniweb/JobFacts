"""Personal-data redaction applied before any model call or storage.

Job listings are mostly about companies, but they often carry a recruiter's e-mail, phone
number or personal profile link. Those are replaced by placeholders; company websites and
generic application links are kept because they are not personal data.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

EMAIL = re.compile(r"\b[\w.+-]+@[\w-]+(?:\.[\w-]+)+\b")
# International or local phone numbers: at least 8 digits, optional +, spaces, dots, dashes.
PHONE = re.compile(r"(?<![\w$€£])\+?\(?\d[\d\s().-]{7,}\d(?![\w%])")
PERSONAL_URL = re.compile(
    r"https?://(?:www\.)?(?:linkedin\.com/in|twitter\.com|x\.com|facebook\.com|instagram\.com|"
    r"calendly\.com|wa\.me|t\.me)/[^\s)>\]]+",
    re.I,
)


@dataclass
class Redaction:
    text: str
    counts: dict[str, int] = field(default_factory=dict)

    @property
    def total(self) -> int:
        return sum(self.counts.values())


def _digits(s: str) -> int:
    return sum(ch.isdigit() for ch in s)


def redact(text: str) -> Redaction:
    counts = {"email": 0, "phone": 0, "personal_url": 0}

    def sub_url(m: re.Match) -> str:
        counts["personal_url"] += 1
        return "[PERSONAL_URL]"

    def sub_email(m: re.Match) -> str:
        counts["email"] += 1
        return "[EMAIL]"

    def sub_phone(m: re.Match) -> str:
        raw = m.group(0)
        if _digits(raw) < 9:
            return raw
        # Without an international prefix, skip amounts and ranges such as
        # "120 000 - 150 000" or "2024-2026".
        if not raw.lstrip().startswith(("+", "(")) and (
            re.search(r"\d{3}\s?000", raw) or re.fullmatch(r"\d{4}\s?-\s?\d{4}", raw.strip())
        ):
            return raw
        counts["phone"] += 1
        return "[PHONE]"

    out = PERSONAL_URL.sub(sub_url, text)
    out = EMAIL.sub(sub_email, out)
    out = PHONE.sub(sub_phone, out)
    return Redaction(out, {k: v for k, v in counts.items() if v})
