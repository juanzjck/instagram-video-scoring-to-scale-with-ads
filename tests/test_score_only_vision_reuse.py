"""Offline tests for cross-provider same-model vision feature reuse in score-only.

Reuses the fixtures/fakes in tests/test_bulk_runs_offline.py, tests/test_mixed_runs.py,
tests/test_score_only_core.py, and tests/test_score_only.py. No key, network, or real model call.
"""

import json
import shutil

import pytest

from app import config, jobs, llm, pipeline
from app import score_only as so
from tests.test_bulk_runs_offline import (  # noqa: F401
    CHOICE, OPEN, S1, S2, VIDEOS, _body, _client, _digest, _tree, env)
from tests.test_claude_code import cli  # noqa: F401
from tests.test_mixed_runs import API, CC, _slug_dir, cc  # noqa: F401
from tests.test_score_only import SRC as CLI_SRC, _answers as _cli_answers, _argv, _scorer, _so, src  # noqa: F401


def test_score_only_reuses_same_model_features_from_other_provider(env, cc):  # noqa: F811
    """New score-only bulk job on claude_code reuses same-model features cached under anthropic,
    with zero vision calls and `features_provider` provenance on every answers.jsonl line."""
    for v in VIDEOS:
        assert not _slug_dir(S1, v, CC).exists()
    r = _client().post("/api/bulk", json=_body(session_ids=[S1], provider="claude_code",
                                               model=CHOICE["model"], mode="score_only"))
    assert r.status_code == 200, r.text
    jobs.wait_bulk(10)
    jid = r.json()["job_id"]
    j = jobs.read_job(jid)
    assert j["status"] == "done"
    assert j["sessions"][S1]["vision_reused_from"] == ["anthropic"]
    assert env.calls["vision"] == [] and env.calls["forbidden"] == 0
    assert cc.pairs() == [(S1, "v1"), (S1, "v2"), (S1, "v3")]
    assert env.msgs.calls == []
    lines = so.read_answers(so.answers_path(jid, S1))
    assert len(lines) == 3
    for a in lines:
        assert a["provider"] == "claude_code"
        assert a["model"] == CHOICE["model"]
        assert a["features_provider"] == "anthropic"
        assert a["status"] == "done"


def test_score_only_other_model_features_not_reused(env, cc):  # noqa: F811
    """Features for a different model id are never reused; still 409 missing_features."""
    other_model = "claude-sonnet-4-6"
    for v in VIDEOS:
        assert _slug_dir(S1, v, API).is_dir()  # has claude-opus-5-5 only
    assert so.missing_features(S1, "claude_code", other_model) == list(VIDEOS)
    p = _client().get("/api/bulk/plan", params={
        "session_ids": [S1], "prompt_id": "P6", "provider": "claude_code",
        "model": other_model, "mode": "score_only",
    }).json()
    assert not p["can_start"]
    assert p["blocking"][0]["code"] == "missing_features"
    assert p["blocking"][0]["videos"] == list(VIDEOS)
    r = _client().post("/api/bulk", json=_body(session_ids=[S1], provider="claude_code",
                                               model=other_model, mode="score_only"))
    assert r.status_code == 409 and r.json()["detail"]["code"] == "missing_features"
    assert r.json()["detail"]["missing"] == {S1: list(VIDEOS)}
    assert cc.calls == [] and env.msgs.calls == [] and env.calls["vision"] == []


def test_score_only_reuse_writes_nothing_in_session(env, cc):  # noqa: F811
    """Cross-provider feature reuse is strictly read-only: session folder bytes are unchanged."""
    before = _tree(env.up / S1)
    before_bytes = _digest(env.up / S1)
    res = so.score_session("bulk-20261128-000001", S1, "P6", "claude_code", CHOICE["model"])
    assert res["done"] == 3 and res["vision_reused_from"] == ["anthropic"]
    assert _tree(env.up / S1) == before
    assert _digest(env.up / S1) == before_bytes
    assert not _slug_dir(S1, "v1", CC).exists()


