import time
from urllib.parse import urlparse
import requests
from bs4 import BeautifulSoup
from .config import USER_AGENT, REQUEST_TIMEOUT, MAX_WEBSITE_PAGES, CRAWL_DELAY_SECONDS
from .contact_extractor import extract_contacts



class WebsiteCrawler:
    def __init__(self):
        self.session = requests.Session()
        self.session.headers.update({"User-Agent": USER_AGENT})

    def _safe_url(self, url):
        parsed = urlparse(url)
        return parsed.scheme in ("http", "https") and bool(parsed.netloc)

    def crawl(self, website: str) -> dict:
        result = {"emails": set(), "phones": set(), "social_links": set(), "addresses": set(), "source_urls": set(), "pages_crawled": 0, "errors": []}
        if not website or not self._safe_url(website):
            result["errors"].append("No valid website URL")
            return result
        queue = [website]
        visited = set()
        root_host = urlparse(website).netloc.lower().replace("www.", "")
        while queue and len(visited) < MAX_WEBSITE_PAGES:
            url = queue.pop(0)
            if url in visited:
                continue
            visited.add(url)
            try:
                response = self.session.get(url, timeout=REQUEST_TIMEOUT, allow_redirects=True)
                if response.status_code >= 400 or "text/html" not in response.headers.get("Content-Type", "").lower():
                    continue
                response.encoding = response.encoding or "utf-8"
                html = response.text
                contacts = extract_contacts(html, response.url)
                for key in ("emails", "phones", "social_links", "addresses"):
                    result[key].update(contacts[key])
                result["source_urls"].add(response.url)
                result["pages_crawled"] += 1
                soup = BeautifulSoup(html, "html.parser")
                if len(visited) < MAX_WEBSITE_PAGES:
                    for link in contacts["contact_links"]:
                        parsed = urlparse(link)
                        host = parsed.netloc.lower().replace("www.", "")
                        if host == root_host and link not in visited and link not in queue:
                            queue.append(link)
                time.sleep(CRAWL_DELAY_SECONDS)
            except requests.RequestException as exc:
                result["errors"].append(f"{url}: {type(exc).__name__}")
        return result
