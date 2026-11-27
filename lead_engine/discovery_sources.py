
"""
Discovery source registry.

Central configuration for lead-discovery providers.
This module does not perform network requests.
"""

from dataclasses import dataclass, field


@dataclass
class DiscoverySource:
    source_id: str
    name: str
    source_type: str
    enabled: bool = False
    priority: int = 100
    requires_api_key: bool = False
    rate_limit_seconds: float = 1.0
    capabilities: list[str] = field(default_factory=list)
    notes: str = ""


# Central registry of discovery and enrichment sources.
SOURCE_REGISTRY: dict[str, DiscoverySource] = {

    "osm_overpass": DiscoverySource(
        source_id="osm_overpass",
        name="OpenStreetMap Overpass",
        source_type="business_discovery",
        enabled=True,
        priority=1,
        rate_limit_seconds=2.0,
        capabilities=["business_name", "location", "category", "website", "phone"],
        notes="Existing OSM discovery integration in pipeline.py",
    ),

    "nominatim": DiscoverySource(
        source_id="nominatim",
        name="Nominatim Geocoder",
        source_type="geocoding",
        enabled=True,
        priority=2,
        rate_limit_seconds=1.1,
        capabilities=["geocoding", "location_coordinates"],
        notes="Used to resolve location names to coordinates. Follow usage policy.",
    ),

    "website_crawler": DiscoverySource(
        source_id="website_crawler",
        name="Business Website Crawler",
        source_type="contact_enrichment",
        enabled=True,
        priority=3,
        rate_limit_seconds=1.0,
        capabilities=["website", "email", "phone", "social_links"],
        notes="Enriches discovered leads; not a standalone discovery search engine.",
    ),

    "search_api": DiscoverySource(
        source_id="search_api",
        name="Web Search API Adapter",
        source_type="business_discovery",
        enabled=False,
        priority=4,
        requires_api_key=True,
        rate_limit_seconds=1.0,
        capabilities=["business_name", "website", "search_snippets"],
        notes="Future adapter. Requires a selected search provider and credentials.",
    ),

    "business_directories": DiscoverySource(
        source_id="business_directories",
        name="Public Business Directories",
        source_type="business_discovery",
        enabled=False,
        priority=5,
        rate_limit_seconds=2.0,
        capabilities=["business_name", "category", "location", "website"],
        notes="Future adapters for permitted directory sources.",
    ),

    "official_data": DiscoverySource(
        source_id="official_data",
        name="Official Public Business Data",
        source_type="business_discovery",
        enabled=False,
        priority=6,
        rate_limit_seconds=1.0,
        capabilities=["business_name", "location", "category"],
        notes="Future integration for relevant open datasets and official APIs.",
    ),
}


def get_sources() -> list[DiscoverySource]:
    """Return all registered sources sorted by priority."""
    return sorted(
        SOURCE_REGISTRY.values(),
        key=lambda source: source.priority,
    )


def get_enabled_sources() -> list[DiscoverySource]:
    """Return only sources that are currently enabled."""
    return [
        source
        for source in get_sources()
        if source.enabled
    ]


def get_source(source_id: str) -> DiscoverySource | None:
    """Get one source by its ID."""
    return SOURCE_REGISTRY.get(source_id)


def enable_source(source_id: str) -> bool:
    """Enable a registered source. Returns False if not found."""
    source = get_source(source_id)

    if source is None:
        return False

    source.enabled = True
    return True


def disable_source(source_id: str) -> bool:
    """Disable a registered source. Returns False if not found."""
    source = get_source(source_id)

    if source is None:
        return False

    source.enabled = False
    return True


def get_sources_by_type(source_type: str) -> list[DiscoverySource]:
    """Filter sources by type."""
    return [
        source
        for source in get_sources()
        if source.source_type == source_type
    ]


def get_source_summary() -> dict:
    """Return summary counts for the registry."""
    sources = get_sources()

    return {
        "total_sources": len(sources),
        "enabled_sources": sum(s.enabled for s in sources),
        "disabled_sources": sum(not s.enabled for s in sources),
        "discovery_sources": sum(
            s.source_type == "business_discovery" for s in sources
        ),
        "enrichment_sources": sum(
            s.source_type == "contact_enrichment" for s in sources
        ),
        "geocoding_sources": sum(
            s.source_type == "geocoding" for s in sources
        ),
    }


if __name__ == "__main__":
    print("===== DISCOVERY SOURCE REGISTRY =====")

    summary = get_source_summary()

    for key, value in summary.items():
        print(f"{key}: {value}")

    print("\n===== REGISTERED SOURCES =====")

    for source in get_sources():
        status = "ENABLED" if source.enabled else "DISABLED"

        print(
            f"[{status}] {source.source_id} | "
            f"{source.name} | "
            f"type={source.source_type} | "
            f"priority={source.priority}"
        )

        print(f"    Capabilities: {', '.join(source.capabilities)}")
        print(f"    Notes: {source.notes}")
