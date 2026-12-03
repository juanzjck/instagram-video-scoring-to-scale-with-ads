"""Offline tests for FEAT-020 / TASK-11-03: read-only bulk job aggregate KPI evaluation in app/jobs.py
and GET /api/bulk/{job_id}.

Runs strictly offline in temp uploads/ using fake LLM clients and zero network/paid calls.
"""

import json
import re
from types import SimpleNamespace

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from app import config, evaluate, ingest, jobs, llm, pipeline, runs
from app.main import app
from tests.test_bulk_runs_offline import (  # noqa: F401
    ADMIN, BRAND, CHOICE, OPEN, OTHER, S1, S2, TESTER, VIDEOS,
    _client, _digest, _session, _sj, _start, _tree, env, real_auth,
)


def _csv(path, header, rows):
    pd.DataFrame(rows, columns=header).to_csv(path, index=False)


def _reply(verdict="SCALE", score=75):
    return f"VERDICT: {verdict}\nSCORE: {score}\nSCORE_RANGE: 65-85\nCONFIDENCE: HIGH\nREASONS:\n1. a\n2. b\n3. c\n"


def _set_verdicts(env, mapping):
    """Configure env.msgs.create to return specific verdicts per (session_id, video_id)."""
    def create(**kwargs):
        msg = kwargs["messages"][0]["content"]
        text = msg if isinstance(msg, str) else msg[0]["text"]
        vid = re.findall(r"Video ID: (\w+)", text)[-1]
        sid = config.DATASET_ID
        env.msgs.calls.append({"session": sid, "video": vid, "model": kwargs["model"], "kwargs": kwargs})
        if env.msgs.hook:
            env.msgs.hook(sid, vid)
        verdict = mapping.get((sid, vid), "SCALE")
        return SimpleNamespace(
            content=[SimpleNamespace(type="text", text=_reply(verdict))],
            usage=SimpleNamespace(input_tokens=100, output_tokens=40),
            stop_reason="end_turn",
        )
    env.msgs.create = create


def _setup_deuna_sessions(up):
    """Create two Deuna-style sessions (no real CAC: performed_well_after_scaling & cac are blank)."""
    for sid, name in (("deuna_1", "Deuna · 1"), ("deuna_2", "Deuna · 2")):
        s = up / sid
        (s / "runs").mkdir(parents=True)
        meta = {"id": sid, "name": name, "form": {}, "ground_truth": {"locked_at": "2026-10-18T00:31:37+00:00"}}
        (s / "session.json").write_text(json.dumps(meta))
        _csv(s / "campaigns.csv", ["campaign_id", "brand"], [["1", "Deuna"]])
        _csv(s / "creators.csv", ["creator_id", "handle"], [["c1", "@creator"]])
        # All 3 videos pass the rule guard (>= 48h, reach >= 1000, all core metrics present)
        _csv(s / "videos.csv",
             ["video_id", "creator_id", "campaign_id", "hours_since_post", "reach", "views",
              "total_interactions", "saved", "shares"],
             [["v1", "c1", "1", 100, 10000, 12000, 500, 50, 20],
              ["v2", "c1", "1", 100, 10000, 12000, 500, 50, 20],
              ["v3", "c1", "1", 100, 10000, 12000, 500, 50, 20]])
        for v in VIDEOS:
            d = s / "runs" / v
            d.mkdir()
            (d / "preprocess.json").write_text(json.dumps({
                "video_id": v, "frames": [], "duration_s": 10,
                "transcript": [{"start_s": 0, "end_s": 3, "text": "hola"}],
            }))
            f = d / "llm" / pipeline.llm_slug(CHOICE)
            f.mkdir(parents=True)
            (f / "features.json").write_text(json.dumps({"hook_strength": "strong", "frames": []}))

    # Ground truth with NO real CAC (blank performed_well_after_scaling & cac)
    _csv(up / "deuna_1" / "ground_truth.csv",
         ["video_id", "expected_verdict", "performed_well_after_scaling", "cac"],
         [["v1", "SCALE", None, None],
          ["v2", "DO_NOT_SCALE", None, None],
          ["v3", "DO_NOT_SCALE", None, None]])
    _csv(up / "deuna_2" / "ground_truth.csv",
         ["video_id", "expected_verdict", "performed_well_after_scaling", "cac"],
         [["v1", "SCALE", None, None],
          ["v2", "SCALE", None, None],
          ["v3", "DEFER_TO_HUMAN", None, None]])


