"""Offline tests for admin bulk runs (FEAT-018): the bulk job runner in app/jobs.py (TASK-8-04) and the
/api/bulk endpoints (TASK-8-05).

Everything runs in a temp uploads/ folder. The real llm.complete() runs against a fake Anthropic client (the
tests/test_integration_offline.py pattern); vision.analyse is a counter; Whisper / ffmpeg / download fail the test.
No key, network or real model call.
"""

import hashlib
import json
import re
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from app import auth, config, fetch, ingest, jobs, llm, media, pipeline, prompts, runs, vision
from app.auth import Role, User
from app import prompt_versions as pv
from app import score_only as so
from app.main import _lifespan, app

ROOT = Path(__file__).resolve().parent.parent
S1 = "20260404-000000-000001"
S2 = "20260404-000000-000002"
OPEN = "20260404-111111-111111"          # the admin's open session: must stay open
VIDEOS = ("v1", "v2", "v3")
CHOICE = {"provider": "anthropic", "model": "claude-opus-5-5"}        # has cached features in S1 / S2
OTHER = {"provider": "anthropic", "model": "claude-sonnet-5-5"}       # no cached features anywhere
REPLY = "VERDICT: SCALE\nSCORE: 72\nSCORE_RANGE: 65-80\nCONFIDENCE: MEDIUM\nREASONS:\n1. a\n2. b\n3. c\n"


def _csv(path, header, rows):
    pd.DataFrame(rows, columns=header).to_csv(path, index=False)


def _digest(folder):
    return {str(p.relative_to(folder)): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(folder.rglob("*")) if p.is_file()}


def _text(req):
    m = req["messages"][0]["content"]
    return m if isinstance(m, str) else m[0]["text"]


class FakeMessages:
    """Records (session, video, model) per call. fail: (session, video) -> exception; hook(session, video) runs first
    (e.g. a cancel); gate: an Event the first call waits on (keeps a job running)."""

    def __init__(self):
        self.calls, self.fail, self.hook, self.gate, self.entered = [], {}, None, None, threading.Event()

    def create(self, **kwargs):
        vid = re.findall(r"Video ID: (\w+)", _text(kwargs))[-1]           # the prompt's own examples come first
        sid = config.DATASET_ID                                           # the pinned session that scores
        self.calls.append({"session": sid, "video": vid, "model": kwargs["model"], "kwargs": kwargs})
        self.entered.set()
        if self.gate is not None:
            self.gate.wait(10)
        if self.hook:
            self.hook(sid, vid)
        if (sid, vid) in self.fail:
            raise self.fail[(sid, vid)]
        return SimpleNamespace(content=[SimpleNamespace(type="text", text=REPLY)],
                               usage=SimpleNamespace(input_tokens=100, output_tokens=40), stop_reason="end_turn")

    def pairs(self):
        return [(c["session"], c["video"]) for c in self.calls]


class FakeModels:
    """The free Models API llm.check_key uses (FEAT-019). calls: (kind, model); dead: an exception to raise."""

    def __init__(self):
        self.calls, self.dead = [], None

    def _hit(self, kind, model=None):
        self.calls.append((kind, model))
        if self.dead is not None:
            raise self.dead

    def list(self, **kwargs):
        self._hit("list")
        return iter([SimpleNamespace(id="claude-opus-5-5")])

    def retrieve(self, model):
        self._hit("retrieve", model)
        return SimpleNamespace(id=model)


