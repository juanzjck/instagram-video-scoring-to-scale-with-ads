"""Offline tests for app/score_only.py (strict score-only core used by bulk runs, FEAT-018 / TASK-8-03).

The real llm.complete() runs against a fake Anthropic client (the tests/test_integration_offline.py pattern), so
the request kwargs are what would go on the wire. No key, network, Whisper, ffmpeg or vision call.
"""

import hashlib
import json
import re
from types import SimpleNamespace

import pandas as pd
import pytest

from app import config, fetch, ingest, llm, media, pipeline, prompts, vision
from app import prompt_versions as pv
from app import score_only as so

SRC = "20260303-000000-000000"
OPEN = "20260303-111111-111111"          # the admin's open session: must stay open
JOB = "bulk-20260303-000000"
VIDEOS = ("v1", "v2", "v3")
CHOICE = {"provider": "anthropic", "model": "claude-opus-5-5"}
SAMPLING = ("temperature", "top_p", "top_k")


def _csv(path, header, rows):
    pd.DataFrame(rows, columns=header).to_csv(path, index=False)


def _digest(folder):
    return {str(p.relative_to(folder)): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(folder.rglob("*")) if p.is_file()}


def _text(req):
    m = req["messages"][0]["content"]
    return m if isinstance(m, str) else m[0]["text"]


def _vid(req):
    return re.findall(r"Video ID: (\w+)", _text(req))[-1]          # the prompt's own examples come first


class FakeMessages:
    """Records each request; the model always says SCALE, so only the rule guard can defer. fail: video -> exception."""

    def __init__(self):
        self.calls, self.fail = [], {}

    def create(self, **kwargs):
        self.calls.append(kwargs)
        vid = _vid(kwargs)
        if vid in self.fail:
            raise self.fail[vid]
        return SimpleNamespace(content=[SimpleNamespace(type="text", text=(
            "VERDICT: SCALE\nSCORE: 72\nSCORE_RANGE: 65-80\nCONFIDENCE: MEDIUM\nREASONS:\n1. a\n2. b\n3. c\n"))],
            usage=SimpleNamespace(input_tokens=100, output_tokens=40), stop_reason="end_turn")

    def videos(self):
        return [_vid(c) for c in self.calls]


@pytest.fixture
def env(tmp_path, monkeypatch):
    """SRC: v1 healthy, v2 posted 10 h ago (rule guard), v3 with reach blank (missing core metric -> guard).
    OPEN is the open session. The fake client answers; every media / vision / fetch entry point counts and fails."""
    for k in ("UPLOADS", "DATASET_ID", "DATA", "MEDIA", "RUNS", "DECISIONS_LOG"):
        monkeypatch.setattr(config, k, getattr(config, k))
    up = tmp_path / "uploads"
    monkeypatch.setattr(config, "UPLOADS", up)
    s = up / SRC
    (s / "runs").mkdir(parents=True)
    (s / "session.json").write_text(json.dumps({
        "id": SRC, "name": "XTB · 1", "form": {}, "llm": {"provider": "ollama", "model": "other"},
        "ground_truth": {"locked_at": "2026-10-18T00:31:37+00:00"},
        "run": {"n": 1, "prompt_id": "P6", "status": "done", "provider": "ollama", "model": "other"}}))
    _csv(s / "campaigns.csv", ["campaign_id", "brand"], [["1", "XTB"]])
    _csv(s / "creators.csv", ["creator_id", "handle"], [["c1", "@a"]])
    _csv(s / "videos.csv", ["video_id", "creator_id", "campaign_id", "hours_since_post", "reach", "views",
                            "total_interactions", "saved", "shares"],
         [["v1", "c1", "1", 200, 50000, 60000, 3000, 500, 200],
          ["v2", "c1", "1", 10, 50000, 60000, 3000, 500, 200],
          ["v3", "c1", "1", 200, None, 60000, 3000, 500, 200]])
    _csv(s / "ground_truth.csv", ["video_id", "expected_verdict", "performed_well_after_scaling", "cac"],
         [["v1", "SCALE", "yes", 10], ["v2", "DEFER_TO_HUMAN", "no", 10], ["v3", "DEFER_TO_HUMAN", "no", 10]])
    for v in VIDEOS:
        d = s / "runs" / v
        (d / "llm" / pipeline.llm_slug(CHOICE)).mkdir(parents=True)
        (d / "preprocess.json").write_text(json.dumps({"video_id": v, "frames": [], "duration_s": 9,
                                                       "transcript": [{"start_s": 0, "end_s": 3, "text": "hola"}]}))
        (d / "llm" / pipeline.llm_slug(CHOICE) / "features.json").write_text(json.dumps(
            {"hook_strength": "strong", "frames": [{"t_s": 0, "note": f"feature-of-{v}", "on_screen_text": None}]}))
        (d / "llm" / pipeline.llm_slug(CHOICE) / "score_p6.json").write_text(json.dumps({"verdict": "DO_NOT_SCALE"}))
    o = up / OPEN
    (o / "runs").mkdir(parents=True)
    (o / "session.json").write_text(json.dumps({"id": OPEN, "name": "open"}))
    config.activate(OPEN)
    ingest.load_inputs.cache_clear()

    forbidden = {"n": 0}

    def boom(*a, **k):
        forbidden["n"] += 1
        raise AssertionError("score-only must not call media / vision / fetch")
    for mod, name in ((vision, "analyse"), (media, "preprocess"), (media, "transcribe"), (media, "_ffmpeg"),
                      (media, "extract_keyframes"), (media, "probe"), (fetch, "download")):
        monkeypatch.setattr(mod, name, boom)
    msgs = FakeMessages()
    monkeypatch.setattr(llm, "client", lambda: SimpleNamespace(messages=msgs))
    monkeypatch.setattr(llm, "WORKSPACE_ID", None)
    yield SimpleNamespace(up=up, src=s, msgs=msgs, forbidden=forbidden)
    config.activate(None)
    ingest.load_inputs.cache_clear()


