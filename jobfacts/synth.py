"""Synthetic, labelled remote-job listings (English and French).

Every listing is fictional: invented companies, contacts on the reserved ``example.com``
domain and phone numbers in the fictional ``+1 555 01xx`` range. Labels are produced by the
generator itself, so they are exact.

Each fact is written with one of several surface forms. Forms flagged ``held_out`` never
appear in the training split: the test split measures generalisation to unseen wording.
"""

from __future__ import annotations

import random
import re
from collections.abc import Callable
from dataclasses import dataclass, field

from jobfacts.schema import RawFacts

# --------------------------------------------------------------------------- vocab

COMPANIES = [
    "Kelvora Data", "Tamblin AI", "Norvessa", "Quilldrop", "Brimloch Labs", "Ostrava Cloud",
    "Pellucid Works", "Zantrio", "Movenna Health", "Corvanta", "Lumetry Systems", "Tessaline",
    "Hallowmere Tech", "Vantorix", "Sablewind", "Orrisa Pay", "Glimmerhaus", "Fennick & Rowe",
    "Talvio Learning", "Ambrevo", "Quorrel Insights", "Nadrell Logistics", "Velisto", "Ombrae",
]
ROLES_EN = [
    "Machine Learning Engineer", "Data Engineer", "Backend Engineer (Python)", "Product Designer",
    "Customer Success Manager", "Data Analyst", "DevOps Engineer", "Generative AI Engineer",
    "Technical Writer", "Growth Marketing Manager", "Frontend Engineer", "Data Scientist",
]
ROLES_FR = [
    "Ingénieur·e Machine Learning", "Data Engineer", "Développeur·se Back-end Python",
    "Product Designer", "Chargé·e de relation client", "Data Analyst", "Ingénieur·e DevOps",
    "Ingénieur·e IA générative", "Rédacteur·rice technique", "Responsable marketing",
]
FIRST = ["alex", "sam", "jordan", "maya", "leo", "ines", "noah", "awa", "omar", "lena"]
LAST = ["martin", "diallo", "smith", "garcia", "nguyen", "kowalski", "dupont", "mensah"]

COUNTRY_EN = {
    "US": "the US", "CA": "Canada", "GB": "the UK", "FR": "France", "DE": "Germany",
    "ES": "Spain", "PT": "Portugal", "NL": "the Netherlands", "BE": "Belgium", "CH": "Switzerland",
    "IE": "Ireland", "PL": "Poland", "SN": "Senegal", "NG": "Nigeria", "KE": "Kenya",
    "ZA": "South Africa", "MA": "Morocco", "CI": "Côte d'Ivoire", "BR": "Brazil", "MX": "Mexico",
    "AR": "Argentina", "CO": "Colombia", "IN": "India", "PH": "Philippines", "JP": "Japan",
    "AU": "Australia", "LU": "Luxembourg", "RU": "Russia", "BY": "Belarus", "IR": "Iran",
    "CU": "Cuba", "SY": "Syria", "KP": "North Korea",
}
# (name, "in <country>" form)
COUNTRY_FR = {
    "US": ("États-Unis", "aux États-Unis"), "CA": ("Canada", "au Canada"),
    "GB": ("Royaume-Uni", "au Royaume-Uni"), "FR": ("France", "en France"),
    "DE": ("Allemagne", "en Allemagne"), "ES": ("Espagne", "en Espagne"),
    "PT": ("Portugal", "au Portugal"), "NL": ("Pays-Bas", "aux Pays-Bas"),
    "BE": ("Belgique", "en Belgique"), "CH": ("Suisse", "en Suisse"),
    "LU": ("Luxembourg", "au Luxembourg"), "SN": ("Sénégal", "au Sénégal"),
    "CI": ("Côte d'Ivoire", "en Côte d'Ivoire"), "MA": ("Maroc", "au Maroc"),
    "NG": ("Nigeria", "au Nigeria"), "KE": ("Kenya", "au Kenya"), "BR": ("Brésil", "au Brésil"),
    "IN": ("Inde", "en Inde"), "RU": ("Russie", "en Russie"), "BY": ("Biélorussie", "en Biélorussie"),
    "IR": ("Iran", "en Iran"), "CU": ("Cuba", "à Cuba"), "SY": ("Syrie", "en Syrie"),
    "KP": ("Corée du Nord", "en Corée du Nord"),
}
REGION_EN = {
    "EU": ["the EU", "the European Union"], "EUROPE": ["Europe"], "EMEA": ["EMEA"],
    "AFRICA": ["Africa"], "NORTH_AMERICA": ["North America"], "LATAM": ["Latin America", "LATAM"],
    "AMERICAS": ["the Americas"], "APAC": ["APAC", "Asia-Pacific"],
}
REGION_FR = {
    "EU": ("l'Union européenne", "dans l'Union européenne"), "EUROPE": ("l'Europe", "en Europe"),
    "EMEA": ("la zone EMEA", "dans la zone EMEA"), "AFRICA": ("l'Afrique", "en Afrique"),
    "NORTH_AMERICA": ("l'Amérique du Nord", "en Amérique du Nord"),
    "LATAM": ("l'Amérique latine", "en Amérique latine"), "APAC": ("l'Asie-Pacifique", "en Asie-Pacifique"),
}
EXCLUDABLE = ["RU", "BY", "IR", "CU", "SY", "KP"]
OFFICES = {"Lisbon": "PT", "Berlin": "DE", "Paris": "FR", "Dakar": "SN", "London": "GB",
           "Toronto": "CA", "Austin": "US", "Lagos": "NG", "Nairobi": "KE", "Madrid": "ES"}
