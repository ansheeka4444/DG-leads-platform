from pathlib import Path
import os

# Defaults to the existing project root database, without modifying its existing tables.
PROJECT_ROOT = Path(__file__).resolve().parent.parent
DB_PATH = Path(os.getenv("LEAD_ENGINE_DB_PATH", PROJECT_ROOT / "leads.db"))

USER_AGENT = os.getenv(
    "LEAD_ENGINE_USER_AGENT",
    "DhampurGreenLeadEngine/1.0 (contact: your-real-email@gmail.com)"
)
REQUEST_TIMEOUT = int(os.getenv("LEAD_ENGINE_TIMEOUT", "15"))
MAX_WEBSITE_PAGES = int(os.getenv("LEAD_ENGINE_MAX_PAGES", "8"))
CRAWL_DELAY_SECONDS = float(os.getenv("LEAD_ENGINE_CRAWL_DELAY", "1.0"))
OSM_RADIUS_METERS = int(os.getenv("LEAD_ENGINE_OSM_RADIUS", "20000"))
MAX_OSM_RESULTS = int(os.getenv("LEAD_ENGINE_MAX_OSM_RESULTS", "300"))
