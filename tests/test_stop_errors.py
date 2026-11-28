"""Offline tests for stop errors and the API key check (sprint-9 / FEAT-019 / TASK-9-01).

A dead key (401), no permission (403), no credit balance (400 "credit balance") or a rate limit (429) means every
further call fails too: bulk jobs (score-only and full), single-session pinned runs (runs.run_for_session) and the
Start pipeline job (jobs.start / runs.start) stop as "partial" with stop_error, and no further video is started.
A 529 overloaded stays a per-video error. llm.check_key uses only the free Models API.

Reuses the isolated env of tests/test_bulk_runs_offline.py (temp uploads/, fake Anthropic client, vision counter,
Whisper / ffmpeg / download forbidden). No key, network or real model call.
"""

import json
import time
from types import SimpleNamespace

import anthropic
import httpx
import pytest

from app import jobs, llm, runs
from app import score_only as so
from tests.test_bulk_runs_offline import (  # noqa: F401  (env is a fixture)
    CHOICE, OPEN, OTHER, S1, S2, VIDEOS, _sj, _start, _wait_idle, env)

URL = "https://api.anthropic.com/v1/messages"


def _resp(status, headers=None, url=URL):
    return httpx.Response(status, request=httpx.Request("POST", url), headers=headers or {})


def _dead_key():
    return anthropic.AuthenticationError("invalid x-api-key", response=_resp(401), body=None)


def _forbidden():
    return anthropic.PermissionDeniedError("permission denied", response=_resp(403), body=None)


def _no_credit():
    return anthropic.BadRequestError("Your credit balance is too low to access the Anthropic API.",
                                     response=_resp(400), body=None)


def _rate_limit(retry_after="120"):
    return anthropic.RateLimitError("rate limited", response=_resp(429, {"retry-after": retry_after}), body=None)


def _overloaded():
    return anthropic.OverloadedError("Overloaded", response=_resp(529), body=None)


STOPS = {"401": (_dead_key, "ProviderAuthError"), "403": (_forbidden, "ProviderAuthError"),
         "credit": (_no_credit, "ProviderAuthError"), "429": (_rate_limit, "RateLimited")}


@pytest.mark.parametrize("kind", sorted(STOPS))
def test_stop_errors_401_permission_credit_ratelimit_stop_bulk_and_single_session(env, kind):
    make, name = STOPS[kind]
    assert name in so.STOP_ERRORS
    # bulk, score-only: the first failing call stops the job; S2 never starts
    env.msgs.fail.update({(s, v): make() for s in (S1, S2, OPEN) for v in VIDEOS})
    job = _start()
    j = jobs.read_job(job["job_id"])
    assert env.msgs.pairs() == [(S1, "v1")]
    assert (j["status"], j["stop_error"]) == ("partial", name)
    assert j["sessions"][S1]["status"] == "partial" and j["sessions"][S2]["status"] == "pending"
    # bulk, full: same, and the run record carries stop_error
    env.msgs.calls.clear()
    job = _start(mode="full")
    j = jobs.read_job(job["job_id"])
    assert env.msgs.pairs() == [(S1, "v1")]
    assert (j["status"], j["stop_error"]) == ("partial", name) and j["sessions"][S2]["status"] == "pending"
    run = _sj(S1)["run"]
    assert (run["status"], run["stop_error"], run["scored"], run["errors"]) == ("partial", name, 0, 1)
    # single session, pinned (runs.run_for_session): stops after the first video
    env.msgs.calls.clear()
    res = runs.run_for_session(S2, "P6", OTHER["provider"], OTHER["model"])
    assert env.msgs.pairs() == [(S2, "v1")]
    assert (res["run"]["status"], res["run"]["stop_error"]) == ("partial", name)
    assert _sj(res["session_id"])["run"]["stop_error"] == name
    # single session, Start pipeline (runs.start -> jobs.start on the open session)
    env.msgs.calls.clear()
    out = runs.start(prompt_id="P6")
    _wait_idle()
    assert out["session_id"] == OPEN and env.msgs.pairs() == [(OPEN, "v1")]
    snap = jobs.snapshot()
    assert snap["stop_error"] == name
    assert snap["videos"]["v1"]["state"] == "error"
    assert {snap["videos"][v]["state"] for v in ("v2", "v3")} == {"stopped"}
    run = _sj(OPEN)["run"]
    assert (run["status"], run["stop_error"], run["scored"]) == ("partial", name, 0)


def test_overloaded_529_does_not_stop(env):
    assert "OverloadedError" not in so.STOP_ERRORS and so.stop_error(_overloaded()) is None
    env.msgs.fail[(S1, "v1")] = _overloaded()
    job = _start()                                                   # score-only bulk
    j = jobs.read_job(job["job_id"])
    assert len(env.msgs.calls) == 6 and j["stop_error"] is None      # every video of both sessions was tried
    assert j["sessions"][S1]["status"] == "partial" and j["sessions"][S2]["status"] == "done"
    env.msgs.calls.clear()
    res = runs.run_for_session(S2, "P6", OTHER["provider"], OTHER["model"])
    assert len(env.msgs.calls) == 3 and res["run"]["status"] == "done" and "stop_error" not in res["run"]
    env.msgs.calls.clear()
    env.msgs.fail[(OPEN, "v1")] = _overloaded()
    runs.start(prompt_id="P6")
    _wait_idle()
    assert [v for _, v in env.msgs.pairs()] == list(VIDEOS) and jobs.snapshot()["stop_error"] is None
    run = _sj(OPEN)["run"]
    assert run["status"] == "partial" and run["errors"] == 1 and run["scored"] == 2 and "stop_error" not in run


