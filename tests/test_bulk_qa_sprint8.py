"""QA gap tests for sprint-8 / FEAT-018 (admin bulk runs), on top of tests/test_bulk_runs_offline.py.

Same isolated env (temp uploads/, fake Anthropic client, vision counter, Whisper / ffmpeg / download forbidden);
no key, network or real model call. Strict auth tests use real Bearer tokens against the conftest temp users file.
"""

import json
import threading

import httpx
import anthropic
import pytest
from fastapi.testclient import TestClient

from app import jobs, pipeline, prompts
from app import prompt_versions as pv
from app.main import app
from tests.test_bulk_runs_offline import (  # noqa: F401  (env / real_auth are fixtures)
    BRAND, CHOICE, OTHER, S1, S2, VIDEOS, _body, _client, _sj, _start, env, real_auth)


def _dead_key():
    req = httpx.Request("POST", "https://api.anthropic.com/v1/messages")
    return anthropic.AuthenticationError("invalid x-api-key", response=httpx.Response(401, request=req), body=None)


def test_dead_key_401_stops_the_bulk_job(env):
    """Fixed in sprint-9 (TASK-9-01): llm maps the 401 to ProviderAuthError, a STOP_ERRORS error."""
    env.msgs.fail.update({(s, v): _dead_key() for s in (S1, S2) for v in VIDEOS})
    job = _start()
    j = jobs.read_job(job["job_id"])
    assert j["status"] == "partial"
    assert len(env.msgs.calls) == 1, env.msgs.pairs()             # every further call would fail too
    assert j["stop_error"] == "ProviderAuthError"


def test_dead_key_401_marks_sessions_partial_and_resume_redoes_all(env):
    """A dead key stops the job on its first call (sprint-9): the session that ran ends partial with nothing done,
    the next one is never started (pending), and a resume with a working key redoes every video."""
    env.msgs.fail.update({(s, v): _dead_key() for s in (S1, S2) for v in VIDEOS})
    job = _start()
    j = jobs.read_job(job["job_id"])
    assert j["status"] == "partial" and j["stop_error"] == "ProviderAuthError"
    assert (j["sessions"][S1]["status"], j["sessions"][S1]["done"]) == ("partial", 0)
    assert (j["sessions"][S2]["status"], j["sessions"][S2]["done"]) == ("pending", 0)
    env.msgs.fail.clear()
    env.msgs.calls.clear()
    jobs.resume_bulk(job["job_id"], background=False)
    assert sorted(env.msgs.pairs()) == sorted((s, v) for s in (S1, S2) for v in VIDEOS)
    assert jobs.read_job(job["job_id"])["status"] == "done"


def test_full_cancel_inside_new_child_then_resume_reuses_that_child(env):
    """A completed run on another model -> the bulk run makes a child; cancelled there, the resume continues in the
    same child (no second child, same run number) and only scores the videos still missing."""
    s = _sj(S1)
    s["run"] = {"n": 1, "prompt_id": "P6", "prompt_sha256": pv.get("P6")["sha256"], "provider": CHOICE["provider"],
                "model": CHOICE["model"], "status": "done", "scored": 3, "videos": 3, "errors": 0}
    (env.up / S1 / "session.json").write_text(json.dumps(s))
    env.msgs.hook = lambda sid, vid: jobs.cancel_bulk() if vid == "v1" else None
    job = _start([S1], mode="full", choice=OTHER)
    j = jobs.read_job(job["job_id"])
    child = j["sessions"][S1]["target_session"]
    assert child and child != S1 and j["sessions"][S1]["created_child"] is True and j["status"] == "partial"
    crun = _sj(child)["run"]
    assert crun["status"] == "partial" and crun["cancelled"] is True and crun["scored"] == 1
    children_before = sorted(p.name for p in env.up.iterdir() if p.is_dir() and not p.name.startswith("_"))
    env.msgs.hook = None
    env.msgs.calls.clear()
    env.calls["vision"].clear()
    jobs.resume_bulk(job["job_id"], background=False)
    j = jobs.read_job(job["job_id"])
    assert j["status"] == "done" and j["sessions"][S1]["target_session"] == child
    assert sorted(p.name for p in env.up.iterdir() if p.is_dir() and not p.name.startswith("_")) == children_before
    assert env.msgs.pairs() == [(child, "v2"), (child, "v3")]
    assert [(sid, v) for sid, v, _ in env.calls["vision"]] == [(child, "v2"), (child, "v3")]
    crun2 = _sj(child)["run"]
    assert crun2["status"] == "done" and crun2["n"] == crun["n"] and crun2["model"] == OTHER["model"]
    assert _sj(S1)["run"]["model"] == CHOICE["model"] and _sj(S1)["run"]["status"] == "done"   # the source untouched


