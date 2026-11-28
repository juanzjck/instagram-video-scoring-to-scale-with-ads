"""Offline tests for the stopped-runs API (sprint-9 / FEAT-019 / TASK-9-04): GET /api/admin/stopped, the resume
previews (GET /api/admin/runs/{sid}/resume/plan, GET /api/bulk/{job_id}/resume/plan) and the resumes
(POST /api/admin/runs/{sid}/resume, POST /api/bulk/{job_id}/resume with provider / model).

Admin only and read only for the list; a paid provider needs confirm (409 with the preview, zero calls) and passes the
free key check (fake Models API) before the job takes the one-job slot; claude_code needs neither; a same-model
provider switch keeps the run (mixed); score-only lines carry their provider; nothing ever resumes on its own.

Reuses tests/test_bulk_runs_offline.py's env (temp uploads/, fake Anthropic messages + models, vision counter) and
tests/test_mixed_runs.py's fake `claude -p`. No key, network or real model call; never data/users.json.
"""

import asyncio
import json
import shutil
import threading
import time

import anthropic
import httpx

from app import collection, config, jobs, pipeline, runs
from app import score_only as so
from app.main import _lifespan, app
from tests.test_bulk_runs_offline import (  # noqa: F401  (env / real_auth are fixtures)
    ADMIN, BRAND, CHOICE, OPEN, S1, S2, TESTER, VIDEOS, _client, _session, _sj, _tree, env, real_auth)
from tests.test_mixed_runs import API, CC, _limit, _partial_on_api, _slug_dir, cc  # noqa: F401  (cc is a fixture)

S3 = "20260404-000000-000003"
S4 = "20260404-000000-000004"


def _dead():
    r = httpx.Response(401, request=httpx.Request("GET", "https://api.anthropic.com/v1/models"))
    return anthropic.AuthenticationError("invalid x-api-key", response=r, body=None)


def _partial_on_cc(cc, sid=S1):                                            # noqa: F811
    """Run 001 on claude_code: v1 scored, v2 hits the usage limit (stop), v3 never starts."""
    cc.fail[(sid, "v2")] = _limit()
    rec = runs.run_for_session(sid, "P6", *CC.values())["run"]
    cc.fail.clear()
    assert rec["status"] == "partial" and rec["stop_error"] == "RateLimited"
    return rec


def _cancelled_job(env, sids=(S2,), mode="score_only", choice=CHOICE, at=("v1",)):   # noqa: F811
    """A bulk job cancelled after the first video of the first session."""
    first = sids[0]
    env.msgs.hook = lambda sid, vid: jobs.cancel_bulk() if (sid, vid) == (first, at[0]) else None
    job = jobs.start_bulk(list(sids), "P6", choice["provider"], choice["model"], mode, background=False)
    env.msgs.hook = None
    assert jobs.read_job(job["job_id"])["status"] == "partial"
    return job["job_id"]


def _wait():
    assert jobs.wait_bulk(10)
    for _ in range(200):
        if not jobs.running():
            return
        time.sleep(0.02)
    raise AssertionError("job did not finish")


# ---------------------------------------------------------------- the list

