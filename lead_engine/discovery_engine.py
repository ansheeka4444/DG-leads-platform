from typing import Callable

from .discovery_sources import get_enabled_sources
from .deduplication import merge_leads


class DiscoveryEngine:
    """Multi-provider business discovery orchestrator."""

    def __init__(self, adapters: dict[str, Callable] | None = None):
        self.adapters = adapters or {}
        self.errors = []
        self.source_results = {}
        self.source_status = {}

    def discover(
        self,
        city: str,
        categories: list[str],
        center: tuple[float, float] | None = None,
        radius: int | None = None,
    ):
        self.errors = []
        self.source_results = {}
        self.source_status = {}

        collected_leads = []

        sources = [
            source
            for source in get_enabled_sources()
            if source.source_type == "business_discovery"
        ]

        adapter_kwargs = {
            "city": city,
            "categories": categories,
        }

        if center is not None:
            adapter_kwargs["center"] = center

        if radius is not None:
            adapter_kwargs["radius"] = radius

        for source in sources:
            adapter = self.adapters.get(source.source_id)

            if adapter is None:
                self.source_status[source.source_id] = "UNCONFIGURED"
                continue

            try:
                leads = adapter(**adapter_kwargs) or []
                self.source_results[source.source_id] = len(leads)
                self.source_status[source.source_id] = "SUCCESS"
                collected_leads.extend(leads)

            except Exception as exc:
                self.source_results[source.source_id] = 0
                self.source_status[source.source_id] = "FAILED"

                self.errors.append({
                    "source_id": source.source_id,
                    "error": str(exc),
                })

        return merge_leads(collected_leads)

    def get_errors(self):
        return list(self.errors)

    def get_source_results(self):
        return dict(self.source_results)

    def get_source_status(self):
        return dict(self.source_status)


def create_default_engine():
    """Create an engine with currently implemented live providers."""
    from .pipeline import discover_osm

    return DiscoveryEngine(
        adapters={
            "osm_overpass": discover_osm,
        }
    )
