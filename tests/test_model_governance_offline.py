"""Offline tests for admin-only model governance (TASK-5-06 / FEAT-006): only admins choose the provider + model,
any role reads GET /api/llm/status (no secrets), brand runs use the admin-set model, and only admins pick a run's
prompt on plan/start. Users are injected with dependency overrides, never data/users.json. No key or network."""

import json
import time

import pytest
from fastapi.testclient import TestClient

from app import auth, config, dataset, jobs, llm, pipeline, scoring
from app.main import app
from tests.test_claude_code import SRC, VIDEOS, uploads  # noqa: F401

REPLY = "VERDICT: SCALE\nSCORE: 70\nCONFIDENCE: MEDIUM\nREASONS:\n1. a 1%\n2. b 2%\n3. c 3%\n"
BRAND = auth.User(id="user_nike", email="brand@nike.la", name="Nike Brand", role=auth.Role.BRAND, brand_name="Nike")
ADMIN = auth.User(id="user_admin", email="admin@partgram.ai", name="Admin", role=auth.Role.ADMIN)


@pytest.fixture
def as_user():
    """Switch the request user. conftest auto-admins this module through require_admin too, so drop that override
    and let the real require_admin check the injected user."""
    def _as(user):
        app.dependency_overrides.pop(auth.require_admin, None)
        app.dependency_overrides[auth.get_current_user] = lambda: user
        app.dependency_overrides[auth.get_current_user_optional] = lambda: user
    yield _as
    app.dependency_overrides.pop(auth.get_current_user, None)
    app.dependency_overrides.pop(auth.get_current_user_optional, None)


@pytest.fixture
def brand_session(uploads, monkeypatch):                                 # noqa: F811
    """A brand-owned open session, the claude CLI 'found' (any file), the model calls faked."""
    sp = config.UPLOADS / SRC / "session.json"
    sp.write_text(json.dumps(json.loads(sp.read_text()) | {"owner_id": BRAND.id}))
    monkeypatch.setattr(config, "CLAUDE_CODE_BIN", __file__)
    monkeypatch.setattr(pipeline.vision, "analyse", lambda vid, row, pre: {"frames": [], "hook_strength": "medium"})
    monkeypatch.setattr(scoring.llm, "complete", lambda prompt, **kw: {"text": REPLY})
    monkeypatch.setattr(llm, "usage", lambda r: config.llm_choice())
    dataset._activate(SRC)
    return sp


def _wait():
    for _ in range(500):
        if not jobs.running():
            return
        time.sleep(0.02)
    raise AssertionError("job did not finish")


def test_put_llm_admin_only(brand_session, as_user, monkeypatch):
    c = TestClient(app)
    as_user(BRAND)
    r = c.put("/api/llm", json={"provider": "claude_code", "model": "claude-brand-pick"})
    assert r.status_code == 403
    assert "llm" not in json.loads(brand_session.read_text())                         # nothing written
    assert c.get("/api/llm").status_code == 403                                      # env names / base URLs: admin only
    assert c.get("/api/llm/models?provider=ollama").status_code == 403
    # Autosaving the form cannot smuggle a model choice in either.
    r = c.put("/api/session", json={"tables": {}, "name": "x", "llm": {"provider": "claude_code", "model": "m"}})
    assert r.status_code == 200, r.text
    assert "llm" not in json.loads(brand_session.read_text())
    as_user(ADMIN)
    r = c.put("/api/llm", json={"provider": "claude_code", "model": "claude-admin-pick"})
    assert r.status_code == 200, r.text
    assert r.json()["current"] == {"provider": "claude_code", "model": "claude-admin-pick"}
    monkeypatch.setattr(jobs, "running", lambda: True)                                # still refused while a job runs
    assert c.put("/api/llm", json={"provider": "claude_code", "model": "other"}).status_code == 409
    as_user(BRAND)
    assert c.put("/api/llm", json={"provider": "claude_code", "model": "other"}).status_code == 403


def test_llm_status_readonly(brand_session, as_user, monkeypatch):
    real = config._env
    monkeypatch.setattr(config, "_env", lambda k, *a: "sk-ant-STATUSSECRET" if k == "ANTHROPIC_API_KEY" else real(k, *a))
    c = TestClient(app)
    as_user(ADMIN)
    assert c.put("/api/llm", json={"provider": "claude_code", "model": "claude-admin-pick"}).status_code == 200
    as_user(BRAND)
    r = c.get("/api/llm/status")
    assert r.status_code == 200
    assert r.json() == {"provider": "claude_code", "model": "claude-admin-pick", "execution_mode": "local_machine"}
    assert "STATUSSECRET" not in r.text and "http" not in r.text and "_KEY" not in r.text
    # Execution mode per provider; an OpenAI-compatible server counts as local only on this machine.
    assert [config.execution_mode(p) for p in ("anthropic", "openai", "gemini", "ollama", "claude_code")] == \
        ["cloud_api"] * 3 + ["local_machine"] * 2
    for url, mode in [("http://localhost:1234/v1", "local_machine"), ("http://127.0.0.1:8080/v1", "local_machine"),
                      ("http://[::1]:1234/v1", "local_machine"), ("https://llm.example.com/v1", "cloud_api"),
                      ("not a url", "cloud_api")]:
        monkeypatch.setattr(config, "LOCAL_LLM_BASE_URL", url)
        assert config.execution_mode("openai_compatible") == mode, url
    # Another brand's open session is not readable; unauthenticated callers get 401.
    other = auth.User(id="user_adidas", email="b@adidas.la", name="Adidas", role=auth.Role.BRAND, brand_name="Adidas")
    as_user(other)
    assert c.get("/api/llm/status").status_code == 403
    app.dependency_overrides.pop(auth.get_current_user, None)
    app.dependency_overrides.pop(auth.get_current_user_optional, None)
    assert TestClient(app).get("/api/llm/status").status_code == 401


def test_brand_run_uses_admin_model(brand_session, as_user):
    c = TestClient(app)
    as_user(ADMIN)
    assert c.put("/api/llm", json={"provider": "claude_code", "model": "claude-admin-pick"}).status_code == 200
    as_user(BRAND)
    plan = c.get("/api/pipeline/plan")
    assert plan.status_code == 200, plan.text
    assert (plan.json()["provider"], plan.json()["model"]) == ("claude_code", "claude-admin-pick")
    r = c.post("/api/pipeline/start", json={})
    assert r.status_code == 200, r.text
    assert (r.json()["run"]["provider"], r.json()["run"]["model"]) == ("claude_code", "claude-admin-pick")
    _wait()
    run = json.loads(brand_session.read_text())["run"]
    assert (run["provider"], run["model"], run["status"]) == ("claude_code", "claude-admin-pick", "done")
    for v in VIDEOS:                                                                   # answers cached under that model
        assert (config.RUNS / v / "llm" / "claude_code--claude-admin-pick").is_dir()


def test_plan_and_start_refuse_brand_prompt_id(brand_session, as_user):
    c = TestClient(app)
    as_user(BRAND)
    assert c.get("/api/pipeline/plan?prompt_id=P6").status_code == 403
    assert c.post("/api/pipeline/start", json={"prompt_id": "P6"}).status_code == 403
    assert not jobs.running() and "run" not in json.loads(brand_session.read_text())
    as_user(ADMIN)
    r = c.get("/api/pipeline/plan?prompt_id=P6")
    assert r.status_code == 200 and r.json()["prompt_id"] == "P6"