def _answers():
    return so.read_answers(so.answers_path(JOB, SRC))


def _run(**kw):
    return so.score_session(JOB, SRC, "P6", CHOICE["provider"], CHOICE["model"], **kw)


def test_score_only_zero_vision_transcribe_calls(env):
    r = _run()
    assert r["done"] == 3 and r["errors"] == 0 and not r["stopped"]
    assert env.forbidden["n"] == 0 and len(env.msgs.calls) == 3
    text = _text(env.msgs.calls[0])
    assert "=== CONTENT FEATURES ===" in text and "feature-of-" in text      # the same-model features.json


def test_score_only_missing_features_lists_videos(env):
    for v in ("v2", "v3"):
        (env.src / "runs" / v / "llm" / pipeline.llm_slug(CHOICE) / "features.json").unlink()
    assert so.missing_features(SRC, *CHOICE.values()) == ["v2", "v3"]
    other = {"provider": "anthropic", "model": "claude-sonnet-5-5"}         # another model's features never count
    assert so.missing_features(SRC, *other.values()) == list(VIDEOS)
    with pytest.raises(so.MissingFeatures, match="v2, v3") as e:
        _run()
    assert e.value.videos == ["v2", "v3"] and e.value.session_id == SRC
    assert env.msgs.calls == [] and env.forbidden["n"] == 0                 # before any model call
    assert not (env.up / so.BULK).exists()


def test_score_only_writes_answers_jsonl_no_copies(env):
    def sessions():
        return sorted(p.name for p in env.up.iterdir() if not p.name.startswith("_"))
    before = sessions()
    _run()
    assert sessions() == before == sorted([SRC, OPEN])                   # no session copy, no child
    assert not (env.up / "_collections").exists() and (env.up / so.BULK).is_dir()
    assert so.answers_path(JOB, SRC) == env.up / "_bulk" / JOB / SRC / "answers.jsonl"
    rows = _answers()
    assert [a["video_id"] for a in rows] == list(VIDEOS)
    sha = pv.get("P6")["sha256"]
    for a in rows:
        assert (a["session_id"], a["prompt_id"], a["prompt_sha256"], a["provider"], a["model"]) == \
            (SRC, "P6", sha, *CHOICE.values())
        assert a["scored_prompt_sha256"] == sha and a["status"] == "done" and a["model_verdict"] == "SCALE"
        assert a["final_verdict"] and a["score"] == 72 and a["reasons"] == ["a", "b", "c"]
    assert config.current_paths()["DATASET_ID"] == OPEN                     # the open session never switched


def test_session_caches_and_run_record_untouched(env):
    before = _digest(env.src)
    _run()
    assert _digest(env.src) == before                                     # score caches, session.json, run record
    assert json.loads((env.src / "session.json").read_text())["run"]["prompt_id"] == "P6"
    assert config.current_paths()["DATASET_ID"] == OPEN and config._session_value("id") == OPEN


