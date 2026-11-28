from dataclasses import dataclass, field
from typing import Optional


@dataclass
class Lead:
    business_name: str
    city: str
    category: str = ""
    address: str = ""
    phone: str = ""
    email: str = ""
    website: str = ""
    source_url: str = ""
    source_name: str = ""
    osm_id: str = ""
    contact_source_urls: list[str] = field(default_factory=list)
    confidence: str = "LOW"
    score: int = 0
    notes: str = ""
    latitude: Optional[float] = None
    longitude: Optional[float] = None
    buyer_fit_score: int = 0
    buyer_fit_tier: str = "LOW"
    buyer_fit_keywords: list[str] = field(default_factory=list)
    buyer_fit_reasons: list[str] = field(default_factory=list)
    # Sugar-based products named on the business's own website.
    web_signals: list[str] = field(default_factory=list)
    # WhatsApp number the business publishes (wa.me link on its website).
    whatsapp: str = ""

    def to_dict(self):
        return self.__dict__.copy()