def test_score_only_deuna_expected_verdict_fallback_and_read_only(env):
    _setup_deuna_sessions(env.up)
    # Confusion across 6 videos:
    # deuna_1: v1 SCALE==SCALE (TP), v2 SCALE!=DO_NOT_SCALE (FP), v3 DO_NOT_SCALE==DO_NOT_SCALE (TN) -> acc 0.667, rec 1.0
    # deuna_2: v1 SCALE==SCALE (TP), v2 DO_NOT_SCALE!=SCALE (FN), v3 DEFER_TO_HUMAN==DEFER_TO_HUMAN (TN) -> acc 0.667, rec 0.5
    # Pooled: TP=2, FP=1, FN=1, TN=2, n=6, winners=3 -> acc=4/6=0.667, prec=2/3=0.667, rec=2/3=0.667, f1=0.667,
    #         false_scale=1, false_scale_rate=1/3=0.333, winners_caught=2, mean_recall=0.75
    _set_verdicts(env, {
        ("deuna_1", "v1"): "SCALE",
        ("deuna_1", "v2"): "SCALE",
        ("deuna_1", "v3"): "DO_NOT_SCALE",
        ("deuna_2", "v1"): "SCALE",
        ("deuna_2", "v2"): "DO_NOT_SCALE",
        ("deuna_2", "v3"): "DEFER_TO_HUMAN",
    })
    job = jobs.start_bulk(["deuna_1", "deuna_2"], "P6", *CHOICE.values(), "score_only", background=False)
    jid = job["job_id"]

    env.msgs.calls.clear()
    env.calls["vision"].clear()
    before_tree = _tree(env.up)
    before_open = _digest(env.up / OPEN)

    c = TestClient(app)
    res = c.get(f"/api/bulk/{jid}")
    assert res.status_code == 200, res.text
    body = res.json()

    agg = body["aggregate"]
    assert agg["metric_source"] == "expected_verdict"
    assert (agg["sessions_total"], agg["sessions_evaluated"], agg["videos_scored"]) == (2, 2, 6)
    assert (agg["tp"], agg["fp"], agg["fn"], agg["tn"], agg["n"]) == (2, 1, 1, 2, 6)
    assert agg["accuracy"] == 0.667
    assert agg["precision"] == 0.667
    assert agg["recall"] == 0.667
    assert agg["f1"] == 0.667
    assert agg["false_scale"] == 1
    assert agg["false_scale_rate"] == 0.333
    assert agg["winners_caught"] == 2
    assert agg["winners"] == 3
    assert agg["winners_caught_rate"] == 0.667
    assert agg["mean_accuracy"] == 0.667
    assert agg["mean_recall"] == 0.75

    # cac_outcome has 0 samples -> all KPI values must be None (never 0)
    cac = agg["cac_outcome"]
    assert cac["n"] == 0 and cac["runs"] == 0
    for k in ("accuracy", "precision", "recall", "f1", "false_scale", "false_scale_rate",
              "winners_caught", "winners", "tp", "fp", "fn", "tn", "mean_accuracy", "mean_recall"):
        assert cac[k] is None, f"expected cac_outcome[{k!r}] to be None, got {cac[k]!r}"

    # expected_verdict breakdown matches primary and includes exact match counts
    exp = agg["expected_verdict"]
    assert exp["n"] == 6 and exp["exact_correct"] == 4 and exp["exact_n"] == 6 and exp["exact_accuracy"] == 0.667
    assert agg["human"] is None
    assert agg["mixed"] is False and agg["providers"] == ["anthropic"] and agg["models"] == [CHOICE["model"]]

    # Strictly read-only, zero LLM/vision calls, active session unchanged
    assert env.msgs.calls == [] and env.calls["vision"] == [] and env.calls["forbidden"] == 0
    assert _tree(env.up) == before_tree
    assert _digest(env.up / OPEN) == before_open
    assert config.DATASET_ID == OPEN