def test_list_stopped_admin_only_and_writes_nothing(env, real_auth):         # noqa: F811
    _partial_on_api(env)
    jid = _cancelled_job(env)
    env.msgs.calls.clear()
    before = _tree(env.up)
    for user in (BRAND, TESTER):
        c = _client(user)
        assert c.get("/api/admin/stopped").status_code == 403
        assert c.get(f"/api/admin/runs/{S1}/resume/plan").status_code == 403
        assert c.post(f"/api/admin/runs/{S1}/resume", json={"confirm": True}).status_code == 403
        assert c.get(f"/api/bulk/{jid}/resume/plan").status_code == 403
        assert c.post(f"/api/bulk/{jid}/resume", json={"confirm": True, "provider": "claude_code"}).status_code == 403
    c = _client(None)
    assert c.get("/api/admin/stopped").status_code == 401
    assert c.get(f"/api/admin/runs/{S1}/resume/plan").status_code == 401
    assert c.post(f"/api/admin/runs/{S1}/resume", json={}).status_code == 401
    assert c.get(f"/api/bulk/{jid}/resume/plan").status_code == 401
    admin = _client(ADMIN)
    r = admin.get("/api/admin/stopped")
    assert r.status_code == 200 and {(x["kind"], x["id"]) for x in r.json()} == {("run", S1), ("bulk", jid)}
    assert admin.get(f"/api/admin/runs/{S1}/resume/plan").status_code == 200
    assert admin.get(f"/api/bulk/{jid}/resume/plan").status_code == 200
    assert _tree(env.up) == before                                         # list and previews write nothing
    assert env.msgs.calls == [] and env.models.calls == [] and not jobs.running()


def test_list_shows_reason_and_resets_at(env, cc):                          # noqa: F811
    for sid in (S3, S4):
        _session(env.up, sid, f"XTB · {sid[-1]}")
    rec = _partial_on_cc(cc, S1)                                           # stop_error + resets_at
    jid = _cancelled_job(env, (S2,))                                       # cancelled bulk job
    full = _cancelled_job(env, (S3,), mode="full")                         # its session run is listed once, as the job
    s4 = _sj(S4)                                                            # a run left running by a stopped server
    s4["run"] = {"n": 1, "prompt_id": "P6", "provider": "anthropic", "model": CHOICE["model"], "status": "running",
                 "scored": 1, "videos": 3, "errors": 0, "started_at": "2026-11-28T10:00:00+00:00"}
    (env.up / S4 / "session.json").write_text(json.dumps(s4))
    orphan = jobs.read_job(jid) | {"job_id": "bulk-20260404-000000-000077", "status": "running", "cancelled": False}
    (env.up / "_bulk" / orphan["job_id"]).mkdir(parents=True)
    (env.up / "_bulk" / orphan["job_id"] / "job.json").write_text(json.dumps(orphan))
    runs.recover_orphans()
    jobs.recover_bulk_orphans()
    cid, _ = collection.ensure_for(S1)                                     # S1 becomes run 001 of a collection

    items = {(x["kind"], x["id"]): x for x in jobs.stopped()}
    assert set(items) == {("run", S1), ("bulk", jid), ("bulk", full), ("run", S4), ("bulk", orphan["job_id"])}
    r1 = items[("run", S1)]
    assert (r1["reason"], r1["stop_error"], r1["resets_at"]) == ("stop_error", "RateLimited", rec["resets_at"])
    assert r1["resets_at"] > time.time() and r1["collection"] == {"id": cid, "name": "XTB · 1", "index": 1}
    assert (r1["provider"], r1["model"], r1["prompt_id"], r1["scored"], r1["videos"], r1["mixed"]) == (
        "claude_code", "claude-opus-5-5", "P6", 1, 3, False)
    b = items[("bulk", jid)]
    assert (b["reason"], b["session_id"], b["name"], b["mode"], b["scored"], b["videos"]) == (
        "cancelled", S2, "XTB · 2", "score_only", 1, 3)
    assert items[("bulk", full)]["reason"] == "cancelled" and items[("bulk", full)]["mode"] == "full"
    assert items[("run", S4)]["reason"] == "interrupted" and items[("bulk", orphan["job_id"])]["reason"] == "interrupted"
    assert not any(x["id"].startswith("_") for x in items.values())        # internals are not sessions
    # the job list exposes resets_at too
    c = _client()
    assert c.get("/api/admin/stopped").json() == jobs.stopped()
    listed = {j["job_id"]: j for j in c.get("/api/bulk").json()}
    assert "resets_at" in listed[jid] and listed[jid]["resets_at"] is None and listed[jid]["mixed"] is False


# ---------------------------------------------------------------- resume a session run

