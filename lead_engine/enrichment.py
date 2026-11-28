from .contact_recovery import crawl_website
from .scoring import score_lead, qualify_buyer


class EnrichmentService:

    def enrich(self, lead):

        crawl = {
            "emails": set(),
            "phones": set(),
            "addresses": set(),
            "social_links": set(),
            "source_urls": set(),
            "pages_crawled": 0,
            "errors": []
        }

        recovery_result = {
            "emails": [],
            "phones": [],
            "found_contacts": [],
            "review_required": [],
            "rejected_contacts": [],
            "contacts": [],
            "addresses": [],
            "social_links": [],
            "pages_crawled": [],
            "status": "NO_WEBSITE"
        }

        if lead.website:
            recovery_result = crawl_website(lead.website)

            crawl["emails"].update(
                recovery_result.get("emails", [])
            )

            crawl["phones"].update(
                recovery_result.get("phones", [])
            )

            crawl["addresses"].update(
                recovery_result.get("addresses", [])
            )

            crawl["social_links"].update(
                recovery_result.get("social_links", [])
            )

            crawl["source_urls"].update(
                recovery_result.get("pages_crawled", [])
            )

            crawl["pages_crawled"] = len(
                recovery_result.get("pages_crawled", [])
            )

            status = recovery_result.get("status", "")

            if status and status not in ("SUCCESS", "NO_PAGES_CRAWLED"):
                crawl["errors"].append(status)

            # Populate only empty primary contact fields
            if not lead.email and crawl["emails"]:
                lead.email = sorted(crawl["emails"])[0]

            if not lead.phone and crawl["phones"]:
                lead.phone = sorted(crawl["phones"])[0]

            if not lead.address and crawl["addresses"]:
                lead.address = sorted(crawl["addresses"])[0]

            # WhatsApp number the business publishes (wa.me link) and the
            # sugar-based products its website names.
            published_whatsapp = recovery_result.get("whatsapp") or []
            if published_whatsapp and not getattr(lead, "whatsapp", ""):
                lead.whatsapp = published_whatsapp[0]
            lead.web_signals = list(recovery_result.get("web_signals") or [])
            crawl["social_links"].update(
                f"https://wa.me/{number}" for number in published_whatsapp
            )

            lead.contact_source_urls = list(
                set(lead.contact_source_urls)
                | crawl["source_urls"]
            )

        # Preserve detailed evidence for database storage
        crawl["recovery_result"] = recovery_result

        # Calculate lead score
        lead.score, lead.confidence = score_lead(lead, crawl)

        lead.social_links = sorted(crawl["social_links"])
        buyer_fit = qualify_buyer(lead)
        lead.buyer_fit_score = buyer_fit["buyer_fit_score"]
        lead.buyer_fit_tier = buyer_fit["buyer_fit_tier"]
        lead.buyer_fit_keywords = buyer_fit["matched_keywords"]
        lead.buyer_fit_reasons = buyer_fit["reasons"]

        return lead, crawl
