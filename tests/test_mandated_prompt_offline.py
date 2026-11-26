"""Offline tests for Admin-mandated production prompt configuration (TASK-2-01 / FEAT-004)."""

import pytest
from app import auth, prompt_versions as pv


@pytest.fixture
def admin_headers():
    admin = auth.get_user_by_email("admin@partgram.ai")
    token = auth.create_access_token(admin)
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def brand_headers():
    brand = auth.get_user_by_email("brand@nike.la")
    token = auth.create_access_token(brand)
    return {"Authorization": f"Bearer {token}"}


def test_admin_set_production_prompt(admin_client):
    # Set to P6
    res = admin_client.post("/api/prompts/production", json={"id": "P6"})
    assert res.status_code == 200
    assert res.json().get("system_default_prompt") == "P6"

    # Verify via GET endpoint
    get_res = admin_client.get("/api/prompts/production")
    assert get_res.status_code == 200
    assert get_res.json().get("system_default_prompt") == "P6"

    # Verify alias route
    alias_res = admin_client.post("/api/prompt-versions/set-production", json={"id": "P6"})
    assert alias_res.status_code == 200
    assert alias_res.json().get("system_default_prompt") == "P6"


def test_brand_set_production_prompt_forbidden(brand_nike_client):
    res = brand_nike_client.post("/api/prompts/production", json={"id": "P6"})
    assert res.status_code == 403


def test_p5_cannot_be_production_prompt(admin_client):
    res = admin_client.post("/api/prompts/production", json={"id": "P5"})
    assert res.status_code == 400
    assert "baseline" in res.json().get("detail", "").lower()


def test_unknown_prompt_rejected(admin_client):
    res = admin_client.post("/api/prompts/production", json={"id": "P999.9"})
    assert res.status_code == 400


def test_system_default_unit():
    # Unit level check of pv.set_system_default and pv.system_default
    pv.set_system_default("P6")
    assert pv.system_default() == "P6"
    listing = pv.listing()
    assert listing.get("system_default") == "P6"
    assert any(v["id"] == "P6" and v.get("is_production") is True for v in listing["versions"])


# --- BUG-002: brands see and run the admin production prompt (TASK-5-04 / TASK-5-05) -------------------------
# Users are set with dependency overrides (not data/users.json), so the test does not depend on local accounts.

import hashlib
import json
import time

from fastapi.testclient import TestClient

from app import config, dataset, jobs, llm, pipeline, prompts, scoring
from app.main import app
from tests.test_claude_code import SRC, VIDEOS, uploads  # noqa: F401

REPLY = "VERDICT: SCALE\nSCORE: 70\nCONFIDENCE: MEDIUM\nREASONS:\n1. a 1%\n2. b 2%\n3. c 3%\n"
BRAND = auth.User(id="user_nike", email="brand@nike.la", name="Nike Brand", role=auth.Role.BRAND, brand_name="Nike")
ADMIN = auth.User(id="user_admin", email="admin@partgram.ai", name="Admin", role=auth.Role.ADMIN)


def _as(user):
    app.dependency_overrides[auth.get_current_user] = lambda: user
    app.dependency_overrides[auth.get_current_user_optional] = lambda: user


@pytest.fixture
def as_user():
    yield _as
    app.dependency_overrides.pop(auth.get_current_user, None)
    app.dependency_overrides.pop(auth.get_current_user_optional, None)


def _variant(marker):
    return prompts.P6.replace("--- End of examples ---", f"{marker}\n--- End of examples ---")


@pytest.fixture
def seeded(uploads, monkeypatch):                                     # noqa: F811
    """A brand-owned session seeded at creation with P6 (no adoption), a library version P6.2, offline model."""
    sp = config.UPLOADS / SRC / "session.json"
    s = json.loads(sp.read_text())
    s |= {"owner_id": BRAND.id, "prompts": {"active": "P6", "adoptions": []}}
    sp.write_text(json.dumps(s))
    monkeypatch.setattr(pipeline.vision, "analyse", lambda vid, row, pre: {"frames": [], "hook_strength": "medium"})
    monkeypatch.setattr(scoring.llm, "complete", lambda prompt, **kw: {"text": REPLY})
    monkeypatch.setattr(llm, "usage", lambda r: {"provider": "anthropic", "model": config.MODEL})
    dataset._activate(SRC)
    new = pv.create("P6", _variant("BUG-002 TUNED"))["id"]
    return {"session": sp, "new": new}


