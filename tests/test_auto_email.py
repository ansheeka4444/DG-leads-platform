import pytest

from lead_engine import auto_email, campaigns


@pytest.fixture
def fake(monkeypatch, tmp_path):
    from lead_engine import storage

    monkeypatch.setattr(storage, "DB_PATH", tmp_path / "a.db")
    storage.init_storage()
    state = {"plans": [], "created": [], "active": None}
    monkeypatch.setattr(campaigns, "active_campaign", lambda: state["active"])
    monkeypatch.setattr(campaigns, "plan", lambda *a, **k: state["plans"].pop(0))

    def create(*args, **kwargs):
        state["created"].append(args)
        return {"id": len(state["created"]), "total": 40}

    monkeypatch.setattr(campaigns, "create_campaign", create)
    return state


def _plan(send, waiting):
    return {"recipients": [{}] * send, "will_send": send, "skipped": {"over_daily_limit": waiting}}


def test_keeps_sending_every_day_until_every_mailbox_is_done(fake):
    assert auto_email.tick() == "off"
    auto_email.start({}, "each", created_by="Amit", campaign_id=1)

    fake["active"] = {"id": 1}
    assert auto_email.tick() == "busy"            # today's batch is still sending
    fake["active"] = None

    fake["plans"] = [_plan(5, 300)]
    assert auto_email.tick() == "waiting"         # limit not free yet: no tiny batches
    fake["plans"] = [_plan(40, 260)]
    assert auto_email.tick() == "started"         # next day: next batch from the same list
    assert fake["created"][0][5] == "each" and auto_email.status()["campaign_ids"] == [1, 1]

    fake["plans"] = [_plan(0, 0)]
    assert auto_email.tick() == "finished"
    assert auto_email.status()["active"] is False and "every mailbox" in auto_email.status()["message"]


def test_stop(fake):
    auto_email.start({}, "care")
    assert auto_email.stop()["active"] is False
    assert auto_email.tick() == "off"
