"""QA sprint-5 (TASK-5-08): gaps left by the sprint's own tests.

- config.pinned(): isolation across threads, nesting, restore on exceptions, current_paths() snapshot.
- ingest.load_inputs(): cached per session folder, a pinned thread reads its own folder.
- Role matrix: tester (non-admin, non-brand) is refused the admin-only LLM routes and prompt override.
- GET /api/prompts/effective is routed before /api/prompts/{prompt_id} and returns ids only.
- Fixed: a brand cannot plan / start the pipeline on another brand's open session; plan/start require login.

Users are injected with dependency overrides, never data/users.json. No key or network."""

import json
import threading

import pytest
from fastapi.testclient import TestClient

from app import auth, config, dataset, ingest, jobs
from app.main import app
from tests.test_claude_code import SRC, uploads  # noqa: F401
from tests.test_model_governance_offline import ADMIN, BRAND, _wait, as_user, brand_session  # noqa: F401

OTHER_BRAND = auth.User(id="user_adidas", email="b@adidas.la", name="Adidas", role=auth.Role.BRAND, brand_name="Adidas")
TESTER = auth.User(id="user_tester", email="t@partgram.ai", name="Tester", role=auth.Role.TESTER)


# --- config.pinned ---------------------------------------------------------------------------------------------

def _paths(tag):
    return {"DATASET_ID": tag, "DATA": f"/d/{tag}", "MEDIA": f"/m/{tag}", "RUNS": f"/r/{tag}",
            "DECISIONS_LOG": f"/r/{tag}/decisions.jsonl"}


@pytest.fixture
def restore_active():
    saved = config.current_paths()
    yield
    for k, v in saved.items():
        setattr(config, k, v)


def test_pin_is_thread_local_and_survives_activate_elsewhere(restore_active):
    for k, v in _paths("A").items():
        setattr(config, k, v)
    pinned_in, release, seen = threading.Event(), threading.Event(), {}

    def job():
        with config.pinned(config.current_paths()):
            pinned_in.set()
            release.wait(5)
            seen["inside"] = config.current_paths()
        seen["after"] = config.current_paths()

    t = threading.Thread(target=job)
    t.start()
    pinned_in.wait(5)
    for k, v in _paths("B").items():                   # the user opens another session meanwhile
        setattr(config, k, v)
    assert config.DATASET_ID == "B" and config.DATA == "/d/B"   # this (request) thread is not pinned
    release.set()
    t.join(5)
    assert seen["inside"] == _paths("A")               # the job kept its session
    assert seen["after"] == _paths("B")                # after the block it follows the active session again


def test_pin_nests_and_restores_on_exception(restore_active):
    for k, v in _paths("A").items():
        setattr(config, k, v)
    with config.pinned(_paths("P1")):
        with pytest.raises(RuntimeError):
            with config.pinned(_paths("P2")):
                assert config.RUNS == "/r/P2"
                raise RuntimeError("boom")
        assert config.RUNS == "/r/P1"
    assert config.current_paths() == _paths("A")


def test_current_paths_is_a_snapshot_not_a_live_view(restore_active):
    for k, v in _paths("A").items():
        setattr(config, k, v)
    snap = config.current_paths()
    for k, v in _paths("B").items():
        setattr(config, k, v)
    assert snap == _paths("A")
    with config.pinned(snap):
        snap["DATA"] = "/mutated"                      # pinned() copies, so a later edit does not leak in
        assert config.DATA == "/d/A"


# --- ingest.load_inputs per folder -----------------------------------------------------------------------------