def test_resume_same_provider_calls_only_missing_videos(env):               # noqa: F811
    first = _partial_on_api(env)
    env.msgs.calls.clear()
    c = _client()
    p = c.get(f"/api/admin/runs/{S1}/resume/plan").json()
    assert (p["action"], p["calls"], p["paid"], p["confirm_required"], p["execution_mode"], p["can_start"]) == (
        "resume", {"vision": 0, "scoring": 2, "total": 2}, True, True, "cloud_api", True)
    r = c.post(f"/api/admin/runs/{S1}/resume", json={"confirm": True})
    assert r.status_code == 200, r.text
    assert r.json()["job"]["origin"] == "run_resume" and r.json()["plan"]["action"] == "resume"
    _wait()
    assert env.msgs.pairs() == [(S1, "v2"), (S1, "v3")]                    # zero calls for the cached v1
    assert env.models.calls == [("retrieve", "claude-opus-5-5")]          # one free key check, before the slot
    run = _sj(S1)["run"]
    assert (run["n"], run["status"], run["scored"], run["mixed"]) == (first["n"], "done", 3, False)
    j = jobs.read_job(r.json()["job_id"])
    assert j["status"] == "done" and j["passes"][0]["provider"] == "anthropic" and j["sessions"][S1]["status"] == "done"
    assert not any(x["id"] == S1 for x in jobs.stopped())


def test_resume_session_run_switch_is_mixed(env, cc):                      # noqa: F811
    first = _partial_on_api(env)
    env.msgs.calls.clear()
    open_sj = (config.UPLOADS / OPEN / "session.json").read_bytes()
    c = _client()
    p = c.get(f"/api/admin/runs/{S1}/resume/plan", params={"provider": "claude_code"}).json()
    assert (p["action"], p["paid"], p["confirm_required"], p["execution_mode"]) == (
        "mixed", False, False, "local_machine")
    assert p["calls"] == {"vision": 0, "scoring": 2, "total": 2} and p["settings"]["model"] == "claude-opus-5-5"
    other = c.get(f"/api/admin/runs/{S1}/resume/plan", params={"provider": "claude_code",
                                                              "model": "claude-sonnet-5-5"}).json()
    assert other["action"] == "child" and other["calls"]["scoring"] == 3
    r = c.post(f"/api/admin/runs/{S1}/resume", json={"provider": "claude_code"})
    assert r.status_code == 200, r.text
    _wait()
    assert cc.pairs() == [(S1, "v2"), (S1, "v3")] and env.msgs.calls == [] and env.models.calls == []
    run = _sj(S1)["run"]
    assert (run["n"], run["status"], run["mixed"]) == (first["n"], "done", True)
    assert run["video_provider"] == {"v1": "anthropic", "v2": "claude_code", "v3": "claude_code"}
    assert run["job_id"] == r.json()["job_id"]
    assert (config.UPLOADS / OPEN / "session.json").read_bytes() == open_sj and config.DATASET_ID == OPEN


def test_resume_claude_code_no_confirm(env, cc):                            # noqa: F811
    _partial_on_cc(cc)
    cc.calls.clear()
    r = _client().post(f"/api/admin/runs/{S1}/resume")                     # no body: the run's provider, no confirm
    assert r.status_code == 200, r.text
    assert r.json()["plan"]["confirm_required"] is False and r.json()["plan"]["paid"] is False
    _wait()
    assert cc.pairs() == [(S1, "v2"), (S1, "v3")] and env.msgs.calls == [] and env.models.calls == []
    assert _sj(S1)["run"]["status"] == "done" and _sj(S1)["run"]["mixed"] is False


