# DG-leads-platform

Lead intelligence dashboard for Dhampur Green: discovers B2B / B2C buyers across India,
scores how "hot" they are for Dhampur Green products, tracks outreach (Portfolio), and
sends business-type-specific email / WhatsApp outreach with the brand banner.

## Stack

- **Backend:** Python, FastAPI, SQLite (`lead_engine/`, `app.py`)
- **Frontend:** Next.js 16 + React 19 + Tailwind CSS 4 + TanStack Query (`frontend-next/`),
  exported as static files and served by FastAPI at `/app`
- **Data sources:** OpenStreetMap (Geofabrik India extract + Overpass), website contact
  crawling, IndiaMART CRM API, inbound webhook (website / Google Ads forms)

## Run locally

```bash
python -m venv venv
venv\Scripts\activate            # Windows
pip install -r requirements.txt

cd frontend-next && npm install && npm run build && cd ..
uvicorn app:app --port 8000       # open http://localhost:8000
```

Copy `.env.example` to `.env` for email (Gmail App Password), WhatsApp Business API,
IndiaMART and inbound-webhook settings. Gmail can also be connected from the dashboard
(Message templates page).

## Useful commands

```bash
python -m lead_engine.osm_extract                  # import every mapped buyer in India
python -m lead_engine.osm_extract --include-horeca # + restaurants, cafes, hotels
python -m lead_engine.reach_enrichment             # crawl websites for phone / email
python -m lead_engine.rescore                      # re-apply the buyer-fit model
python -m pytest -q                                # tests
```

## Data and secrets

`.env`, the SQLite database (`leads.db`), backups, uploads and outbox files are
git-ignored on purpose: they contain passwords and business contact data and must not
be published.