def _wait():
    for _ in range(500):
        if not jobs.running():
            return
        time.sleep(0.02)
    raise AssertionError("job did not finish")


def test_brand_effective_prompt_endpoint(seeded, as_user):
    c = TestClient(app)
    as_user(ADMIN)
    assert c.post("/api/prompts/production", json={"id": seeded["new"]}).status_code == 200
    as_user(BRAND)
    r = c.get("/api/prompts/effective")
    assert r.status_code == 200
    assert r.json() == {"effective_prompt_id": seeded["new"], "source": "production",
                        "production_prompt_id": seeded["new"]}                       # ids only, no prompt text
    assert c.get("/api/prompts").status_code == 403                                    # the library stays admin-only
    assert c.get(f"/api/prompts/{seeded['new']}").status_code == 403
    config.activate(None)                                                              # no session open: production
    assert c.get("/api/prompts/effective").json()["effective_prompt_id"] == seeded["new"]
    app.dependency_overrides.pop(auth.get_current_user, None)
    app.dependency_overrides.pop(auth.get_current_user_optional, None)
    assert TestClient(app).get("/api/prompts/effective").status_code == 401           # authenticated roles only


def test_suite_does_not_touch_real_library():
    real = config.ROOT / "uploads" / "_prompts" / "library.json"
    before = hashlib.sha256(real.read_bytes()).hexdigest() if real.exists() else None
    assert pv._lib_path() != real                                                      # conftest isolates it
    pv.set_system_default("P6")                                                        # a write lands in the temp copy
    assert pv.system_default() == "P6" and pv._lib_path().is_file()
    after = hashlib.sha256(real.read_bytes()).hexdigest() if real.exists() else None
    assert before == after


def test_seeded_session_follows_new_production(seeded, as_user):
    c = TestClient(app)
    as_user(ADMIN)
    assert c.post("/api/prompts/production", json={"id": seeded["new"]}).status_code == 200
    as_user(BRAND)
    plan = c.get("/api/pipeline/plan")
    assert plan.status_code == 200 and plan.json()["prompt_id"] == seeded["new"]
    r = c.post("/api/pipeline/start", json={})
    assert r.status_code == 200, r.text
    assert r.json()["run"]["prompt_id"] == seeded["new"]
    _wait()
    run = json.loads(seeded["session"].read_text())["run"]
    assert run["prompt_id"] == seeded["new"] and run["prompt_sha256"] == pv.get(seeded["new"])["sha256"]
    assert run["status"] == "done"
    stage = pv.stage(seeded["new"])
    for v in VIDEOS:                                                                   # scored with the new version
        assert pipeline._exists(v, stage) and not pipeline._exists(v, "score_p6")
    assert {x["prompt_id"] for x in c.get("/api/videos").json()} == {seeded["new"]}    # brand views its run
    assert json.loads(seeded["session"].read_text())["prompts"] == {"active": "P6", "adoptions": []}  # not rewritten


def test_admin_adoption_wins_over_production(seeded, as_user):
    c = TestClient(app)
    as_user(ADMIN)
    r = c.put("/api/prompts/active", json={"id": seeded["new"], "override_reason": "admin pins this campaign to it"})
    assert r.status_code == 200 and r.json()["active"] == seeded["new"]
    newer = pv.create("P6", _variant("BUG-002 NEWER"))["id"]
    assert c.post("/api/prompts/production", json={"id": newer}).status_code == 200
    assert c.post("/api/prompts/production", json={"id": "P5"}).status_code == 400   # P5 still not production
    assert c.get("/api/prompts").json()["active"] == seeded["new"]                     # admin sees the same id
    as_user(BRAND)
    assert c.get("/api/prompts/effective").json() == {"effective_prompt_id": seeded["new"], "source": "session",
                                                      "production_prompt_id": newer}
    assert c.get("/api/pipeline/plan").json()["prompt_id"] == seeded["new"]