def _session(up, sid, name, features=True, run=None):
    s = up / sid
    (s / "runs").mkdir(parents=True)
    meta = {"id": sid, "name": name, "form": {}, "ground_truth": {"locked_at": "2026-10-18T00:31:37+00:00"}}
    if run:
        meta["run"] = run
    (s / "session.json").write_text(json.dumps(meta))
    _csv(s / "campaigns.csv", ["campaign_id", "brand"], [["1", "XTB"]])
    _csv(s / "creators.csv", ["creator_id", "handle"], [["c1", "@a"]])
    _csv(s / "videos.csv", ["video_id", "creator_id", "campaign_id", "hours_since_post", "reach", "views",
                            "total_interactions", "saved", "shares"],
         [["v1", "c1", "1", 200, 50000, 60000, 3000, 500, 200],
          ["v2", "c1", "1", 10, 50000, 60000, 3000, 500, 200],              # < 48 h: rule guard
          ["v3", "c1", "1", 200, None, 60000, 3000, 500, 200]])             # reach blank: missing core metric
    _csv(s / "ground_truth.csv", ["video_id", "expected_verdict", "performed_well_after_scaling", "cac"],
         [["v1", "SCALE", "yes", 10], ["v2", "DEFER_TO_HUMAN", "no", 10], ["v3", "DEFER_TO_HUMAN", "no", 10]])
    for v in VIDEOS:
        d = s / "runs" / v
        d.mkdir()
        (d / "preprocess.json").write_text(json.dumps({"video_id": v, "frames": [], "duration_s": 9,
                                                       "transcript": [{"start_s": 0, "end_s": 3, "text": "hola"}]}))
        if features:
            f = d / "llm" / pipeline.llm_slug(CHOICE)
            f.mkdir(parents=True)
            (f / "features.json").write_text(json.dumps({"hook_strength": "strong", "frames": []}))
    return s


@pytest.fixture
def env(tmp_path, monkeypatch):
    for k in ("UPLOADS", "DATASET_ID", "DATA", "MEDIA", "RUNS", "DECISIONS_LOG"):
        monkeypatch.setattr(config, k, getattr(config, k))
    up = tmp_path / "uploads"
    monkeypatch.setattr(config, "UPLOADS", up)
    for sid, name in ((S1, "XTB · 1"), (S2, "XTB · 2"), (OPEN, "open")):
        _session(up, sid, name)
    config.activate(OPEN)
    ingest.load_inputs.cache_clear()
    jobs.reset()
    jobs._ctl.update(job=None, cancel=False, stop_error=None, thread=None)
    calls = {"vision": [], "forbidden": 0}

    def analyse(vid, row, pre):
        calls["vision"].append((config.DATASET_ID, vid, config.llm_choice()["model"]))
        return {"frames": [], "hook_strength": "medium"}

    def boom(*a, **k):
        calls["forbidden"] += 1
        raise AssertionError("bulk runs must not call Whisper / ffmpeg / download here")
    monkeypatch.setattr(vision, "analyse", analyse)
    for mod, name in ((media, "preprocess"), (media, "transcribe"), (media, "_ffmpeg"), (media, "extract_keyframes"),
                      (fetch, "download")):
        monkeypatch.setattr(mod, name, boom)
    monkeypatch.setattr(pipeline, "fetch_clip", lambda vid: False)
    monkeypatch.setattr(pipeline, "card", lambda vid, prompt_id=None: {"video_id": vid})
    monkeypatch.setattr(llm, "unavailable_reason", lambda p: None if p in ("anthropic", "claude_code", "ollama") else "X_KEY is not set")
    msgs, models = FakeMessages(), FakeModels()
    monkeypatch.setattr(llm, "client", lambda: SimpleNamespace(messages=msgs, models=models))
    monkeypatch.setattr(llm, "WORKSPACE_ID", None)
    yield SimpleNamespace(up=up, msgs=msgs, calls=calls, models=models)
    if msgs.gate is not None:
        msgs.gate.set()
    jobs.wait_bulk(10)
    config.activate(None)
    ingest.load_inputs.cache_clear()


def _sj(sid):
    return json.loads((config.UPLOADS / sid / "session.json").read_text())


def _wait_idle():
    for _ in range(500):
        if not jobs.running():
            return
        time.sleep(0.02)
    raise AssertionError("job did not finish")


def _start(sids=(S1, S2), mode="score_only", choice=CHOICE, prompt="P6", **kw):
    return jobs.start_bulk(list(sids), prompt, choice["provider"], choice["model"], mode, background=False, **kw)


# ---------------------------------------------------------------- TASK-8-04: the runner

