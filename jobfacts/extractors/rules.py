"""Rule-based baseline: regular expressions and lexicons, no model.

It is written the way a reasonable engineer would write a first version in a day, looking
only at the phrasings of the training split. Cues that only appear in held-out phrasings are
deliberately absent, so its test score shows how rules behave on unseen wording.
"""

from __future__ import annotations

import re

from jobfacts.extractors.base import Extraction, Extractor
from jobfacts.geo import COUNTRY_ALIASES, REGION_ALIASES, TIMEZONES
from jobfacts.schema import RawFacts

PAY_HINT = re.compile(r"salary|compensation|pay\b|rate:|we offer|rémunération|salaire|tarif|fourchette", re.I)
PAY_DISTRACTOR = re.compile(r"learning budget|allowance|leave|retreat|formation|prime|congés", re.I)
NUM = r"\d{1,3}(?:[ , ]\d{3})+(?:[.,]\d+)?|\d+(?:[.,]\d+)?"
AMOUNT = re.compile(rf"(C\$|\$|€|£)?\s?({NUM})\s?(k|K)?(?:\s?(€|£|\$))?")
PERIODS = [
    ("hour", r"per hour|/hour|an hour|/hr\b|hourly|de l'heure|/h\b|par heure|\(hour\)|\(hr\)"),
    ("day", r"per day|/day|a day|daily|par jour|/jour|\(day\)"),
    ("month", r"per month|/month|a month|monthly|/mo\b|par mois|/mois|mensuel|\(month\)|\(mo\)"),
    ("year", r"per year|/year|a year|annually|/yr\b|par an\b|/an\b|annuel|\(year\)|\(yr\)"),
]
CURRENCIES = [
    ("CAD", r"C\$|\bCAD\b"), ("XOF", r"FCFA|\bXOF\b"), ("CHF", r"\bCHF\b"), ("GBP", r"£|\bGBP\b"),
    ("EUR", r"€|\bEUR\b"), ("USD", r"\$|\bUSD\b"),
]


def _num(s: str) -> float:
    s = s.replace("\u202f", " ")
    if re.fullmatch(r"\d{1,3}(?:[ ,]\d{3})+(?:\.\d+)?", s):  # 120,000 / 120 000 / 1,200.50
        return float(s.replace(" ", "").replace(",", ""))
    if re.fullmatch(r"\d{1,3}(?: \d{3})+,\d+", s):  # 1 200,50
        return float(s.replace(" ", "").replace(",", "."))
    return float(s.replace(",", "."))


def _lines(text: str) -> list[str]:
    return [ln.strip(" -•\t") for ln in re.split(r"\n|(?<=\.)\s+(?=[A-Z0-9])", text) if ln.strip()]


def extract_pay(text: str) -> dict | None:
    for line in _lines(text):
        if not PAY_HINT.search(line) or PAY_DISTRACTOR.search(line):
            continue
        currency = next((c for c, pat in CURRENCIES if re.search(pat, line)), None)
        if currency is None:
            continue
        period = next((p for p, pat in PERIODS if re.search(pat, line, re.I)), None)
        amounts = []
        for m in AMOUNT.finditer(line):
            value = _num(m.group(2))
            if m.group(3):
                value *= 1000
            amounts.append(value)
        if not amounts:
            continue
        low = line.lower()
        if len(amounts) >= 2:
            lo, hi = amounts[0], amounts[1]
            if lo > hi:
                lo, hi = hi, lo
        elif re.search(r"up to|jusqu", low):
            lo, hi = None, amounts[0]
        elif re.search(r"\bfrom\b|starting|à partir", low):
            lo, hi = amounts[0], None
        else:
            lo = hi = amounts[0]
        return {"min": lo, "max": hi, "currency": currency, "period": period}
    return None


def _find_countries(fragment: str) -> list[str]:
    low = fragment.lower()
    found = []
    for name, code in sorted(COUNTRY_ALIASES.items(), key=lambda kv: -len(kv[0])):
        if len(name) <= 3:  # "us", "uk", "eu": match as whole words only
            pat = rf"(?<![\w.]){re.escape(name)}(?![\w])"
        else:
            pat = rf"\b{re.escape(name)}\b"
        if re.search(pat, low):
            if code not in found:
                found.append(code)
            low = re.sub(pat, " ", low)
    return found


def _find_regions(fragment: str) -> list[str]:
    low = fragment.lower()
    for name in COUNTRY_ALIASES:  # "South Africa" must not count as the AFRICA region
        if len(name) > 3:
            low = re.sub(rf"\b{re.escape(name)}\b", " ", low)
    found = []
    for name, code in sorted(REGION_ALIASES.items(), key=lambda kv: -len(kv[0])):
        if re.search(rf"(?<![\w]){re.escape(name)}(?![\w])", low):
            if code not in found:
                found.append(code)
            low = low.replace(name, " ")
    return found


ELIG_HINT = re.compile(
    r"location|based in|within|live in|open to|we hire|cannot hire|hire across|anywhere|worldwide|globally|"
    r"except|preferred|monde|résid|basés|télétravail|sauf|préférence", re.I)


