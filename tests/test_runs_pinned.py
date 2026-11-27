"""Offline tests for session-pinned runs (runs.run_for_session, FEAT-018 / TASK-8-02): a run for session X never changes
the open session, a completed run branches into a child without dataset._activate, the record carries mode and
started_by, vision is reused only for the same provider + model, cancel stops between videos, and orphaned "running"
records become "partial" at startup. No model, key or network."""

import json

import pytest
from fastapi.testclient import TestClient

from app import collection, config, dataset, jobs, runs
from app.main import app
from tests.test_claude_code import SRC, VIDEOS, uploads  # noqa: F401
from tests.test_runs import _sj, _v2, _wait, env  # noqa: F401

ADMIN = {"user_id": "user_admin", "role": "admin"}


def _llm():
    return config.llm_choice()


def _other_session():
    """A second saved session (a plain copy of SRC) that becomes the open one."""
    other = dataset.copy_session(SRC)["id"]
    dataset._activate(other)
    return other


@pytest.fixture
def no_activate(monkeypatch):
    calls = []
    real = dataset._activate
    monkeypatch.setattr(dataset, "_activate", lambda sid: (calls.append(sid), real(sid)))
    return calls


def test_pinned_start_keeps_open_session(env, no_activate):         # noqa: F811
    other = _other_session()
    no_activate.clear()
    llm = _llm()
    out = runs.run_for_session(SRC, "P6", llm["provider"], llm["model"], started_by=ADMIN)
    assert out["session_id"] == SRC and out["created_child"] is False
    assert config.DATASET_ID == other and no_activate == []            # the open session did not move
    run = _sj(SRC)["run"]
    assert (run["n"], run["prompt_id"], run["status"], run["scored"], run["videos"]) == (1, "P6", "done", 3, 3)
    assert out["run"] == run and "run" not in _sj(other)               # nothing written to the open session
    assert all((config.UPLOADS / SRC / "runs" / v / "llm").is_dir() for v in VIDEOS)
    assert not any((config.UPLOADS / other / "runs" / v / "llm").exists() for v in VIDEOS)


def test_pinned_resume_of_an_unfinished_run_stays_in_place(env):    # noqa: F811
    llm = _llm()
    env["fail"] = True
    first = runs.run_for_session(SRC, "P6", llm["provider"], llm["model"])
    assert first["run"]["status"] == "partial" and (first["run"]["scored"], first["run"]["errors"]) == (2, 1)
    env["fail"] = False
    out = runs.run_for_session(SRC, "P6", llm["provider"], llm["model"])
    assert out["session_id"] == SRC and out["created_child"] is False and out["run"]["status"] == "done"
    assert "collection" not in _sj(SRC)


def test_pinned_completed_run_creates_child_without_activate(env, no_activate):   # noqa: F811
    other = _other_session()
    llm = _llm()
    runs.run_for_session(SRC, "P6", llm["provider"], llm["model"])
    pid = _v2()
    no_activate.clear()
    out = runs.run_for_session(SRC, pid, llm["provider"], llm["model"], started_by=ADMIN)
    child = out["session_id"]
    assert out["created_child"] is True and child not in (SRC, other)
    assert no_activate == [] and config.DATASET_ID == other            # never opened, open session unchanged
    cs, ps = _sj(child), _sj(SRC)
    assert ps["collection"]["index"] == 1 and cs["collection"]["index"] == 2 and cs["collection"]["id"] == ps["collection"]["id"]
    assert collection._read(ps["collection"]["id"])["children"] == [child]
    assert cs["run"]["prompt_id"] == pid and cs["run"]["n"] == 2 and cs["run"]["status"] == "done"
    assert ps["run"]["prompt_id"] == "P6" and ps["run"]["n"] == 1      # the source keeps its own run
    assert cs["ground_truth"]["locked_at"] == ps["ground_truth"]["locked_at"]


def test_run_record_has_mode_and_started_by(env):                    # noqa: F811
    llm = _llm()
    rec = runs.run_for_session(SRC, "P6", llm["provider"], llm["model"], started_by=ADMIN)["run"]
    for k in ("prompt_id", "prompt_sha256", "provider", "model", "mode", "started_by", "started_by_role"):
        assert rec.get(k) is not None, k
    assert (rec["mode"], rec["started_by"], rec["started_by_role"]) == ("full", "user_admin", "admin")
    assert _sj(SRC)["run"] == rec
    with pytest.raises(ValueError):
        runs.run_for_session(SRC, "P6", llm["provider"], llm["model"], mode="score_only")
    with pytest.raises(ValueError):
        runs.run_for_session(SRC, "P5", llm["provider"], llm["model"])
    with pytest.raises(KeyError):
        runs.run_for_session(SRC, "P6.999", llm["provider"], llm["model"])


