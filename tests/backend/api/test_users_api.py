"""Card #42 - API tests: admin user management (/api/users).

Source: Aline's doc "User management endpoints" (16 Dec) and her code on develop
(backend/app/api/routes/users.py). US-13: only ADMIN manages accounts.
Every test creates its own throwaway accounts, so the shared dev accounts are never changed.
"""
import time

import pytest

from tests.backend.conftest import ADMIN_EMAIL, login

pytestmark = pytest.mark.api

PASSWORD = "qa-password-123"


def bearer(token):
    return {"Authorization": f"Bearer {token}"}


def unique_email(prefix="qa"):
    return f"{prefix}-{time.time_ns()}@amalitech.com"


@pytest.fixture(autouse=True)
def users_api(client, admin_headers):
    r = client.get("/api/users", headers=admin_headers)
    if r.status_code in (404, 405):
        pytest.skip("Admin user management not merged yet (GET /api/users returns 404)")


@pytest.fixture
def make_user(client, admin_headers):
    """Create a throwaway account and return {id, email, password}."""
    def _make(role="user"):
        email = unique_email()
        r = client.post("/api/users", headers=admin_headers,
                        json={"email": email, "password": PASSWORD, "role": role})
        assert r.status_code == 201, r.text
        return {"id": r.json()["id"], "email": email, "password": PASSWORD}
    return _make


# ---------- create ----------

def test_api40_admin_creates_user_who_can_log_in(client, admin_headers):
    email = unique_email()
    r = client.post("/api/users", headers=admin_headers,
                    json={"email": email, "password": PASSWORD, "role": "user"})
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["email"] == email and body["role"] == "user" and body["is_active"] is True
    assert "password" not in r.text.lower(), "no password or hash may be returned"
    assert login(client, email, PASSWORD).status_code == 200


def test_api41_email_stored_lowercase_and_duplicate_in_any_case_is_409(client, admin_headers):
    base = f"QA-Case-{time.time_ns()}@AmaliTech.com"
    r = client.post("/api/users", headers=admin_headers, json={"email": base, "password": PASSWORD})
    assert r.status_code == 201, r.text
    assert r.json()["email"] == base.lower()
    again = client.post("/api/users", headers=admin_headers,
                        json={"email": base.upper(), "password": PASSWORD})
    assert again.status_code == 409


@pytest.mark.parametrize("payload,why", [
    ({"password": "a" * 7}, "password shorter than 8"),
    ({"password": "a" * 129}, "password longer than 128"),
    ({"email": "not-an-email"}, "invalid email"),
    ({"role": "superadmin"}, "unknown role"),
])
def test_api42_invalid_new_user_returns_422(client, admin_headers, payload, why):
    body = {"email": unique_email(), "password": PASSWORD, "role": "user", **payload}
    r = client.post("/api/users", headers=admin_headers, json=body)
    assert r.status_code == 422, f"{why}: got {r.status_code}"


# ---------- list ----------

def test_api43_list_users_paginates_with_limit_and_offset(client, admin_headers, make_user):
    make_user(); make_user(); make_user()
    everyone = client.get("/api/users?limit=100", headers=admin_headers).json()
    page = client.get("/api/users?limit=2&offset=1", headers=admin_headers)
    assert page.status_code == 200, page.text
    assert [u["id"] for u in page.json()] == [u["id"] for u in everyone[1:3]]
    assert "password" not in page.text.lower()


@pytest.mark.parametrize("query", ["limit=0", "limit=101", "offset=-1"])
def test_api44_list_users_with_out_of_range_paging_returns_422(client, admin_headers, query):
    assert client.get(f"/api/users?{query}", headers=admin_headers).status_code == 422


# ---------- update ----------

def test_api45_admin_cannot_disable_or_demote_self(client, admin_headers):
    me = client.get("/api/auth/me", headers=admin_headers).json()
    assert me["email"] == ADMIN_EMAIL
    for change in ({"is_active": False}, {"role": "user"}):
        r = client.patch(f"/api/users/{me['id']}", headers=admin_headers, json=change)
        assert r.status_code == 400, f"{change}: got {r.status_code}"
    still = client.get("/api/auth/me", headers=admin_headers).json()
    assert still["role"] == "admin" and still["is_active"] is True


@pytest.mark.parametrize("body", [
    {},
    {"is_active": None},
    {"email": "changed@amalitech.com"},
    {"password": "new-password-123"},
])
def test_api46_patch_with_invalid_body_returns_422(client, admin_headers, make_user, body):
    u = make_user()
    r = client.patch(f"/api/users/{u['id']}", headers=admin_headers, json=body)
    assert r.status_code == 422, f"{body}: got {r.status_code}"


def test_api47_patch_unknown_user_returns_404(client, admin_headers):
    r = client.patch("/api/users/999999", headers=admin_headers, json={"is_active": False})
    assert r.status_code == 404


def test_api48_reenabling_a_user_restores_login(client, admin_headers, make_user):
    u = make_user()
    client.patch(f"/api/users/{u['id']}", headers=admin_headers, json={"is_active": False})
    assert login(client, u["email"], u["password"]).status_code == 401
    r = client.patch(f"/api/users/{u['id']}", headers=admin_headers, json={"is_active": True})
    assert r.status_code == 200 and r.json()["is_active"] is True
    assert login(client, u["email"], u["password"]).status_code == 200


def test_api49_demoted_admin_gets_403_with_same_token(client, admin_headers, make_user):
    a = make_user(role="admin")
    token = login(client, a["email"], a["password"]).json()["access_token"]
    assert client.get("/api/users", headers=bearer(token)).status_code == 200

    r = client.patch(f"/api/users/{a['id']}", headers=admin_headers, json={"role": "user"})
    assert r.status_code == 200, r.text
    assert client.get("/api/users", headers=bearer(token)).status_code == 403, \
        "role changes must apply immediately, even to an existing token"
