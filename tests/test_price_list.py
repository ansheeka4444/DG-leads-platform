import pytest

from lead_engine import emailer, price_list, storage
from lead_engine.messaging import log_message
from lead_engine.models import Lead
from lead_engine.outreach import record_activity


@pytest.fixture
def lead(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "DB_PATH", tmp_path / "p.db")
    storage.init_storage()
    from lead_engine.whatsapp_storage import init_whatsapp_storage

    init_whatsapp_storage()
    lead_id = storage.upsert_lead(Lead(business_name="Sweet Wholesale", city="Agra, Uttar Pradesh, India",
                                       category="wholesale", email="buy@sweetwholesale.example"))
    sent = []
    monkeypatch.setattr(emailer, "deliver", lambda msg, lead_id=None, account=None: sent.append((msg, account))
                        or {"status": "SENT", "provider_id": msg["Message-ID"]})
    return lead_id, sent


def test_price_list_answers_the_reply_in_its_thread(lead):
    lead_id, sent = lead
    with pytest.raises(ValueError, match="no thread"):
        price_list.send(lead_id)
    log_message(lead_id, "EMAIL", "wholesale", "buy@sweetwholesale.example", "Stock Dhampur Green jaggery", "b",
                "SENT", provider_id="<ours@dhampurgreen.com>", sender="horeca")
    with storage.get_connection() as con:
        con.execute("CREATE TABLE IF NOT EXISTS reply_events (message_id TEXT PRIMARY KEY, lead_id INTEGER, "
                    "kind TEXT, created_at TEXT)")
        con.execute("INSERT INTO reply_events VALUES ('<theirs@buyer.example>', ?, 'reply', '2026-12-08')", (lead_id,))
        con.commit()
    record_activity(lead_id, "RESPONSE", channel="EMAIL", outcome="INTERESTED")

    result = price_list.send(lead_id)
    msg, account = sent[0]
    assert result["status"] == "SENT" and account == "horeca"  # from the mailbox that emailed them
    assert msg["Subject"] == "Re: Stock Dhampur Green jaggery" and msg["To"] == "buy@sweetwholesale.example"
    assert msg["In-Reply-To"] == "<theirs@buyer.example>"
    assert msg["References"] == "<ours@dhampurgreen.com> <theirs@buyer.example>"
    files = [p.get_filename() for p in msg.iter_attachments()]
    assert files == ["Dhampur_Green_Price_List.pdf"]
    text = msg.get_body(("plain",)).get_content()
    assert "monthly quantity" in text and "Sweet Wholesale" in text

    with pytest.raises(ValueError, match="already sent"):
        price_list.send(lead_id)
    assert price_list.send(lead_id, force=True)["status"] == "SENT"
    # The price list email is not the thread to answer next time.
    assert price_list.thread(lead_id)["subject"] == "Stock Dhampur Green jaggery"


def test_never_after_not_interested_and_auto_only_when_switched_on(lead, monkeypatch):
    lead_id, sent = lead
    log_message(lead_id, "EMAIL", "wholesale", "buy@sweetwholesale.example", "Hello", "b", "SENT",
                provider_id="<o@x>", sender="care")
    monkeypatch.delenv("PRICE_LIST_AUTO", raising=False)
    assert price_list.auto_send(lead_id, "please share price list") is None and not sent
    monkeypatch.setenv("PRICE_LIST_AUTO", "1")
    assert price_list.auto_send(lead_id, "let us meet tomorrow") is None  # no price ask
    assert price_list.auto_send(lead_id, "please share price list")["status"] == "SENT"
    record_activity(lead_id, "RESPONSE", channel="EMAIL", outcome="NOT_INTERESTED")
    with pytest.raises(ValueError, match="not interested"):
        price_list.send(lead_id, force=True)