def test_start_pipeline_record_also_has_mode(env):                   # noqa: F811
    TestClient(app).post("/api/pipeline/start", json={}); _wait()
    assert _sj(SRC)["run"]["mode"] == "full"


def test_vision_reused_only_same_provider_model(env):                # noqa: F811
    llm = _llm()
    runs.run_for_session(SRC, "P6", llm["provider"], llm["model"])
    assert env["vision"] == 3
    same = runs.run_for_session(SRC, _v2(), llm["provider"], llm["model"])
    assert same["created_child"] and same["run"]["vision_reused"] is True and env["vision"] == 3   # features copied
    other = runs.run_for_session(SRC, "P6", "ollama", "qwen2.5vl:7b")
    assert other["created_child"] and other["run"]["vision_reused"] is False and env["vision"] == 6
    assert other["run"]["provider"] == "ollama" and _sj(other["session_id"])["llm"] == {"provider": "ollama", "model": "qwen2.5vl:7b"}
    assert _sj(SRC).get("llm") in (None, {"provider": llm["provider"], "model": llm["model"]})       # the source's model untouched
    repeat = runs.run_for_session(SRC, "P6", llm["provider"], llm["model"])
    assert repeat["run"]["repeat_of"] == [1] and repeat["run"]["n"] == 4


def test_cancel_stops_between_videos_and_resumes(env):               # noqa: F811
    llm = _llm()
    assert runs.run_for_session(SRC, "P6", llm["provider"], llm["model"], cancel=lambda: True) is None
    assert "run" not in _sj(SRC)                                       # cancelled before anything: nothing written
    seen = []
    out = runs.run_for_session(SRC, "P6", llm["provider"], llm["model"], cancel=lambda: len(seen) >= 1,
                               progress=lambda vid, f: f.get("state") == "done" and seen.append(vid))
    assert out["run"]["status"] == "partial" and out["run"]["cancelled"] is True and out["run"]["scored"] == 1
    assert env["score"] == 1
    again = runs.run_for_session(SRC, "P6", llm["provider"], llm["model"])
    assert again["session_id"] == SRC and again["run"]["status"] == "done" and "cancelled" not in again["run"]


def test_failed_child_creation_leaves_no_child_and_no_parent(env, monkeypatch):   # noqa: F811
    llm = _llm()
    runs.run_for_session(SRC, "P6", llm["provider"], llm["model"])
    pid = _v2()
    before = sorted(p.name for p in config.UPLOADS.iterdir() if p.name[0].isdigit())
    monkeypatch.setattr(runs, "_set_session_llm", lambda sid, llm: (_ for _ in ()).throw(OSError("disk full")))
    with pytest.raises(OSError):
        runs.run_for_session(SRC, pid, llm["provider"], llm["model"])
    assert sorted(p.name for p in config.UPLOADS.iterdir() if p.name[0].isdigit()) == before
    assert "collection" not in _sj(SRC) and not list(collection.root().glob("col-*"))   # no child, no auto parent


def test_orphaned_running_run_marked_partial_on_startup(env):        # noqa: F811
    s = _sj(SRC)
    s["run"] = {"n": 1, "prompt_id": "P6", "provider": _llm()["provider"], "model": _llm()["model"],
                "status": "running", "scored": 1, "videos": 3, "errors": 0}
    (config.UPLOADS / SRC / "session.json").write_text(json.dumps(s))
    done = dataset.copy_session(SRC)["id"]
    d = _sj(done); d["run"] = dict(s["run"], status="done"); (config.UPLOADS / done / "session.json").write_text(json.dumps(d))
    with TestClient(app):                                              # runs the lifespan startup
        pass
    run = _sj(SRC)["run"]
    assert run["status"] == "partial" and run["interrupted_at"] and run["scored"] == 1
    assert _sj(done)["run"]["status"] == "done"                        # only "running" records change
    assert runs.plan()["action"] == "resume"                           # Start pipeline resumes it in place


def test_startup_skips_the_session_of_a_live_job(env, monkeypatch):  # noqa: F811
    s = _sj(SRC)
    s["run"] = {"n": 1, "prompt_id": "P6", "status": "running"}
    (config.UPLOADS / SRC / "session.json").write_text(json.dumps(s))
    monkeypatch.setattr(jobs, "snapshot", lambda: {"running": True, "session_id": SRC})
    assert runs.recover_orphans() == [] and _sj(SRC)["run"]["status"] == "running"