def test_full_xtb_cac_outcome_primary_and_human_baseline(env):
    # S1: v1=SCALE (cac yes -> TP), v2/v3 rule-guarded to DEFER_TO_HUMAN (cac no -> TN, TN)
    # S2: same -> pooled TP=2, FP=0, FN=0, TN=4, n=6, accuracy=1.0, precision=1.0, recall=1.0, f1=1.0
    # Add blind human reviews on S1 (1 false positive on v2) and S2 (all correct)
    _csv(env.up / S1 / "manual_review.csv",
         ["video_id", "reviewer", "decision", "minutes_spent"],
         [["v1", "Ana", "SCALE", 4.0],
          ["v2", "Ana", "SCALE", 2.0],
          ["v3", "Ana", "DO_NOT_SCALE", 3.0]])
    _csv(env.up / S2 / "manual_review.csv",
         ["video_id", "reviewer", "decision", "minutes_spent"],
         [["v1", "Bo", "SCALE", 5.0],
          ["v2", "Bo", "DO_NOT_SCALE", 4.0],
          ["v3", "Bo", "DO_NOT_SCALE", 3.0]])

    job = jobs.start_bulk([S1, S2], "P6", *CHOICE.values(), "full", background=False)
    jid = job["job_id"]

    env.msgs.calls.clear()
    env.calls["vision"].clear()
    before_tree = _tree(env.up)

    c = TestClient(app)
    res = c.get(f"/api/bulk/{jid}")
    assert res.status_code == 200, res.text
    body = res.json()

    # Per-session evaluation AND run record both present for full mode
    for sid in (S1, S2):
        assert body["sessions"][sid]["run"]["job_id"] == jid
        assert body["sessions"][sid]["evaluation"]["answered"] == 3
        assert body["sessions"][sid]["evaluation"]["ground_truth_locked"] is True
        assert body["sessions"][sid]["evaluation"]["metrics"]["cac_outcome"]["n"] == 3

    agg = body["aggregate"]
    assert agg["metric_source"] == "cac_outcome"
    assert (agg["sessions_total"], agg["sessions_evaluated"], agg["videos_scored"]) == (2, 2, 6)
    assert (agg["tp"], agg["fp"], agg["fn"], agg["tn"], agg["n"]) == (2, 0, 0, 4, 6)
    assert (agg["accuracy"], agg["precision"], agg["recall"], agg["f1"]) == (1.0, 1.0, 1.0, 1.0)
    assert agg["false_scale"] == 0 and agg["false_scale_rate"] == 0.0
    assert agg["winners_caught"] == 2 and agg["winners"] == 2 and agg["winners_caught_rate"] == 1.0
    assert agg["mixed"] is False and agg["providers"] == ["anthropic"] and agg["models"] == [CHOICE["model"]]

    # Human blind baseline comparison present and accurate:
    # Ana: v1 TP, v2 FP, v3 TN; Bo: v1 TP, v2 TN, v3 TN -> TP=2, FP=1, FN=0, TN=3, n=6
    hum = agg["human"]
    assert hum is not None
    assert hum["metric_source"] == "cac_outcome"
    assert hum["reviewers"] == ["Ana", "Bo"]
    assert hum["mean_minutes"] == 3.5
    assert (hum["tp"], hum["fp"], hum["fn"], hum["tn"], hum["n"]) == (2, 1, 0, 3, 6)
    assert hum["accuracy"] == 0.833 and hum["precision"] == 0.667 and hum["recall"] == 1.0 and hum["f1"] == 0.8
    assert hum["false_scale"] == 1 and hum["false_scale_rate"] == 0.25 and hum["winners_caught"] == 2

    assert env.msgs.calls == [] and env.calls["vision"] == [] and env.calls["forbidden"] == 0
    assert _tree(env.up) == before_tree
    assert config.DATASET_ID == OPEN


