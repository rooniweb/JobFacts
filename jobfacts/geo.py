"""Regions, country aliases and timezone abbreviations.

Region membership is a product decision, kept in code (not learned) so it can be reviewed
and changed without retraining. Country codes are ISO 3166-1 alpha-2.
"""

from __future__ import annotations

EU = set(
    "AT BE BG HR CY CZ DK EE FI FR DE GR HU IE IT LV LT LU MT NL PL PT RO SK SI ES SE".split()
)
EUROPE = EU | set("GB NO CH IS LI UA RS BA ME MK AL MD BY RU AD MC SM VA".split())
AFRICA = set(
    "DZ AO BJ BW BF BI CV CM CF TD KM CD CG CI DJ EG GQ ER SZ ET GA GM GH GN GW KE LS LR LY MG "
    "MW ML MR MU MA MZ NA NE NG RW ST SN SC SL SO ZA SS SD TZ TG TN UG ZM ZW".split()
)
MIDDLE_EAST = set("AE BH IL IQ IR JO KW LB OM PS QA SA SY TR YE".split())
NORTH_AMERICA = {"US", "CA", "MX"}
LATAM = set("MX GT BZ SV HN NI CR PA CU DO HT CO VE EC PE BO PY CL AR UY BR".split())
AMERICAS = NORTH_AMERICA | LATAM | set("JM TT BS BB GY SR".split())
APAC = set("AU NZ JP KR CN HK TW SG MY ID TH VN PH IN PK BD LK NP MM KH LA MN FJ PG".split())

REGIONS: dict[str, set[str]] = {
    "EU": EU,
    "EUROPE": EUROPE,
    "EMEA": EUROPE | AFRICA | MIDDLE_EAST,
    "AFRICA": AFRICA,
    "NORTH_AMERICA": NORTH_AMERICA,
    "LATAM": LATAM,
    "AMERICAS": AMERICAS,
    "APAC": APAC,
}

ALL_COUNTRIES = set().union(*REGIONS.values())

# Probe panel used by the eligibility-verdict metric.
PROBE_COUNTRIES = ["SN", "NG", "FR", "DE", "GB", "US", "CA", "BR", "IN", "JP"]

# Names as they appear in listings (English and French). Lower-case keys.
COUNTRY_ALIASES: dict[str, str] = {
    "united states": "US", "united states of america": "US", "usa": "US", "u.s.": "US",
    "us": "US", "the us": "US", "états-unis": "US", "etats-unis": "US",
    "canada": "CA",
    "united kingdom": "GB", "uk": "GB", "u.k.": "GB", "great britain": "GB", "royaume-uni": "GB",
    "france": "FR", "germany": "DE", "allemagne": "DE", "spain": "ES", "espagne": "ES",
    "portugal": "PT", "netherlands": "NL", "pays-bas": "NL", "belgium": "BE", "belgique": "BE",
    "switzerland": "CH", "suisse": "CH", "ireland": "IE", "irlande": "IE", "poland": "PL",
    "pologne": "PL", "italy": "IT", "italie": "IT", "luxembourg": "LU", "sweden": "SE",
    "senegal": "SN", "sénégal": "SN", "nigeria": "NG", "kenya": "KE", "south africa": "ZA",
    "afrique du sud": "ZA", "morocco": "MA", "maroc": "MA", "ivory coast": "CI",
    "côte d'ivoire": "CI", "cote d'ivoire": "CI", "ghana": "GH", "egypt": "EG", "égypte": "EG",
    "tunisia": "TN", "tunisie": "TN", "cameroon": "CM", "cameroun": "CM",
    "brazil": "BR", "brésil": "BR", "mexico": "MX", "mexique": "MX", "argentina": "AR",
    "argentine": "AR", "colombia": "CO", "colombie": "CO", "chile": "CL", "chili": "CL",
    "india": "IN", "inde": "IN", "philippines": "PH", "japan": "JP", "japon": "JP",
    "australia": "AU", "australie": "AU", "singapore": "SG", "singapour": "SG",
    "russia": "RU", "russie": "RU", "belarus": "BY", "biélorussie": "BY", "iran": "IR",
    "cuba": "CU", "syria": "SY", "syrie": "SY", "north korea": "KP", "corée du nord": "KP",
}

# Region names as they appear in listings. Lower-case keys.
REGION_ALIASES: dict[str, str] = {
    "worldwide": "WORLDWIDE", "anywhere": "WORLDWIDE", "global": "WORLDWIDE",
    "monde entier": "WORLDWIDE", "partout dans le monde": "WORLDWIDE", "n'importe où": "WORLDWIDE",
    "european union": "EU", "eu": "EU", "union européenne": "EU", "ue": "EU",
    "europe": "EUROPE", "emea": "EMEA", "africa": "AFRICA", "afrique": "AFRICA",
    "north america": "NORTH_AMERICA", "amérique du nord": "NORTH_AMERICA",
    "latam": "LATAM", "latin america": "LATAM", "amérique latine": "LATAM",
    "americas": "AMERICAS", "the americas": "AMERICAS", "amériques": "AMERICAS",
    "apac": "APAC", "asia-pacific": "APAC", "asia pacific": "APAC", "asie-pacifique": "APAC",
}

TIMEZONES: dict[str, float] = {
    "UTC": 0, "GMT": 0, "WET": 0, "BST": 1, "CET": 1, "WAT": 1, "CEST": 2, "EET": 2, "CAT": 2,
    "EAT": 3, "MSK": 3, "IST": 5.5, "SGT": 8, "JST": 9, "AEST": 10,
    "EST": -5, "ET": -5, "EDT": -4, "CST": -6, "CT": -6, "MST": -7, "PST": -8, "PT": -8,
    "PDT": -7, "BRT": -3,
}


def expand_region(region: str) -> set[str] | None:
    """Countries of a region; ``None`` for WORLDWIDE (everyone)."""
    if region == "WORLDWIDE":
        return None
    return set(REGIONS.get(region, set()))
