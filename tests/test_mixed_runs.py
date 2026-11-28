"""Offline tests for mixed runs (sprint-9 / FEAT-019 / TASK-9-02): an unfinished run resumed with the same prompt and the
same model id on another provider (runs.run_for_session(allow_switch=True)) stays the same run, marked mixed, with one
pass per provider; only videos with no answer from any pass call the new adapter; vision features are copied across
provider slugs, score answers never; a different model id still makes a child; the open session never changes; every run
records its passes; pipeline.video_choice / stage_path / load_run resolve each video from the provider that scored it.

Reuses the isolated env of tests/test_bulk_runs_offline.py (temp uploads/, fake Anthropic client recording
(session, video), vision counter, Whisper / ffmpeg / download forbidden) plus a fake `claude -p` subprocess that records
(session, video) the same way. No key, network or real model call.
"""

import json
import re
import subprocess
import time
from types import SimpleNamespace

import pytest

from app import config, llm, pipeline, runs
from tests.test_bulk_runs_offline import (  # noqa: F401  (env is a fixture)
    OPEN, REPLY, S1, S2, VIDEOS, _digest, _sj, _wait_idle, env)
from tests.test_claude_code import _events

API = {"provider": "anthropic", "model": "claude-opus-5-5"}
CC = {"provider": "claude_code", "model": "claude-opus-5-5"}          # same model id, another provider


def _limit():
    return llm.RateLimited("usage limit reached", int(time.time()) + 7200)


class FakeCC:
    """Stands in for subprocess.run of `claude -p`: records (session, video); fail: (session, video) -> exception."""

    def __init__(self):
        self.calls, self.fail = [], {}

    def run(self, cmd, input=None, capture_output=None, text=None, cwd=None, env=None, timeout=None):
        msg = json.loads(input)["message"]["content"]
        body = " ".join(b.get("text", "") for b in msg if b.get("type") == "text")
        vid = (re.findall(r"Video ID: (\w+)", body) or [None])[-1]
        sid = config.DATASET_ID
        self.calls.append((sid, vid, cmd[cmd.index("--model") + 1]))
        if (sid, vid) in self.fail:
            raise self.fail[(sid, vid)]
        return subprocess.CompletedProcess(cmd, 0, _events(REPLY), "")

    def pairs(self):
        return [(s, v) for s, v, _ in self.calls]


@pytest.fixture
def cc(env, monkeypatch, tmp_path):                                       # noqa: F811
    binary = tmp_path / "claude"
    binary.write_text("#!/bin/sh\n")
    monkeypatch.setattr(config, "CLAUDE_CODE_BIN", str(binary))
    fake = FakeCC()
    monkeypatch.setattr(llm, "subprocess", SimpleNamespace(run=fake.run, TimeoutExpired=subprocess.TimeoutExpired))
    return fake


def _slug_dir(sid, vid, choice):
    return config.UPLOADS / sid / "runs" / vid / "llm" / pipeline.llm_slug(choice)


def _partial_on_api(env, sid=S1):                                         # noqa: F811
    """Run 001 on anthropic: v1 scored, v2 hits a usage limit (stop), v3 never starts."""
    env.msgs.fail[(sid, "v2")] = _limit()
    out = runs.run_for_session(sid, "P6", *API.values())
    env.msgs.fail.clear()
    assert out["run"]["status"] == "partial" and out["run"]["scored"] == 1 and not out["created_child"]
    return out["run"]


# ---------------------------------------------------------------- the switch