def test_concurrent_start_409(env):
    env.msgs.gate = threading.Event()
    job = jobs.start_bulk([S1, S2], "P6", *CHOICE.values(), "score_only", background=True)
    assert job and env.msgs.entered.wait(5)
    assert jobs.running() and jobs.snapshot()["kind"] == "bulk"
    c = TestClient(app)
    assert c.post("/api/pipeline/start", json={}).status_code == 409             # Start pipeline refused
    assert c.post("/api/iterations", json={"prompt_id": "P6"}).status_code == 409  # iteration refused
    assert _start() is False                                                        # a second bulk job refused
    st = c.get("/api/pipeline/status").json()
    b = st["bulk"]
    assert st["running"] and st["kind"] == "bulk" and b["job_id"] == job["job_id"] and b["mode"] == "score_only"
    assert (b["runs_total"], b["runs_done"], b["current_session"]) == (2, 0, S1)
    assert b["sessions"][S1]["status"] == "running" and b["sessions"][S2]["status"] == "pending"
    env.msgs.gate.set()
    assert jobs.wait_bulk(10)
    st = c.get("/api/pipeline/status").json()
    assert not st["running"] and st["bulk"]["status"] == "done" and st["bulk"]["runs_done"] == 2
    # and the other way round: a running pipeline job refuses a bulk start
    env.msgs.gate, env.msgs.entered = threading.Event(), threading.Event()
    assert jobs.start(["v1"], prompt_id="P6")
    assert env.msgs.entered.wait(5) and jobs.snapshot()["kind"] == "pipeline"
    assert _start() is False
    env.msgs.gate.set()
    _wait_idle()


def test_cancel_between_videos(env):
    env.msgs.hook = lambda sid, vid: jobs.cancel_bulk() if (sid, vid) == (S1, "v1") else None
    job = _start()
    assert env.msgs.pairs() == [(S1, "v1")]                                         # the call in progress finished
    j = jobs.read_job(job["job_id"])
    assert j["status"] == "partial" and j["cancelled"] is True and not jobs.running()
    assert j["sessions"][S1]["status"] == "partial" and j["sessions"][S1]["done_videos"] == ["v1"]
    assert j["sessions"][S2]["status"] == "pending"
    assert so.done_videos(job["job_id"], S1) == {"v1"} and not so.answers_path(job["job_id"], S2).exists()
    # full mode: the run record ends partial + cancelled, and the cancel lands between videos too
    env.msgs.calls.clear()
    env.msgs.hook = lambda sid, vid: jobs.cancel_bulk() if vid == "v2" else None
    job = _start([S1], mode="full")
    assert env.msgs.pairs() == [(S1, "v1"), (S1, "v2")]
    run = _sj(S1)["run"]
    assert run["status"] == "partial" and run["cancelled"] is True and run["scored"] == 2 and run["job_id"] == job["job_id"]
    assert jobs.read_job(job["job_id"])["sessions"][S1]["status"] == "partial"


def test_provider_error_partial_then_resume_only_missing(env):
    env.msgs.fail[(S1, "v2")] = llm.ProviderUnavailable("no key")
    job = _start()
    jid = job["job_id"]
    assert env.msgs.pairs() == [(S1, "v1"), (S1, "v2")]                             # the job stopped at the error
    j = jobs.read_job(jid)
    assert (j["status"], j["stop_error"], j["cancelled"]) == ("partial", "ProviderUnavailable", False)
    assert j["sessions"][S1]["status"] == "partial" and j["sessions"][S2]["status"] == "pending"
    env.msgs.fail.clear()
    env.msgs.calls.clear()
    j = jobs.resume_bulk(jid, background=False)
    assert sorted(env.msgs.pairs()) == sorted([(S1, "v2"), (S1, "v3"), (S2, "v1"), (S2, "v2"), (S2, "v3")])
    j = jobs.read_job(jid)
    assert j["status"] == "done" and j["stop_error"] is None and len(j["passes"]) == 2
    assert all(e["status"] == "done" and e["done"] == 3 for e in j["sessions"].values())
    with pytest.raises(jobs.BulkConflict, match="complete"):
        jobs.resume_bulk(jid, background=False)
    # full mode on another model: a RateLimited stops it; the resume redoes only the missing videos in place
    env.msgs.calls.clear()
    env.msgs.fail[(S1, "v2")] = llm.RateLimited("usage limit")
    job = _start([S1, S2], mode="full", choice=OTHER)
    assert env.calls["vision"] == [(S1, "v1", OTHER["model"]), (S1, "v2", OTHER["model"])]
    j = jobs.read_job(job["job_id"])
    assert j["status"] == "partial" and j["stop_error"] == "RateLimited" and j["sessions"][S2]["status"] == "pending"
    assert _sj(S1)["run"]["status"] == "partial"
    env.msgs.fail.clear()
    env.msgs.calls.clear()
    env.calls["vision"].clear()
    jobs.resume_bulk(job["job_id"], background=False)
    assert env.msgs.pairs() == [(S1, "v2"), (S1, "v3"), (S2, "v1"), (S2, "v2"), (S2, "v3")]
    assert [(s, v) for s, v, _ in env.calls["vision"]] == [(S1, "v3"), (S2, "v1"), (S2, "v2"), (S2, "v3")]
    j = jobs.read_job(job["job_id"])
    assert j["status"] == "done" and j["sessions"][S1]["target_session"] == S1 and j["sessions"][S1]["created_child"] is False
    assert _sj(S1)["run"]["status"] == "done" and _sj(S1)["run"]["n"] == 1


