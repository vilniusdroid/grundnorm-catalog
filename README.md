# Grundnorm Daily Catalog

Public source catalog for the **Grundnorm Daily** Android app.

## Endpoints

- Live catalog JSON: `https://vilniusdroid.github.io/grundnorm-catalog/catalog.json`
- Landing page: `https://vilniusdroid.github.io/grundnorm-catalog/`

## Structure

- `catalog.json` — Curated languages, regions, tracks, and official RSS/Atom article and podcast feeds.
- `scripts/check_feeds.py` — Validates HTTP reachability (`< 400`) and RSS/Atom XML structure for every feed in `catalog.json`, writing results to `feed_failures.md`.
- `.github/workflows/check-feeds.yml` — Runs the feed check daily at `06:00 UTC` (plus on pushes to `catalog.json` and manual dispatch) and opens a GitHub Issue if any feed fails.

## Local Verification

```bash
python scripts/check_feeds.py
```