def test_score_only_includes_human_baseline_when_present(env):
    _setup_deuna_sessions(env.up)
    _csv(env.up / "deuna_1" / "manual_review.csv",
         ["video_id", "reviewer", "decision", "minutes_spent"],
         [["v1", "Ana", "SCALE", 6.0], ["v2", "Ana", "DO_NOT_SCALE", 4.0]])
    job = jobs.start_bulk(["deuna_1"], "P6", *CHOICE.values(), "score_only", background=False)

    env.msgs.calls.clear()
    body = TestClient(app).get(f"/api/bulk/{job['job_id']}").json()
    agg = body["aggregate"]
    assert agg["metric_source"] == "expected_verdict"
    hum = agg["human"]
    assert hum is not None and hum["metric_source"] == "expected_verdict"
    assert hum["reviewers"] == ["Ana"] and hum["mean_minutes"] == 5.0
    assert (hum["tp"], hum["fp"], hum["fn"], hum["tn"], hum["n"]) == (1, 0, 0, 1, 2)
    assert hum["accuracy"] == 1.0 and env.msgs.calls == []


def test_unlocked_ground_truth_and_unscored_sessions_return_none(env):
    # Even if ground_truth.csv + manual_review.csv exist on disk, unlocked ground truth must yield None (never 0)
    _csv(env.up / S1 / "manual_review.csv",
         ["video_id", "reviewer", "decision", "minutes_spent"],
         [["v1", "Ana", "SCALE", 2.0]])
    for sid in (S1, S2):
        s = _sj(sid)
        s["ground_truth"] = {"locked_at": None}
        (env.up / sid / "session.json").write_text(json.dumps(s))

    for mode in ("score_only", "full"):
        job = jobs.start_bulk([S1, S2], "P6", *CHOICE.values(), mode, background=False)
        env.msgs.calls.clear()
        before_tree = _tree(env.up)
        body = TestClient(app).get(f"/api/bulk/{job['job_id']}").json()
        agg = body["aggregate"]
        assert agg["metric_source"] is None
        assert (agg["sessions_total"], agg["sessions_evaluated"], agg["videos_scored"]) == (2, 0, 6)
        assert agg["n"] == 0 and agg["human"] is None
        for k in ("accuracy", "precision", "recall", "f1", "false_scale", "false_scale_rate",
                  "winners_caught", "winners", "winners_caught_rate", "tp", "fp", "fn", "tn",
                  "mean_accuracy", "min_accuracy", "max_accuracy", "mean_recall"):
            assert agg[k] is None, f"{mode}: expected aggregate[{k!r}] is None, got {agg[k]!r}"
            assert agg["cac_outcome"][k] is None
            assert agg["expected_verdict"][k] is None
        assert env.msgs.calls == [] and _tree(env.up) == before_tree