def test_orphaned_running_job_marked_partial_on_startup(env):
    import asyncio
    jid = "bulk-20260404-000000-000000"
    orphan = {"job_id": jid, "kind": "bulk", "status": "running", "current_session": S1,
              "settings": {"session_ids": [S1, S2], "prompt_id": "P6", "prompt_sha256": pv.get("P6")["sha256"],
                           "provider": CHOICE["provider"], "model": CHOICE["model"], "mode": "score_only"},
              "sessions": {S1: {"status": "running", "videos": 3, "done": 1, "errors": 0, "done_videos": ["v1"]},
                           S2: {"status": "pending", "videos": 3, "done": 0, "errors": 0, "done_videos": []}}}
    p = env.up / "_bulk" / jid / "job.json"
    p.parent.mkdir(parents=True)
    p.write_text(json.dumps(orphan))
    done = {"job_id": "bulk-20260404-000000-000009", "status": "done", "settings": orphan["settings"], "sessions": {}}
    (env.up / "_bulk" / done["job_id"]).mkdir()
    (env.up / "_bulk" / done["job_id"] / "job.json").write_text(json.dumps(done))

    async def boot():
        async with _lifespan(app):
            pass
    asyncio.run(boot())
    j = jobs.read_job(jid)
    assert j["status"] == "partial" and j["interrupted_at"] and j["sessions"][S1]["status"] == "partial"
    assert jobs.read_job(done["job_id"])["status"] == "done"                     # finished jobs untouched
    jobs.resume_bulk(jid, background=False)                                       # resumable: only the rest is scored
    assert jobs.read_job(jid)["status"] == "done"
    assert (S1, "v1") in env.msgs.pairs()                                         # no answer was on disk for v1
    assert len(env.msgs.calls) == 6


def test_open_session_unchanged_after_bulk(env):
    before_open = _digest(env.up / OPEN)
    _start(mode="score_only")
    _start(mode="full", choice=OTHER)
    assert config.current_paths()["DATASET_ID"] == OPEN and config._session_value("id") == OPEN
    assert _digest(env.up / OPEN) == before_open
    assert _sj(S1)["run"]["model"] == OTHER["model"] and _sj(S2)["run"]["model"] == OTHER["model"]


# ---------------------------------------------------------------- TASK-8-05: the API

@pytest.fixture
def real_auth():
    """Strict auth for this test: drop the conftest auto-admin override (restored afterwards). Real Bearer tokens
    against the conftest temp users file, never data/users.json."""
    saved = dict(app.dependency_overrides)
    for d in (auth.get_current_user, auth.get_current_user_optional, auth.require_admin):
        app.dependency_overrides.pop(d, None)
    yield
    app.dependency_overrides.clear()
    app.dependency_overrides.update(saved)


def _client(user=None):
    if user is None:
        return TestClient(app)
    return TestClient(app, headers={"Authorization": f"Bearer {auth.create_access_token(user)}"})


def _tree(folder):
    """Every path (files and folders) under folder with the file hashes: 'writes nothing' means this is unchanged."""
    return {str(p.relative_to(folder)): (hashlib.sha256(p.read_bytes()).hexdigest() if p.is_file() else "dir")
            for p in sorted(folder.rglob("*"))}


