# lux-waste-feed

Luxembourg waste collection dates, one small JSON file per municipality, rebuilt twice a day by GitHub Actions and served on GitHub Pages.

Source: [Waste - Municipal waste collection calendars](https://data.public.lu/en/datasets/waste-municipal-waste-collection-calendars-dechets-calendriers-municipaux-de-collecte-des-dechets/) (Mäin Offall - Meng Ressourcen), Administration de l'environnement, CC0. It covers the next three months for the municipalities that take part in the Mäin Offall app.

## Use

- `https://colmixofficial.github.io/lux-waste-feed/index.json`: all municipalities with their slugs and villages
- `https://colmixofficial.github.io/lux-waste-feed/c/<slug>.json`: one municipality, e.g. `c/bous-waldbredimus.json`

```json
{
  "commune": "Bous-Waldbredimus",
  "updated": "2026-12-20T04:17:00Z",
  "types": ["Biodéchets", "Déchets ménagers en mélange"],
  "zones": [
    {"place": "", "streets": ["Toutes les rues"], "dates": [["2026-12-21", [0]], ["2026-12-23", [1]]]}
  ]
}
```

A zone is a village plus the streets that share the same dates. Each date lists indexes into `types`.

## Run locally

```
python build.py docs
```