def test_resume_switch_same_model_is_mixed_same_run_n(env, cc):             # noqa: F811
    first = _partial_on_api(env)
    out = runs.run_for_session(S1, "P6", *CC.values(), allow_switch=True)
    rec = out["run"]
    assert out["session_id"] == S1 and out["created_child"] is False
    assert (rec["n"], rec["status"], rec["scored"], rec["errors"]) == (first["n"], "done", 3, 0)
    assert rec["mixed"] is True and (rec["provider"], rec["model"]) == ("claude_code", "claude-opus-5-5")
    assert [(p["provider"], p["model"], p["videos"]) for p in rec["passes"]] == [
        ("anthropic", "claude-opus-5-5", ["v1"]), ("claude_code", "claude-opus-5-5", ["v2", "v3"])]
    assert all(p["started_at"] and p["finished_at"] for p in rec["passes"])
    assert rec["video_provider"] == {"v1": "anthropic", "v2": "claude_code", "v3": "claude_code"}
    assert "stop_error" not in rec and _sj(S1)["run"] == rec and "collection" not in _sj(S1)
    assert _sj(S1)["llm"] == CC                                            # the session follows the latest pass
    # the per-video lookup: each video from the provider that scored it
    with config.pinned(config.session_paths(S1)):
        assert [pipeline.video_choice(v)["provider"] for v in VIDEOS] == ["anthropic", "claude_code", "claude_code"]
        assert pipeline.stage_path("v1", "score_p6").parent.name == pipeline.llm_slug(API)
        assert pipeline.stage_path("v2", "score_p6").parent.name == pipeline.llm_slug(CC)
        assert all((pipeline.load_run(v, "score_p6") or {}).get("verdict") for v in VIDEOS)
        assert pipeline.load("v1", "score_p6") is None                     # the plain reader would miss it
        assert pipeline.video_choice("v1", stage="score_p5") == CC         # other stages: the session's model
    # read by path from outside the session (no pin): pass its run and a default
    assert pipeline.video_choice("v1", rec, default=CC) == API and pipeline.video_choice("v9", rec, default=CC) == CC
    assert pipeline.video_choice("v1", dict(rec, mixed=False), default=CC) == CC
    # resuming a done run is a child, never another pass
    again = runs.run_for_session(S1, "P6", *API.values(), allow_switch=True)
    assert again["created_child"] is True and _sj(S1)["run"] == rec


def test_resume_switch_calls_cc_adapter_not_anthropic(env, cc):              # noqa: F811
    _partial_on_api(env)
    assert env.msgs.pairs() == [(S1, "v1"), (S1, "v2")] and cc.calls == []
    runs.run_for_session(S1, "P6", *CC.values(), allow_switch=True)
    assert cc.pairs() == [(S1, "v2"), (S1, "v3")]                          # only the videos with no answer yet
    assert {m for _, _, m in cc.calls} == {"claude-opus-5-5"}
    assert env.msgs.pairs() == [(S1, "v1"), (S1, "v2")]                    # no further Anthropic call


def test_resume_switch_calls_anthropic_adapter_not_cc(env, cc):              # noqa: F811
    cc.fail[(S1, "v1")] = RuntimeError("one bad answer")                   # a per-video error, the run goes on
    cc.fail[(S1, "v3")] = _limit()
    first = runs.run_for_session(S1, "P6", *CC.values())
    assert (first["run"]["status"], first["run"]["scored"], first["run"]["stop_error"]) == ("partial", 1, "RateLimited")
    assert cc.pairs() == [(S1, "v1"), (S1, "v2"), (S1, "v3")] and env.msgs.calls == []
    out = runs.run_for_session(S1, "P6", *API.values(), allow_switch=True)
    rec = out["run"]
    assert env.msgs.pairs() == [(S1, "v1"), (S1, "v3")] and len(cc.calls) == 3
    assert out["created_child"] is False and rec["n"] == 1 and rec["mixed"] is True and rec["status"] == "done"
    assert rec["video_provider"] == {"v1": "anthropic", "v2": "claude_code", "v3": "anthropic"}
    assert [p["videos"] for p in rec["passes"]] == [["v2"], ["v1", "v3"]]
    assert "stop_error" not in rec and "resets_at" not in rec


def test_switch_leaves_other_provider_cache_untouched(env, cc):              # noqa: F811
    _partial_on_api(env)
    before = {v: _digest(_slug_dir(S1, v, API)) for v in VIDEOS}
    runs.run_for_session(S1, "P6", *CC.values(), allow_switch=True)
    assert {v: _digest(_slug_dir(S1, v, API)) for v in VIDEOS} == before   # byte-identical, nothing added
    assert all((_slug_dir(S1, v, CC) / "score_p6.json").is_file() for v in ("v2", "v3"))