def _body(**kw):
    return {"session_ids": [S1, S2], "prompt_id": "P6", "provider": "claude_code", "model": "claude-opus-5-5",
            "mode": "full"} | kw


def _plan_q(**kw):
    b = _body(**kw)
    return {"session_ids": b["session_ids"], "prompt_id": b["prompt_id"], "provider": b["provider"],
            "model": b["model"], "mode": b["mode"]}


ADMIN = User(id="user_admin", email="admin@partgram.ai", name="Admin", role=Role.ADMIN)
BRAND = User(id="user_nike", email="brand@nike.la", name="Nike", role=Role.BRAND, brand_name="Nike")
TESTER = User(id="user_tester_x", email="tester@partgram.ai", name="Tess", role=Role.TESTER)


def test_bulk_non_admin_403_and_writes_nothing(env, real_auth):
    pv.listing()                                                                    # the prompt library exists already
    before = _tree(env.up)
    for user in (BRAND, TESTER):
        c = _client(user)
        assert c.get("/api/bulk/plan", params=_plan_q()).status_code == 403
        assert c.post("/api/bulk", json=_body(confirm=True)).status_code == 403
        assert c.post("/api/bulk/cancel").status_code == 403
        assert c.get("/api/bulk").status_code == 403
        assert c.get("/api/bulk/bulk-x").status_code == 403
        assert c.post("/api/bulk/bulk-x/resume", json={}).status_code == 403
    assert _tree(env.up) == before and not (env.up / "_bulk").exists()
    assert env.msgs.calls == [] and env.calls["vision"] == [] and not jobs.running()
    r = _client(ADMIN).get("/api/bulk/plan", params=_plan_q())                      # admin is let through
    assert r.status_code == 200, r.text


def test_bulk_unauthenticated_401(env, real_auth):
    pv.listing()
    before = _tree(env.up)
    c = _client(None)
    assert c.get("/api/bulk/plan", params=_plan_q()).status_code == 401
    assert c.post("/api/bulk", json=_body(confirm=True)).status_code == 401
    assert c.post("/api/bulk/cancel").status_code == 401
    assert c.get("/api/bulk").status_code == 401
    assert c.get("/api/bulk/bulk-x").status_code == 401
    assert c.post("/api/bulk/bulk-x/resume", json={}).status_code == 401
    assert _tree(env.up) == before and env.msgs.calls == []


def test_bulk_validation_422(env):
    c = TestClient(app)
    pv.listing()
    before = _tree(env.up)
    bad = [_body(prompt_id="P6.99"), _body(prompt_id="P5"), _body(prompt_id="../x"), _body(session_ids=[S1, "nope"]),
           _body(session_ids=["../etc"]), _body(session_ids=[]), _body(mode="fast"), _body(mode="auto"),
           _body(provider="openai", model="gpt-x"), _body(provider="nope")]
    for b in bad:
        r = c.post("/api/bulk", json=b | {"confirm": True})
        assert r.status_code == 422, (b, r.text)
        r = c.get("/api/bulk/plan", params={k: v for k, v in b.items()})
        assert r.status_code == 422, (b, r.text)
    assert "not configured" in c.post("/api/bulk", json=_body(provider="openai", model="m", confirm=True)).json()["detail"]
    assert c.post("/api/bulk", json={"session_ids": [S1]}).status_code == 422          # prompt / provider missing
    assert _tree(env.up) == before and env.msgs.calls == [] and not jobs.running()