def test_bulk_resume_switch_to_claude_code_uses_anthropic_features(env, cc):  # noqa: F811
    """A score-only bulk job stopped on anthropic (e.g. ProviderAuthError) resumes on claude_code
    reusing anthropic's same-model features: no missing_features blocking, only missing videos scored."""
    env.msgs.fail[(S1, "v2")] = llm.ProviderAuthError("credit balance too low")
    job = jobs.start_bulk([S1], "P6", *API.values(), "score_only", background=False)
    env.msgs.fail.clear()
    env.msgs.calls.clear()
    jid = job["job_id"]
    assert jobs.read_job(jid)["stop_error"] == "ProviderAuthError"
    assert so.done_videos(jid, S1) == {"v1"}

    before = _tree(env.up / S1)
    plan = _client().get(f"/api/bulk/{jid}/resume/plan", params={"provider": "claude_code"}).json()
    assert plan["can_start"] is True
    assert plan["blocking"] == []
    assert plan["action"] == "mixed"
    assert plan["calls"] == {"vision": 0, "scoring": 2, "total": 2}
    assert plan["sessions"][0]["vision_reused_from"] == ["anthropic"]
    assert "vision reused from anthropic" in plan["confirm_text"].lower()

    r = _client().post(f"/api/bulk/{jid}/resume", json={"provider": "claude_code"})
    assert r.status_code == 200, r.text
    jobs.wait_bulk(10)

    assert cc.pairs() == [(S1, "v2"), (S1, "v3")]
    assert env.msgs.calls == [] and env.calls["vision"] == []
    assert _tree(env.up / S1) == before

    lines = so.read_answers(so.answers_path(jid, S1))
    done_lines = [a for a in lines if a["status"] == "done"]
    assert [(a["video_id"], a["provider"], a["features_provider"]) for a in done_lines] == [
        ("v1", "anthropic", "anthropic"),
        ("v2", "claude_code", "anthropic"),
        ("v3", "claude_code", "anthropic"),
    ]
    j = jobs.read_job(jid)
    assert j["status"] == "done" and j["mixed"] is True
    assert j["sessions"][S1]["vision_reused_from"] == ["anthropic"]


def test_cli_score_only_strict_without_flag(src, cli):  # noqa: F811
    """scripts/score_only.py keeps strict per-provider behaviour unless --reuse-vision is passed."""
    cli_mod = _so()
    for v in VIDEOS:
        cc_dir = src / CLI_SRC / "runs" / v / "llm" / pipeline.llm_slug({"provider": "claude_code", "model": "claude-opus-5-5"})
        api_dir = src / CLI_SRC / "runs" / v / "llm" / pipeline.llm_slug({"provider": "anthropic", "model": "claude-opus-5-5"})
        shutil.move(str(cc_dir), str(api_dir))
    fake = cli(_scorer)
    with pytest.raises(SystemExit, match="v1"):
        cli_mod.main(_argv("--with-p5", runs=1))
    assert fake.calls == []

    r = cli_mod.main(_argv("--with-p5", "--reuse-vision", runs=1))
    assert r["runs"]["done"] == 1
    assert len(fake.calls) == 6
    p6_rows = [a for a in _cli_answers(src) if a["kind"] == "p6"]
    assert len(p6_rows) == 3 and all(a["features_provider"] == "anthropic" for a in p6_rows)


def test_plan_reports_vision_reused_from(env, cc, monkeypatch):  # noqa: F811
    """Both bulk_plan and bulk_resume_plan report vision_reused_from per session and in confirm_text,
    and respect deterministic prefer order when multiple providers hold same-model features."""
    ol = {"provider": "ollama", "model": CHOICE["model"]}
    for v in VIDEOS:
        d = _slug_dir(S1, v, ol)
        d.mkdir(parents=True)
        shutil.copy2(_slug_dir(S1, v, API) / "features.json", d / "features.json")

    plan = jobs.bulk_plan([S1, S2], "P6", "claude_code", CHOICE["model"], mode="score_only")
    assert plan["can_start"] is True
    by_sid = {x["session_id"]: x for x in plan["sessions"]}
    assert by_sid[S1]["vision_reused_from"] == ["anthropic"]  # sorted: anthropic < ollama
    assert by_sid[S2]["vision_reused_from"] == ["anthropic"]
    assert "vision reused from anthropic" in plan["confirm_text"].lower()

    with config.pinned(so.session_paths(S1)):
        feats, src_prov = so.features_for("v1", CC, prefer=("ollama",))
        assert feats is not None and src_prov == "ollama"

    # A job started on ollama and cancelled after v1: resume plan on claude_code prefers earlier pass ("ollama")
    monkeypatch.setitem(llm._ADAPTERS, "ollama", lambda model, content, *a: (
        jobs.cancel_bulk() if config.DATASET_ID == S1 else None,
        {"text": "VERDICT: SCALE\nSCORE: 72\nSCORE_RANGE: 65-80\nCONFIDENCE: MEDIUM\nREASONS:\n1. a\n2. b\n3. c\n",
         "input_tokens": 1, "output_tokens": 1, "stop_reason": "end_turn"},
    )[1])
    job = jobs.start_bulk([S1, S2], "P6", "ollama", CHOICE["model"], "score_only", background=False)
    assert job["status"] == "partial"

    rplan = jobs.bulk_resume_plan(job["job_id"], provider="claude_code")
    r_by = {x["session_id"]: x for x in rplan["sessions"]}
    assert r_by[S1]["vision_reused_from"] == ["ollama"]
    assert r_by[S2]["vision_reused_from"] == ["anthropic"]
    assert "vision reused from anthropic, ollama" in rplan["confirm_text"].lower()
