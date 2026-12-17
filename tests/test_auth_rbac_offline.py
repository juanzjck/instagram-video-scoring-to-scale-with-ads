"""Offline unit and integration tests for Authentication and RBAC (TASK-1-01)."""

from __future__ import annotations

import time
import pytest
from fastapi import HTTPException

from app import auth
from app.auth import Role, User


def test_password_hashing():
    pw = "mysecret123"
    h = auth.hash_password(pw)
    assert auth.verify_password(pw, h)
    assert not auth.verify_password("wrongpassword", h)
    assert not auth.verify_password(pw, "malformed_hash")


def test_seed_users_loading():
    users = auth.load_users()
    assert len(users) >= 4
    admin = auth.get_user_by_email("admin@partgram.ai")
    assert admin is not None
    assert admin.role == Role.ADMIN
    assert admin.brand_name is None

    nike = auth.get_user_by_email("brand@nike.la")
    assert nike is not None
    assert nike.role == Role.BRAND
    assert nike.brand_name == "Nike"


def test_authenticate_user():
    admin = auth.authenticate_user("admin@partgram.ai", "partgram123")
    assert admin is not None
    assert admin.role == Role.ADMIN

    # Invalid password
    assert auth.authenticate_user("admin@partgram.ai", "wrongpw") is None
    # Unknown user
    assert auth.authenticate_user("unknown@partgram.ai", "partgram123") is None


def test_token_generation_and_validation():
    u = User(id="user_test", email="test@brand.la", name="Tester", role=Role.BRAND, brand_name="TestBrand")
    token = auth.create_access_token(u, expires_in_seconds=60)
    assert isinstance(token, str)
    assert token.count(".") == 2

    payload = auth.decode_access_token(token)
    assert payload["sub"] == "user_test"
    assert payload["email"] == "test@brand.la"
    assert payload["role"] == "brand"
    assert payload["brand_name"] == "TestBrand"


def test_invalid_token_rejected():
    with pytest.raises(ValueError, match="Invalid token format"):
        auth.decode_access_token("not-a-jwt")

    with pytest.raises(ValueError, match="Invalid token format"):
        auth.decode_access_token("a.b")

    u = User(id="u1", email="u1@test.com", name="U1", role=Role.BRAND)
    token = auth.create_access_token(u)
    # Tamper with signature
    tampered = token[:-4] + "xxxx"
    with pytest.raises(ValueError, match="Invalid token signature"):
        auth.decode_access_token(tampered)


def test_expired_token_rejected():
    u = User(id="u1", email="u1@test.com", name="U1", role=Role.BRAND)
    # Create token with -10 second expiration
    token = auth.create_access_token(u, expires_in_seconds=-10)
    with pytest.raises(ValueError, match="Token has expired"):
        auth.decode_access_token(token)


def test_require_role_dependencies():
    admin = User(id="a1", email="admin@partgram.ai", role=Role.ADMIN)
    brand = User(id="b1", email="brand@nike.la", role=Role.BRAND, brand_name="Nike")

    admin_checker = auth.require_role(Role.ADMIN)
    brand_checker = auth.require_role(Role.BRAND)

    # Admin passes both admin and brand checks
    assert admin_checker(admin) == admin
    assert brand_checker(admin) == admin

    # Brand passes brand check but fails admin check with 403
    assert brand_checker(brand) == brand
    with pytest.raises(HTTPException) as exc_info:
        admin_checker(brand)
    assert exc_info.value.status_code == 403


# ---------------------------------------------------------------------------
# API Endpoint Integration Tests (TASK-1-02 & TASK-1-03)
# ---------------------------------------------------------------------------

from fastapi.testclient import TestClient
from app.main import app
from app import config, dataset


@pytest.fixture
def api_client():
    return TestClient(app)


@pytest.fixture
def admin_headers():
    admin = auth.get_user_by_email("admin@partgram.ai")
    token = auth.create_access_token(admin)
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def brand_nike_headers():
    nike = auth.get_user_by_email("brand@nike.la")
    token = auth.create_access_token(nike)
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def brand_adidas_headers():
    adidas = auth.get_user_by_email("brand@adidas.la")
    token = auth.create_access_token(adidas)
    return {"Authorization": f"Bearer {token}"}


def test_auth_login_endpoint(api_client):
    # Form-data login (/api/auth/token)
    res = api_client.post("/api/auth/token", data={"username": "admin@partgram.ai", "password": "partgram123"})
    assert res.status_code == 200
    data = res.json()
    assert "access_token" in data
    assert data["user"]["email"] == "admin@partgram.ai"
    assert data["user"]["role"] == "admin"

    # JSON login (/api/auth/login)
    res = api_client.post("/api/auth/login", json={"email": "brand@nike.la", "password": "partgram123"})
    assert res.status_code == 200
    data = res.json()
    assert data["user"]["brand_name"] == "Nike"

    # Bad credentials
    res = api_client.post("/api/auth/login", json={"email": "brand@nike.la", "password": "wrong"})
    assert res.status_code == 401