def test_paid_provider_requires_confirm(env):
    c = TestClient(app)
    pv.listing()
    before = _tree(env.up)
    r = c.post("/api/bulk", json=_body(provider="anthropic", mode="score_only"))
    assert r.status_code == 409
    d = r.json()["detail"]
    assert d["code"] == "confirm_required" and d["preview"]["paid"] is True
    assert d["preview"]["calls"] == {"vision": 0, "scoring": 6, "total": 6} and "paid API" in d["preview"]["confirm_text"]
    assert _tree(env.up) == before and env.msgs.calls == []
    r = c.post("/api/bulk", json=_body(provider="anthropic", mode="score_only", confirm=True))
    assert r.status_code == 200, r.text
    jobs.wait_bulk(10)
    assert jobs.read_job(r.json()["job_id"])["status"] == "done" and len(env.msgs.calls) == 6
    # claude_code and ollama: no confirm needed
    for provider in ("claude_code", "ollama"):
        p = c.get("/api/bulk/plan", params=_plan_q(provider=provider, model="m1")).json()
        assert p["paid"] is False and p["confirm_required"] is False and p["execution_mode"] == "local_machine"
    calls = []
    import app.llm as _llm
    orig = _llm._ADAPTERS["claude_code"]
    _llm._ADAPTERS["claude_code"] = lambda model, content, *a: (calls.append(model) or
                                                               {"text": REPLY, "input_tokens": 1, "output_tokens": 1,
                                                                "stop_reason": "end_turn"})
    try:
        r = c.post("/api/bulk", json=_body(session_ids=[S1], provider="claude_code", model="claude-opus-5-5"))
        assert r.status_code == 200, r.text
        jobs.wait_bulk(10)
    finally:
        _llm._ADAPTERS["claude_code"] = orig
    assert jobs.read_job(r.json()["job_id"])["status"] == "done" and calls == ["claude-opus-5-5"] * 3


def test_plan_writes_nothing_calls_no_model(env):
    c = TestClient(app)
    pv.listing()                                                                    # library init is not the plan's write
    # S2 has a completed run on another model: a full plan makes a child there, with vision re-run
    s = _sj(S2)
    s["run"] = {"n": 1, "prompt_id": "P6", "provider": OTHER["provider"], "model": OTHER["model"], "status": "done",
                "scored": 3, "videos": 3, "errors": 0}
    (env.up / S2 / "session.json").write_text(json.dumps(s))
    (env.up / S1 / "runs" / "v3" / "llm" / pipeline.llm_slug(CHOICE) / "features.json").unlink()
    before = _tree(env.up)
    full = c.get("/api/bulk/plan", params=_plan_q(provider="anthropic")).json()
    by = {x["session_id"]: x for x in full["sessions"]}
    assert by[S1]["action"] == "first" and (by[S1]["vision_calls"], by[S1]["scoring_calls"]) == (1, 3)
    assert by[S2]["action"] == "child" and by[S2]["vision_reused"] is False and by[S2]["vision_calls"] == 3
    assert by[S2]["disk_bytes"] > 0 and by[S1]["disk_bytes"] == 0 and full["disk_bytes"] == by[S2]["disk_bytes"]
    assert full["calls"] == {"vision": 4, "scoring": 6, "total": 10} and full["paid"] and full["can_start"]
    assert full["settings"]["prompt_sha256"] == pv.get("P6")["sha256"] and "10 model calls" in full["confirm_text"]
    so_plan = c.get("/api/bulk/plan", params=_plan_q(provider="anthropic", mode="score_only")).json()
    assert so_plan["calls"]["vision"] == 0 and so_plan["can_start"] is False
    assert so_plan["blocking"] == [{"code": "missing_features", "session_id": S1, "videos": ["v3"],
                                    "message": so_plan["blocking"][0]["message"]}]
    assert _tree(env.up) == before
    assert env.msgs.calls == [] and env.calls["vision"] == [] and env.calls["forbidden"] == 0
    # start refuses score_only with missing features before any call, listing session / video ids
    r = c.post("/api/bulk", json=_body(provider="anthropic", mode="score_only", confirm=True))
    assert r.status_code == 409 and r.json()["detail"]["missing"] == {S1: ["v3"]}
    assert _tree(env.up) == before and env.msgs.calls == []


