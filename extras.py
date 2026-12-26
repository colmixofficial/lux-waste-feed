"""Collection dates for the 12 municipalities missing from the national open data.

Each fetcher yields the same rows as build.parse(): (iso date, type, municipality, village, street).
"""
import json
import os
import re
from datetime import date, datetime, timedelta

from build import ALL_STREETS, download

SICA_API = "https://dashboard.sicaapp.lu/api/api/app/pickup-date?filter[community_id]={}&filter[dateRange]={},{}"
SICA = {"Bertrange": 1, "Garnich": 2, "Kehlen": 3, "Koerich": 4, "Kopstal": 5, "Steinfort": 6, "Habscht": 7}
STRASSEN = "https://www.strassen.lu/fr/collectes-dechets-ics"
ROSPORT = "https://www.rosportmompach.lu/fr/api-waste"
CALENDARS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "calendars.json")

# Local names -> the names used by the national open data. Unknown names pass through unchanged.
HOUSEHOLD, BIO, PAPER = "Déchets ménagers en mélange", "Biodéchets", "Papier/Carton"
NAMES = {
    "Déchets résiduels": [HOUSEHOLD],
    "Déchets ménagers": [HOUSEHOLD],
    "Déchets organiques": [BIO],
    "Papier-carton": [PAPER],
    "Papier / Carton": [PAPER],
    "Papier et Verre": [PAPER, "Verre"],
    "Valorlux - sac bleu": ["Valorlux"],
    "Emballages Valorlux": ["Valorlux"],
    "PMC Valorlux": ["Valorlux"],
    "Arbustes, déchets de la taille d’arbres": ["Déchets de verdure"],
    "Déchets d'arbustes": ["Déchets de verdure"],
    "Ferraille et appareils électriques": ["Ferraille", "Déchets d’équipements électriques et électroniques"],
    "Sapins de Noël": ["Arbres de Noël"],
    "Collecte de vieux vêtements": ["Vieux vêtements"],
}


def sica(commune):
    today = date.today()
    raw = download(SICA_API.format(SICA[commune], today, today + timedelta(days=92)))
    for e in json.loads(raw):
        if not e["isDisabled"] and e["status"] == "CONFIRMED":
            yield e["date"][:10], e["pickup_type"]["name"]["fr"]


def strassen():
    for event in download(STRASSEN).decode("utf-8").split("BEGIN:VEVENT")[1:]:
        day = re.search(r"^DTSTART;VALUE=DATE:(\d{4})(\d\d)(\d\d)", event, re.M)
        yield "-".join(day.groups()), re.search(r"^SUMMARY:(.*?)\r?$", event, re.M)[1]


def rosport():
    for kind in json.loads(download(ROSPORT)):
        # The mobile recycling centre is a drop-off point, not a collection
        if kind["state"] != "Active" or kind["title"].startswith("Centre de ressources"):
            continue
        for d in kind["calendar"]["dates"]:
            # Either a plain date, or local midnight written in UTC (22:00 or 23:00 the day before)
            local = datetime.fromisoformat(d) + timedelta(hours=2)
            yield local.date().isoformat(), kind["title"]


def printed(commune):
    # shortcut: typed in from the yearly PDFs, add the new year to calendars.json every December
    # (/waste/health lists the municipality under "stale" 30 days before its dates run out)
    with open(CALENDARS, encoding="utf-8") as f:
        types = json.load(f)[commune]["types"]
    return [(d, kind) for kind, days in types.items() for d in days]


def rows(commune, entries, days=92):
    """Keep the next three months, like the national feed."""
    first, last = date.today().isoformat(), (date.today() + timedelta(days=days)).isoformat()
    for iso, name in entries:
        if first <= iso <= last:
            for kind in NAMES.get(name.strip(), [name.strip()]):
                yield iso, kind, commune, "", ALL_STREETS


# municipality -> (page to credit, fetcher)
EXTRAS = {c: ("https://sica.lu/abfuhrtermine/", lambda c=c: sica(c)) for c in SICA}
EXTRAS["Strassen"] = (
    "https://www.strassen.lu/fr/environnement-mobilite/dechets-recyclage/calendrier-des-collectes", strassen)
EXTRAS["Rosport-Mompach"] = ("https://www.rosportmompach.lu/fr/calendrier-des-dechets", rosport)
with open(CALENDARS, encoding="utf-8") as _f:
    for _c, _v in json.load(_f).items():
        EXTRAS[_c] = (_v["source"], lambda c=_c: printed(c))
