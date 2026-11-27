"""Pytest configuration and shared test fixtures for PartGram tests."""

from __future__ import annotations

import json
import shutil
import pytest
from fastapi.testclient import TestClient

from app import auth, config, prompt_versions as pv
from app.auth import Role, User
from app.main import app


@pytest.fixture
def admin_user() -> User:
    u = auth.get_user_by_email("admin@partgram.ai")
    if u:
        return User(id=u.id, email=u.email, name=u.name, role=u.role, brand_name=u.brand_name)
    return User(id="user_admin", email="admin@partgram.ai", name="Admin", role=Role.ADMIN)


@pytest.fixture
def brand_user_nike() -> User:
    u = auth.get_user_by_email("brand@nike.la")
    if u:
        return User(id=u.id, email=u.email, name=u.name, role=u.role, brand_name=u.brand_name)
    return User(id="user_nike", email="brand@nike.la", name="Nike Brand", role=Role.BRAND, brand_name="Nike")


@pytest.fixture
def brand_user_adidas() -> User:
    u = auth.get_user_by_email("brand@adidas.la")
    if u:
        return User(id=u.id, email=u.email, name=u.name, role=u.role, brand_name=u.brand_name)
    return User(id="user_adidas", email="brand@adidas.la", name="Adidas Brand", role=Role.BRAND, brand_name="Adidas")


@pytest.fixture
def admin_token(admin_user: User) -> str:
    return auth.create_access_token(admin_user)


@pytest.fixture
def brand_nike_token(brand_user_nike: User) -> str:
    return auth.create_access_token(brand_user_nike)


@pytest.fixture
def brand_adidas_token(brand_user_adidas: User) -> str:
    return auth.create_access_token(brand_user_adidas)


@pytest.fixture
def admin_headers(admin_token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {admin_token}"}


@pytest.fixture
def brand_nike_headers(brand_nike_token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {brand_nike_token}"}


@pytest.fixture
def brand_adidas_headers(brand_adidas_token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {brand_adidas_token}"}


@pytest.fixture
def unauth_client() -> TestClient:
    return TestClient(app)


@pytest.fixture
def admin_client(admin_headers: dict[str, str]) -> TestClient:
    return TestClient(app, headers=admin_headers)


@pytest.fixture
def brand_nike_client(brand_nike_headers: dict[str, str]) -> TestClient:
    return TestClient(app, headers=brand_nike_headers)


@pytest.fixture
def brand_adidas_client(brand_adidas_headers: dict[str, str]) -> TestClient:
    return TestClient(app, headers=brand_adidas_headers)


@pytest.fixture(autouse=True)
def isolate_users_file(tmp_path, monkeypatch):
    """Isolate users.json in a temp directory so tests never read or write the real data/users.json.
    The temp file starts from the built-in seed users (auth._DEFAULT_SEED_USERS), not from the real file:
    the real accounts belong to the user and must never be read, copied, stashed or changed by tests."""
    test_users_file = tmp_path / "users.json"
    test_users_file.write_text(json.dumps({"users": auth._DEFAULT_SEED_USERS}, indent=2), encoding="utf-8")
    monkeypatch.setattr(auth, "USERS_FILE", test_users_file)


@pytest.fixture(autouse=True)
def isolate_prompt_library(tmp_path_factory, monkeypatch):
    """Point the global prompt library (uploads/_prompts/library.json) at a temp file so no test reads or
    mutates the real one (e.g. setting the production prompt). It starts empty and already migrated, so the
    one-time import never rewrites real sessions; production is the built-in P6. Tests that move
    config.UPLOADS to their own temp folder keep their library under it, as before."""
    real_uploads = config.UPLOADS
    test_lib = tmp_path_factory.mktemp("prompt_library") / "library.json"   # outside tmp_path: tests use it as UPLOADS
    test_lib.write_text(json.dumps({"next": 2, "versions": [], "migrated": True,
                                    "system_default_prompt": pv.DEFAULT_ACTIVE}), encoding="utf-8")
    monkeypatch.setattr(pv, "_lib_path", lambda: test_lib if config.UPLOADS == real_uploads
                        else config.UPLOADS / "_prompts" / "library.json")


@pytest.fixture(autouse=True)
def cleanup_test_sessions():
    """Clean up any sessions created in config.UPLOADS during a test so tests do not pollute disk."""
    if not config.UPLOADS.exists():
        yield
        return
    before = set(p.name for p in config.UPLOADS.iterdir())
    yield
    after = set(p.name for p in config.UPLOADS.iterdir())
    for sid in after - before:
        p = config.UPLOADS / sid
        if p.is_dir():
            shutil.rmtree(p, ignore_errors=True)


@pytest.fixture(autouse=True)
def auto_auth_for_legacy_tests(request: pytest.FixtureRequest):
    """Automatically authenticate legacy tests as Admin, while preserving strict auth in test_auth_rbac_offline."""
    if any(k in request.module.__name__ for k in ("test_auth_rbac", "test_auth_login_ui", "test_user_management", "test_mandated_prompt", "test_normal_user_pipeline", "test_blind_review", "test_admin_session_parity", "test_collection_auth")):
        yield
        return

    admin = auth.User(id="user_admin", email="admin@partgram.ai", name="System Admin", role=Role.ADMIN)
    app.dependency_overrides[auth.get_current_user] = lambda: admin
    app.dependency_overrides[auth.get_current_user_optional] = lambda: admin
    app.dependency_overrides[auth.require_admin] = lambda: admin
    try:
        yield
    finally:
        app.dependency_overrides.pop(auth.get_current_user, None)
        app.dependency_overrides.pop(auth.get_current_user_optional, None)
        app.dependency_overrides.pop(auth.require_admin, None)