def test_ratelimited_stores_resets_at(env):
    later = int(time.time()) + 7200
    # an Anthropic 429 becomes RateLimited with resets_at from retry-after
    t0 = time.time()
    with pytest.raises(llm.RateLimited) as e:
        env.msgs.fail[(OPEN, "v1")] = _rate_limit("60")
        llm.complete("Video ID: v1", choice=CHOICE)
    assert t0 + 59 <= e.value.resets_at <= time.time() + 61
    # bulk, score-only and full: job.json resets_at
    env.msgs.fail.clear()
    env.msgs.fail[(S1, "v1")] = llm.RateLimited("usage limit", later)
    job = _start()
    j = jobs.read_job(job["job_id"])
    assert (j["stop_error"], j["resets_at"]) == ("RateLimited", later)
    assert jobs.snapshot()["bulk"]["resets_at"] == later
    job = _start(mode="full")
    j = jobs.read_job(job["job_id"])
    assert (j["stop_error"], j["resets_at"]) == ("RateLimited", later)
    assert (_sj(S1)["run"]["stop_error"], _sj(S1)["run"]["resets_at"]) == ("RateLimited", later)
    # single session: run record resets_at
    env.msgs.fail[(S2, "v1")] = llm.RateLimited("usage limit", later)
    res = runs.run_for_session(S2, "P6", OTHER["provider"], OTHER["model"])
    assert (res["run"]["stop_error"], res["run"]["resets_at"]) == ("RateLimited", later)
    # a resume clears them
    env.msgs.fail.clear()
    jobs.resume_bulk(job["job_id"], background=False)
    j = jobs.read_job(job["job_id"])
    assert j["status"] == "done" and (j["stop_error"], j["resets_at"]) == (None, None)
    env.msgs.fail[(OPEN, "v1")] = llm.RateLimited("usage limit", later)
    runs.start(prompt_id="P6")
    _wait_idle()
    assert jobs.snapshot()["resets_at"] == later
    run = _sj(OPEN)["run"]
    assert (run["stop_error"], run["resets_at"]) == ("RateLimited", later)
    json.dumps(run)                                                  # stays plain JSON


class _Models:
    def __init__(self, exc=None):
        self.exc, self.calls = exc, []

    def list(self, **kw):
        self.calls.append(("list", kw))
        if self.exc:
            raise self.exc
        return iter([SimpleNamespace(id="claude-opus-5-5")])

    def retrieve(self, model):
        self.calls.append(("retrieve", model))
        if self.exc:
            raise self.exc
        return SimpleNamespace(id=model)


class _NoMessages:
    def __init__(self):
        self.calls = 0

    def create(self, **kw):
        self.calls += 1
        raise AssertionError("check_key must not make a paid call")

    stream = create


def test_check_key_dead_key(monkeypatch):
    monkeypatch.setattr(llm, "unavailable_reason", lambda p: None)
    msgs = _NoMessages()
    dead = _Models(anthropic.AuthenticationError("invalid x-api-key",
                                                 response=_resp(401, url="https://api.anthropic.com/v1/models"),
                                                 body=None))
    monkeypatch.setattr(llm, "client", lambda: SimpleNamespace(models=dead, messages=msgs))
    why = llm.check_key("anthropic")
    assert why and "401" in why and "invalid x-api-key" in why
    assert llm.check_key("anthropic", "claude-opus-5-5")
    assert [c[0] for c in dead.calls] == ["list", "retrieve"] and msgs.calls == 0
    ok = _Models()
    monkeypatch.setattr(llm, "client", lambda: SimpleNamespace(models=ok, messages=msgs))
    assert llm.check_key("anthropic") is None and llm.check_key("anthropic", "claude-opus-5-5") is None
    assert msgs.calls == 0
    for p in ("claude_code", "ollama", "openai_compatible"):           # no key to check
        assert llm.check_key(p) is None
    monkeypatch.setattr(llm, "unavailable_reason", lambda p: "ANTHROPIC_API_KEY is not set")
    assert llm.check_key("anthropic") == "ANTHROPIC_API_KEY is not set"
    assert msgs.calls == 0


def test_api_key_not_in_claude_code_env(monkeypatch, tmp_path):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-dead-key-for-test")
    monkeypatch.setenv("ANTHROPIC_AUTH_TOKEN", "tok")
    monkeypatch.setenv("CLAUDECODE", "1")
    env = llm._cc_env()
    assert not any(k.startswith("ANTHROPIC") or k.startswith("CLAUDE") for k in env)
    assert "sk-ant-dead-key-for-test" not in json.dumps(env)
    seen = []                                                         # and the subprocess really gets that env
    binary = tmp_path / "claude"
    binary.write_text("#!/bin/sh\n")
    monkeypatch.setattr(llm.config, "CLAUDE_CODE_BIN", str(binary))

    def run(cmd, env=None, **kw):
        seen.append(env)
        out = json.dumps({"type": "result", "subtype": "success", "is_error": False, "result": "ok",
                          "stop_reason": "end_turn", "usage": {"input_tokens": 1, "output_tokens": 1}})
        return SimpleNamespace(stdout=out + "\n", stderr="", returncode=0)
    monkeypatch.setattr(llm, "subprocess", SimpleNamespace(run=run, TimeoutExpired=TimeoutError))
    llm.complete("hi", choice={"provider": "claude_code", "model": "claude-opus-5-5"})
    assert seen and "ANTHROPIC_API_KEY" not in seen[0] and "sk-ant-dead-key-for-test" not in json.dumps(seen[0])
