"""QA gap tests for sprint-10 (BUG-004 reconcile, BUG-005 paid bulk key check, TEST-001 real-uploads guard).

Covers what the dev tests leave open: score-only jobs never reconcile from a run record, the reconcile writes only
job.json (no cache / session.json change), a run_resume job that stops again next to the bulk job it came from, the
legacy fallback for job.json files without run_at_start, a run finished in a child that is not the job's own, the dead
key on a FULL paid bulk start, and probes of the conftest audit-hook guard on paths whose parent does not exist (so an
unguarded write fails with FileNotFoundError and nothing is ever created in the real uploads/).

Reuses tests/test_bulk_runs_offline.py's env (temp uploads/, fake Anthropic messages + models) and
tests/test_mixed_runs.py's fake `claude -p`. No key, network or real model call; never data/users.json.
"""

import json
import os
import shutil
import subprocess
import threading

import anthropic
import httpx
import pytest

from app import config, jobs, runs
from tests import conftest
from tests.test_bulk_runs_offline import (  # noqa: F401  (env / real_auth are fixtures)
    ADMIN, CHOICE, S1, S2, _body, _client, _digest, _sj, env, real_auth)
from tests.test_mixed_runs import CC, _limit, cc  # noqa: F401  (cc is a fixture)


def _listed():
    return [(x["kind"], x["id"], x.get("session_id")) for x in jobs.stopped()]


def _stop_cc_job(cc, sids, fail=(S1, "v2"), **kw):                          # noqa: F811
    cc.fail[fail] = _limit()
    job = jobs.start_bulk(list(sids), "P6", *CC.values(), "full", background=False, **kw)
    cc.fail.clear()
    assert jobs.read_job(job["job_id"])["status"] == "partial"
    return job["job_id"]


def _tree_without_bulk(up):
    return {k: v for k, v in _digest(up).items() if not k.startswith("_bulk")}


# ---------------------------------------------------------------- BUG-004

def test_score_only_job_not_reconciled_from_a_done_run_record(env, cc):    # noqa: F811
    env.msgs.fail[(S1, "v2")] = _limit()
    job = jobs.start_bulk([S1], "P6", *CHOICE.values(), "score_only", background=False)
    env.msgs.fail.clear()
    jid = job["job_id"]
    assert jobs.read_job(jid)["status"] == "partial"
    assert runs.run_for_session(S1, "P6", *CHOICE.values())["run"]["status"] == "done"   # a full run, same setup
    before = jobs.job_path(jid).read_text()
    assert ("bulk", jid, S1) in _listed()
    plan = jobs.bulk_resume_plan(jid)
    assert "complete" not in {b["code"] for b in plan["blocking"]} and plan["calls"]["scoring"] == 2
    assert jobs.job_path(jid).read_text() == before                            # score-only: answers.jsonl only


def test_reconcile_writes_only_job_json(env, cc):                          # noqa: F811
    jid = _stop_cc_job(cc, (S1, S2))
    assert runs.run_for_session(S1, "P6", *CC.values())["run"]["status"] == "done"
    assert runs.run_for_session(S2, "P6", *CC.values())["run"]["status"] == "done"
    tree = _tree_without_bulk(env.up)
    mtimes = {str(p): p.stat().st_mtime_ns for p in env.up.rglob("*") if "_bulk" not in p.parts}
    env.msgs.calls.clear()
    cc.calls.clear()
    assert jid not in {x[1] for x in _listed()}
    assert "complete" in {b["code"] for b in jobs.bulk_resume_plan(jid)["blocking"]}
    with pytest.raises(jobs.BulkConflict, match="complete"):
        jobs.resume_bulk(jid, background=False)
    assert _tree_without_bulk(env.up) == tree                                 # caches + session.json untouched
    assert {str(p): p.stat().st_mtime_ns for p in env.up.rglob("*") if "_bulk" not in p.parts} == mtimes
    assert sorted(p.name for p in (env.up / "_bulk" / jid).iterdir()) == ["job.json"]   # no tmp file left behind
    assert jobs.read_job(jid)["status"] == "done" and cc.calls == [] and env.msgs.calls == []


