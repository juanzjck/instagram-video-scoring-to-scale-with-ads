"""SEC-001: the public default JWT secret is for local development only."""

import asyncio

import pytest
from fastapi.testclient import TestClient

from app import auth
from app.main import _lifespan, app

ADMIN = auth.User(id="user_admin", email="admin@partgram.ai", name="Admin", role=auth.Role.ADMIN)


def _start():
    async def run():
        async with _lifespan(app):
            return True
    return asyncio.run(run())


def _set(monkeypatch, secret, require="1"):
    monkeypatch.setenv("REQUIRE_JWT_SECRET", require)
    if secret is None:
        monkeypatch.delenv("JWT_SECRET", raising=False)
    else:
        monkeypatch.setenv("JWT_SECRET", secret)
    monkeypatch.setattr(auth, "JWT_SECRET", auth._jwt_secret())


@pytest.mark.parametrize("secret", [None, "", "  ", auth.DEFAULT_JWT_SECRET, auth.DEFAULT_JWT_SECRET + "\n"])
def test_startup_fails_without_a_private_secret(monkeypatch, secret):
    _set(monkeypatch, secret)
    with pytest.raises(RuntimeError, match="JWT_SECRET"):
        _start()


def test_startup_with_a_private_secret_or_without_the_flag(monkeypatch):
    _set(monkeypatch, "a-random-secret")
    assert _start()
    _set(monkeypatch, None, require="")
    assert auth.JWT_SECRET == auth.DEFAULT_JWT_SECRET.encode() and _start()


def test_a_token_signed_with_the_public_default_is_rejected(monkeypatch):
    app.dependency_overrides.clear()                     # real auth, not the suite's automatic admin
    _set(monkeypatch, None, require="")
    forged = auth.create_access_token(ADMIN)
    forged_review = auth.create_review_token("s1")
    client = TestClient(app)
    assert client.get("/api/admin/users", headers={"Authorization": f"Bearer {forged}"}).status_code == 200
    _set(monkeypatch, "a-random-secret")
    assert client.get("/api/admin/users", headers={"Authorization": f"Bearer {forged}"}).status_code == 401
    with pytest.raises(ValueError):
        auth.decode_review_token(forged_review)
    good = auth.create_access_token(ADMIN)
    assert client.get("/api/admin/users", headers={"Authorization": f"Bearer {good}"}).status_code == 200
