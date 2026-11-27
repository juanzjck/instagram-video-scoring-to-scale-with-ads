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

from app import config, fetch, ingest, jobs, llm, media, pipeline, prompts, runs, vision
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
    msgs = FakeMessages()
    monkeypatch.setattr(llm, "client", lambda: SimpleNamespace(messages=msgs))
    monkeypatch.setattr(llm, "WORKSPACE_ID", None)
    yield SimpleNamespace(up=up, msgs=msgs, calls=calls)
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
