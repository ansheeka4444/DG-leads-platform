from lead_engine import discovery_state


def setup_test_db(tmp_path, monkeypatch):
    monkeypatch.setattr(
        discovery_state,
        "DB_PATH",
        tmp_path / "test_discovery_state.db"
    )
    discovery_state.init_discovery_state()


def test_mark_started_sets_running_status(tmp_path, monkeypatch):
    setup_test_db(tmp_path, monkeypatch)

    categories = ["bakery", "wholesale"]
    discovery_state.mark_started("Lucknow", categories)

    row = discovery_state.get_run_status("Lucknow", categories)

    assert row is not None
    assert row["status"] == "RUNNING"
    assert row["started_at"] is not None
    assert row["completed_at"] is None


def test_mark_completed_saves_count(tmp_path, monkeypatch):
    setup_test_db(tmp_path, monkeypatch)

    categories = ["bakery"]
    discovery_state.mark_started("Lucknow", categories)
    discovery_state.mark_completed("Lucknow", categories, 25)

    row = discovery_state.get_run_status("Lucknow", categories)

    assert row["status"] == "COMPLETED"
    assert row["discovered_count"] == 25
    assert row["completed_at"] is not None
    assert row["error_message"] is None


def test_mark_failed_saves_error(tmp_path, monkeypatch):
    setup_test_db(tmp_path, monkeypatch)

    categories = ["bakery"]
    discovery_state.mark_started("Kanpur", categories)
    discovery_state.mark_failed("Kanpur", categories, "Request timed out")

    row = discovery_state.get_run_status("Kanpur", categories)

    assert row["status"] == "FAILED"
    assert row["error_message"] == "Request timed out"
    assert row["completed_at"] is not None


def test_completed_locations_only_returns_completed(tmp_path, monkeypatch):
    setup_test_db(tmp_path, monkeypatch)

    categories = ["bakery"]
    discovery_state.mark_started("Lucknow", categories)
    discovery_state.mark_completed("Lucknow", categories, 10)

    discovery_state.mark_started("Kanpur", categories)
    discovery_state.mark_failed("Kanpur", categories, "Temporary failure")

    completed = discovery_state.get_completed_locations(categories)

    assert "Lucknow" in completed
    assert "Kanpur" not in completed


def test_category_order_is_normalized(tmp_path, monkeypatch):
    setup_test_db(tmp_path, monkeypatch)

    discovery_state.mark_started(
        "Lucknow",
        ["wholesale", "bakery"]
    )

    row = discovery_state.get_run_status(
        "Lucknow",
        ["bakery", "wholesale"]
    )

    assert row is not None
    assert row["status"] == "RUNNING"


def test_restarting_location_does_not_duplicate_checkpoint(tmp_path, monkeypatch):
    setup_test_db(tmp_path, monkeypatch)

    categories = ["bakery"]
    discovery_state.mark_started("Lucknow", categories)
    discovery_state.mark_completed("Lucknow", categories, 10)

    discovery_state.mark_started("Lucknow", categories)

    row = discovery_state.get_run_status("Lucknow", categories)

    with discovery_state.get_connection() as con:
        count = con.execute(
            "SELECT COUNT(*) FROM discovery_location_runs "
            "WHERE location = ?",
            ("Lucknow",)
        ).fetchone()[0]

    assert count == 1
    assert row["status"] == "RUNNING"
    assert row["completed_at"] is None
    assert row["error_message"] is None


def test_run_summary_counts_statuses(tmp_path, monkeypatch):
    setup_test_db(tmp_path, monkeypatch)

    categories = ["bakery"]

    discovery_state.mark_started("Lucknow", categories)
    discovery_state.mark_completed("Lucknow", categories, 10)

    discovery_state.mark_started("Kanpur", categories)
    discovery_state.mark_failed("Kanpur", categories, "Test error")

    summary = discovery_state.get_run_summary()

    assert summary.get("COMPLETED") == 1
    assert summary.get("FAILED") == 1
