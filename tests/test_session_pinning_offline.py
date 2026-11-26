"""BUG-001: a pipeline/iteration job is pinned to the session it was started in, so a user can open any
session while it runs without redirecting the job's writes. Mutating routes stay locked. No model, key or network."""

import json
import shutil
import threading
import time

import pytest
from fastapi.testclient import TestClient

from app import auth, config, dataset, jobs, llm, pipeline, scoring
from app.main import app
from tests.test_claude_code import SRC, VIDEOS, uploads  # noqa: F401

REPLY = "VERDICT: SCALE\nSCORE: 70\nCONFIDENCE: MEDIUM\nREASONS:\n1. a 1%\n2. b 2%\n3. c 3%\n"
OTHER = "20260101-000000-000001"


def _files(folder):
    return sorted(str(p.relative_to(folder)) for p in folder.rglob("*") if p.is_file())


@pytest.fixture
def two_sessions(uploads, monkeypatch):                                # noqa: F811
    """Session A (SRC, v1..v3) and session B (OTHER, different videos w1, w2); the model's first answer blocks
    until the test releases it, so the test can switch sessions while the job is mid-run."""
    b = config.UPLOADS / OTHER
    (b / "runs").mkdir(parents=True)
    for n in ("campaigns.csv", "creators.csv", "ground_truth.csv"):
        shutil.copy(config.UPLOADS / SRC / n, b / n)
    (b / "videos.csv").write_text("video_id,creator_id,campaign_id,hours_since_post,reach,views,total_interactions,"
                                  "saved,shares\nw1,c1,1,200,50000,60000,3000,500,200\nw2,c1,1,200,50000,60000,3000,500,200\n")
    (b / "session.json").write_text(json.dumps({"id": OTHER, "name": "XTB · 2", "form": {}}))
    entered, release = threading.Event(), threading.Event()

    def complete(prompt, **kw):
        entered.set()
        assert release.wait(10), "test never released the job"
        return {"text": REPLY}
    monkeypatch.setattr(pipeline.vision, "analyse", lambda vid, row, pre: {"frames": [], "hook_strength": "medium"})
    monkeypatch.setattr(scoring.llm, "complete", complete)
    monkeypatch.setattr(llm, "usage", lambda r: {"provider": "anthropic", "model": config.MODEL})
    dataset._activate(SRC)
    yield {"a": config.UPLOADS / SRC, "b": b, "entered": entered, "release": release}
    release.set()
    _wait()


def _wait():
    for _ in range(500):
        if not jobs.running():
            return
        time.sleep(0.02)
    raise AssertionError("job did not finish")


def test_job_writes_stay_in_pinned_session(two_sessions):
    s, c = two_sessions, TestClient(app)
    b_before = _files(s["b"])
    r = c.post("/api/pipeline/start", json={})
    assert r.status_code == 200 and r.json()["session_id"] == SRC
    assert s["entered"].wait(10)
    assert c.get("/api/pipeline/status").json()["session_id"] == SRC

    assert c.post(f"/api/sessions/{OTHER}/open").status_code == 200        # switch mid-run
    vids = c.get("/api/videos").json()                                      # the user now views B, mid-run
    assert config.DATASET_ID == OTHER and {v["video_id"] for v in vids} == {"w1", "w2"}
    s["release"].set()
    _wait()

    st = c.get("/api/pipeline/status").json()
    assert st["session_id"] == SRC and st["done"] == len(VIDEOS)
    assert all(v["state"] == "done" and v["verdict"] for v in st["videos"].values()), st["videos"]
    a_runs = _files(s["a"] / "runs")
    for v in VIDEOS:                                                        # score caches landed in A
        assert any(f.startswith(f"{v}/llm/") and f.endswith("score_p6.json") for f in a_runs), a_runs
    run = json.loads((s["a"] / "session.json").read_text())["run"]
    assert run["status"] == "done" and run["scored"] == len(VIDEOS)        # run record finished in A
    assert _files(s["b"]) == b_before                                       # B untouched
    assert "run" not in json.loads((s["b"] / "session.json").read_text())
    assert config.DATASET_ID == OTHER                                       # the job did not move the open session


def test_iteration_freeze_stays_in_pinned_session(two_sessions):
    s, c = two_sessions, TestClient(app)
    r = c.post("/api/iterations", json={"prompt_id": "P6"})
    assert r.status_code == 200 and r.json()["session_id"] == SRC
    assert s["entered"].wait(10)
    assert c.post(f"/api/sessions/{OTHER}/open").status_code == 200
    s["release"].set()
    _wait()
    rec = json.loads((s["a"] / "runs" / "iterations" / "0001.json").read_text())
    assert rec["status"] == "done" and set(rec["videos"]) == set(VIDEOS)
    assert all(x["final"] and x["p5_final"] for x in rec["videos"].values()), rec["videos"]
    assert not (s["b"] / "runs" / "iterations").exists()


def test_open_while_running_200(uploads, monkeypatch):                 # noqa: F811
    monkeypatch.setattr(jobs, "running", lambda: True)
    c = TestClient(app)
    r = c.post(f"/api/sessions/{SRC}/open")
    assert r.status_code == 200, r.text
    assert config.DATASET_ID == SRC
    assert c.post("/api/sessions/does-not-exist/open").status_code == 404


def test_open_while_running_still_checks_owner(uploads, monkeypatch):  # noqa: F811
    p = config.UPLOADS / SRC / "session.json"
    p.write_text(json.dumps(json.loads(p.read_text()) | {"owner_id": "user_adidas"}))
    monkeypatch.setattr(jobs, "running", lambda: True)
    nike = auth.User(id="user_nike", email="brand@nike.la", name="Nike", role=auth.Role.BRAND, brand_name="Nike")
    monkeypatch.setitem(app.dependency_overrides, auth.get_current_user, lambda: nike)
    assert TestClient(app).post(f"/api/sessions/{SRC}/open").status_code == 403


def test_mutating_routes_409_while_running(uploads, monkeypatch):      # noqa: F811
    dataset._activate(SRC)
    monkeypatch.setattr(jobs, "running", lambda: True)
    c = TestClient(app)
    for method, url, kw in [
        ("post", "/api/dataset", {"json": {"tables": {}}}),
        ("post", "/api/dataset/reset", {}),
        ("post", f"/api/sessions/{SRC}/copy", {"json": {}}),
        ("delete", f"/api/sessions/{SRC}", {}),
        ("put", "/api/prompts/active", {"json": {"id": "P6"}}),
        ("put", "/api/llm", {"json": {"provider": "anthropic"}}),
        ("post", "/api/pipeline/start", {"json": {}}),
    ]:
        r = getattr(c, method)(url, **kw)
        assert r.status_code == 409, (method, url, r.status_code, r.text)
    assert (config.UPLOADS / SRC).is_dir()
