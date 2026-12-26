#!/usr/bin/env python3
"""Split Luxembourg's national waste collection calendar into one small JSON per municipality.

Source: "Waste - Municipal waste collection calendars" (Mäin Offall - Meng Ressourcen),
Administration de l'environnement, data.public.lu, licence CC0.
The source CSV covers the next three months and is refreshed daily.

Usage: python build.py [OUTPUT_DIR]   (default: docs)
"""
import csv
import io
import json
import os
import shutil
import sys
import time
import unicodedata
import urllib.request
from collections import defaultdict
from datetime import datetime, timezone

SOURCE = "https://data.public.lu/en/datasets/r/c3805ec5-7836-49a4-9983-effaf81910d0"
DATASET = ("https://data.public.lu/en/datasets/"
           "waste-municipal-waste-collection-calendars-dechets-calendriers-municipaux-de-collecte-des-dechets/")
ALL_STREETS = "Toutes les rues"


def slug(text):
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower()
    out = "".join(c if c.isalnum() else "-" for c in text)
    while "--" in out:
        out = out.replace("--", "-")
    return out.strip("-")


def download(url, tries=4):
    for attempt in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "waste-feed/1.0"})
            with urllib.request.urlopen(req, timeout=120) as r:
                return r.read()
        except Exception as e:  # network hiccup: wait and retry
            if attempt == tries - 1:
                raise
            print(f"download failed ({e}), retrying", file=sys.stderr)
            time.sleep(20 * (attempt + 1))


def parse(raw):
    text = raw.decode("utf-8-sig")
    rows = csv.reader(io.StringIO(text), delimiter=";")
    header = [h.strip() for h in next(rows)]
    need = ["Date", "Type de collecte", "Commune", "Localité", "Rue"]
    missing = [n for n in need if n not in header]
    if missing:
        raise RuntimeError(f"CSV header changed, missing {missing}: {header}")
    ix = {n: header.index(n) for n in need}
    for row in rows:
        if len(row) < len(header):
            continue
        d = row[ix["Date"]].strip()
        try:
            iso = datetime.strptime(d, "%d/%m/%Y").date().isoformat()
        except ValueError:
            continue
        kind = row[ix["Type de collecte"]].strip()
        commune = row[ix["Commune"]].strip()
        if not kind or not commune:
            continue
        loc = row[ix["Localité"]].strip()
        street = row[ix["Rue"]].strip() or ALL_STREETS
        yield iso, kind, commune, loc, street


def documents(rows, now, source=DATASET, licence="CC0"):
    """Group (iso date, type, municipality, village, street) rows into one document per municipality."""
    # commune -> (loc, street) -> set((date, kind))
    data = defaultdict(lambda: defaultdict(set))
    for iso, kind, commune, loc, street in rows:
        data[commune][(loc, street)].add((iso, kind))
    docs = []
    for commune in sorted(data, key=slug):
        places = data[commune]
        kinds = sorted({k for s in places.values() for _, k in s})
        kx = {k: i for i, k in enumerate(kinds)}
        # streets with the same dates share one zone
        zones = defaultdict(list)
        for (loc, street), entries in places.items():
            by_day = defaultdict(set)
            for iso, kind in entries:
                by_day[iso].add(kx[kind])
            dates = tuple((d, tuple(sorted(t))) for d, t in sorted(by_day.items()))
            zones[(loc, dates)].append(street)
        zone_list = []
        for (loc, dates), streets in sorted(zones.items(), key=lambda z: (slug(z[0][0]), sorted(z[1]))):
            zone_list.append({
                "place": loc,
                "streets": sorted(streets),
                "dates": [[d, list(t)] for d, t in dates],
            })
        s = slug(commune)
        docs.append({
            "commune": commune,
            "slug": s,
            "updated": now,
            "source": source,
            "licence": licence,
            "types": kinds,
            "zones": zone_list,
        })
    return docs


def index_entry(doc):
    return {
        "commune": doc["commune"],
        "slug": doc["slug"],
        "places": sorted({z["place"] for z in doc["zones"] if z["place"]}),
    }


def national(now):
    rows = list(parse(download(SOURCE)))
    docs = documents(rows, now)
    if len(rows) < 1000 or len(docs) < 80:
        raise RuntimeError(f"Source looks broken: {len(rows)} rows, {len(docs)} municipalities. Keeping the old feed.")
    return docs


def build(out):
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    docs = national(now)
    if os.path.isdir(out):
        shutil.rmtree(out)
    os.makedirs(os.path.join(out, "c"))
    for doc in docs:
        with open(os.path.join(out, "c", doc["slug"] + ".json"), "w", encoding="utf-8") as f:
            json.dump(doc, f, ensure_ascii=False, separators=(",", ":"))
    index = [index_entry(doc) for doc in docs]

    with open(os.path.join(out, "index.json"), "w", encoding="utf-8") as f:
        json.dump({"updated": now, "source": DATASET, "licence": "CC0", "communes": index},
                  f, ensure_ascii=False, separators=(",", ":"))
    links = "\n".join(f'<li><a href="c/{c["slug"]}.json">{c["commune"]}</a></li>' for c in index)
    with open(os.path.join(out, "index.html"), "w", encoding="utf-8") as f:
        f.write(f"""<!doctype html><meta charset="utf-8"><title>Lux waste feed</title>
<h1>Luxembourg waste collection feed</h1>
<p>One JSON per municipality, rebuilt daily from the
<a href="{DATASET}">M&auml;in Offall open data</a> (CC0). Updated {now}.
Index: <a href="index.json">index.json</a></p>
<ul>
{links}
</ul>
""")
    open(os.path.join(out, ".nojekyll"), "w").close()
    print(f"{len(index)} municipalities -> {out}")


if __name__ == "__main__":
    build(sys.argv[1] if len(sys.argv) > 1 else "docs")