OFFICES_FR = {"Lisbonne": "PT", "Berlin": "DE", "Paris": "FR", "Dakar": "SN", "Londres": "GB",
              "Toronto": "CA", "Abidjan": "CI", "Casablanca": "MA", "Bruxelles": "BE", "Genève": "CH"}
TZ = {"CET": 1, "EST": -5, "PST": -8, "GMT": 0, "WAT": 1, "EAT": 3, "IST": 5.5, "SGT": 8, "BRT": -3}
SYMBOL = {"USD": "$", "EUR": "€", "GBP": "£", "CAD": "C$", "CHF": "CHF ", "XOF": ""}

PERIOD_EN = {
    "year": ["per year", "/year", "a year", "annually", "/yr"],
    "month": ["per month", "/month", "a month", "monthly", "/mo"],
    "hour": ["per hour", "/hour", "an hour", "/hr", "hourly"],
    "day": ["per day", "/day", "a day", "daily"],
}
PERIOD_FR = {
    "year": ["par an", "/an", "brut annuel", "annuels"],
    "month": ["par mois", "/mois", "brut mensuel", "mensuels"],
    "hour": ["de l'heure", "/h", "par heure"],
    "day": ["par jour", "/jour"],
}
LANG_EN = {"en": "English", "fr": "French", "de": "German", "es": "Spanish", "pt": "Portuguese"}
LANG_FR = {"en": "anglais", "fr": "français", "de": "allemand", "es": "espagnol", "pt": "portugais"}


# --------------------------------------------------------------------------- helpers

@dataclass
class Form:
    """A surface form for a fact. ``render`` returns the text."""

    name: str
    render: Callable[..., str]
    held_out: bool = False


@dataclass
class Listing:
    id: str
    lang: str
    split: str
    text: str
    labels: dict
    forms: list[str] = field(default_factory=list)
    held_out_forms: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "id": self.id, "lang": self.lang, "split": self.split, "text": self.text,
            "labels": self.labels, "forms": self.forms, "held_out_forms": self.held_out_forms,
        }


def _join_en(items: list[str], conj: str = "or") -> str:
    if len(items) == 1:
        return items[0]
    return ", ".join(items[:-1]) + f" {conj} " + items[-1]


def _join_fr(items: list[str], conj: str = "ou") -> str:
    if len(items) == 1:
        return items[0]
    return ", ".join(items[:-1]) + f" {conj} " + items[-1]


def _utc(x: float) -> str:
    if x == 0:
        return "UTC"
    sign = "+" if x > 0 else "-"
    v = abs(x)
    return f"UTC{sign}{int(v)}" if v == int(v) else f"UTC{sign}{int(v)}:30"