def test_resume_paid_without_confirm_409_zero_calls(env, cc):               # noqa: F811
    _partial_on_cc(cc)
    cc.calls.clear()
    before = _tree(env.up)
    c = _client()
    r = c.post(f"/api/admin/runs/{S1}/resume", json={"provider": "anthropic"})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "confirm_required"
    pv_ = r.json()["detail"]["preview"]
    assert (pv_["action"], pv_["paid"], pv_["calls"]["total"]) == ("mixed", True, 2) and pv_["confirm_text"]
    jid = _cancelled_job(env, (S2,))
    env.msgs.calls.clear()
    before = _tree(env.up)
    r = c.post(f"/api/bulk/{jid}/resume", json={"provider": "anthropic"})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "confirm_required"
    assert _tree(env.up) == before
    assert env.msgs.calls == [] and cc.calls == [] and env.models.calls == [] and not jobs.running()


def test_resume_paid_dead_key_rejected_before_slot(env, cc):                # noqa: F811
    _partial_on_cc(cc)
    jid = _cancelled_job(env, (S2,))
    env.msgs.calls.clear()
    cc.calls.clear()
    env.models.dead = _dead()
    before = _tree(env.up)
    c = _client()
    r = c.post(f"/api/admin/runs/{S1}/resume", json={"provider": "anthropic", "confirm": True})
    assert r.status_code == 422 and r.json()["detail"]["code"] == "key_rejected"
    assert "401" in r.json()["detail"]["message"] and "sk-" not in r.text
    r = c.post(f"/api/bulk/{jid}/resume", json={"confirm": True})
    assert r.status_code == 422 and r.json()["detail"]["code"] == "key_rejected"
    assert env.models.calls == [("retrieve", "claude-opus-5-5")] * 2       # only the free Models API
    assert env.msgs.calls == [] and cc.calls == [] and not jobs.running()
    assert _tree(env.up) == before and len(jobs.list_jobs()) == 1          # no job created, the slot never taken


def test_resume_busy_409(env):                                              # noqa: F811
    _partial_on_api(env)
    jid = _cancelled_job(env, (S2,))
    env.msgs.calls.clear()
    env.msgs.gate, env.msgs.entered = threading.Event(), threading.Event()
    assert jobs.start(["v1"], prompt_id="P6")                              # any job holds the one slot
    try:
        assert env.msgs.entered.wait(5)
        c = _client()
        for url, body in ((f"/api/admin/runs/{S1}/resume", {"confirm": True}), (f"/api/bulk/{jid}/resume", {"confirm": True})):
            r = c.post(url, json=body)
            assert r.status_code == 409 and r.json()["detail"]["code"] == "busy"
        assert not c.get(f"/api/admin/runs/{S1}/resume/plan").json()["can_start"]
        assert env.models.calls == []
    finally:
        env.msgs.gate.set()
        for _ in range(500):
            if not jobs.running():
                break
            time.sleep(0.02)
    assert [s for s, _ in env.msgs.pairs()] == [OPEN]                     # only the job that held the slot


def test_resume_complete_409(env):                                          # noqa: F811
    runs.run_for_session(S2, "P6", *API.values())                          # done
    job = jobs.start_bulk([S1], "P6", *CHOICE.values(), "score_only", background=False)
    env.msgs.calls.clear()
    c = _client()
    r = c.post(f"/api/admin/runs/{S2}/resume", json={"confirm": True})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "complete"
    r = c.post(f"/api/bulk/{job['job_id']}/resume", json={"confirm": True, "provider": "claude_code"})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "complete"
    r = c.post(f"/api/admin/runs/{OPEN}/resume", json={"confirm": True})   # no recorded run
    assert r.status_code == 409 and r.json()["detail"]["code"] == "no_run"
    assert env.msgs.calls == [] and env.models.calls == [] and not jobs.running()


def test_resume_unknown_404(env):                                           # noqa: F811
    c = _client()
    assert c.post("/api/admin/runs/20991231-000000-000000/resume", json={"confirm": True}).status_code == 404
    assert c.get("/api/admin/runs/20991231-000000-000000/resume/plan").status_code == 404
    assert c.post("/api/admin/runs/_bulk/resume", json={}).status_code == 404
    assert c.post("/api/bulk/bulk-nope/resume", json={"provider": "claude_code"}).status_code == 404
    assert c.get("/api/bulk/bulk-nope/resume/plan").status_code == 404
    assert env.msgs.calls == [] and not (env.up / "_bulk").exists()