def test_full_mode_vision_per_video_and_run_record_fields(env):
    c = TestClient(app)
    r = c.post("/api/bulk", json=_body(provider="anthropic", model=OTHER["model"], confirm=True))
    assert r.status_code == 200, r.text
    jobs.wait_bulk(10)
    jid = r.json()["job_id"]
    assert sorted((s, v) for s, v, _ in env.calls["vision"]) == [(s, v) for s in (S1, S2) for v in VIDEOS]
    assert {m for _, _, m in env.calls["vision"]} == {OTHER["model"]} and env.calls["forbidden"] == 0
    assert {c_["model"] for c_ in env.msgs.calls} == {OTHER["model"]} and len(env.msgs.calls) == 6
    for req in env.msgs.calls:
        assert not {"temperature", "top_p", "top_k"} & set(req["kwargs"])          # no sampling parameters
    sha = pv.get("P6")["sha256"]
    for sid in (S1, S2):
        run = _sj(sid)["run"]
        assert (run["prompt_id"], run["prompt_sha256"], run["provider"], run["model"], run["mode"]) == \
            ("P6", sha, "anthropic", OTHER["model"], "full")
        assert (run["started_by"], run["started_by_role"], run["job_id"], run["status"]) == ("user_admin", "admin", jid, "done")
        for v in VIDEOS:
            assert (env.up / sid / "runs" / v / "llm" / pipeline.llm_slug(OTHER) / "score_p6.json").is_file()
    j = c.get(f"/api/bulk/{jid}").json()
    assert j["status"] == "done" and j["running"] is False and j["started_by"] == {"user_id": "user_admin", "role": "admin"}
    assert j["settings"] == {"session_ids": [S1, S2], "prompt_id": "P6", "prompt_sha256": sha, "provider": "anthropic",
                             "model": OTHER["model"], "mode": "full"}
    assert j["sessions"][S1]["run"]["job_id"] == jid and j["sessions"][S1]["run_n"] == 1
    # rule guard in code: v2 (< 48 h) and v3 (reach blank) end DEFER_TO_HUMAN, model verdict kept
    with config.pinned(config.session_paths(S1)):
        for v in ("v2", "v3"):
            sc = json.loads((env.up / S1 / "runs" / v / "llm" / pipeline.llm_slug(OTHER) / "score_p6.json").read_text())
            assert sc["verdict"] == "DEFER_TO_HUMAN" and sc["model_verdict"] == "SCALE"
    assert c.get("/api/bulk").json()[0]["job_id"] == jid
    assert c.get("/api/bulk/bulk-nope").status_code == 404


def test_model_switch_never_reuses_other_model_cache(env):
    c = TestClient(app)
    c.post("/api/bulk", json=_body(session_ids=[S1], provider="anthropic", model=CHOICE["model"], confirm=True))
    jobs.wait_bulk(10)
    assert env.calls["vision"] == [] and len(env.msgs.calls) == 3                  # same model: cached features reused
    assert _sj(S1)["run"]["status"] == "done"
    env.msgs.calls.clear()
    r = c.post("/api/bulk", json=_body(session_ids=[S1], provider="anthropic", model=OTHER["model"], confirm=True))
    jobs.wait_bulk(10)
    jid = r.json()["job_id"]
    j = jobs.read_job(jid)
    child = j["sessions"][S1]["target_session"]
    assert child != S1 and j["sessions"][S1]["created_child"] is True and j["sessions"][S1]["run_n"] == 2
    assert [(s, v) for s, v, _ in env.calls["vision"]] == [(child, v) for v in VIDEOS]   # vision re-run on the new model
    assert {x["model"] for x in env.msgs.calls} == {OTHER["model"]} and len(env.msgs.calls) == 3
    crun = _sj(child)["run"]
    assert crun["vision_reused"] is False and crun["model"] == OTHER["model"] and crun["job_id"] == jid
    for v in VIDEOS:
        llm_dirs = sorted(p.name for p in (env.up / child / "runs" / v / "llm").iterdir())
        assert llm_dirs == [pipeline.llm_slug(OTHER)]                              # nothing of the other model copied
    assert _sj(S1)["run"]["model"] == CHOICE["model"]                              # the source keeps its own run
    assert config.current_paths()["DATASET_ID"] == OPEN


