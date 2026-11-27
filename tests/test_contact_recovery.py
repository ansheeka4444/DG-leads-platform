from bs4 import BeautifulSoup
from types import SimpleNamespace

from lead_engine import contact_recovery


def test_extract_contacts_from_scripts_skips_jquery_vendor(monkeypatch):
    soup = BeautifulSoup(
        """
        <script src="/template/js/jquery-ui-1.9.2.custom.min.js"></script>
        <script src="/assets/contact-config.js"></script>
        """,
        "html.parser",
    )

    requested_urls = []

    class FakeResponse:
        encoding = "utf-8"

        def raise_for_status(self):
            pass

        def iter_content(self, chunk_size):
            yield b'{"contact_phone": "+919876543210"}'

    def fake_get(url, **kwargs):
        requested_urls.append(url)
        return FakeResponse()

    monkeypatch.setattr(contact_recovery.requests, "get", fake_get)
    monkeypatch.setattr(contact_recovery.time, "sleep", lambda _: None)
    monkeypatch.setattr(
        contact_recovery,
        "extract_contacts_from_text",
        lambda text, source_url, source_type: [
            {
                "type": "PHONE",
                "value": "+919876543210",
                "source_url": source_url,
                "source_type": source_type,
            }
        ],
    )

    robots = SimpleNamespace(can_fetch=lambda user_agent, url: True)

    records = contact_recovery.extract_contacts_from_scripts(
        soup,
        "https://example.com/",
        robots,
    )

    assert requested_urls == [
        "https://example.com/assets/contact-config.js"
    ]
    assert len(records) == 1
    assert records[0]["source_type"] == "JAVASCRIPT"



def test_vendor_scripts_do_not_consume_business_script_limit(monkeypatch):
    soup = BeautifulSoup(
        """
        <script src="/js/jquery.min.js"></script>
        <script src="/js/bootstrap.min.js"></script>
        <script src="/js/popper.min.js"></script>
        <script src="/js/contact.js"></script>
        <script src="/js/about.js"></script>
        <script src="/js/config.js"></script>
        """,
        "html.parser",
    )

    requested_urls = []

    class FakeResponse:
        encoding = "utf-8"

        def raise_for_status(self):
            pass

        def iter_content(self, chunk_size):
            yield b"contact configuration"

    def fake_get(url, **kwargs):
        requested_urls.append(url)
        return FakeResponse()

    monkeypatch.setattr(contact_recovery.requests, "get", fake_get)
    monkeypatch.setattr(contact_recovery.time, "sleep", lambda _: None)
    monkeypatch.setattr(
        contact_recovery,
        "extract_contacts_from_text",
        lambda text, source_url, source_type: [],
    )

    robots = SimpleNamespace(can_fetch=lambda user_agent, url: True)

    contact_recovery.extract_contacts_from_scripts(
        soup,
        "https://example.com/",
        robots,
    )

    assert requested_urls == [
        "https://example.com/js/contact.js",
        "https://example.com/js/about.js",
        "https://example.com/js/config.js",
    ]
