"""QA gap tests for sprint-9 / FEAT-019 (resume stopped runs, mixed runs, stop errors).

Covers what the dev tests leave open: the rule guard on the ANTHROPIC answers of a claude_code run resumed on the paid
API (the reverse direction of tests/test_mixed_attribution.py), no sampling parameters on those calls, an iteration
stopping on a stop error (behaviour change of jobs.start), and a strict xfail for a stale stopped bulk job whose session
run was finished outside it.

Reuses the isolated env of tests/test_bulk_runs_offline.py (temp uploads/, fake Anthropic messages + models, vision
counter, Whisper / ffmpeg / download forbidden) and the fake `claude -p` of tests/test_mixed_runs.py. No key, network
or real model call; never data/users.json.
"""

import pytest

from app import config, iterations, jobs, llm, pipeline, runs
from tests.test_bulk_runs_offline import OPEN, S1, VIDEOS, _sj, _wait_idle, env  # noqa: F401  (env is a fixture)
from tests.test_mixed_runs import API, CC, _limit, _slug_dir, cc  # noqa: F401  (cc is a fixture)

SAMPLING = ("temperature", "top_p", "top_k")


def _partial_on_cc(cc, sid=S1):                                            # noqa: F811
    cc.fail[(sid, "v2")] = _limit()
    rec = runs.run_for_session(sid, "P6", *CC.values())["run"]
    cc.fail.clear()
    assert rec["status"] == "partial" and rec["stop_error"] == "RateLimited" and rec["scored"] == 1
    return rec


def test_rule_guard_runs_after_anthropic_answer_of_a_cc_run_resumed_on_the_api(env, cc):   # noqa: F811
    first = _partial_on_cc(cc)
    cc.calls.clear()
    env.msgs.calls.clear()
    rec = runs.run_for_session(S1, "P6", *API.values(), allow_switch=True)["run"]
    assert (rec["n"], rec["mixed"], rec["status"]) == (first["n"], True, "done")
    assert rec["video_provider"] == {"v1": "claude_code", "v2": "anthropic", "v3": "anthropic"}
    assert cc.calls == [] and env.msgs.pairs() == [(S1, "v2"), (S1, "v3")]       # only the missing videos, on the API
    for c in env.msgs.calls:                                                    # no sampling parameter is ever sent
        assert not set(c["kwargs"]) & set(SAMPLING)
    with config.pinned(config.session_paths(S1)):
        for v in ("v2", "v3"):                                                  # v2 < 48 h, v3 reach blank
            s = pipeline.load(v, "score_p6", API)
            assert (s["verdict"], s["model_verdict"], s["rule_override"]) == ("DEFER_TO_HUMAN", "SCALE", True)
            assert s["rule_hits"]
        assert pipeline.load("v1", "score_p6", API) is None                    # v1's answer was not copied
        assert pipeline.load("v1", "score_p6", CC)["verdict"] == "SCALE"


def test_iteration_stops_on_a_stop_error_and_freezes_the_rest_as_not_started(env):   # noqa: F811
    """Behaviour change of TASK-9-01: jobs.start (also used by iterations) stops on a STOP_ERRORS error."""
    env.msgs.fail[(OPEN, "v1")] = llm.ProviderAuthError("Anthropic rejected the API key (401)")
    assert iterations.start("P6")
    _wait_idle()
    assert env.msgs.pairs() == [(OPEN, "v1")]                                   # v2 / v3 never called
    snap = jobs.snapshot()
    assert snap["stop_error"] == "ProviderAuthError"
    assert {v: snap["videos"][v]["state"] for v in VIDEOS} == {"v1": "error", "v2": "stopped", "v3": "stopped"}
    rec = iterations.listing()[0]
    assert rec["errors"] == 3 and all(rec["videos"][v]["final"] is None for v in VIDEOS)
    assert rec["videos"]["v2"]["error"].startswith("not started: the job stopped on ProviderAuthError")


@pytest.mark.xfail(strict=True, reason=(
    "BUG: a partial bulk job stays listed in GET /api/admin/stopped after its session's run was finished another "
    "way (POST /api/admin/runs/{sid}/resume, or Start pipeline in the session). Its resume preview then says 'child' "
    "and resuming it re-scores every video in a new child run (paid on anthropic). jobs.stopped() / bulk_resume_plan "
    "(app/jobs.py) do not check whether the target session's run is already complete."))
def test_stale_bulk_job_after_its_run_was_resumed_elsewhere(env, cc):     # noqa: F811
    cc.fail[(S1, "v2")] = _limit()
    job = jobs.start_bulk([S1], "P6", *CC.values(), "full", background=False)
    cc.fail.clear()
    jid = job["job_id"]
    assert jobs.read_job(jid)["status"] == "partial"
    assert _sj(S1)["run"]["job_id"] == jid
    # the same run is finished outside the job (what the run route / Start pipeline do)
    out = runs.run_for_session(S1, "P6", *CC.values())
    assert out["run"]["status"] == "done" and not out["created_child"]
    cc.calls.clear()
    plan = jobs.bulk_resume_plan(jid)
    listed = {x["id"] for x in jobs.stopped()}
    assert jid not in listed or (plan["action"] != "child" and plan["calls"]["total"] == 0)