def test_no_auto_resume(env, cc):                                           # noqa: F811
    rec = _partial_on_cc(cc)
    jid = _cancelled_job(env, (S2,))
    s = _sj(S1)
    s["run"]["resets_at"] = int(time.time()) - 60                          # the usage limit has reset already
    (env.up / S1 / "session.json").write_text(json.dumps(s))
    j = jobs.read_job(jid) | {"stop_error": "RateLimited", "resets_at": int(time.time()) - 60}
    (env.up / "_bulk" / jid / "job.json").write_text(json.dumps(j))
    env.msgs.calls.clear()
    cc.calls.clear()

    async def boot():
        async with _lifespan(app):
            await asyncio.sleep(0.05)
    asyncio.run(boot())                                                    # a server restart
    c = _client()
    c.get("/api/admin/stopped")
    c.get(f"/api/admin/runs/{S1}/resume/plan")
    c.get("/api/bulk")
    time.sleep(0.1)
    assert not jobs.running() and env.msgs.calls == [] and cc.calls == []
    assert _sj(S1)["run"]["status"] == "partial" and _sj(S1)["run"]["n"] == rec["n"]
    assert jobs.read_job(jid)["status"] == "partial"
    assert {x["id"] for x in jobs.stopped()} == {S1, jid}


def test_resume_plan_actions_resume_mixed_child(env, cc):                   # noqa: F811
    _partial_on_api(env)
    same = jobs.run_resume_plan(S1)
    mixed = jobs.run_resume_plan(S1, "claude_code")
    child = jobs.run_resume_plan(S1, "claude_code", "claude-sonnet-5-5")
    assert [x["action"] for x in (same, mixed, child)] == ["resume", "mixed", "child"]
    assert (same["calls"]["scoring"], mixed["calls"]["scoring"], child["calls"]["scoring"]) == (2, 2, 3)
    assert mixed["calls"]["vision"] == 0 and child["calls"]["vision"] == 3   # features copied vs a fresh child
    for p in (same, mixed, child):
        assert set(p) >= {"action", "calls", "paid", "confirm_required", "execution_mode", "confirm_text", "blocking",
                          "can_start"}
    # a full bulk job on claude_code stopped by the usage limit: resume on anthropic is mixed, another model refused
    cc.fail[(S2, "v2")] = _limit()
    job = jobs.start_bulk([S2], "P6", *CC.values(), "full", background=False)
    cc.fail.clear()
    jid = job["job_id"]
    assert jobs.read_job(jid)["stop_error"] == "RateLimited"
    assert jobs.bulk_resume_plan(jid)["action"] == "resume"
    m = jobs.bulk_resume_plan(jid, "anthropic")
    assert (m["action"], m["paid"], m["calls"]["scoring"]) == ("mixed", True, 2)
    x = jobs.bulk_resume_plan(jid, "anthropic", "claude-sonnet-5-5")
    assert not x["can_start"] and [b["code"] for b in x["blocking"]] == ["model_changed"]
    r = _client().post(f"/api/bulk/{jid}/resume", json={"provider": "anthropic", "model": "claude-sonnet-5-5",
                                                       "confirm": True})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "model_changed"
    # full bulk resume on another provider: the session's run becomes mixed, job passes record providers
    cc.calls.clear()
    r = _client().post(f"/api/bulk/{jid}/resume", json={"provider": "anthropic", "confirm": True})
    assert r.status_code == 200, r.text
    _wait()
    j = jobs.read_job(jid)
    assert j["status"] == "done" and j["mixed"] is True and j["settings"]["provider"] == "anthropic"
    assert [(p["provider"], p["model"]) for p in j["passes"]] == [("claude_code", "claude-opus-5-5"),
                                                                 ("anthropic", "claude-opus-5-5")]
    run = _sj(S2)["run"]
    assert run["mixed"] and run["n"] == 1 and run["video_provider"] == {
        "v1": "claude_code", "v2": "anthropic", "v3": "anthropic"}
    assert cc.calls == [] and [p for p in env.msgs.pairs() if p[0] == S2] == [(S2, "v2"), (S2, "v3")]


