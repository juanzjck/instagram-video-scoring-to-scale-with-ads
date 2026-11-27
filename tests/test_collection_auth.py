"""Offline tests for TASK-8-01 (FEAT-018): creating a collection and adding runs to one are admin only.
No token -> 401, brand or tester -> 403, and a refused request writes nothing under uploads/. Admin keeps working.
Real Bearer tokens against the conftest temp users file (this module is excluded from the auto-admin override);
never data/users.json. Tmp uploads, no key or network."""

import hashlib

from fastapi.testclient import TestClient

from app import auth, collection, config
from app.auth import Role, User
from app.main import app
from tests.test_claude_code import SRC, uploads  # noqa: F401


def _client(user: User | None) -> TestClient:
    if user is None:
        return TestClient(app)
    return TestClient(app, headers={"Authorization": f"Bearer {auth.create_access_token(user)}"})


def _uploads_digest():
    return {str(p.relative_to(config.UPLOADS)): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(config.UPLOADS.rglob("*")) if p.is_file()}


def test_collection_create_and_children_require_admin(uploads):
    admin = User(id="user_admin", email="admin@partgram.ai", name="Admin", role=Role.ADMIN)
    brand = User(id="user_nike", email="brand@nike.la", name="Nike", role=Role.BRAND, brand_name="Nike")
    tester = User(id="user_tester_x", email="tester@partgram.ai", name="Tess", role=Role.TESTER)

    existing = collection.create(SRC, "Existing", children=1)       # a collection to add children to
    cid = existing["id"]
    before = _uploads_digest()
    dirs_before = sorted(p.name for p in config.UPLOADS.rglob("*") if p.is_dir())

    for user, code in ((None, 401), (brand, 403), (tester, 403)):
        api = _client(user)
        r = api.post("/api/collections", json={"source": SRC, "name": "Sneaky", "children": 2})
        assert r.status_code == code, (user, r.text)
        r = api.post(f"/api/collections/{cid}/children", json={"n": 2})
        assert r.status_code == code, (user, r.text)

    assert _uploads_digest() == before                               # refused requests create nothing
    assert sorted(p.name for p in config.UPLOADS.rglob("*") if p.is_dir()) == dirs_before
    assert len(collection.get(cid)["child_ids"]) == 1

    api = _client(admin)                                              # admin behaviour unchanged
    r = api.post("/api/collections", json={"source": SRC, "name": "Admin made", "children": 1})
    assert r.status_code == 200, r.text
    assert len(r.json()["child_ids"]) == 1
    r = api.post(f"/api/collections/{cid}/children", json={"n": 2})
    assert r.status_code == 200, r.text
    assert len(r.json()["child_ids"]) == 3