def test_non_admin_status_hides_other_sessions_of_a_bulk_job(env, real_auth):
    env.msgs.gate = threading.Event()
    job = jobs.start_bulk([S1, S2], "P6", *CHOICE.values(), "score_only", background=True)
    assert job and env.msgs.entered.wait(5)
    try:
        st = _client(BRAND).get("/api/pipeline/status")
        assert st.status_code == 200
        st = st.json()
        assert st["running"] is True and st["kind"] == "bulk"
        assert set(st["bulk"]) == {"job_id", "mode", "status", "runs_total", "runs_done"}
        assert st["videos"] == {} and st["session_id"] is None
        anon = _client(None).get("/api/pipeline/status")          # no token: allowed (pre-existing), trimmed too
        assert anon.status_code == 200
        assert set(anon.json()["bulk"]) == {"job_id", "mode", "status", "runs_total", "runs_done"}
        assert anon.json()["videos"] == {} and anon.json()["session_id"] is None
    finally:
        env.msgs.gate.set()
        jobs.wait_bulk(10)


def test_plan_reports_busy_while_a_job_runs(env):
    c = TestClient(app)
    env.msgs.gate = threading.Event()
    job = jobs.start_bulk([S1], "P6", *CHOICE.values(), "score_only", background=True)
    assert job and env.msgs.entered.wait(5)
    try:
        p = c.get("/api/bulk/plan", params={"session_ids": [S2], "prompt_id": "P6", "provider": "anthropic",
                                            "model": CHOICE["model"], "mode": "score_only"}).json()
        assert p["can_start"] is False and any(b["code"] == "busy" for b in p["blocking"])
        r = c.post(f"/api/bulk/{job['job_id']}/resume", json={"confirm": True})
        assert r.status_code == 409
    finally:
        env.msgs.gate.set()
        jobs.wait_bulk(10)


def test_resume_422_when_the_prompt_was_deleted_after_a_cancel(env):
    c = TestClient(app)
    pid = pv.create("P6", prompts.P6.replace("--- End of examples ---", "QA\n--- End of examples ---"))["id"]
    env.msgs.hook = lambda sid, vid: jobs.cancel_bulk()
    job = _start(prompt=pid)
    assert jobs.read_job(job["job_id"])["status"] == "partial"
    env.msgs.hook = None
    assert c.delete(f"/api/prompts/{pid}").status_code == 200        # a partial job does not hold its prompt
    env.msgs.calls.clear()
    r = c.post(f"/api/bulk/{job['job_id']}/resume", json={"confirm": True})
    assert r.status_code == 422 and pid in r.text
    assert env.msgs.calls == [] and not jobs.running()


def test_score_only_answers_carry_library_sha_and_both_verdicts(env):
    """Every answers.jsonl line: prompt id + library sha, provider, model, model and final verdict; rule-guard
    videos (v2 < 48 h, v3 reach blank) end DEFER_TO_HUMAN with the model's SCALE kept."""
    from app import score_only as so
    job = _start([S1], prompt="P6")
    lines = so.read_answers(so.answers_path(job["job_id"], S1))
    assert len(lines) == 3
    sha = pv.get("P6")["sha256"]
    for a in lines:
        assert (a["prompt_id"], a["prompt_sha256"], a["provider"], a["model"]) == ("P6", sha, *CHOICE.values())
        assert a["model_verdict"] == "SCALE"
    by = {a["video_id"]: a for a in lines}
    assert by["v1"]["final_verdict"] == "SCALE"
    assert by["v2"]["final_verdict"] == by["v3"]["final_verdict"] == "DEFER_TO_HUMAN"
    # nothing written in the session folder (no copies, no score cache)
    assert not list((env.up / S1 / "runs").glob("*/llm/*/score_p6.json"))
    assert not (env.up / S1 / "runs" / "v1" / "llm" / pipeline.llm_slug(CHOICE) / "score_p6.json").exists()


def test_paid_resume_without_confirm_409_with_preview_and_no_call(env):
    c = TestClient(app)
    env.msgs.hook = lambda sid, vid: jobs.cancel_bulk()
    r = c.post("/api/bulk", json=_body(provider="anthropic", model=CHOICE["model"], mode="score_only", confirm=True))
    assert r.status_code == 200
    jobs.wait_bulk(10)
    env.msgs.hook = None
    env.msgs.calls.clear()
    r = c.post(f"/api/bulk/{r.json()['job_id']}/resume")                 # no body at all
    assert r.status_code == 409 and r.json()["detail"]["code"] == "confirm_required"
    assert r.json()["detail"]["preview"]["paid"] is True and env.msgs.calls == []
