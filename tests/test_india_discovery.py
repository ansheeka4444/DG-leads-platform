from lead_engine import india_discovery


def test_show_plan_displays_zone_plan(capsys, monkeypatch):
    locations = [
        {"query_location": "Test City, Test State, India"},
    ]

    monkeypatch.setattr(
        india_discovery,
        "get_location_batches",
        lambda batch_size, state: [locations],
    )
    monkeypatch.setattr(
        india_discovery,
        "get_locations",
        lambda state=None: locations,
    )

    india_discovery.show_plan(batch_size=1, batch_index=1)

    output = capsys.readouterr().out

    assert "INDIA DISCOVERY DRY RUN" in output
    assert "Zone plan: 3x3 grid per city" in output
    assert "Test City, Test State, India" in output
    assert "No discovery requests were made." in output


def test_show_plan_invalid_batch_handled(capsys, monkeypatch):
    locations = [
        {"query_location": "Test City, Test State, India"},
    ]

    monkeypatch.setattr(
        india_discovery,
        "get_location_batches",
        lambda batch_size, state: [locations],
    )
    monkeypatch.setattr(
        india_discovery,
        "get_locations",
        lambda state=None: locations,
    )

    india_discovery.show_plan(batch_size=1, batch_index=5)

    output = capsys.readouterr().out

    assert "Invalid batch number" in output
    assert "Dry run only" not in output


def test_preview_run_processes_all_zones_without_saving(capsys, monkeypatch):
    locations = [
        {"query_location": "Test City, Test State, India"},
    ]

    zones = [
        {
            "zone_id": f"z{i}",
            "latitude": 28.0 + i * 0.01,
            "longitude": 77.0 + i * 0.01,
            "radius_m": 8000,
        }
        for i in range(9)
    ]

    calls = []

    class FakeEngine:
        def discover(self, city, categories, center=None, radius=None):
            calls.append((city, categories, center, radius))
            return []

        def get_errors(self):
            return []

    monkeypatch.setattr(
        india_discovery,
        "get_location_batches",
        lambda batch_size, state: [locations],
    )
    monkeypatch.setattr(
        india_discovery,
        "geocode_city",
        lambda city: (28.0, 77.0),
    )
    monkeypatch.setattr(
        india_discovery,
        "generate_search_zones",
        lambda **kwargs: zones,
    )
    monkeypatch.setattr(
        india_discovery,
        "create_default_engine",
        lambda: FakeEngine(),
    )
    monkeypatch.setattr(
        india_discovery.time,
        "sleep",
        lambda delay: None,
    )

    summary = india_discovery.run_batch(
        batch_size=1,
        batch_index=1,
        delay=0,
        save=False,
    )

    assert len(calls) == 9
    assert all(call[3] == 8000 for call in calls)
    assert summary["discovered_count"] == 0
    assert summary["saved_count"] == 0
    assert summary["failed_locations"] == []

    output = capsys.readouterr().out
    assert "zones=9/9" in output


def test_geocoding_failure_is_reported_and_continues(
    capsys, monkeypatch
):
    locations = [
        {"query_location": "Bad City, India"},
    ]

    class FakeEngine:
        def discover(self, *args, **kwargs):
            raise AssertionError("Discovery should not run")

        def get_errors(self):
            return []

    monkeypatch.setattr(
        india_discovery,
        "get_location_batches",
        lambda batch_size, state: [locations],
    )
    monkeypatch.setattr(
        india_discovery,
        "geocode_city",
        lambda city: None,
    )
    monkeypatch.setattr(
        india_discovery,
        "create_default_engine",
        lambda: FakeEngine(),
    )

    summary = india_discovery.run_batch(
        batch_size=1,
        batch_index=1,
        delay=0,
        save=False,
    )

    assert summary["processed_locations"] == 1
    assert summary["failed_locations"] == ["Bad City, India"]

    output = capsys.readouterr().out
    assert "CITY PREPARATION FAILED" in output
    assert "Failed locations: 1" in output


def test_resume_skips_completed_zones(capsys, monkeypatch):
    locations = [
        {"query_location": "Resume City, India"},
    ]

    zones = [
        {
            "zone_id": f"z{i}",
            "latitude": 28.0 + i * 0.01,
            "longitude": 77.0 + i * 0.01,
            "radius_m": 8000,
        }
        for i in range(9)
    ]

    calls = []
    completed_marks = []

    class FakeEngine:
        def discover(self, city, categories, center=None, radius=None):
            calls.append(center)
            return []

        def get_errors(self):
            return []

    monkeypatch.setattr(
        india_discovery,
        "get_location_batches",
        lambda batch_size, state: [locations],
    )
    monkeypatch.setattr(
        india_discovery,
        "geocode_city",
        lambda city: (28.0, 77.0),
    )
    monkeypatch.setattr(
        india_discovery,
        "generate_search_zones",
        lambda **kwargs: zones,
    )
    monkeypatch.setattr(
        india_discovery,
        "create_default_engine",
        lambda: FakeEngine(),
    )
    monkeypatch.setattr(
        india_discovery,
        "init_storage",
        lambda: None,
    )
    monkeypatch.setattr(
        india_discovery,
        "init_discovery_state",
        lambda: None,
    )
    monkeypatch.setattr(
        india_discovery,
        "mark_started",
        lambda *args: None,
    )
    monkeypatch.setattr(
        india_discovery,
        "mark_failed",
        lambda *args: None,
    )
    monkeypatch.setattr(
        india_discovery,
        "mark_completed",
        lambda location, categories, count=0: completed_marks.append(
            (location, count)
        ),
    )
    monkeypatch.setattr(
        india_discovery,
        "get_run_status",
        lambda location, categories: (
            {"status": "COMPLETED"}
            if location.endswith(("z0", "z1", "z2"))
            else None
        ),
    )
    monkeypatch.setattr(
        india_discovery.time,
        "sleep",
        lambda delay: None,
    )

    summary = india_discovery.run_batch(
        batch_size=1,
        batch_index=1,
        delay=0,
        save=True,
        force=False,
    )

    assert len(calls) == 6
    assert summary["failed_locations"] == []

    output = capsys.readouterr().out
    assert "SKIPPED completed zone" in output
    assert "zones=9/9" in output
    assert "City checkpoint: COMPLETED" in output