def test_auth_me_endpoint(api_client, brand_nike_headers):
    # Unauthenticated
    res = api_client.get("/api/auth/me")
    assert res.status_code == 401

    # Authenticated
    res = api_client.get("/api/auth/me", headers=brand_nike_headers)
    assert res.status_code == 200
    data = res.json()
    assert data["email"] == "brand@nike.la"
    assert data["role"] == "brand"


def test_account_list_needs_an_admin(api_client, brand_nike_headers, admin_headers):
    """SEC-003: the old public list is gone; the admin list refuses everyone else."""
    for headers, old, admin_list in ((None, 404, 401), (brand_nike_headers, 404, 403), (admin_headers, 404, 200)):
        assert api_client.get("/api/auth/users", headers=headers).status_code == old
        assert api_client.get("/api/admin/users", headers=headers).status_code == admin_list


def test_admin_endpoint_forbidden_for_brand(api_client, brand_nike_headers):
    # Unauthenticated -> 401
    res = api_client.get("/api/prompts")
    assert res.status_code == 401

    res = api_client.get("/api/prompt-versions")
    assert res.status_code == 401

    # Brand -> 403 Forbidden
    res = api_client.get("/api/prompts", headers=brand_nike_headers)
    assert res.status_code == 403

    res = api_client.get("/api/prompt-versions", headers=brand_nike_headers)
    assert res.status_code == 403

    res = api_client.put("/api/ground-truth", json={"rows": []}, headers=brand_nike_headers)
    assert res.status_code == 403

    res = api_client.post("/api/ground-truth/lock", json={"rows": []}, headers=brand_nike_headers)
    assert res.status_code == 403


def test_admin_endpoint_allowed_for_admin(api_client, admin_headers):
    res = api_client.get("/api/prompts", headers=admin_headers)
    assert res.status_code == 200

    res = api_client.get("/api/prompt-versions", headers=admin_headers)
    assert res.status_code == 200


def test_brand_session_tenant_isolation(api_client, brand_nike_headers, brand_adidas_headers, admin_headers, tmp_path, monkeypatch):
    monkeypatch.setattr(config, "UPLOADS", tmp_path)

    # 1. Nike creates a session
    nike_user = auth.get_user_by_email("brand@nike.la")
    sess_nike = dataset._new_session("Nike Spring Campaign", owner_id=nike_user.id)
    sid_nike = sess_nike["id"]

    # 2. Adidas creates a session
    adidas_user = auth.get_user_by_email("brand@adidas.la")
    sess_adidas = dataset._new_session("Adidas Summer Run", owner_id=adidas_user.id)
    sid_adidas = sess_adidas["id"]

    # 3. Nike lists sessions -> only Nike sees sid_nike
    res = api_client.get("/api/sessions", headers=brand_nike_headers)
    assert res.status_code == 200
    listed_ids = [s["id"] for s in res.json()]
    assert sid_nike in listed_ids
    assert sid_adidas not in listed_ids

    # 4. Adidas lists sessions -> only Adidas sees sid_adidas
    res = api_client.get("/api/sessions", headers=brand_adidas_headers)
    assert res.status_code == 200
    listed_ids = [s["id"] for s in res.json()]
    assert sid_adidas in listed_ids
    assert sid_nike not in listed_ids

    # 5. Admin lists sessions -> sees both
    res = api_client.get("/api/sessions", headers=admin_headers)
    assert res.status_code == 200
    listed_ids = [s["id"] for s in res.json()]
    assert sid_nike in listed_ids
    assert sid_adidas in listed_ids

    # 6. Cross-tenant access: Adidas tries to open Nike's session -> 403 Forbidden
    res = api_client.post(f"/api/sessions/{sid_nike}/open", headers=brand_adidas_headers)
    assert res.status_code == 403

    # 7. Nike opens own session -> 200
    res = api_client.post(f"/api/sessions/{sid_nike}/open", headers=brand_nike_headers)
    assert res.status_code == 200

    # 8. Admin opens Nike's session -> 200
    res = api_client.post(f"/api/sessions/{sid_nike}/open", headers=admin_headers)
    assert res.status_code == 200


def test_sessions_require_authenticated_jwt(api_client, admin_headers, brand_nike_headers):
    # Unauthenticated -> 401 Unauthorized
    res = api_client.get("/api/sessions")
    assert res.status_code == 401
    assert "Bearer" in res.headers.get("www-authenticate", "")

    res = api_client.get("/api/collections")
    assert res.status_code == 401
    assert "Bearer" in res.headers.get("www-authenticate", "")

    res = api_client.post("/api/sessions/some_session_id/open")
    assert res.status_code == 401
    assert "Bearer" in res.headers.get("www-authenticate", "")

    # Authenticated -> 200 OK
    res = api_client.get("/api/sessions", headers=admin_headers)
    assert res.status_code == 200

    res = api_client.get("/api/collections", headers=admin_headers)
    assert res.status_code == 200

    res = api_client.get("/api/sessions", headers=brand_nike_headers)
    assert res.status_code == 200


