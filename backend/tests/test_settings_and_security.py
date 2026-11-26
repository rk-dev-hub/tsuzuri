import io

from PIL import Image

from app.core.config import get_settings
from tests.conftest import login


def _png(size=(600, 400), fmt="PNG") -> bytes:
    out = io.BytesIO()
    Image.new("RGB", size, (20, 120, 110)).save(out, format=fmt)
    return out.getvalue()


def test_icon_is_reencoded_and_svg_rejected(client, shop):
    login(client, "admin@example.com")
    res = client.put("/api/business-settings/icon", files={"file": ("a.png", _png(), "image/png")})
    assert res.status_code == 200 and res.json()["has_icon"] is True
    icon = client.get("/api/customer/branding/icon")
    assert icon.headers["content-type"] == "image/png"
    assert max(Image.open(io.BytesIO(icon.content)).size) == 256
    svg = b'<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>'
    assert client.put("/api/business-settings/icon", files={"file": ("a.svg", svg, "image/svg+xml")}).status_code == 422
    big = b"\x89PNG" + b"0" * (210 * 1024)
    assert client.put("/api/business-settings/icon", files={"file": ("b.png", big, "image/png")}).status_code == 422
    assert client.delete("/api/business-settings/icon").json()["has_icon"] is False


def test_templates_are_validated_and_previewed(client, shop):
    login(client, "admin@example.com")
    bad = client.put(
        "/api/business-settings", json={"mail_templates": {"login_code": {"subject": "x", "body": "コードなし"}}}
    )
    assert bad.status_code == 422
    unknown = client.post(
        "/api/business-settings/preview", json={"kind": "reservation_confirmed", "subject": "{nope}", "body": "x"}
    )
    assert unknown.status_code == 422
    ok = client.post(
        "/api/business-settings/preview",
        json={"kind": "reservation_confirmed", "subject": "【{store_name}】確定", "body": "{datetime}\n{staff}"},
    )
    assert ok.json()["subject"] == "【渋谷店】確定"
    saved = client.put("/api/business-settings", json={"business_name": "Kinari", "mail_templates": {}})
    assert saved.json()["effective_business_name"] == "Kinari"
    reset = client.put("/api/business-settings", json={"business_name": None})
    assert reset.json()["effective_business_name"] == "Shiori"


def test_security_headers_and_no_store(client, shop):
    res = client.get("/api/health")
    assert res.headers["x-frame-options"] == "DENY"
    assert "default-src 'self'" in res.headers["content-security-policy"]
    assert res.headers["cache-control"] == "no-store"


def test_body_limit(client, shop):
    login(client, "staff@example.com")
    res = client.post("/api/customers", content=b"x" * (3 * 1024 * 1024), headers={"content-type": "application/json"})
    assert res.status_code == 413


def test_validation_errors_do_not_echo_input(client, shop):
    client.get("/api/auth/csrf")
    res = client.post("/api/auth/login", json={"email": "not-an-email", "password": "SuperSecretValue"})
    assert res.status_code == 422
    assert "SuperSecretValue" not in res.text


def test_docs_disabled_in_production(monkeypatch):
    import importlib

    import app.main as main

    monkeypatch.setattr(get_settings(), "app_env", "production")
    reloaded = importlib.reload(main)
    try:
        assert reloaded.app.docs_url is None and reloaded.app.openapi_url is None
    finally:
        monkeypatch.setattr(get_settings(), "app_env", "development")
        importlib.reload(main)


def test_audit_log_records_settings_change(client, shop):
    login(client, "admin@example.com")
    client.put("/api/business-settings", json={"business_name": "Kinari"})
    actions = [row["action"] for row in client.get("/api/audit-logs").json()]
    assert "business_settings.updated" in actions and "auth.login" in actions