def test_blank_metrics_none_and_guard_defers(env):
    with config.pinned(so.session_paths(SRC)):
        row, _ = pipeline._row("v3")
        assert ingest.num(row.get("reach")) is None                          # blank, not 0
        assert config.NA in pipeline.summary("v3", True, choice=CHOICE)
    _run()
    got = {a["video_id"]: a for a in _answers()}
    assert got["v1"]["final_verdict"] == "SCALE" and not got["v1"]["rule_override"]
    for v in ("v2", "v3"):
        assert got[v]["final_verdict"] == "DEFER_TO_HUMAN" and got[v]["model_verdict"] == "SCALE"
        assert got[v]["rule_override"] is True and got[v]["rule_hits"]
    assert any("reach" in h for h in got["v3"]["rule_hits"])
    ev = so.evaluate_answers(JOB, SRC)
    assert ev["ground_truth_locked"] and ev["answered"] == 3
    assert ev["metrics"]["expected_verdict"] == {"correct": 3, "n": 3, "accuracy": 1.0}
    assert ev["videos"]["v3"] == {"model_verdict": "SCALE", "final_verdict": "DEFER_TO_HUMAN", "score": 72,
                                  "rule_override": True}


def test_evaluation_not_available_without_locked_ground_truth(env):
    sj = env.src / "session.json"
    s = json.loads(sj.read_text())
    s.pop("ground_truth")
    sj.write_text(json.dumps(s))
    _run()
    ev = so.evaluate_answers(JOB, SRC)
    assert ev["metrics"] is None and ev["ground_truth_locked"] is False and ev["why"]


def test_no_sampling_params_sent(env):
    _run()
    assert len(env.msgs.calls) == 3
    for req in env.msgs.calls:
        assert not set(SAMPLING) & set(req)
        assert req["model"] == CHOICE["model"]                              # the chosen model, not the session's


def test_p5_refused(env):
    with pytest.raises(so.PromptRefused, match="baseline"):
        so.score_session(JOB, SRC, "P5", *CHOICE.values())
    with pytest.raises(so.PromptRefused, match="unknown"):
        so.score_session(JOB, SRC, "P6.99", *CHOICE.values())
    with pytest.raises(so.ScoreOnlyError, match="provider"):
        so.score_session(JOB, SRC, "P6", "nope", "x")
    with pytest.raises(so.ScoreOnlyError, match="session"):
        so.score_session(JOB, "no-such-session", "P6", *CHOICE.values())
    assert env.msgs.calls == [] and not (env.up / so.BULK).exists()


def test_resume_skips_done_pairs(env):
    env.msgs.fail["v2"] = RuntimeError("provider hiccup")
    r = _run()
    assert (r["done"], r["errors"], r["stopped"]) == (2, 1, False)
    assert so.done_videos(JOB, SRC) == {"v1", "v3"}
    env.msgs.fail.clear()
    env.msgs.calls.clear()
    r = _run()
    assert env.msgs.videos() == ["v2"] and (r["skipped"], r["done"]) == (2, 1)
    assert so.done_videos(JOB, SRC) == set(VIDEOS)
    env.msgs.calls.clear()
    assert _run()["planned"] == 0 and env.msgs.calls == []                # nothing left: no call
    with pytest.raises(so.ScoreOnlyError, match="another"):               # same job, other model
        so.score_session(JOB, SRC, "P6", "anthropic", "claude-sonnet-5-5")


def test_stop_error_and_cancel_end_early(env):
    env.msgs.fail["v1"] = llm.ProviderUnavailable("no key")
    r = _run()
    assert r["stopped"] and r["stop_error"] == "ProviderUnavailable" and r["made"] == 1
    env.msgs.fail.clear()
    env.msgs.calls.clear()
    seen = []
    r = _run(should_stop=lambda: len(seen) >= 1, on_video=lambda v, rec: seen.append(v))
    assert r["cancelled"] and seen == ["v1"] and env.msgs.videos() == ["v1"]


def test_tuned_version_uses_its_own_text(env):
    pid = pv.create("P6", prompts.P6.replace("--- End of examples ---", "TUNED\n--- End of examples ---"))["id"]
    so.score_session(JOB, SRC, pid, *CHOICE.values())
    assert "TUNED" in _text(env.msgs.calls[0])
    assert {a["prompt_sha256"] for a in _answers()} == {pv.get(pid)["sha256"]}
