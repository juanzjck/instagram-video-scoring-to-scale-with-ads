"""Offline tests for mixed-run attribution (sprint-9 / FEAT-019 / TASK-9-03): every reader of a run's score caches
(video list, decisions, Evaluation, export, prompt pack, activity, recap, collection evaluations) resolves each video
from the provider that scored it, and evaluation / export / collection payloads label the run mixed with the provider
per video. Plain (unmixed) runs read exactly as before. P5, the ground truth and blank metrics are untouched.

Reuses the env of tests/test_bulk_runs_offline.py and the fake `claude -p` of tests/test_mixed_runs.py: no key,
network or real model call.
"""

import csv
import hashlib
import io
import json
import zipfile
from pathlib import Path

from fastapi.testclient import TestClient

from app import activity, collection, config, evaluate, export, ingest, pipeline, recap
from app.main import app
from tests.test_bulk_runs_offline import OPEN, S1, S2, VIDEOS, _sj, env  # noqa: F401  (env is a fixture)
from tests.test_mixed_runs import API, CC, _partial_on_api, cc  # noqa: F401  (cc is a fixture)
from app import runs

ROOT = Path(__file__).resolve().parent.parent
OWNERS = {"v1": "anthropic", "v2": "claude_code", "v3": "claude_code"}


def _mixed(env):                                                          # noqa: F811
    """S1: run 001 started on anthropic (v1), stopped, resumed on claude_code with the same model id (v2, v3)."""
    _partial_on_api(env)
    rec = runs.run_for_session(S1, "P6", *CC.values(), allow_switch=True)["run"]
    assert rec["mixed"] and rec["video_provider"] == OWNERS
    return rec


def _open(sid):
    config.activate(sid)
    ingest.load_inputs.cache_clear()