def test_p5_and_ground_truth_bytes_unchanged(env):
    c = TestClient(app)
    p5 = {f: (ROOT / "app" / f).read_bytes() for f in ("p5_template.txt", "flatten.py")}
    gt = {sid: (env.up / sid / "ground_truth.csv").read_bytes() for sid in (S1, S2)}
    locks = {sid: _sj(sid)["ground_truth"] for sid in (S1, S2)}
    c.post("/api/bulk", json=_body(provider="anthropic", mode="score_only", confirm=True)); jobs.wait_bulk(10)
    r = c.post("/api/bulk", json=_body(provider="anthropic", model=OTHER["model"], confirm=True)); jobs.wait_bulk(10)
    assert all(e["status"] == "done" for e in jobs.read_job(r.json()["job_id"])["sessions"].values())
    assert {f: (ROOT / "app" / f).read_bytes() for f in p5} == p5
    assert {sid: (env.up / sid / "ground_truth.csv").read_bytes() for sid in gt} == gt
    assert {sid: _sj(sid)["ground_truth"] for sid in locks} == locks
    assert not list(env.up.glob("*/runs/*/llm/*/score_p5.json"))                    # P5 is never scored in bulk
    config.activate(S1)                                                             # ground truth edits still refused
    rows = [{"video_id": "v1", "expected_verdict": "DO_NOT_SCALE"}]
    assert c.put("/api/ground-truth", json={"rows": rows}).status_code == 409
    config.activate(OPEN)


def test_prompt_delete_409_while_bulk_uses_it(env):
    c = TestClient(app)
    pid = pv.create("P6", prompts.P6.replace("--- End of examples ---", "TUNED\n--- End of examples ---"))["id"]
    env.msgs.gate = threading.Event()
    r = c.post("/api/bulk", json=_body(prompt_id=pid, provider="anthropic", mode="score_only", confirm=True))
    assert r.status_code == 200, r.text
    assert env.msgs.entered.wait(5)
    d = c.delete(f"/api/prompts/{pid}")
    assert d.status_code == 409 and r.json()["job_id"] in d.json()["detail"]
    assert any(v["id"] == pid for v in pv.listing()["versions"])
    env.msgs.gate.set()
    jobs.wait_bulk(10)
    assert c.delete(f"/api/prompts/{pid}").status_code == 200                      # free again once the job is over
    # a job.json left queued / running (no thread yet) also blocks the delete
    pid2 = pv.create("P6", prompts.P6 + "\nX")["id"]
    jid = "bulk-20260404-000000-000005"
    (env.up / "_bulk" / jid).mkdir(parents=True)
    (env.up / "_bulk" / jid / "job.json").write_text(json.dumps({"job_id": jid, "status": "queued",
                                                                 "settings": {"prompt_id": pid2}, "sessions": {}}))
    assert c.delete(f"/api/prompts/{pid2}").status_code == 409


def test_cancel_endpoint_and_status_block(env):
    c = TestClient(app)
    assert c.post("/api/bulk/cancel").status_code == 409                           # nothing running
    env.msgs.gate = threading.Event()
    r = c.post("/api/bulk", json=_body(provider="anthropic", mode="score_only", confirm=True))
    assert env.msgs.entered.wait(5)
    assert c.post("/api/bulk", json=_body(provider="anthropic", mode="score_only", confirm=True)).status_code == 409
    x = c.post("/api/bulk/cancel")
    assert x.status_code == 200 and x.json()["status"]["bulk"]["cancel_requested"] is True
    env.msgs.gate.set()
    jobs.wait_bulk(10)
    jid = r.json()["job_id"]
    j = c.get(f"/api/bulk/{jid}").json()
    assert j["status"] == "partial" and j["cancelled"] is True and j["sessions"][S1]["evaluation"]["answered"] == 1
    assert j["sessions"][S2]["evaluation"]["answered"] == 0 and j["sessions"][S2]["evaluation"]["metrics"] is None
    r2 = c.post(f"/api/bulk/{jid}/resume", json={})
    assert r2.status_code == 409 and r2.json()["detail"]["code"] == "confirm_required"
    r2 = c.post(f"/api/bulk/{jid}/resume", json={"confirm": True})
    assert r2.status_code == 200, r2.text
    jobs.wait_bulk(10)
    j = c.get(f"/api/bulk/{jid}").json()
    assert j["status"] == "done" and len(env.msgs.calls) == 6
    assert j["sessions"][S1]["evaluation"]["metrics"]["expected_verdict"]["n"] == 3
    assert c.post(f"/api/bulk/{jid}/resume", json={"confirm": True}).status_code == 409
    assert c.post("/api/bulk/bulk-nope/resume", json={}).status_code == 404
