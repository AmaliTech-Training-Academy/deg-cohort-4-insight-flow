"""Card #42 - API tests: health, login, tokens and roles.

Source: Aline's doc "InsightFlow backend: auth and ingestion details for QA" (15 Dec)
and her code on develop (backend/app/api/routes/auth.py, deps.py).
Tests for features that are not merged yet skip themselves until they land:
none: all auth features are merged into develop (16 Dec).
"""
import os
import time

import pytest

from tests.backend.conftest import ADMIN_EMAIL, ADMIN_PASSWORD, USER_EMAIL, USER_PASSWORD, login

pytestmark = pytest.mark.api

WRONG_LOGIN_MESSAGE = "Incorrect email or password"


def bearer(token):
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def fresh_login(client, throwaway_user):
    """A new login on a throwaway account, for tests that use up or revoke tokens.

    Reusing a refresh token revokes ALL of that user's sessions (theft protection),
    so these tests must never use the shared admin/user accounts.
    """
    r = login(client, throwaway_user["email"], throwaway_user["password"])
    assert r.status_code == 200, r.text
    return r.json()


@pytest.fixture
def refresh_endpoint(client, fresh_login):
    """Skip until refresh tokens are merged (Aline's PR #60)."""
    if "refresh_token" not in fresh_login:
        pytest.skip("Refresh tokens not merged yet (login returns no refresh_token)")
    return fresh_login


# ---------- health ----------

def test_api01_health_is_public_and_ok(client):
    r = client.get("/api/health")
    assert r.status_code == 200
    assert r.json() == {"status": "ok"}


# ---------- login ----------

def test_api02_admin_can_log_in(client):
    r = login(client, ADMIN_EMAIL, ADMIN_PASSWORD)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["access_token"]
    assert body["token_type"] == "bearer"


def test_api03_user_can_log_in(client):
    r = login(client, USER_EMAIL, USER_PASSWORD)
    assert r.status_code == 200, r.text
    assert r.json()["access_token"]


def test_api04_me_returns_admin_profile_without_password(client, admin_headers):
    r = client.get("/api/auth/me", headers=admin_headers)
    assert r.status_code == 200, r.text
    me = r.json()
    assert me["email"] == ADMIN_EMAIL
    assert me["role"] == "admin"
    assert me["is_active"] is True
    assert {"id", "created_at"} <= me.keys()
    assert "password" not in r.text.lower(), "no password or hash may ever be returned"


def test_api05_me_returns_user_role(client, user_headers):
    r = client.get("/api/auth/me", headers=user_headers)
    assert r.status_code == 200, r.text
    assert r.json()["role"] == "user"


def test_api06_wrong_password_returns_401(client):
    r = login(client, ADMIN_EMAIL, "wrong-password")
    assert r.status_code == 401
    assert r.json()["detail"] == WRONG_LOGIN_MESSAGE
    assert "access_token" not in r.text


def test_api07_unknown_email_gives_same_401_as_wrong_password(client):
    r = login(client, "nobody@amalitech.com", "password123")
    assert r.status_code == 401
    assert r.json()["detail"] == WRONG_LOGIN_MESSAGE, "must not reveal whether the email exists"


def test_api08_login_email_is_case_insensitive(client):
    r = login(client, ADMIN_EMAIL.upper(), ADMIN_PASSWORD)
    assert r.status_code == 200, r.text


def test_api09_login_with_missing_field_returns_422(client):
    r = client.post("/api/auth/login", data={"username": ADMIN_EMAIL})
    assert r.status_code == 422
    assert "password" in r.text


# ---------- access tokens ----------

def test_api10_me_without_token_returns_401(client):
    assert client.get("/api/auth/me").status_code == 401


def test_api11_me_with_fake_or_tampered_token_returns_401(client, admin_headers):
    real = admin_headers["Authorization"].split()[1]
    tampered = real[:-4] + ("AAAA" if not real.endswith("AAAA") else "BBBB")
    for token in ["not-a-real-token", tampered]:
        r = client.get("/api/auth/me", headers=bearer(token))
        assert r.status_code == 401, f"token {token[:15]}... gave {r.status_code}"


def test_api12_refresh_token_cannot_be_used_as_access_token(client, refresh_endpoint):
    r = client.get("/api/auth/me", headers=bearer(refresh_endpoint["refresh_token"]))
    assert r.status_code == 401


# ---------- refresh tokens (PR #60) ----------

def test_api13_refresh_returns_a_new_working_pair(client, refresh_endpoint):
    r = client.post("/api/auth/refresh", json={"refresh_token": refresh_endpoint["refresh_token"]})
    assert r.status_code == 200, r.text
    new = r.json()
    assert new["access_token"] and new["refresh_token"]
    assert new["refresh_token"] != refresh_endpoint["refresh_token"], "tokens must rotate"
    assert client.get("/api/auth/me", headers=bearer(new["access_token"])).status_code == 200


def test_api14_access_token_cannot_be_used_to_refresh(client, refresh_endpoint):
    r = client.post("/api/auth/refresh", json={"refresh_token": refresh_endpoint["access_token"]})
    assert r.status_code == 401