class Generator:
    def __init__(self, seed: int, split: str):
        self.rng = random.Random(seed)
        self.split = split
        self.forms: list[str] = []
        self.held: list[str] = []
        self.code_before = False

    # ---- form selection
    def pick(self, forms: list[Form]) -> Form:
        if self.split == "train":
            pool = [f for f in forms if not f.held_out]
        else:
            held = [f for f in forms if f.held_out]
            pool = held if held and self.rng.random() < 0.4 else forms
        f = self.rng.choice(pool)
        self.forms.append(f.name)
        if f.held_out:
            self.held.append(f.name)
        return f

    def choice(self, seq):
        return self.rng.choice(seq)

    # ---- numbers
    def money(self, amount: float, currency: str, lang: str, style: str) -> str:
        if currency == "XOF":
            n = f"{int(amount):,}".replace(",", " ")
            return f"{n} FCFA" if style != "code" else f"{n} XOF"
        if style == "k":
            k = amount / 1000
            ks = f"{k:g}"
            if lang == "fr":
                return f"{ks} k€" if currency == "EUR" else f"{ks}k {currency}"
            return f"{SYMBOL[currency]}{ks}k" if currency in ("USD", "GBP", "CAD", "EUR") else f"{ks}k {currency}"
        whole = amount == int(amount)
        if lang == "fr":
            n = f"{int(amount):,}".replace(",", " ") if whole else f"{amount:.2f}".replace(".", ",")
            if style == "code":
                return f"{n} {currency}"
            sym = SYMBOL[currency].strip()
            return f"{n} {sym or currency}" if currency not in ("USD", "CAD") else f"{n} {currency}"
        n = f"{int(amount):,}" if whole else f"{amount:.2f}"
        if style == "code":
            return f"{currency} {n}" if self.code_before else f"{n} {currency}"
        if currency in ("USD", "GBP", "EUR", "CAD"):
            return f"{SYMBOL[currency]}{n}"
        return f"{currency} {n}"

    def amount(self, currency: str, period: str) -> float:
        r = self.rng
        if currency == "XOF":
            if period == "year":
                return r.randrange(36, 361) * 100_000
            if period == "month":
                return r.randrange(6, 61) * 50_000
            if period == "day":
                return r.randrange(5, 41) * 5_000
            return r.randrange(2, 21) * 1_000
        if period == "year":
            return r.randrange(30, 201) * 1000 if r.random() < 0.7 else r.randrange(6, 41) * 5000
        if period == "month":
            return r.randrange(20, 151) * 100
        if period == "day":
            return r.randrange(15, 91) * 10
        return float(r.randrange(15, 151)) if r.random() < 0.85 else r.randrange(30, 300) / 2

    # ---- slots ------------------------------------------------------------------

    def pay(self, lang: str) -> tuple[str | None, dict | None]:
        r = self.rng
        if r.random() < 0.22:
            if r.random() < 0.5:
                return None, None
            line = self.pick([
                Form("pay_none_competitive", lambda: "Salary: competitive, based on experience" if lang == "en" else "Rémunération : selon profil"),
                Form("pay_none_doe", lambda: "Compensation: DOE" if lang == "en" else "Salaire : à négocier"),
                Form("pay_none_ho", lambda: "Pay will be discussed during the first call" if lang == "en" else "Le salaire sera discuté lors du premier échange", held_out=True),
            ]).render()
            return line, None
        currency = r.choices(["USD", "EUR", "GBP", "CAD", "CHF", "XOF"],
                             [0.45, 0.25, 0.1, 0.07, 0.05, 0.08] if lang == "en" else [0.15, 0.55, 0.03, 0.07, 0.05, 0.15])[0]
        period = r.choices(["year", "month", "hour", "day"], [0.45, 0.25, 0.2, 0.1])[0]
        shape = r.choices(["range", "from", "upto", "single"], [0.68, 0.11, 0.11, 0.10])[0]
        self.code_before = r.random() < 0.5
        a, b = sorted([self.amount(currency, period), self.amount(currency, period)])
        if shape == "range" and a == b:
            b = a * 1.2 if period not in ("hour",) else a + 10
            b = round(b, 2)
        lo, hi = {"range": (a, b), "from": (a, None), "upto": (None, b), "single": (a, a)}[shape]
        style = "k" if period in ("year", "month") and currency != "XOF" and all(
            v is None or (v % 1000 == 0) for v in (lo, hi)) and r.random() < 0.4 else r.choice(["full", "full", "code"])
        m = lambda v: self.money(v, currency, lang, style)  # noqa: E731
        per = r.choice(PERIOD_EN[period] if lang == "en" else PERIOD_FR[period])
        sep = r.choice([" – ", "-", " - ", " to "]) if lang == "en" else r.choice([" – ", " - ", " à "])

        if lang == "en":
            forms = {
                "range": [
                    Form("pay_range_salary", lambda: f"Salary: {m(lo)}{sep}{m(hi)} {per}"),
                    Form("pay_range_comp", lambda: f"Compensation: {m(lo)}{sep}{m(hi)} {per}"),
                    Form("pay_range_offer", lambda: f"We offer {m(lo)}{sep}{m(hi)} {per}, depending on experience."),
                    Form("pay_range_band", lambda: f"Pay band: {m(lo)}{sep}{m(hi)} ({per.strip('/')})"),
                    Form("pay_range_budget_ho", lambda: f"The budget for this role sits between {m(lo)} and {m(hi)} {per}.", held_out=True),
                    Form("pay_range_emoji_ho", lambda: f"💰 {m(lo)}{sep}{m(hi)} {per}", held_out=True),
                ],
                "from": [
                    Form("pay_from_starting", lambda: f"Salary starting at {m(lo)} {per}"),
                    Form("pay_from_from", lambda: f"Compensation: from {m(lo)} {per}"),
                    Form("pay_from_plus_ho", lambda: f"Pay: {m(lo)}+ {per}", held_out=True),
                ],
                "upto": [
                    Form("pay_upto_upto", lambda: f"Salary: up to {m(hi)} {per}"),
                    Form("pay_upto_max", lambda: f"Compensation of up to {m(hi)} {per}"),
                    Form("pay_upto_capped_ho", lambda: f"Pay is capped at {m(hi)} {per}.", held_out=True),
                ],
                "single": [
                    Form("pay_single_rate", lambda: f"Rate: {m(lo)} {per}"),
                    Form("pay_single_fixed", lambda: f"Fixed salary of {m(lo)} {per}"),
                    Form("pay_single_flat_ho", lambda: f"This position pays a flat {m(lo)} {per}.", held_out=True),
                ],
            }[shape]
        else:
            forms = {
                "range": [
                    Form("pay_range_fr_remu", lambda: f"Rémunération : {m(lo)}{sep}{m(hi)} {per}"),
                    Form("pay_range_fr_entre", lambda: f"Salaire : entre {m(lo)} et {m(hi)} {per}"),
                    Form("pay_range_fr_fourchette", lambda: f"Fourchette de salaire : {m(lo)}{sep}{m(hi)} {per}"),
                    Form("pay_range_fr_package_ho", lambda: f"Package proposé : {m(lo)}{sep}{m(hi)} {per}, selon expérience.", held_out=True),
                ],
                "from": [
                    Form("pay_from_fr_partir", lambda: f"Salaire à partir de {m(lo)} {per}"),
                    Form("pay_from_fr_minimum_ho", lambda: f"Rémunération minimale : {m(lo)} {per}", held_out=True),
                ],
                "upto": [
                    Form("pay_upto_fr_jusqua", lambda: f"Salaire jusqu'à {m(hi)} {per}"),
                    Form("pay_upto_fr_plafond_ho", lambda: f"Rémunération plafonnée à {m(hi)} {per}.", held_out=True),
                ],
                "single": [
                    Form("pay_single_fr_fixe", lambda: f"Salaire fixe de {m(lo)} {per}"),
                    Form("pay_single_fr_tarif", lambda: f"Tarif : {m(lo)} {per}"),
                ],
            }[shape]
        line = self.pick(forms).render()
        return line, {"min": lo, "max": hi, "currency": currency, "period": period}

    def eligibility(self, lang: str, office_country: str | None) -> tuple[str | None, dict]:
        r = self.rng
        empty = {"regions": [], "countries": [], "excluded_countries": [], "preferred_countries": []}
        if office_country:
            others = [c for c in (COUNTRY_EN if lang == "en" else COUNTRY_FR) if c not in EXCLUDABLE and c != office_country]
            cs = [office_country] + r.sample(others, r.choice([0, 0, 1]))
            return self._countries_line(lang, cs, remote_word=False), {**empty, "countries": cs}
        kind = r.choices(
            ["worldwide", "world_pref", "world_excl", "regions", "countries", "region_pref", "none"],
            [0.24, 0.09, 0.08, 0.24, 0.2, 0.05, 0.10],
        )[0]
        if kind == "none":
            return None, empty
        if kind in ("worldwide", "world_pref", "world_excl"):
            label = {**empty, "regions": ["WORLDWIDE"]}
            if kind == "worldwide":
                forms = [
                    Form("elig_ww_location", lambda: "Location: Remote (worldwide)"),
                    Form("elig_ww_anywhere", lambda: "Fully remote: work from anywhere in the world."),
                    Form("elig_ww_global", lambda: "We hire globally; this role is open worldwide."),
                    Form("elig_ww_earth_ho", lambda: "Location: anywhere on Earth with a good internet connection.", held_out=True),
                ] if lang == "en" else [
                    Form("elig_ww_fr_monde", lambda: "Localisation : télétravail, monde entier"),
                    Form("elig_ww_fr_partout", lambda: "Poste ouvert partout dans le monde."),
                    Form("elig_ww_fr_pays_ho", lambda: "Vous pouvez travailler depuis n'importe quel pays.", held_out=True),
                ]
                return self.pick(forms).render(), label
            if kind == "world_pref":
                pc = r.choice(["US", "GB", "CA", "FR", "DE"] if lang == "en" else ["FR", "BE", "CA", "SN"])
                label["preferred_countries"] = [pc]
                forms = [
                    Form("elig_wwpref_dash", lambda: f"Remote - Worldwide, {COUNTRY_EN[pc].replace('the ', '')} preferred"),
                    Form("elig_wwpref_sentence", lambda: f"Open worldwide; candidates based in {COUNTRY_EN[pc]} are preferred."),
                    Form("elig_wwpref_bonus_ho", lambda: f"Anywhere in the world is fine, but being in {COUNTRY_EN[pc]} is a plus.", held_out=True),
                ] if lang == "en" else [
                    Form("elig_wwpref_fr", lambda: f"Monde entier, avec une préférence pour les candidats basés {COUNTRY_FR[pc][1]}."),
                    Form("elig_wwpref_fr_atout_ho", lambda: f"Télétravail depuis n'importe où ; résider {COUNTRY_FR[pc][1]} est un atout.", held_out=True),
                ]
                return self.pick(forms).render(), label
            ex = sorted(r.sample(EXCLUDABLE, r.choice([1, 2, 3])))
            label["excluded_countries"] = ex
            if lang == "en":
                names = [COUNTRY_EN[c] for c in ex]
                forms = [
                    Form("elig_wwexcl_except", lambda: f"Remote anywhere except {_join_en(names, 'and')}."),
                    Form("elig_wwexcl_cannot", lambda: f"Open worldwide. We cannot hire in {_join_en(names, 'or')}."),
                    Form("elig_wwexcl_sanctions_ho", lambda: f"Global role; due to sanctions, residents of {_join_en(names, 'and')} are not eligible.", held_out=True),
                ]
            else:
                names = [COUNTRY_FR[c][1] for c in ex]
                forms = [
                    Form("elig_wwexcl_fr_sauf", lambda: f"Partout dans le monde, sauf {_join_fr(names, 'et')}."),
                    Form("elig_wwexcl_fr_impossible_ho", lambda: f"Poste mondial ; nous ne pouvons pas recruter {_join_fr(names, 'ni')}.", held_out=True),
                ]
            return self.pick(forms).render(), label
        if kind in ("regions", "region_pref"):
            pool = list(REGION_EN if lang == "en" else REGION_FR)
            regs = sorted(r.sample(pool, 1 if r.random() < 0.75 or kind == "region_pref" else 2))
            label = {**empty, "regions": regs}
            if kind == "region_pref":
                from jobfacts.geo import REGIONS
                cands = sorted(c for c in REGIONS[regs[0]] if c in (COUNTRY_EN if lang == "en" else COUNTRY_FR) and c not in EXCLUDABLE)
                if cands:
                    pc = r.choice(cands)
                    label["preferred_countries"] = [pc]
                    if lang == "en":
                        rn = r.choice(REGION_EN[regs[0]])
                        line = self.pick([
                            Form("elig_regpref", lambda: f"Remote across {rn}, {COUNTRY_EN[pc].replace('the ', '')} preferred."),
                            Form("elig_regpref_ho", lambda: f"Anywhere in {rn} works; we lean towards people in {COUNTRY_EN[pc]}.", held_out=True),
                        ]).render()
                    else:
                        line = self.pick([Form("elig_regpref_fr", lambda: f"Télétravail {REGION_FR[regs[0]][1]}, de préférence {COUNTRY_FR[pc][1]}.")]).render()
                    return line, label
            if lang == "en":
                rn = [r.choice(REGION_EN[x]) for x in regs]
                forms = [
                    Form("elig_reg_open", lambda: f"Open to candidates based in {_join_en(rn, 'or')}."),
                    Form("elig_reg_only", lambda: f"Location: Remote ({_join_en(rn, 'or')} only)"),
                    Form("elig_reg_hire", lambda: f"We hire across {_join_en(rn, 'and')}."),
                    Form("elig_reg_reside_ho", lambda: f"You must reside within {_join_en(rn, 'or')}.", held_out=True),
                ]
            else:
                rn = [REGION_FR[x][1] for x in regs]
                forms = [
                    Form("elig_reg_fr_ouvert", lambda: f"Ouvert aux candidats basés {_join_fr(rn)}."),
                    Form("elig_reg_fr_depuis", lambda: f"Télétravail possible uniquement {_join_fr(rn)}."),
                    Form("elig_reg_fr_residence_ho", lambda: f"Résidence obligatoire {_join_fr(rn)}.", held_out=True),
                ]
            return self.pick(forms).render(), label
        # countries
        pool = [c for c in (COUNTRY_EN if lang == "en" else COUNTRY_FR) if c not in EXCLUDABLE]
        cs = sorted(r.sample(pool, r.choice([1, 1, 2, 3])))
        return self._countries_line(lang, cs), {**empty, "countries": cs}

    def _countries_line(self, lang: str, cs: list[str], remote_word: bool = True) -> str:
        if lang == "en":
            names = [COUNTRY_EN[c] for c in cs]
            forms = [
                Form("elig_cty_based", lambda: f"Must be based in {_join_en(names, 'or')}."),
                Form("elig_cty_within", lambda: f"Remote within {_join_en(names, 'or')} only."),
                Form("elig_cty_live", lambda: f"Candidates must live in {_join_en(names, 'or')}."),
                Form("elig_cty_righttowork_ho", lambda: f"You need the right to work in {_join_en(names, 'or')}.", held_out=True),
            ]
        else:
            names = [COUNTRY_FR[c][1] for c in cs]
            forms = [
                Form("elig_cty_fr_uniquement", lambda: f"Télétravail autorisé uniquement depuis : {_join_fr([COUNTRY_FR[c][0] for c in cs], 'ou')}."),
                Form("elig_cty_fr_resider", lambda: f"Vous devez résider {_join_fr(names)}."),
                Form("elig_cty_fr_autorisation_ho", lambda: f"Autorisation de travail requise {_join_fr(names)}.", held_out=True),
            ]
        if not remote_word:  # hybrid / on-site listings: avoid "remote" wording that would contradict the mode
            forms = [f for f in forms if f.name not in ("elig_cty_within", "elig_cty_fr_uniquement")]
        return self.pick(forms).render()

    def timezone(self, lang: str) -> tuple[str | None, dict | None]:
        r = self.rng
        if r.random() < 0.45:
            return None, None
        kind = r.choice(["aligned", "within", "between"])
        if kind == "aligned":
            name = r.choice(list(TZ))
            x = TZ[name]
            label = {"utc_min": x, "utc_max": x}
            forms = [
                Form("tz_aligned_hours", lambda: f"Working hours aligned with {name} ({_utc(x)})."),
                Form("tz_aligned_work", lambda: f"You will work {name} business hours."),
                Form("tz_aligned_core_ho", lambda: f"Core hours follow {name}.", held_out=True),
            ] if lang == "en" else [
                Form("tz_aligned_fr", lambda: f"Horaires alignés sur le fuseau {name} ({_utc(x)})."),
                Form("tz_aligned_fr_ho", lambda: f"Vous travaillerez aux heures de bureau {name}.", held_out=True),
            ]
        elif kind == "within":
            name = r.choice(list(TZ))
            n = r.choice([1, 2, 3, 4])
            x = TZ[name]
            label = {"utc_min": max(-12, x - n), "utc_max": min(14, x + n)}
            forms = [
                Form("tz_within_pm", lambda: f"Candidates must be within ±{n} hours of {name}."),
                Form("tz_within_plusminus", lambda: f"Timezone: {name} +/- {n} h"),
            ] if lang == "en" else [
                Form("tz_within_fr", lambda: f"Fuseau horaire : {name} à ±{n} h."),
            ]
        else:
            a = r.choice([-8, -6, -5, -3, -1, 0, 1])
            b = a + r.choice([2, 3, 4, 5, 6])
            label = {"utc_min": a, "utc_max": b}
            forms = [
                Form("tz_between_utc", lambda: f"Timezone: between {_utc(a)} and {_utc(b)}."),
                Form("tz_between_range", lambda: f"We hire in time zones {_utc(a)} to {_utc(b)}."),
                Form("tz_between_gmt_ho", lambda: f"{_utc(a).replace('UTC', 'GMT')} to {_utc(b).replace('UTC', 'GMT')} only.", held_out=True),
            ] if lang == "en" else [
                Form("tz_between_fr", lambda: f"Fuseau horaire : entre {_utc(a)} et {_utc(b)}."),
            ]
        return self.pick(forms).render(), label

    def employment(self, lang: str, seniority: str | None = None) -> tuple[str | None, str | None]:
        r = self.rng
        if seniority == "intern":
            # The title ("... Intern", "Stagiaire ...") already states it; the line is optional.
            if r.random() < 0.3:
                return None, "internship"
            t = "internship"
        elif r.random() < 0.15:
            return None, None
        else:
            t = r.choices(["full_time", "part_time", "contract", "freelance"], [0.55, 0.11, 0.16, 0.18])[0]
        months = r.choice([3, 6, 12, 18])
        hours = r.choice([15, 20, 24, 30])
        en = {
            "full_time": [Form("emp_ft_full", lambda: "Full-time"), Form("emp_ft_type", lambda: "Employment type: full time, permanent"),
                          Form("emp_ft_hours_ho", lambda: "Permanent position, 40 hours per week.", held_out=True)],
            "part_time": [Form("emp_pt", lambda: f"Part-time ({hours} h/week)"), Form("emp_pt_type", lambda: "Employment type: part time")],
            "contract": [Form("emp_ct_months", lambda: f"{months}-month contract"), Form("emp_ct_fixed", lambda: f"Fixed-term contract ({months} months)"),
                         Form("emp_ct_temp_ho", lambda: f"Temporary role for {months} months, extension possible.", held_out=True)],
            "freelance": [Form("emp_fl_mission", lambda: "Freelance mission"), Form("emp_fl_contractor", lambda: "Engagement: independent contractor (B2B)"),
                          Form("emp_fl_invoice_ho", lambda: "You will invoice us as a self-employed professional.", held_out=True)],
            "internship": [Form("emp_in", lambda: f"Internship ({months} months)"), Form("emp_in_paid", lambda: "Paid internship")],
        }
        fr = {
            "full_time": [Form("emp_fr_cdi", lambda: "CDI, temps plein"), Form("emp_fr_ft", lambda: "Type de contrat : CDI"),
                          Form("emp_fr_cdi_long_ho", lambda: "Contrat à durée indéterminée.", held_out=True)],
            "part_time": [Form("emp_fr_pt", lambda: f"Temps partiel ({hours} h par semaine)")],
            "contract": [Form("emp_fr_cdd", lambda: f"CDD de {months} mois")],
            "freelance": [Form("emp_fr_fl", lambda: "Mission freelance"), Form("emp_fr_fl_ho", lambda: "Statut indépendant, facturation mensuelle.", held_out=True)],
            "internship": [Form("emp_fr_stage", lambda: f"Stage de {months} mois")],
        }
        return self.pick((en if lang == "en" else fr)[t]).render(), t

    def remote_mode(self, lang: str) -> tuple[str | None, str | None, str | None]:
        """Returns (line, label, office_country)."""
        r = self.rng
        t = r.choices(["fully_remote", "hybrid", "onsite", None], [0.65, 0.15, 0.05, 0.15])[0]
        if t is None:
            return None, None, None
        offices = OFFICES if lang == "en" else OFFICES_FR
        city = r.choice(list(offices))
        days = r.choice([1, 2, 3])
        en = {
            "fully_remote": [Form("rem_full_100", lambda: "100% remote"), Form("rem_full_fully", lambda: "Fully remote, distributed team"),
                             Form("rem_full_remotefirst_ho", lambda: "Remote-first: there is no office to come to.", held_out=True)],
            "hybrid": [Form("rem_hyb", lambda: f"Hybrid: {days} day(s) a week in our {city} office"),
                       Form("rem_hyb_ho", lambda: f"Mostly remote, with {days} office day(s) per week in {city}.", held_out=True)],
            "onsite": [Form("rem_on", lambda: f"On-site in our {city} office")],
        }
        fr = {
            "fully_remote": [Form("rem_fr_full", lambda: "Télétravail à 100 %"), Form("rem_fr_fullremote", lambda: "Full remote")],
            "hybrid": [Form("rem_fr_hyb", lambda: f"Hybride : {days} jour(s) par semaine dans nos bureaux de {city}")],
            "onsite": [Form("rem_fr_on", lambda: f"Poste sur site, à {city}")],
        }
        line = self.pick((en if lang == "en" else fr)[t]).render()
        return line, t, (offices[city] if t in ("hybrid", "onsite") else None)

    def seniority(self, lang: str) -> tuple[str, str | None, str | None]:
        """Returns (title prefix/suffix word, requirement line, label)."""
        r = self.rng
        if r.random() < 0.2:
            return "", None, None
        s = r.choices(["intern", "junior", "mid", "senior", "lead"], [0.06, 0.2, 0.22, 0.38, 0.14])[0]
        years = {"intern": None, "junior": r.choice([0, 1, 2]), "mid": r.choice([2, 3, 4]),
                 "senior": r.choice([5, 6, 7, 8]), "lead": r.choice([7, 8, 10])}[s]
        if lang == "en":
            word = {"intern": "Intern", "junior": "Junior", "mid": r.choice(["Mid-level", "Intermediate"]),
                    "senior": "Senior", "lead": r.choice(["Lead", "Staff"])}[s]
            req = None if not years else f"{years}+ years of relevant experience."
        else:
            word = {"intern": "Stagiaire", "junior": "junior", "mid": "confirmé·e", "senior": "senior", "lead": "lead"}[s]
            req = None if not years else f"Au moins {years} ans d'expérience sur un poste similaire."
        return word, req, s

    def languages(self, lang: str) -> tuple[str | None, list[str]]:
        r = self.rng
        opts = [([], 0.3), (["en"], 0.38), (["fr"], 0.08), (["en", "fr"], 0.16), (["de", "en"], 0.03),
                (["en", "es"], 0.03), (["en", "pt"], 0.02)]
        langs = r.choices([o[0] for o in opts], [o[1] for o in opts])[0]
        if not langs:
            return None, []
        if lang == "en":
            names = [LANG_EN[x] for x in langs]
            forms = [
                Form("lang_fluent", lambda: f"Fluent {_join_en(names, 'and')} required."),
                Form("lang_professional", lambda: f"Professional working proficiency in {_join_en(names, 'and')}."),
                Form("lang_working_ho", lambda: f"Our working language{'s are' if len(names) > 1 else ' is'} {_join_en(names, 'and')}.", held_out=True),
            ]
        else:
            names = [LANG_FR[x] for x in langs]
            forms = [
                Form("lang_fr_courant", lambda: f"{_join_fr(names, 'et').capitalize()} courant{'s' if len(names) > 1 else ''} exigé{'s' if len(names) > 1 else ''}."),
                Form("lang_fr_maitrise", lambda: f"Maîtrise indispensable : {_join_fr(names, 'et')}."),
                Form("lang_fr_travail_ho", lambda: f"Langue{'s' if len(names) > 1 else ''} de travail : {_join_fr(names, 'et')}.", held_out=True),
            ]
        return self.pick(forms).render(), langs

    def visa(self, lang: str) -> tuple[str | None, bool | None]:
        r = self.rng
        v = r.choices([None, True, False], [0.68, 0.13, 0.19])[0]
        if v is None:
            return None, None
        if lang == "en":
            forms = [Form("visa_yes", lambda: "Visa sponsorship available."), Form("visa_yes_sponsor", lambda: "We sponsor work visas for this role."),
                     Form("visa_yes_relocation_ho", lambda: "Relocation package and visa support provided.", held_out=True)] if v else \
                    [Form("visa_no", lambda: "We are unable to sponsor visas."), Form("visa_no_short", lambda: "No visa sponsorship."),
                     Form("visa_no_already_ho", lambda: "Sponsorship is not offered, so you must already hold a work permit.", held_out=True)]
        else:
            forms = [Form("visa_fr_yes", lambda: "Parrainage de visa possible.")] if v else \
                    [Form("visa_fr_no", lambda: "Pas de parrainage de visa."), Form("visa_fr_no_ho", lambda: "Nous ne prenons pas en charge les démarches de visa.", held_out=True)]
        return self.pick(forms).render(), v

    # ---- boilerplate with distractor numbers --------------------------------

    def intro(self, lang: str, company: str) -> str:
        r = self.rng
        year = r.randrange(2009, 2025)
        size = r.randrange(8, 400)
        countries = r.randrange(3, 40)
        if lang == "en":
            return r.choice([
                f"{company} was founded in {year} and now counts {size} people across {countries} countries.",
                f"At {company}, a team of {size} builds tools used by thousands of small businesses.",
                f"{company} ({size} employees, founded {year}) helps companies make sense of their data.",
            ])
        return r.choice([
            f"Fondée en {year}, {company} compte aujourd'hui {size} collaborateurs dans {countries} pays.",
            f"Chez {company}, une équipe de {size} personnes conçoit des outils pour les PME.",
        ])

    def duties(self, lang: str) -> list[str]:
        en = ["Design, build and maintain production services.", "Work closely with product and design teams.",
              "Write clear documentation and review code.", "Own features from idea to production.",
              "Analyse data and share insights with stakeholders.", "Improve reliability, monitoring and costs."]
        fr = ["Concevoir et maintenir des services en production.", "Travailler avec les équipes produit et design.",
              "Rédiger une documentation claire et relire le code.", "Porter des fonctionnalités de l'idée à la production.",
              "Analyser les données et partager vos conclusions."]
        return self.rng.sample(en if lang == "en" else fr, 3)

    def benefits(self, lang: str) -> list[str]:
        r = self.rng
        if lang == "en":
            pool = [f"{r.randrange(20, 31)} days of paid leave", f"${r.randrange(5, 31) * 100} yearly learning budget",
                    f"€{r.randrange(3, 11) * 100} equipment allowance", "Stock options", "Health insurance",
                    f"{r.randrange(2, 5)} team retreats a year", "401(k) matching"]
        else:
            pool = [f"{r.randrange(25, 31)} jours de congés payés", f"Budget formation de {r.randrange(5, 31) * 100} € par an",
                    "Mutuelle prise en charge à 100 %", f"Prime de transport de {r.randrange(3, 11) * 10} € par mois",
                    "Tickets restaurant"]
        return r.sample(pool, 3)

    def contact(self, lang: str) -> str:
        r = self.rng
        email = f"{r.choice(FIRST)}.{r.choice(LAST)}@example.com"
        phone = f"+1 555 01{r.randrange(0, 100):02d} {r.randrange(0, 10000):04d}"
        if lang == "en":
            return r.choice([f"Questions? Write to {email}.", f"Contact our recruiter at {email} or {phone}.",
                             "Apply through our careers page."])
        return r.choice([f"Des questions ? Écrivez à {email}.", f"Contact : {email} / {phone}", "Postulez via notre page carrières."])

    # ---- assembly ------------------------------------------------------------

    def listing(self, idx: int) -> Listing:
        r = self.rng
        self.forms, self.held = [], []
        lang = "en" if r.random() < 0.75 else "fr"
        company = r.choice(COMPANIES)
        role = r.choice(ROLES_EN if lang == "en" else ROLES_FR)

        word, req_years, seniority = self.seniority(lang)
        rem_line, remote, office = self.remote_mode(lang)
        elig_line, elig = self.eligibility(lang, office)
        if remote is None and elig_line and re.search(r"\bremote\b|télétravail", elig_line, re.I):
            remote = "fully_remote"  # "Remote (EU only)" states the remote mode too
        pay_line, pay = self.pay(lang)
        tz_line, tz = self.timezone(lang)
        emp_line, emp = self.employment(lang, seniority)
        lang_line, langs = self.languages(lang)
        visa_line, visa = self.visa(lang)

        if lang == "en":
            title = f"{word} {role}".strip() if word not in ("Intern",) else f"{role} Intern"
        else:
            title = f"{role} {word}".strip() if word != "Stagiaire" else f"Stagiaire {role}"

        facts = [x for x in (rem_line, elig_line, emp_line, pay_line, tz_line, visa_line) if x]
        r.shuffle(facts)
        reqs = [x for x in (req_years, lang_line) if x]
        reqs += r.sample(["Strong Python skills.", "Experience with cloud platforms.", "Clear written communication.",
                          "Comfortable with ambiguity."] if lang == "en" else
                         ["Bonne maîtrise de Python.", "Expérience des environnements cloud.", "Aisance rédactionnelle."], 2)
        r.shuffle(reqs)

        if lang == "en":
            h_about, h_role, h_req, h_facts, h_ben = "About us", "What you will do", "What we are looking for", r.choice(["Key facts", "The details", "Logistics"]), "Benefits"
        else:
            h_about, h_role, h_req, h_facts, h_ben = "Qui sommes-nous", "Vos missions", "Profil recherché", r.choice(["En bref", "Infos pratiques"]), "Avantages"

        blocks = [
            f"{title} — {company}",
            f"{h_about}\n{self.intro(lang, company)}",
            f"{h_role}\n" + "\n".join(f"- {d}" for d in self.duties(lang)),
            f"{h_req}\n" + "\n".join(f"- {d}" for d in reqs),
        ]
        if facts:
            if r.random() < 0.7:
                blocks.append(f"{h_facts}\n" + "\n".join(f"- {f}" for f in facts))
            else:
                blocks.append(" ".join(f if f.endswith(".") else f + "." for f in facts))
        blocks.append(f"{h_ben}\n" + "\n".join(f"- {b}" for b in self.benefits(lang)))
        blocks.append(self.contact(lang))
        text = "\n\n".join(blocks)

        labels = RawFacts(
            pay=pay, employment_type=emp, remote=remote, eligibility=elig, timezone=tz,
            seniority=seniority, languages=langs, visa_sponsorship=visa,
        ).canonical()
        return Listing(f"{self.split}-{idx:05d}", lang, self.split, text, labels, list(self.forms), list(self.held))


def generate(n: int, split: str, seed: int) -> list[Listing]:
    g = Generator(seed, split)
    return [g.listing(i) for i in range(n)]


DATASET_VERSION = "synth-v1"
DEFAULT_SIZES = {"train": 2400, "test": 400}
DEFAULT_SEEDS = {"train": 13, "test": 9001}


def build(sizes: dict[str, int] | None = None) -> dict[str, list[Listing]]:
    sizes = sizes or DEFAULT_SIZES
    return {split: generate(n, split, DEFAULT_SEEDS[split]) for split, n in sizes.items()}