def _sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def test_mixed_run_attribution_in_views_evaluation_export(env, cc):         # noqa: F811
    _mixed(env)
    runs.run_for_session(S2, "P6", *API.values())                          # a plain run next to it
    calls = (len(env.msgs.calls), len(cc.calls))

    # readers by path (session not open): export, activity
    rows = {r["video_id"]: r for r in export.results(config.UPLOADS / S1)}
    assert all(rows[v]["p6_verdict"] for v in VIDEOS)                      # none "not scored"
    assert {v: rows[v]["p6_provider"] for v in VIDEOS} == OWNERS
    assert all(rows[v]["run_mixed"] is True for v in VIDEOS)
    ai = activity._ai_verdicts({"id": S1, "session": _sj(S1)}, VIDEOS)
    assert all(ai[v] for v in VIDEOS)

    _open(S1)
    c = TestClient(app)
    listed = {r["video_id"]: r for r in c.get("/api/videos").json()}
    assert all(listed[v]["verdict"] and listed[v]["scored"] for v in VIDEOS)
    assert {v: listed[v]["provider"] for v in VIDEOS} == OWNERS and all(listed[v]["mixed"] for v in VIDEOS)

    ev = c.get("/api/evaluate").json()
    assert ev["mixed"] is True and ev["providers"] == ["anthropic", "claude_code"]
    assert {r["video_id"]: r["provider"] for r in ev["videos"]} == OWNERS
    assert all(r["p6_final"] for r in ev["videos"]) and ev["prompt_info"]["scored"] == 3
    assert ev["verdict_accuracy"]["P6 multimodal, after rule guard"]["n"] == 3

    # the open session's export and prompt pack
    rows = {r["video_id"]: r for r in export.results(config.UPLOADS / S1)}
    assert {v: rows[v]["p6_provider"] for v in VIDEOS} == OWNERS and all(rows[v]["p6_verdict"] for v in VIDEOS)
    path, _ = export.build(S1)
    try:
        z = zipfile.ZipFile(path)
        out = list(csv.DictReader(io.StringIO(z.read("results.csv").decode())))
        assert {r["video_id"]: r["p6_provider"] for r in out} == OWNERS and {r["run_mixed"] for r in out} == {"True"}
        e = json.loads(z.read("evaluation.json"))
        assert e["mixed"] is True and {r["video_id"]: r["provider"] for r in e["videos"]} == OWNERS
        assert "MIXED (same model id on anthropic, claude_code)" in z.read("MANIFEST.txt").decode()
        assert z.read("prompt_pack.md").decode().count("### ") == 3        # every video, from its own provider
    finally:
        path.unlink()

    # a decision logs the AI verdict of the provider that scored the video
    r = c.post("/api/videos/v1/decision", json={"action": "scale", "reviewer": "ana"})
    assert r.status_code == 200
    last = json.loads((config.UPLOADS / S1 / "runs" / "decisions.jsonl").read_text().splitlines()[-1])
    assert last["ai_verdict"] == "SCALE"

    # recap selection sees every video's score
    top, _, scores = recap.select("1", prompt_id="P6")
    assert top == "v1" and all(scores[v] for v in VIDEOS)

    # the plain run reads exactly as before: one provider, not mixed
    _open(S2)
    ev2 = evaluate.run(run_missing=False)
    assert ev2["mixed"] is False and ev2["providers"] == ["anthropic"]
    assert all(r["provider"] == "anthropic" and r["p6_final"] for r in ev2["videos"])
    assert all(r["run_mixed"] is False for r in export.results(config.UPLOADS / S2))

    # collection evaluations: mixed run labelled, kept out of the per provider / model comparison
    _open(OPEN)
    cid, _ = collection.ensure_for(S1)
    collection.add_run(cid, S2)
    cev = collection.evaluations(cid)
    by_id = {r["id"]: r for r in cev["runs"]}
    assert by_id[S1]["mixed"] is True and by_id[S1]["providers"] == ["anthropic", "claude_code"]
    assert cev["mixed_runs"] == [S1] and all(not r["mixed"] for i, r in by_id.items() if i != S1)
    plain_n = sum(1 for r in cev["runs"] if not r["mixed"] and not r["error"])
    for agg in cev["aggregate_by_llm"].values():
        assert all(m["runs"] <= plain_n for row in agg.values() for m in row.values())
    assert collection.get(cid)["mixed_runs"] == [S1]
    assert config.DATASET_ID == OPEN
    assert (len(env.msgs.calls), len(cc.calls)) == calls                  # every reader: zero model calls


def test_p5_ground_truth_bytes_unchanged_and_blank_none_after_mixed_resume(env, cc):   # noqa: F811
    fixed = {p: _sha(ROOT / "app" / p) for p in ("p5_template.txt", "flatten.py")}
    gt = _sha(config.UPLOADS / S1 / "ground_truth.csv")
    _mixed(env)
    assert {p: _sha(ROOT / "app" / p) for p in fixed} == fixed
    assert _sha(config.UPLOADS / S1 / "ground_truth.csv") == gt
    assert not list((config.UPLOADS / S1 / "runs").rglob("score_p5.json"))   # P5 is never run by a pass

    rows = {r["video_id"]: r for r in export.results(config.UPLOADS / S1)}
    assert rows["v3"]["reach"] is None                                    # blank stays None, never 0
    assert rows["v3"]["p5_verdict"] is None and rows["v3"]["p5_score"] is None
    _open(S1)
    ev = evaluate.run(run_missing=False)
    v3 = next(r for r in ev["videos"] if r["video_id"] == "v3")
    assert v3["p5_final"] is None and v3["p5_score"] is None
    # the rule guard ran on claude_code's answer: v2 (< 48 h) and v3 (reach blank) defer, model verdict kept
    for v in ("v2", "v3"):
        r = next(x for x in ev["videos"] if x["video_id"] == v)
        assert (r["provider"], r["p6_model"], r["p6_final"], r["p6_rule_override"]) == (
            "claude_code", "SCALE", "DEFER_TO_HUMAN", True)
    assert "not available" in pipeline.summary("v3", True)                # flatten renders the blank reach
    assert _sha(config.UPLOADS / S1 / "ground_truth.csv") == gt
