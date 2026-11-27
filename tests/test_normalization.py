from lead_engine.normalization import (
    normalize_text,
    normalize_email,
    normalize_phone,
    normalize_website,
)


def test_normalize_text_removes_extra_spaces():
    assert normalize_text("  Dhampur   Green   Sugar  ") == "Dhampur Green Sugar"


def test_normalize_email_lowercase():
    assert normalize_email(" INFO@EXAMPLE.COM ") == "info@example.com"


def test_normalize_email_removes_mailto():
    assert normalize_email("mailto:Sales@Example.com?subject=Hello") == "sales@example.com"


def test_normalize_email_rejects_invalid():
    assert normalize_email("invalid-email") == ""


def test_normalize_phone_indian_number():
    assert normalize_phone("9876543210") == "+919876543210"


def test_normalize_phone_with_indian_prefix():
    assert normalize_phone("+91 98765-43210") == "+919876543210"


def test_normalize_website_removes_path():
    assert normalize_website("https://example.com/contact") == "https://example.com"


def test_normalize_website_lowercase_domain():
    assert normalize_website("https://EXAMPLE.COM/about") == "https://example.com"


def test_normalize_website_adds_https():
    assert normalize_website("example.com/contact") == "https://example.com"