def test_zero_denominator_kpis_and_partial_unscored_session_stay_none(env):
    # S1: all DO_NOT_SCALE ground truth, model predicts DO_NOT_SCALE for all -> TP=0, FP=0, FN=0, TN=3
    # Denominators: precision (TP+FP=0), recall (TP+FN=0), F1 (2TP+FP+FN=0) -> all None (never 0)
    _csv(env.up / S1 / "ground_truth.csv",
         ["video_id", "expected_verdict", "performed_well_after_scaling", "cac"],
         [["v1", "DO_NOT_SCALE", "no", 10],
          ["v2", "DO_NOT_SCALE", "no", 10],
          ["v3", "DO_NOT_SCALE", "no", 10]])
    _set_verdicts(env, {(S1, "v1"): "DO_NOT_SCALE", (S1, "v2"): "DO_NOT_SCALE", (S1, "v3"): "DO_NOT_SCALE"})
    # Cancel after S1 finishes (S2 stays pending / unscored)
    env.msgs.hook = lambda sid, vid: jobs.cancel_bulk() if (sid, vid) == (S1, "v3") else None
    job = jobs.start_bulk([S1, S2], "P6", *CHOICE.values(), "score_only", background=False)

    body = TestClient(app).get(f"/api/bulk/{job['job_id']}").json()
    agg = body["aggregate"]
    assert body["sessions"][S2]["evaluation"]["metrics"] is None
    assert (agg["sessions_total"], agg["sessions_evaluated"], agg["videos_scored"]) == (2, 1, 3)
    assert agg["metric_source"] == "cac_outcome"
    assert (agg["tp"], agg["fp"], agg["fn"], agg["tn"], agg["n"]) == (0, 0, 0, 3, 3)
    assert agg["accuracy"] == 1.0 and agg["mean_accuracy"] == 1.0 and agg["min_accuracy"] == 1.0
    assert agg["false_scale"] == 0 and agg["false_scale_rate"] == 0.0
    assert agg["precision"] is None
    assert agg["recall"] is None
    assert agg["f1"] is None
    assert agg["winners_caught_rate"] is None
    assert agg["mean_recall"] is None

    # All-winners case -> false_scale_rate denominator (FP + TN = 0) must be None
    _csv(env.up / S1 / "ground_truth.csv",
         ["video_id", "expected_verdict", "performed_well_after_scaling", "cac"],
         [["v1", "SCALE", "yes", 10], ["v2", "SCALE", "yes", 10], ["v3", "SCALE", "yes", 10]])
    body2 = TestClient(app).get(f"/api/bulk/{job['job_id']}").json()
    agg2 = body2["aggregate"]
    assert (agg2["tp"], agg2["fp"], agg2["fn"], agg2["tn"]) == (0, 0, 3, 0)
    assert agg2["false_scale_rate"] is None
    assert agg2["precision"] is None
    assert agg2["recall"] == 0.0


def test_mixed_provider_attribution_score_only_and_full(env, monkeypatch):
    # Prepare claude_code features alongside anthropic features on S1 so score_only can switch providers
    cc_calls = []
    orig_cc = llm._ADAPTERS["claude_code"]
    monkeypatch.setitem(
        llm._ADAPTERS,
        "claude_code",
        lambda model, content, *a: (
            cc_calls.append(model) or
            {"text": _reply("SCALE"), "input_tokens": 10, "output_tokens": 5, "stop_reason": "end_turn"}
        ),
    )
    for v in VIDEOS:
        src_feat = env.up / S1 / "runs" / v / "llm" / pipeline.llm_slug(CHOICE) / "features.json"
        dst_dir = env.up / S1 / "runs" / v / "llm" / pipeline.llm_slug({"provider": "claude_code", "model": CHOICE["model"]})
        dst_dir.mkdir(parents=True, exist_ok=True)
        (dst_dir / "features.json").write_text(src_feat.read_text())

    try:
        # 1) score_only mixed job
        env.msgs.hook = lambda sid, vid: jobs.cancel_bulk() if vid == "v1" else None
        j_so = jobs.start_bulk([S1], "P6", *CHOICE.values(), "score_only", background=False)
        env.msgs.hook = None
        jobs.resume_bulk(j_so["job_id"], provider="claude_code", background=False)
        assert len(cc_calls) == 2

        env.msgs.calls.clear()
        cc_calls.clear()
        res_so = TestClient(app).get(f"/api/bulk/{j_so['job_id']}").json()
        agg_so = res_so["aggregate"]
        assert agg_so["mixed"] is True
        assert agg_so["providers"] == ["anthropic", "claude_code"]
        assert agg_so["models"] == [CHOICE["model"]]
        assert agg_so["accuracy"] == 1.0 and agg_so["videos_scored"] == 3
        assert env.msgs.calls == [] and cc_calls == []

        # 2) full mixed job
        env.msgs.hook = lambda sid, vid: jobs.cancel_bulk() if vid == "v1" else None
        j_full = jobs.start_bulk([S1], "P6", *CHOICE.values(), "full", background=False)
        env.msgs.hook = None
        jobs.resume_bulk(j_full["job_id"], provider="claude_code", background=False)
        assert len(cc_calls) == 2

        env.msgs.calls.clear()
        cc_calls.clear()
        res_full = TestClient(app).get(f"/api/bulk/{j_full['job_id']}").json()
        agg_full = res_full["aggregate"]
        assert agg_full["mixed"] is True
        assert agg_full["providers"] == ["anthropic", "claude_code"]
        assert agg_full["models"] == [CHOICE["model"]]
        assert agg_full["accuracy"] == 1.0 and agg_full["videos_scored"] == 3
        assert env.msgs.calls == [] and cc_calls == []
    finally:
        monkeypatch.setitem(llm._ADAPTERS, "claude_code", orig_cc)


