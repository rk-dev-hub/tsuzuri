import pyotp

from app.core import rate_limit
from app.models import AuditLog
from tests.conftest import PASSWORD, login


def test_login_sets_httponly_session_and_csrf_cookie(client, shop):
    res = login(client, "staff@example.com")
    assert res.status_code == 200
    assert res.json()["user"]["email"] == "staff@example.com"
    cookies = res.headers.get_list("set-cookie")
    session = next(c for c in cookies if c.startswith("tsuzuri_session="))
    assert "HttpOnly" in session and "SameSite=lax" in session
    csrf = next(c for c in cookies if c.startswith("tsuzuri_csrf="))
    assert "HttpOnly" not in csrf
    assert client.get("/api/auth/me").json()["name"] == "佐藤"


def test_login_failure_is_generic_and_locks_after_five(client, shop):
    unknown = login(client, "nobody@example.com", "wrong-password-1")
    assert unknown.status_code == 401
    assert unknown.json()["detail"] == "メールアドレスまたはパスワードが正しくありません"
    rate_limit.clear_all()
    for _ in range(5):
        res = login(client, "staff@example.com", "wrong-password-1")
        assert res.status_code == 401
        assert res.json()["detail"] == "メールアドレスまたはパスワードが正しくありません"
    assert login(client, "staff@example.com").status_code == 429


def test_post_without_csrf_header_is_rejected(client, shop):
    login(client, "staff@example.com")
    res = client.post("/api/customers", json={"name": "テスト"}, headers={"X-CSRF-Token": "nope"})
    assert res.status_code == 403
    client.get("/api/auth/csrf")
    raw = client.cookies.get("tsuzuri_csrf")
    assert client.post("/api/customers", json={"name": "テスト"}, headers={"X-CSRF-Token": raw}).status_code == 201


def test_login_requires_csrf(client, shop):
    res = client.post("/api/auth/login", json={"email": "staff@example.com", "password": PASSWORD})
    assert res.status_code == 403


def test_first_login_must_change_password(client, make, shop):
    make.user(shop["store"], email="new@example.com", must_change_password=True)
    assert login(client, "new@example.com").json()["user"]["must_change_password"] is True
    assert client.get("/api/customers").status_code == 403
    short = client.post("/api/auth/change-password", json={"current_password": PASSWORD, "new_password": "short"})
    assert short.status_code == 422
    ok = client.post(
        "/api/auth/change-password", json={"current_password": PASSWORD, "new_password": "BrandNewPass123"}
    )
    assert ok.status_code == 200 and ok.json()["must_change_password"] is False
    assert client.get("/api/customers").status_code == 200


def test_logout_revokes_existing_tokens(client, shop):
    login(client, "staff@example.com")
    stolen = client.cookies.get("tsuzuri_session")
    assert client.post("/api/auth/logout").status_code == 204
    client.cookies.set("tsuzuri_session", stolen)
    assert client.get("/api/auth/me").status_code == 401


def test_password_change_revokes_other_sessions(client, shop):
    from fastapi.testclient import TestClient

    from app.main import app

    login(client, "staff@example.com")
    other = TestClient(app)
    other.cookies.set("tsuzuri_session", client.cookies.get("tsuzuri_session"))
    client.post("/api/auth/change-password", json={"current_password": PASSWORD, "new_password": "AnotherPass123"})
    assert other.get("/api/auth/me").status_code == 401
    assert client.get("/api/auth/me").status_code == 200


def test_admin_totp_flow(client, db, shop):
    login(client, "admin@example.com")
    setup = client.post("/api/auth/totp/setup").json()
    totp = pyotp.TOTP(setup["secret"])
    assert client.post("/api/auth/totp/enable", json={"code": "000000"}).status_code == 422
    assert client.post("/api/auth/totp/enable", json={"code": totp.now()}).json()["totp_enabled"] is True
    client.post("/api/auth/logout")
    client.cookies.clear()
    res = login(client, "admin@example.com")
    assert res.json() == {"mfa_required": True, "user": None}
    assert client.get("/api/auth/me").status_code == 401
    assert client.post("/api/auth/mfa", json={"code": "123456"}).status_code == 401
    assert client.post("/api/auth/mfa", json={"code": totp.now()}).json()["user"]["email"] == "admin@example.com"
    assert db.query(AuditLog).filter(AuditLog.action == "auth.totp_enabled").count() == 1


def test_staff_cannot_set_up_totp(client, shop):
    login(client, "staff@example.com")
    assert client.post("/api/auth/totp/setup").status_code == 403


def test_mfa_attempts_are_limited(client, shop):
    login(client, "admin@example.com")
    secret = client.post("/api/auth/totp/setup").json()["secret"]
    client.post("/api/auth/totp/enable", json={"code": pyotp.TOTP(secret).now()})
    client.post("/api/auth/logout")
    login(client, "admin@example.com")
    for _ in range(5):
        client.post("/api/auth/mfa", json={"code": "000000"})
    assert client.post("/api/auth/mfa", json={"code": pyotp.TOTP(secret).now()}).status_code == 429
    rate_limit.clear_all()


def test_inactive_user_cannot_login(client, db, shop):
    shop["staff"].is_active = False
    db.flush()
    assert login(client, "staff@example.com").status_code == 401