def test_features_copied_scores_not_copied(env, cc):                        # noqa: F811
    _partial_on_api(env)
    assert env.calls["vision"] == []                                       # S1 has anthropic features cached
    out = runs.run_for_session(S1, "P6", *CC.values(), allow_switch=True)
    assert env.calls["vision"] == [] and out["run"]["vision_reused"] is True   # vision not redone on claude_code
    for v in VIDEOS:
        src, dst = _slug_dir(S1, v, API) / "features.json", _slug_dir(S1, v, CC) / "features.json"
        assert dst.read_bytes() == src.read_bytes()
    assert not (_slug_dir(S1, "v1", CC) / "score_p6.json").exists()        # v1's answer stays where it was made
    assert sorted(p.name for p in _slug_dir(S1, "v1", CC).iterdir()) == ["features.json"]


def test_resume_switch_other_model_creates_child(env, cc):                  # noqa: F811
    first = _partial_on_api(env)
    out = runs.run_for_session(S1, "P6", "claude_code", "claude-sonnet-5-5", allow_switch=True)
    assert out["created_child"] is True and out["session_id"] != S1
    rec = out["run"]
    assert rec["n"] == 2 and rec["mixed"] is False and rec["vision_reused"] is False
    assert [p["provider"] for p in rec["passes"]] == ["claude_code"] and rec["passes"][0]["videos"] == list(VIDEOS)
    assert cc.pairs() == [(out["session_id"], v) for v in VIDEOS]
    assert _sj(S1)["run"] == first                                         # the unfinished run is left as it is


def test_allow_switch_false_keeps_child_behaviour(env, cc):                 # noqa: F811
    first = _partial_on_api(env)
    out = runs.run_for_session(S1, "P6", *CC.values())                    # same model id, but no allow_switch
    assert out["created_child"] is True and out["run"]["n"] == 2 and out["run"]["mixed"] is False
    assert cc.pairs() == [(out["session_id"], v) for v in VIDEOS]          # a fresh run scores everything
    assert _sj(S1)["run"] == first and _sj(S1).get("llm") in (None, API)        # the source keeps its run and model


def test_switch_needs_the_same_prompt_text(env, cc, monkeypatch):           # noqa: F811
    first = _partial_on_api(env)
    s = _sj(S1)
    s["run"] = dict(first, prompt_sha256="0" * 64)                         # the run was made from another P6 text
    (config.UPLOADS / S1 / "session.json").write_text(json.dumps(s))
    out = runs.run_for_session(S1, "P6", *CC.values(), allow_switch=True)
    assert out["created_child"] is True


def test_open_session_unchanged_after_resume(env, cc):                      # noqa: F811
    _partial_on_api(env)
    sj = (config.UPLOADS / OPEN / "session.json").read_bytes()
    runs_before = _digest(config.UPLOADS / OPEN / "runs")
    runs.run_for_session(S1, "P6", *CC.values(), allow_switch=True)
    assert config.DATASET_ID == OPEN and config.DATA == (config.UPLOADS / OPEN).resolve()
    assert (config.UPLOADS / OPEN / "session.json").read_bytes() == sj
    assert _digest(config.UPLOADS / OPEN / "runs") == runs_before
    assert config.llm_choice() == config.resolve_llm(None)                 # the open session's model untouched


def test_crashed_pass_answers_are_not_resent(env, cc):                      # noqa: F811
    """A pass that died mid-run (server stop) left answers its record does not list: they are still not re-scored."""
    _partial_on_api(env)
    s = _sj(S1)
    s["run"] = dict(s["run"], video_provider={}, passes=[dict(s["run"]["passes"][0], videos=[])])
    (config.UPLOADS / S1 / "session.json").write_text(json.dumps(s))
    rec = runs.run_for_session(S1, "P6", *CC.values(), allow_switch=True)["run"]
    assert cc.pairs() == [(S1, "v2"), (S1, "v3")] and rec["video_provider"]["v1"] == "anthropic"


