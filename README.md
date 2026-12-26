# lux-waste-feed

Waste collection dates for all 100 Luxembourg municipalities, one small JSON file per municipality, served by a small read-only API.

## API

GET and HEAD only, no login, 60 requests a minute per client.

- `/waste/municipalities.json`: all municipalities with their slugs and villages
- `/waste/<slug>.json`: one municipality, e.g. `/waste/weiler-la-tour.json`
- `/waste/health`: `ok`, `updated`, `age_seconds`, and the sources that are out of date in `stale`

```json
{
  "commune": "Bous-Waldbredimus",
  "slug": "bous-waldbredimus",
  "updated": "2026-12-20T04:17:00Z",
  "source": "https://data.public.lu/...",
  "licence": "CC0",
  "types": ["Biodéchets", "Déchets ménagers en mélange"],
  "zones": [
    {"place": "", "streets": ["Toutes les rues"], "dates": [["2026-12-21", [0]], ["2026-12-23", [1]]]}
  ]
}
```

A zone is a village plus the streets that share the same dates. Each date lists indexes into `types`. Files cover the next three months.

## Sources

Refreshed when the server starts, then every 24 hours (every hour while a source fails). A source that fails keeps its last good data.

| Municipalities | Source |
|---|---|
| 88 | [Mäin Offall open data](https://data.public.lu/en/datasets/waste-municipal-waste-collection-calendars-dechets-calendriers-municipaux-de-collecte-des-dechets/), Administration de l'environnement, CC0 |
| Bertrange, Garnich, Habscht, Kehlen, Koerich, Kopstal, Steinfort | [SICA](https://sica.lu/abfuhrtermine/) |
| Strassen | [strassen.lu](https://www.strassen.lu/fr/environnement-mobilite/dechets-recyclage/calendrier-des-collectes) (iCal) |
| Rosport-Mompach | [rosportmompach.lu](https://www.rosportmompach.lu/fr/calendrier-des-dechets) |
| Junglinster, Lorentzweiler, Mondercange | Their yearly PDF, in `calendars.json` |

**Every December:** add the new year for the last three to `calendars.json`. They show up under `stale` in `/waste/health` from early December.

## Run

```
docker compose up -d --build        # http://127.0.0.1:8122/waste/health
python3 -m unittest test_server
```

`python build.py docs` still writes the national feed as static files.