# ---------------------------------------------------------------- score-only resume on another provider

def test_score_only_resume_records_provider_per_line(env, cc):              # noqa: F811
    jid = _cancelled_job(env, (S1,))                                       # v1 answered on anthropic
    for v in VIDEOS:                                                        # S1 has claude_code features too
        dst = _slug_dir(S1, v, CC)
        dst.mkdir(parents=True, exist_ok=True)
        shutil.copy2(_slug_dir(S1, v, API) / "features.json", dst / "features.json")
    before = _tree(env.up / S1)
    p = _client().get(f"/api/bulk/{jid}/resume/plan", params={"provider": "claude_code"}).json()
    assert (p["action"], p["calls"]["scoring"], p["paid"], p["can_start"]) == ("mixed", 2, False, True)
    r = _client().post(f"/api/bulk/{jid}/resume", json={"provider": "claude_code"})
    assert r.status_code == 200, r.text
    _wait()
    lines = so.read_answers(so.answers_path(jid, S1))
    assert [(a["video_id"], a["provider"], a["model"]) for a in lines] == [
        ("v1", "anthropic", "claude-opus-5-5"), ("v2", "claude_code", "claude-opus-5-5"),
        ("v3", "claude_code", "claude-opus-5-5")]
    assert cc.pairs() == [(S1, "v2"), (S1, "v3")] and env.models.calls == []
    j = jobs.read_job(jid)
    assert j["status"] == "done" and j["mixed"] is True and j["allow_switch"] is True
    assert [p["provider"] for p in j["passes"]] == ["anthropic", "claude_code"]
    ev = _client().get(f"/api/bulk/{jid}").json()["sessions"][S1]["evaluation"]
    assert ev["mixed"] is True and ev["providers"] == ["anthropic", "claude_code"]
    assert ev["video_provider"] == {"v1": "anthropic", "v2": "claude_code", "v3": "claude_code"}
    assert _tree(env.up / S1) == before                                    # score-only never writes in the session
    # a job that never switched still refuses a file made on another provider (scripts/score_only.py stays strict)
    try:
        so.score_session(jid, S1, "P6", "anthropic", "claude-opus-5-5")
        raise AssertionError("expected ScoreOnlyError")
    except so.ScoreOnlyError as e:
        assert "provider" in str(e)


def test_score_only_switch_missing_features_behaviour(env, cc):             # noqa: F811
    """Chosen behaviour: 409 missing_features listing the videos, nothing copied, zero calls. Score-only never
    writes under a session folder and never computes vision; a full mixed resume (which copies features across
    provider slugs of the same model) is the way to get them."""
    jid = _cancelled_job(env, (S1,))
    env.msgs.calls.clear()
    before, job_before = _tree(env.up / S1), (env.up / "_bulk" / jid / "job.json").read_bytes()
    p = jobs.bulk_resume_plan(jid, "claude_code")
    assert not p["can_start"] and p["blocking"][0]["code"] == "missing_features"
    r = _client().post(f"/api/bulk/{jid}/resume", json={"provider": "claude_code"})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "missing_features"
    assert r.json()["detail"]["missing"] == {S1: list(VIDEOS)}
    assert _tree(env.up / S1) == before and not _slug_dir(S1, "v1", CC).exists()
    assert (env.up / "_bulk" / jid / "job.json").read_bytes() == job_before
    assert cc.calls == [] and env.msgs.calls == [] and env.calls["vision"] == [] and not jobs.running()
    assert pipeline.stage_file(config.UPLOADS / S1 / "runs", "v1", "features", CC) is None