def extract_eligibility(text: str) -> dict:
    out = {"regions": [], "countries": [], "excluded_countries": [], "preferred_countries": []}
    for line in _lines(text):
        if not ELIG_HINT.search(line) or re.search(r"language|langue|time ?zone|fuseau|visa", line, re.I):
            continue
        low = line.lower()
        excl = re.search(r"except|cannot hire|sauf", low)
        pref = re.search(r"preferred|préférence", low)
        if excl:
            base, rest = line[: excl.start()], line[excl.start():]
            out["excluded_countries"] += _find_countries(rest)
            out["regions"] += _find_regions(base)
            out["countries"] += _find_countries(base)
        elif pref:
            # "Worldwide, US preferred" / "Europe, de préférence en France"
            regions = _find_regions(line)
            countries = _find_countries(line)
            out["regions"] += regions
            out["preferred_countries"] += countries
        else:
            out["regions"] += _find_regions(line)
            out["countries"] += _find_countries(line)
        if re.search(r"anywhere", low) and "WORLDWIDE" not in out["regions"]:
            out["regions"].append("WORLDWIDE")
    for k in out:
        out[k] = sorted(set(out[k]))
    return out


def _offset(token: str) -> float | None:
    token = token.upper().replace("GMT", "UTC")
    m = re.fullmatch(r"UTC([+-]\d{1,2})(?::(30))?", token)
    if m:
        v = float(m.group(1))
        return v + (0.5 if m.group(2) and v >= 0 else -0.5 if m.group(2) else 0)
    if token == "UTC":
        return 0.0
    return TIMEZONES.get(token)


TZ_TOKEN = r"(?:UTC|GMT)(?:[+-]\d{1,2}(?::30)?)?|[A-Z]{2,4}"


def extract_timezone(text: str) -> dict | None:
    for line in _lines(text):
        if not re.search(r"time ?zone|hours|fuseau|utc|gmt", line, re.I):
            continue
        m = re.search(rf"({TZ_TOKEN})\s*(?:and|to|et|-|–)\s*({TZ_TOKEN})", line)
        if m:
            a, b = _offset(m.group(1)), _offset(m.group(2))
            if a is not None and b is not None and a <= b:
                return {"utc_min": a, "utc_max": b}
        m = re.search(rf"(?:±|\+/-)\s*(\d{{1,2}})\s*(?:h|hours?)\s*(?:of\s+)?({TZ_TOKEN})?", line)
        if m:
            tz = m.group(2) or next((t for t in re.findall(TZ_TOKEN, line) if _offset(t) is not None), None)
            x = _offset(tz) if tz else None
            if x is not None:
                n = float(m.group(1))
                return {"utc_min": max(-12, x - n), "utc_max": min(14, x + n)}
        for tok in re.findall(TZ_TOKEN, line):
            x = _offset(tok)
            if x is not None:
                return {"utc_min": x, "utc_max": x}
    return None


def extract_employment(text: str) -> str | None:
    low = text.lower()
    if re.search(r"internship|\bintern\b|\bstage\b|stagiaire", low):
        return "internship"
    if re.search(r"freelance|independent contractor|\bb2b\b", low):
        return "freelance"
    if re.search(r"part-time|part time|temps partiel", low):
        return "part_time"
    if re.search(r"month contract|fixed-term|\bcdd\b", low):
        return "contract"
    if re.search(r"full-time|full time|\bcdi\b|permanent|temps plein", low):
        return "full_time"
    return None


def extract_remote(text: str) -> str | None:
    low = text.lower()
    if re.search(r"hybrid|hybride", low):
        return "hybrid"
    if re.search(r"on-site|sur site", low):
        return "onsite"
    if re.search(r"100% remote|fully remote|full remote|télétravail à 100|\bremote\b|télétravail", low):
        return "fully_remote"
    return None


def extract_seniority(text: str) -> str | None:
    title = text.strip().splitlines()[0].lower() if text.strip() else ""
    for label, pat in [("intern", r"\bintern\b|stagiaire"), ("junior", r"\bjunior\b"),
                       ("mid", r"mid-level|intermediate|confirmé"), ("senior", r"\bsenior\b"),
                       ("lead", r"\blead\b|\bstaff\b")]:
        if re.search(pat, title):
            return label
    return None


LANG_NAMES = {"english": "en", "anglais": "en", "french": "fr", "français": "fr", "german": "de",
              "allemand": "de", "spanish": "es", "espagnol": "es", "portuguese": "pt", "portugais": "pt"}


def extract_languages(text: str) -> list[str]:
    out: set[str] = set()
    for line in _lines(text):
        if not re.search(r"fluent|proficiency|required|courant|maîtrise", line, re.I):
            continue
        for name, code in LANG_NAMES.items():
            if re.search(rf"\b{name}\b", line, re.I):
                out.add(code)
    return sorted(out)


def extract_visa(text: str) -> bool | None:
    for line in _lines(text):
        if not re.search(r"visa|sponsor", line, re.I):
            continue
        if re.search(r"unable|\bno\b|\bnot\b|cannot|pas de", line, re.I):
            return False
        return True
    return None


class RulesExtractor(Extractor):
    name = "rules"
    model_id = "rules-v1"

    def _extract(self, text: str) -> Extraction:
        raw = RawFacts(
            pay=extract_pay(text),
            employment_type=extract_employment(text),
            remote=extract_remote(text),
            eligibility=extract_eligibility(text),
            timezone=extract_timezone(text),
            seniority=extract_seniority(text),
            languages=extract_languages(text),
            visa_sponsorship=extract_visa(text),
        )
        return Extraction(raw, self.name, self.name, self.model_id, 0.0, confidence=1.0)