def test_run_resume_job_that_stops_again_then_finishes_reconciles_both(env, cc):   # noqa: F811
    jid = _stop_cc_job(cc, (S1,))
    rid = _stop_cc_job(cc, (S1,), allow_switch=True, origin="run_resume")    # the admin run resume hits the limit again
    assert _sj(S1)["run"]["status"] == "partial" and _sj(S1)["run"]["job_id"] == rid
    ids = {x[1] for x in _listed()}
    assert jid in ids and rid in ids                                          # both stopped jobs name S1 (see below)
    cc.calls.clear()
    assert jobs.resume_bulk(rid, background=False)["status"] == "done"
    n = len(cc.calls)
    assert n == 2                                                             # v2, v3 only (v1 cached)
    assert _listed() == []                                                    # J reconciles from R's finished run
    plan = jobs.bulk_resume_plan(jid)
    assert plan["calls"]["total"] == 0 and "complete" in {b["code"] for b in plan["blocking"]}
    assert len(cc.calls) == n and env.msgs.calls == []


@pytest.mark.xfail(strict=True, reason=(
    "BUG (minor): while a run_resume job R for a session stops partial again, GET /api/admin/stopped lists both the "
    "original bulk job J and R for the same session (jobs.stopped, app/jobs.py:554: every partial job is listed; only "
    "kind=run rows are de-duplicated by run.job_id). Resuming either one is safe (the other reconciles afterwards), "
    "but the list shows the same stopped work twice."))
def test_one_stopped_entry_per_session_when_run_resume_stops_again(env, cc):     # noqa: F811
    _stop_cc_job(cc, (S1,))
    _stop_cc_job(cc, (S1,), allow_switch=True, origin="run_resume")
    rows = [x for x in jobs.stopped() if x.get("session_id") == S1 or S1 in (x.get("session_ids") or [])]
    assert len(rows) == 1, rows


def test_run_done_in_a_child_that_is_not_the_jobs_own_is_ignored(env, cc):  # noqa: F811
    assert runs.run_for_session(S2, "P6", *CC.values())["run"]["status"] == "done"   # S2 complete before the job
    jid = _stop_cc_job(cc, (S1, S2))                                          # S2 pending, the job plans a repeat child
    other = runs.run_for_session(S2, "P6", *CC.values())                      # Start pipeline on S2: its own new child
    assert other["created_child"] and other["run"]["status"] == "done"
    assert jid in {x[1] for x in _listed()}
    j = jobs.read_job(jid)
    assert j["sessions"][S2]["status"] == "pending" and "reconciled" not in j["sessions"][S2]
    by = {x["session_id"]: x for x in jobs.bulk_resume_plan(jid)["sessions"]}
    assert by[S2]["action"] == "child" and by[S2]["target_session"] == S2


def test_legacy_job_without_run_at_start_uses_finished_at(env, cc):        # noqa: F811
    assert runs.run_for_session(S2, "P6", *CC.values())["run"]["status"] == "done"
    jid = _stop_cc_job(cc, (S1, S2))
    j = jobs.read_job(jid)
    for e in j["sessions"].values():
        e.pop("run_at_start", None)                                           # a job.json written before sprint-10
    j["created_at"] = "2026-11-01T10:00:00+00:00"
    jobs._write_job(j)
    s = json.loads((env.up / S2 / "session.json").read_text())
    s["run"]["finished_at"] = "2026-11-01T09:59:59+00:00"                    # done before the job: a repeat is planned
    (env.up / S2 / "session.json").write_text(json.dumps(s))
    jobs.stopped()
    assert jobs.read_job(jid)["sessions"][S2]["status"] == "pending"
    s["run"]["finished_at"] = "2026-11-01T10:00:01+00:00"                    # finished after the job was created
    (env.up / S2 / "session.json").write_text(json.dumps(s))
    jobs.stopped()
    assert jobs.read_job(jid)["sessions"][S2]["status"] == "done"


