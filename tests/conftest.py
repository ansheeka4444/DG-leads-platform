"""Shared test setup."""

import pytest


@pytest.fixture(autouse=True)
def _no_real_dns(monkeypatch):
    """Email domain checks never touch the network in tests: every domain has a
    mail server unless a test says otherwise."""
    from lead_engine import email_quality

    monkeypatch.setattr(email_quality, "_lookup_mx", lambda domain: not domain.startswith("dead"))
    monkeypatch.setattr(email_quality, "_confirm_dead", lambda domains: {d for d in domains if d.startswith("dead")})
