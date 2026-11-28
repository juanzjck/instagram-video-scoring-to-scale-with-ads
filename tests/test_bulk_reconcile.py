"""Offline tests for BUG-004 (sprint-10 / TASK-10-01): a stopped full-mode bulk job is reconciled with its target
sessions' run records (app/jobs.py _reconcile / _finished_for). A session whose target run was finished another way
(admin run resume, Start pipeline, another job) with the job's setup counts as done, persisted in job.json; a job with
every session reconciled is done, drops off the stopped list, and its resume is refused with zero model calls and no
child. A target run still partial, or done with another setup, or already done before the job started, is left alone.

Reuses tests/test_bulk_runs_offline.py's env (temp uploads/, fake Anthropic messages + models, vision counter) and
tests/test_mixed_runs.py's fake `claude -p`. No key, network or real model call; never data/users.json.
"""

import pytest

from app import config, jobs, runs
from tests.test_bulk_runs_offline import S1, S2, _client, _sj, env  # noqa: F401  (env is a fixture)
from tests.test_mixed_runs import API, CC, _limit, cc  # noqa: F401  (cc is a fixture)

OTHER_MODEL = {"provider": "claude_code", "model": "claude-sonnet-5-5"}


def _stopped_job(cc, sids=(S1, S2)):                                        # noqa: F811
    """A claude_code full bulk job stopped by a usage limit on S1/v2: S1's run 001 partial, later sessions pending."""
    cc.fail[(S1, "v2")] = _limit()
    job = jobs.start_bulk(list(sids), "P6", *CC.values(), "full", background=False)
    cc.fail.clear()
    j = jobs.read_job(job["job_id"])
    assert j["status"] == "partial" and j["sessions"][S1]["status"] == "partial"
    assert _sj(S1)["run"]["status"] == "partial" and _sj(S1)["run"]["job_id"] == job["job_id"]
    return job["job_id"]


def _listed():
    return {x["id"] for x in jobs.stopped()}


def test_partial_bulk_job_still_listed_when_target_run_partial(env, cc):    # noqa: F811
    jid = _stopped_job(cc, (S1,))
    before = jobs.job_path(jid).read_text()
    cc.calls.clear()
    assert jid in _listed()
    plan = jobs.bulk_resume_plan(jid)
    assert not plan["blocking"] and plan["action"] == "resume"
    assert plan["calls"]["scoring"] == 2                                       # v2, v3: as before the fix
    assert jobs.job_path(jid).read_text() == before                            # nothing reconciled, nothing written
    # the run route resumes it normally; until it finishes the job is the one listing (the run is not listed twice)
    assert jobs.run_resume_plan(S1)["action"] == "resume"
    assert [x["kind"] for x in jobs.stopped()] == ["bulk"]
    assert cc.calls == [] and env.msgs.calls == []


def test_reconciled_status_persisted_in_job_json(env, cc):                  # noqa: F811
    jid = _stopped_job(cc)
    assert jobs.read_job(jid)["sessions"][S2]["status"] == "pending"
    assert runs.run_for_session(S1, "P6", *CC.values())["run"]["status"] == "done"   # finished outside the job
    assert jid in _listed()                                                    # S2 is still to do
    j = jobs.read_job(jid)
    e = j["sessions"][S1]
    assert (j["status"], e["status"], e["run_n"], e["done"], e["errors"]) == ("partial", "done", 1, 3, 0)
    assert e["reconciled"]["session_id"] == S1 and e["reconciled"]["run_n"] == 1
    assert j["sessions"][S2]["status"] == "pending"
    plan = jobs.bulk_resume_plan(jid)
    assert [x["session_id"] for x in plan["sessions"]] == [S2]                # S1 is not planned again
    # S2 finished by Start pipeline in that session (no run before the job: a first run in place)
    assert runs.run_for_session(S2, "P6", *CC.values())["run"]["status"] == "done"
    assert jid not in _listed()
    j = jobs.read_job(jid)
    assert j["status"] == "done" and j["reconciled_at"]
    assert j["sessions"][S2]["status"] == "done" and j["sessions"][S2]["reconciled"]["session_id"] == S2


@pytest.mark.parametrize("other", [API, OTHER_MODEL], ids=["other_provider", "other_model"])
def test_reconcile_ignores_run_done_with_other_setup(env, cc, other):      # noqa: F811
    jid = _stopped_job(cc)
    out = runs.run_for_session(S2, "P6", *other.values())                  # S2 had no run: done in place, other setup
    assert out["run"]["status"] == "done" and not out["created_child"]
    before = jobs.job_path(jid).read_text()
    assert jid in _listed()
    plan = jobs.bulk_resume_plan(jid)
    assert jobs.job_path(jid).read_text() == before
    assert jobs.read_job(jid)["sessions"][S2]["status"] == "pending"
    by = {x["session_id"]: x for x in plan["sessions"]}
    assert set(by) == {S1, S2} and by[S2]["action"] == "child"               # the job's setup still has to run there


def test_reconcile_ignores_run_already_done_before_the_job(env, cc):       # noqa: F811
    assert runs.run_for_session(S2, "P6", *CC.values())["run"]["status"] == "done"
    jid = _stopped_job(cc)
    assert jobs.read_job(jid)["sessions"][S2]["run_at_start"]["n"] == 1
    assert jid in _listed()
    assert jobs.read_job(jid)["sessions"][S2]["status"] == "pending"
    by = {x["session_id"]: x for x in jobs.bulk_resume_plan(jid)["sessions"]}
    assert by[S2]["action"] == "child"                                        # a repeat run, as the job planned


def test_resume_reconciled_job_zero_calls_no_child(env, cc):                # noqa: F811
    jid = _stopped_job(cc, (S1,))
    assert runs.run_for_session(S1, "P6", *CC.values())["run"]["status"] == "done"
    cc.calls.clear()
    env.msgs.calls.clear()
    n_vision = len(env.calls["vision"])
    dirs = sorted(p.name for p in config.UPLOADS.iterdir())
    plan = jobs.bulk_resume_plan(jid)
    assert plan["calls"] == {"vision": 0, "scoring": 0, "total": 0} and plan["sessions"] == []
    assert "complete" in {b["code"] for b in plan["blocking"]} and not plan["can_start"]
    with pytest.raises(jobs.BulkConflict, match="complete"):
        jobs.resume_bulk(jid, background=False)
    r = _client().post(f"/api/bulk/{jid}/resume", json={"confirm": True})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "complete"
    assert jid not in _listed()
    assert cc.calls == [] and env.msgs.calls == [] and len(env.calls["vision"]) == n_vision
    assert sorted(p.name for p in config.UPLOADS.iterdir()) == dirs           # no child, no collection
    assert not jobs.running()