# ---------------------------------------------------------------- BUG-005

def _dead():
    r = httpx.Response(401, request=httpx.Request("GET", "https://api.anthropic.com/v1/models"))
    return anthropic.AuthenticationError("invalid x-api-key", response=r, body=None)


def test_full_mode_paid_bulk_dead_key_422_nothing_written(env, real_auth):
    from app import prompt_versions as pv
    pv.listing()
    env.models.dead = _dead()
    before = _digest(env.up)
    r = _client(ADMIN).post("/api/bulk", json=_body(provider=CHOICE["provider"], model=CHOICE["model"], mode="full",
                                                   confirm=True))
    assert r.status_code == 422, r.text
    d = r.json()["detail"]
    assert d["code"] == "key_rejected" and "invalid x-api-key" in d["message"] and d["preview"]["paid"] is True
    assert "sk-" not in r.text                                                # never the key
    assert env.models.calls == [("retrieve", CHOICE["model"])]
    assert env.msgs.calls == [] and env.calls["vision"] == [] and not jobs.running()
    assert not (env.up / "_bulk").exists() and _digest(env.up) == before
    assert all("run" not in _sj(s) for s in (S1, S2))


# ---------------------------------------------------------------- TEST-001 guard probes (parent never exists)

MISSING = conftest.REAL_UPLOADS / "__qa_sprint10_never_exists__"


def _blocked(fn):
    try:
        fn()
    except PermissionError as e:
        assert "real uploads" in str(e)
        return True
    except FileNotFoundError:
        return False                                                          # the guard let it through
    finally:
        assert not MISSING.exists()
    return False


@pytest.mark.parametrize("name,fn", [
    ("open_w", lambda: open(MISSING / "x.json", "w")),
    ("path_write_text", lambda: (MISSING / "x.json").write_text("x")),
    ("os_open_creat", lambda: os.open(str(MISSING / "x"), os.O_CREAT | os.O_WRONLY)),
    ("makedirs", lambda: os.makedirs(MISSING / "a" / "b")),
    ("replace", lambda: os.replace(str(MISSING / "a"), str(MISSING / "b"))),
    ("unlink", lambda: os.unlink(MISSING / "x")),
    ("rmtree_ignore_errors", lambda: shutil.rmtree(MISSING, ignore_errors=False)),
    ("copyfile_dst", lambda: shutil.copyfile(__file__, MISSING / "x")),
    ("relative_path", lambda: open(os.path.relpath(MISSING / "x", os.getcwd()), "w")),
])
def test_guard_blocks_real_calls(name, fn):
    assert _blocked(fn), name
    conftest._guard["hits"].clear()


def test_guard_records_a_background_thread_write():
    errs = []

    def worker():
        try:
            open(MISSING / "t.json", "w")
        except Exception as e:                                                # noqa: BLE001
            errs.append(type(e).__name__)
    t = threading.Thread(target=worker)
    t.start()
    t.join(5)
    assert errs == ["PermissionError"] and conftest._guard["hits"] and not MISSING.exists()
    conftest._guard["hits"].clear()


def test_guard_does_not_see_subprocess_writes():
    """Documented limit: a child process (ffmpeg, `claude -p`, touch) is not audited by this process's hook."""
    r = subprocess.run(["/usr/bin/touch", str(MISSING / "x")], capture_output=True)
    assert r.returncode != 0 and not conftest._guard["hits"] and not MISSING.exists()   # failed only: no parent dir


def test_guard_allows_temp_uploads_named_like_the_real_one(tmp_path):
    p = tmp_path / "uploads" / "_bulk" / "x"
    p.parent.mkdir(parents=True)
    p.write_text("ok")
    shutil.rmtree(tmp_path / "uploads")
    assert not conftest._guard["hits"]