def test_load_inputs_cached_per_folder_and_pinned_thread_reads_its_own(uploads):  # noqa: F811
    other = dataset.copy_session(SRC)["id"]
    vp = config.UPLOADS / other / "videos.csv"
    lines = vp.read_text(encoding="utf-8").splitlines()
    vp.write_text("\n".join(lines[:2]) + "\n", encoding="utf-8")   # the copy keeps one video only
    dataset._activate(SRC)
    src_ids = set(ingest.load_inputs()[0])
    dataset._activate(other)
    other_ids = set(ingest.load_inputs()[0])
    assert len(other_ids) == 1 and other_ids < src_ids
    seen = {}
    dataset._activate(SRC)
    paths = config.current_paths()
    dataset._activate(other)

    def job():
        with config.pinned(paths):
            seen["ids"] = set(ingest.load_inputs()[0])

    t = threading.Thread(target=job)
    t.start()
    t.join(5)
    assert seen["ids"] == src_ids                       # no cross-session cache bleed
    assert set(ingest.load_inputs()[0]) == other_ids


# --- role matrix -----------------------------------------------------------------------------------------------

def test_tester_role_cannot_touch_model_config_or_override_prompt(brand_session, as_user):  # noqa: F811
    c = TestClient(app)
    as_user(TESTER)
    assert c.put("/api/llm", json={"provider": "claude_code", "model": "x"}).status_code == 403
    assert c.get("/api/llm").status_code == 403
    assert c.get("/api/llm/models?provider=ollama").status_code == 403
    assert c.get("/api/pipeline/plan?prompt_id=P6").status_code == 403
    assert c.post("/api/pipeline/start", json={"prompt_id": "P6"}).status_code == 403
    assert not jobs.running() and "llm" not in json.loads(brand_session.read_text())


def test_effective_route_is_not_shadowed_and_returns_ids_only(brand_session, as_user):  # noqa: F811
    c = TestClient(app)
    as_user(BRAND)
    r = c.get("/api/prompts/effective")
    assert r.status_code == 200, r.text
    assert set(r.json()) == {"effective_prompt_id", "source", "production_prompt_id"}
    assert r.json()["source"] == "production"
    assert c.get("/api/prompts/P6").status_code == 403          # the {prompt_id} route stays admin-only
    assert c.get("/api/prompts").status_code == 403
    as_user(OTHER_BRAND)
    assert c.get("/api/prompts/effective").status_code == 403   # another brand's open session


# --- pipeline access (were bugs, fixed) ------------------------------------------------------------------------------------------------------

def test_other_brand_cannot_start_pipeline_on_foreign_session(brand_session, as_user):  # noqa: F811
    c = TestClient(app)
    as_user(ADMIN)                                      # the faked claude_code path, as in test_brand_run_uses_admin_model
    assert c.put("/api/llm", json={"provider": "claude_code", "model": "claude-admin-pick"}).status_code == 200
    as_user(OTHER_BRAND)
    r = c.post("/api/pipeline/start", json={})
    try:
        assert r.status_code == 403, r.text
    finally:
        _wait()


def test_other_brand_cannot_plan_on_foreign_session(brand_session, as_user):  # noqa: F811
    c = TestClient(app)
    as_user(OTHER_BRAND)
    assert c.get("/api/pipeline/plan").status_code == 403


def test_owner_brand_can_still_plan_on_own_session(brand_session, as_user):  # noqa: F811
    c = TestClient(app)
    as_user(BRAND)
    assert c.get("/api/pipeline/plan").status_code == 200


def test_plan_and_start_require_login_so_prompt_rule_cannot_be_bypassed(brand_session):  # noqa: F811
    """Without a token the admin-only prompt rule used to be skipped (user is None)."""
    for dep in (auth.get_current_user, auth.get_current_user_optional, auth.require_admin):
        app.dependency_overrides.pop(dep, None)
    c = TestClient(app)
    assert c.get("/api/pipeline/plan?prompt_id=P6").status_code == 401
    assert c.get("/api/pipeline/plan").status_code == 401
    assert c.post("/api/pipeline/start", json={"prompt_id": "P6"}).status_code == 401
    assert c.post("/api/pipeline/start", json={}).status_code == 401
    assert not jobs.running()