def test_api15_reused_refresh_token_is_rejected_and_revokes_newest(client, refresh_endpoint):
    old = refresh_endpoint["refresh_token"]
    first = client.post("/api/auth/refresh", json={"refresh_token": old})
    assert first.status_code == 200, first.text
    newest = first.json()["refresh_token"]

    reuse = client.post("/api/auth/refresh", json={"refresh_token": old})
    assert reuse.status_code == 401, "a refresh token works only once"

    after = client.post("/api/auth/refresh", json={"refresh_token": newest})
    assert after.status_code == 401, "reuse must revoke all of the user's tokens"


def test_api16_logout_ends_this_session_only(client):
    # Aline's doc: logout needs no body; that session's access AND refresh tokens stop
    # working at once, while another device stays logged in.
    s1 = login(client, ADMIN_EMAIL, ADMIN_PASSWORD).json()
    s2 = login(client, ADMIN_EMAIL, ADMIN_PASSWORD).json()

    r = client.post("/api/auth/logout", headers=bearer(s1["access_token"]))
    if r.status_code in (404, 405):
        pytest.skip("Logout not built yet")
    assert r.status_code == 204, r.text

    assert client.get("/api/auth/me", headers=bearer(s1["access_token"])).status_code == 401
    assert client.post("/api/auth/refresh",
                       json={"refresh_token": s1["refresh_token"]}).status_code == 401
    assert client.get("/api/auth/me", headers=bearer(s2["access_token"])).status_code == 200, \
        "the other session must stay logged in"


def test_api32_logout_all_ends_every_session(client, throwaway_user):
    # Uses a throwaway account: logout-all on the shared admin would also end the
    # session every other test is using.
    u = throwaway_user
    s1 = login(client, u["email"], u["password"]).json()
    s2 = login(client, u["email"], u["password"]).json()

    r = client.post("/api/auth/logout-all", headers=bearer(s1["access_token"]))
    if r.status_code in (404, 405):
        pytest.skip("Logout-all not built yet")
    assert r.status_code == 204, r.text

    for s in (s1, s2):
        assert client.get("/api/auth/me", headers=bearer(s["access_token"])).status_code == 401
        assert client.post("/api/auth/refresh",
                           json={"refresh_token": s["refresh_token"]}).status_code == 401


# ---------- not testable yet ----------

@pytest.mark.skipif(os.getenv("RUN_RATE_LIMIT_TEST") != "1",
                    reason="Opt-in: uses up the login limit. Run alone with RUN_RATE_LIMIT_TEST=1")
def test_api17_sixth_login_within_a_minute_returns_429(client):
    # Every attempt counts, even with the right password (Aline's doc).
    codes = [login(client, ADMIN_EMAIL, ADMIN_PASSWORD, retry_on_429=False).status_code
             for _ in range(6)]
    assert 429 in codes, f"status codes were {codes}"
    r = login(client, ADMIN_EMAIL, ADMIN_PASSWORD, retry_on_429=False)
    assert r.status_code == 429
    assert r.headers.get("Retry-After") == "60"


@pytest.fixture
def users_api(client, admin_headers):
    """Skip until Aline's admin user management is merged (feature/user-status)."""
    r = client.get("/api/users", headers=admin_headers)
    if r.status_code in (404, 405):
        pytest.skip("Admin user management not merged yet (GET /api/users returns 404)")


@pytest.fixture
def throwaway_user(client, admin_headers, users_api):
    """Create a fresh USER account (so the shared dev accounts are never disabled)."""
    email = f"qa-{time.time_ns()}@amalitech.com"
    password = "qa-password-123"
    r = client.post("/api/users", headers=admin_headers,
                    json={"email": email, "password": password, "role": "user"})
    assert r.status_code == 201, r.text
    return {"id": r.json()["id"], "email": email, "password": password}


def test_api18_disabled_user_cannot_log_in_and_token_stops_working(
        client, admin_headers, throwaway_user):
    u = throwaway_user
    r = login(client, u["email"], u["password"])
    assert r.status_code == 200, r.text
    token = r.json()["access_token"]
    assert client.get("/api/auth/me", headers=bearer(token)).status_code == 200

    r = client.patch(f"/api/users/{u['id']}", headers=admin_headers, json={"is_active": False})
    assert r.status_code == 200, r.text
    assert r.json()["is_active"] is False

    assert client.get("/api/auth/me", headers=bearer(token)).status_code == 401, \
        "an existing token must stop working once the user is disabled"
    r = login(client, u["email"], u["password"])
    assert r.status_code == 401
    assert r.json()["detail"] == WRONG_LOGIN_MESSAGE


def test_api19_user_cannot_manage_users(client, user_headers, users_api):
    # US-13: USERs view reports but cannot change anything
    assert client.get("/api/users", headers=user_headers).status_code == 403
    r = client.post("/api/users", headers=user_headers,
                    json={"email": "qa-nope@amalitech.com", "password": "qa-password-123"})
    assert r.status_code == 403