def test_zone_provider_failure_marks_city_failed(capsys, monkeypatch):
    locations = [{"query_location": "Failure City, India"}]
    zones = [
        {
            "zone_id": f"z{i}",
            "latitude": 28.0,
            "longitude": 77.0 + i * 0.01,
            "radius_m": 8000,
        }
        for i in range(9)
    ]

    failed_marks = []
    completed_marks = []

    class FakeEngine:
        def discover(self, *args, **kwargs):
            raise RuntimeError("Simulated provider outage")

        def get_errors(self):
            return []

    monkeypatch.setattr(
        india_discovery,
        "get_location_batches",
        lambda batch_size, state: [locations],
    )
    monkeypatch.setattr(india_discovery, "geocode_city", lambda city: (28.0, 77.0))
    monkeypatch.setattr(india_discovery, "generate_search_zones", lambda **kwargs: zones)
    monkeypatch.setattr(india_discovery, "create_default_engine", lambda: FakeEngine())
    monkeypatch.setattr(india_discovery, "init_storage", lambda: None)
    monkeypatch.setattr(india_discovery, "init_discovery_state", lambda: None)
    monkeypatch.setattr(india_discovery, "mark_started", lambda *args: None)
    monkeypatch.setattr(
        india_discovery,
        "mark_failed",
        lambda location, categories, error: failed_marks.append((location, error)),
    )
    monkeypatch.setattr(
        india_discovery,
        "mark_completed",
        lambda location, categories, count=0: completed_marks.append(location),
    )
    monkeypatch.setattr(india_discovery, "get_run_status", lambda *args: None)
    monkeypatch.setattr(india_discovery.time, "sleep", lambda delay: None)

    summary = india_discovery.run_batch(
        batch_size=1,
        batch_index=1,
        delay=0,
        save=True,
    )

    assert len(failed_marks) == 10  # 9 zones + city checkpoint
    assert completed_marks == []
    assert summary["failed_locations"] == ["Failure City, India"]

    output = capsys.readouterr().out
    assert "ZONE FAILED" in output
    assert "City checkpoint: FAILED" in output

def test_partial_provider_results_are_saved_and_zone_is_failed(
    capsys, monkeypatch
):
    from lead_engine.models import Lead

    locations = [{"query_location": "Partial City, India"}]
    zones = [
        {
            "zone_id": f"z{i}",
            "latitude": 28.0,
            "longitude": 77.0 + i * 0.01,
            "radius_m": 8000,
        }
        for i in range(9)
    ]

    saved_leads = []
    failed_marks = []
    completed_marks = []

    class FakeEngine:
        def discover(self, city, categories, center=None, radius=None):
            return [
                Lead(
                    business_name="Test Bakery",
                    city=city,
                    category="bakery",
                )
            ]

        def get_errors(self):
            return [{
                "source_id": "test_provider",
                "error": "Simulated partial provider outage",
            }]

    class FakeService:
        def enrich(self, lead):
            return lead, {}

    monkeypatch.setattr(
        india_discovery, "get_location_batches",
        lambda batch_size, state: [locations],
    )
    monkeypatch.setattr(
        india_discovery, "geocode_city",
        lambda city: (28.0, 77.0),
    )
    monkeypatch.setattr(
        india_discovery, "generate_search_zones",
        lambda **kwargs: zones,
    )
    monkeypatch.setattr(
        india_discovery, "create_default_engine",
        lambda: FakeEngine(),
    )
    monkeypatch.setattr(
        india_discovery, "EnrichmentService",
        FakeService,
    )
    monkeypatch.setattr(india_discovery, "init_storage", lambda: None)
    monkeypatch.setattr(
        india_discovery, "init_discovery_state", lambda: None
    )
    monkeypatch.setattr(
        india_discovery, "mark_started", lambda *args: None
    )
    monkeypatch.setattr(
        india_discovery, "mark_failed",
        lambda location, categories, error:
            failed_marks.append((location, error)),
    )
    monkeypatch.setattr(
        india_discovery, "mark_completed",
        lambda location, categories, count=0:
            completed_marks.append(location),
    )
    monkeypatch.setattr(
        india_discovery, "get_run_status", lambda *args: None
    )
    monkeypatch.setattr(
        india_discovery, "upsert_lead",
        lambda lead, **kwargs: (
            saved_leads.append(lead) or len(saved_leads)
        ),
    )
    monkeypatch.setattr(
        india_discovery, "save_contact_evidence",
        lambda lead_id, recovery: 1,
    )
    monkeypatch.setattr(india_discovery.time, "sleep", lambda delay: None)

    summary = india_discovery.run_batch(
        batch_size=1,
        batch_index=1,
        delay=0,
        save=True,
    )

    assert len(saved_leads) == 9
    assert all(lead.business_name == "Test Bakery" for lead in saved_leads)
    assert len(failed_marks) == 10  # 9 zones + city checkpoint
    assert completed_marks == []
    assert summary["failed_locations"] == ["Partial City, India"]

    output = capsys.readouterr().out
    assert "PROVIDER WARNING" in output
    assert "Zone checkpoint: FAILED - retry required" in output
    assert "City checkpoint: FAILED" in output

