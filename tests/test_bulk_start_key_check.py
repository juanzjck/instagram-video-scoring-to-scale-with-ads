"""Offline tests for BUG-005 / TASK-10-02: POST /api/bulk runs the free key check (llm.check_key, fake Models API)
after the confirm gate and BEFORE the job takes the one-job slot, with the same 422 key_rejected shape as a resume.
claude_code / ollama have no key to check; GET /api/bulk/plan never calls the Models API.

Reuses tests/test_bulk_runs_offline.py's env (temp uploads/, fake Anthropic messages + models with a `dead` switch,
vision counter). No key, network or real model call; never data/users.json.
"""

import anthropic
import httpx
from fastapi.testclient import TestClient

from app import jobs, llm
from app import prompt_versions as pv
from app.main import app
from tests.test_bulk_runs_offline import (  # noqa: F401  (env / real_auth are fixtures)
    ADMIN, CHOICE, REPLY, S1, _body, _client, _plan_q, _tree, env, real_auth)


def _dead():
    r = httpx.Response(401, request=httpx.Request("GET", "https://api.anthropic.com/v1/models"))
    return anthropic.AuthenticationError("invalid x-api-key", response=r, body=None)


def _stub_adapter(monkeypatch, provider):
    calls = []
    monkeypatch.setitem(llm._ADAPTERS, provider, lambda model, content, *a: (
        calls.append(model) or {"text": REPLY, "input_tokens": 1, "output_tokens": 1, "stop_reason": "end_turn"}))
    return calls


def test_bulk_start_paid_dead_key_422_before_slot(env, real_auth):
    pv.listing()                                                                    # library init is not the start's write
    env.models.dead = _dead()
    before = _tree(env.up)
    c = _client(ADMIN)
    r = c.post("/api/bulk", json=_body(provider=CHOICE["provider"], model=CHOICE["model"], mode="score_only"))
    assert r.status_code == 409 and r.json()["detail"]["code"] == "confirm_required"
    assert env.models.calls == []                                                   # confirm gate comes first
    r = c.post("/api/bulk", json=_body(provider=CHOICE["provider"], model=CHOICE["model"], mode="score_only",
                                       confirm=True))
    assert r.status_code == 422, r.text
    d = r.json()["detail"]
    assert d["code"] == "key_rejected" and "invalid x-api-key" in d["message"]
    assert d["preview"]["settings"]["provider"] == "anthropic" and d["preview"]["paid"] is True
    assert env.models.calls == [("retrieve", CHOICE["model"])]
    assert env.msgs.calls == [] and env.calls["vision"] == [] and not jobs.running()
    assert not (env.up / "_bulk").exists() and _tree(env.up) == before and jobs.list_jobs() == []


def test_bulk_start_claude_code_no_key_check(env, monkeypatch):
    c = TestClient(app)
    pv.listing()
    env.models.dead = _dead()                                                       # would reject if it were called
    for provider in ("claude_code", "ollama"):
        calls = _stub_adapter(monkeypatch, provider)
        r = c.post("/api/bulk", json=_body(session_ids=[S1], provider=provider, model="claude-opus-5-5"))
        assert r.status_code == 200, (provider, r.text)
        jobs.wait_bulk(10)
        assert jobs.read_job(r.json()["job_id"])["status"] == "done"
        assert calls == ["claude-opus-5-5"] * 3
    assert env.models.calls == [] and env.msgs.calls == []


def test_bulk_plan_makes_no_key_call(env):
    c = TestClient(app)
    pv.listing()
    env.models.dead = _dead()
    before = _tree(env.up)
    for mode in ("full", "score_only"):
        r = c.get("/api/bulk/plan", params=_plan_q(provider=CHOICE["provider"], model=CHOICE["model"], mode=mode))
        assert r.status_code == 200, r.text
        assert r.json()["paid"] is True
    assert env.models.calls == [] and env.msgs.calls == [] and _tree(env.up) == before


def test_bulk_start_paid_good_key_starts(env):
    c = TestClient(app)
    pv.listing()
    r = c.post("/api/bulk", json=_body(provider=CHOICE["provider"], model=CHOICE["model"], mode="score_only",
                                       confirm=True))
    assert r.status_code == 200, r.text
    jobs.wait_bulk(10)
    assert jobs.read_job(r.json()["job_id"])["status"] == "done"
    assert env.models.calls == [("retrieve", CHOICE["model"])]                      # one free check, then the job
    assert len(env.msgs.calls) == 6
