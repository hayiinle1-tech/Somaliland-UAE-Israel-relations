# Somaliland–UAE–Israel Relations: scraper + simulator + site

- `scraper/scraper.py` — daily RSS scraper (Google News queries + regional outlets). Tags dyad (SL-IL, SL-UAE, UAE-IL, TRI), event type and a −10…+10 tone score; merges into `data/events.json`.
- `index.html` — static site: relationship indices, network view, Monte Carlo scenario simulator, filterable timeline. Loads `data/events.json` (falls back to embedded seed data).
- `.github/workflows/scrape.yml` — runs the scraper every day at 07:17 Mogadishu time and commits new events.

## Run locally
    pip install feedparser
    python scraper/scraper.py
    python -m http.server 8000   # open http://localhost:8000

## Deploy on GitHub Pages
1. Create a repo (e.g. `hayiinle1-tech/Somaliland-UAE-Israel-relations`), push these files.
2. Settings → Pages → Deploy from branch `main` / root.
3. Settings → Actions → General → Workflow permissions → Read and write.

Simulator weights are stated assumptions (see "Model assumptions" on the page), not a forecast.