def test_full_child_session_evaluated_instead_of_source(env):
    # S1 already has a run on CHOICE; bulk full on OTHER creates a child session
    jobs.start_bulk([S1], "P6", *CHOICE.values(), "full", background=False)
    job = jobs.start_bulk([S1], "P6", *OTHER.values(), "full", background=False)
    jid = job["job_id"]
    child = jobs.read_job(jid)["sessions"][S1]["target_session"]
    assert child and child != S1

    env.msgs.calls.clear()
    env.calls["vision"].clear()
    before_tree = _tree(env.up)

    res = TestClient(app).get(f"/api/bulk/{jid}").json()
    assert res["sessions"][S1]["evaluation"]["target_session"] == child
    assert res["aggregate"]["models"] == [OTHER["model"]]
    assert res["aggregate"]["providers"] == [OTHER["provider"]]
    assert res["aggregate"]["mixed"] is False
    assert res["aggregate"]["metric_source"] == "cac_outcome"
    assert res["aggregate"]["accuracy"] == 1.0
    assert jobs.aggregate_bulk_kpis(jobs.read_job(jid)) == res["aggregate"]
    assert jobs.evaluate_bulk_job(jid)["aggregate"] == res["aggregate"]
    assert env.msgs.calls == [] and env.calls["vision"] == [] and _tree(env.up) == before_tree


def test_bulk_kpis_rbac_401_403_404_and_200(env, real_auth):
    job = jobs.start_bulk([S1], "P6", *CHOICE.values(), "score_only", background=False)
    jid = job["job_id"]
    env.msgs.calls.clear()
    before_tree = _tree(env.up)

    # 401 unauthenticated
    r_anon = _client(None).get(f"/api/bulk/{jid}")
    assert r_anon.status_code == 401

    # 403 non-admin (brand and tester)
    for user in (BRAND, TESTER):
        r_forbid = _client(user).get(f"/api/bulk/{jid}")
        assert r_forbid.status_code == 403

    # 404 unknown job for admin
    r_missing = _client(ADMIN).get("/api/bulk/bulk-nope")
    assert r_missing.status_code == 404

    # 200 admin with aggregate
    r_ok = _client(ADMIN).get(f"/api/bulk/{jid}")
    assert r_ok.status_code == 200
    assert r_ok.json()["aggregate"]["metric_source"] == "cac_outcome"
    assert env.msgs.calls == [] and _tree(env.up) == before_tree
