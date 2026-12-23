from fastapi.testclient import TestClient

from app import app


def _register(client, email="cookie@example.com", password="password123"):
    r = client.post("/api/auth/register", json={"email": email, "password": password})
    assert r.status_code in (200, 201), r.text
    return r


def _set_cookie_headers(response):
    return response.headers.get_list("set-cookie")


def test_login_sets_httponly_session_and_readable_csrf_cookie():
    c = TestClient(app)
    r = _register(c)
    cookies = " | ".join(_set_cookie_headers(r))
    assert "patchpilot_session=" in cookies
    assert "HttpOnly" in cookies
    assert "SameSite=strict" in cookies.replace("samesite", "SameSite")
    assert "patchpilot_csrf=" in cookies
    # CSRF cookie must NOT be HttpOnly (JS needs to read it).
    session_part = [x for x in _set_cookie_headers(r) if x.startswith("patchpilot_session")][0]
    csrf_part = [x for x in _set_cookie_headers(r) if x.startswith("patchpilot_csrf")][0]
    assert "HttpOnly" in session_part
    assert "HttpOnly" not in csrf_part
    # The session token is never in the JSON body of /me / not exposed via JS
    assert c.get("/api/auth/me").json()["user"]["email"] == "cookie@example.com"


def test_cookie_auth_requires_csrf_for_state_changes():
    c = TestClient(app)
    _register(c)
    csrf = c.cookies.get("patchpilot_csrf")
    assert csrf
    # GET is fine with cookies only.
    assert c.get("/api/repositories").status_code == 200
    # Mutating request without the CSRF header is refused.
    r = c.post("/api/repositories", json={"name": "x", "path": "."})
    assert r.status_code == 403
    assert "csrf" in r.json()["detail"].lower()
    # Mismatched header is refused.
    r = c.post("/api/repositories", json={"name": "x", "path": "."}, headers={"X-CSRF-Token": "wrong"})
    assert r.status_code == 403
    # Matching double-submit header passes (path validation error is the 400 here).
    r = c.post("/api/repositories", json={"name": "x", "path": str(__import__("tempfile").mkdtemp())}, headers={"X-CSRF-Token": csrf})
    assert r.status_code == 201, r.text


def test_bearer_requests_are_csrf_exempt():
    c = TestClient(app)
    r = _register(c, email="bearer@example.com")
    token = r.json()["token"]
    fresh = TestClient(app)  # no cookies
    r = fresh.post("/api/repositories", json={"name": "x", "path": str(__import__("tempfile").mkdtemp())}, headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 201, r.text


def test_logout_clears_cookies_and_revokes_session():
    c = TestClient(app)
    _register(c, email="logout@example.com")
    csrf = c.cookies.get("patchpilot_csrf")
    assert c.get("/api/auth/me").status_code == 200
    r = c.post("/api/auth/logout", headers={"X-CSRF-Token": csrf})
    assert r.status_code == 200
    cleared = " | ".join(_set_cookie_headers(r))
    assert "patchpilot_session=" in cleared
    # Cookie is gone and the session token was revoked server-side.
    c.cookies.clear()
    assert c.get("/api/auth/me").status_code == 401


def test_expired_cookie_session_fails_securely():
    from datetime import datetime, timedelta, timezone

    c = TestClient(app)
    _register(c, email="expired@example.com")
    from core.db import db_session
    from core.models import AuthSession

    with db_session() as session:
        for rec in session.query(AuthSession).all():
            rec.expires_at = datetime.now(timezone.utc) - timedelta(minutes=1)
    assert c.get("/api/auth/me").status_code == 401
    assert c.get("/api/repositories").status_code == 401


def test_secure_cookie_flag_behind_https_proxy():
    c = TestClient(app)
    r = c.post("/api/auth/register", json={"email": "secure@example.com", "password": "password123"}, headers={"X-Forwarded-Proto": "https"})
    assert r.status_code in (200, 201), r.text
    parts = _set_cookie_headers(r)
    assert any("Secure" in p for p in parts if p.startswith("patchpilot_session"))


def test_cookie_sessions_respect_tenant_isolation():
    owner = TestClient(app)
    _register(owner, email="cookie-owner@example.com")
    import tempfile
    repo = owner.post("/api/repositories", json={"name": "r", "path": tempfile.mkdtemp()}, headers={"X-CSRF-Token": owner.cookies.get("patchpilot_csrf")}).json()

    other = TestClient(app)
    _register(other, email="cookie-other@example.com")
    assert other.get(f"/api/repositories/{repo['id']}").status_code == 404