# ---------------------------------------------------------------- plain runs

def test_plain_run_records_first_pass(env, cc):                              # noqa: F811
    rec = runs.run_for_session(S2, "P6", *API.values())["run"]
    assert rec["mixed"] is False and len(rec["passes"]) == 1
    p = rec["passes"][0]
    assert (p["provider"], p["model"], p["videos"]) == ("anthropic", "claude-opus-5-5", list(VIDEOS))
    assert p["started_at"] == rec["started_at"] and p["finished_at"]
    assert rec["video_provider"] == dict.fromkeys(VIDEOS, "anthropic")
    with config.pinned(config.session_paths(S2)):                           # unmixed: the lookup is the session model
        assert all(pipeline.video_choice(v) == config.llm_choice() for v in VIDEOS)
    # a same-provider resume is a second pass of the same provider: not mixed, only the missing video in it
    env.msgs.fail[(S1, "v2")] = RuntimeError("one bad answer")
    runs.run_for_session(S1, "P6", *API.values())
    env.msgs.fail.clear()
    env.msgs.calls.clear()
    rec = runs.run_for_session(S1, "P6", *API.values())["run"]
    assert env.msgs.pairs() == [(S1, "v2")] and rec["status"] == "done" and rec["n"] == 1
    assert rec["mixed"] is False and [p["videos"] for p in rec["passes"]] == [["v1", "v3"], ["v2"]]
    # Start pipeline (runs.start on the open session) records its pass too
    out = runs.start(prompt_id="P6")
    _wait_idle()
    run = _sj(OPEN)["run"]
    assert out["session_id"] == OPEN and run["status"] == "done" and run["mixed"] is False
    assert [(p["provider"], p["videos"]) for p in run["passes"]] == [("anthropic", list(VIDEOS))]
    assert run["passes"][0]["finished_at"]


def test_legacy_record_without_passes_becomes_a_pass_on_resume(env, cc):    # noqa: F811
    first = _partial_on_api(env)
    s = _sj(S1)
    s["run"] = {k: v for k, v in first.items() if k not in ("passes", "video_provider", "mixed")}
    (config.UPLOADS / S1 / "session.json").write_text(json.dumps(s))
    rec = runs.run_for_session(S1, "P6", *CC.values(), allow_switch=True)["run"]
    assert [(p["provider"], p["videos"]) for p in rec["passes"]] == [("anthropic", ["v1"]), ("claude_code", ["v2", "v3"])]
    assert cc.pairs() == [(S1, "v2"), (S1, "v3")]


def test_start_pipeline_resume_of_mixed_run_calls_only_missing(env, cc):     # noqa: F811
    _partial_on_api(env, OPEN)                                             # the open session's own run, pinned
    cc.fail[(OPEN, "v3")] = _limit()
    rec = runs.run_for_session(OPEN, "P6", *CC.values(), allow_switch=True)["run"]
    assert rec["mixed"] and rec["status"] == "partial" and rec["video_provider"] == {"v1": "anthropic", "v2": "claude_code"}
    cc.fail.clear()
    cc.calls.clear()
    env.msgs.calls.clear()
    assert runs.plan("P6")["action"] == "resume"                           # the session's llm follows the latest pass
    runs.start(prompt_id="P6")
    _wait_idle()
    run = _sj(OPEN)["run"]
    assert cc.pairs() == [(OPEN, "v3")] and env.msgs.calls == []          # v1 stays anthropic's, v2 cached on cc
    assert (run["n"], run["status"], run["scored"], run["mixed"]) == (1, "done", 3, True)
    assert run["video_provider"] == {"v1": "anthropic", "v2": "claude_code", "v3": "claude_code"}
    assert [p["provider"] for p in run["passes"]] == ["anthropic", "claude_code", "claude_code"]
