"""Offline tests for FEAT-021 / TASK-11-05: read-only GET /api/admin/evaluations all-runs aggregator
with campaign grouping, caching, filters, and pagination.

Runs strictly offline in temp uploads/ using fake LLM clients and zero network/paid calls.
"""

import json
import os
import time
from types import SimpleNamespace

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from app import collection, config, evaluate, jobs, llm, pipeline, prompts, trash
from app import prompt_versions as pv
from app.main import app
from tests.test_bulk_kpis_offline import _set_verdicts, _setup_deuna_sessions
from tests.test_bulk_runs_offline import (  # noqa: F401
    ADMIN, BRAND, CHOICE, OPEN, OTHER, S1, S2, TESTER, VIDEOS,
    _client, _digest, _session, _sj, _tree, env, real_auth,
)


def _csv(path, header, rows):
    pd.DataFrame(rows, columns=header).to_csv(path, index=False)


def _reply(verdict="SCALE", score=75):
    return f"VERDICT: {verdict}\nSCORE: {score}\nSCORE_RANGE: 65-85\nCONFIDENCE: HIGH\nREASONS:\n1. a\n2. b\n3. c\n"


def test_admin_evaluations_rbac_401_403_and_200(env, real_auth):
    jobs.start_bulk([S1], "P6", *CHOICE.values(), "score_only", background=False)
    env.msgs.calls.clear()
    before_tree = _tree(env.up)

    # 401 unauthenticated
    r_anon = _client(None).get("/api/admin/evaluations")
    assert r_anon.status_code == 401

    # 403 non-admin (brand and tester)
    for user in (BRAND, TESTER):
        r_forbid = _client(user).get("/api/admin/evaluations")
        assert r_forbid.status_code == 403

    # 200 admin
    r_ok = _client(ADMIN).get("/api/admin/evaluations")
    assert r_ok.status_code == 200, r_ok.text
    body = r_ok.json()
    assert body["total_campaigns"] == 1
    assert body["total_runs"] == 1
    assert env.msgs.calls == [] and _tree(env.up) == before_tree


def test_combined_full_collection_and_score_only_aggregation_and_invariance(env):
    # Blind human review on S1 and S2
    _csv(env.up / S1 / "manual_review.csv",
         ["video_id", "reviewer", "decision", "minutes_spent"],
         [["v1", "Ana", "SCALE", 4.0], ["v2", "Ana", "SCALE", 2.0], ["v3", "Ana", "DO_NOT_SCALE", 3.0]])
    _csv(env.up / S2 / "manual_review.csv",
         ["video_id", "reviewer", "decision", "minutes_spent"],
         [["v1", "Bo", "SCALE", 5.0], ["v2", "Bo", "DO_NOT_SCALE", 4.0], ["v3", "Bo", "DO_NOT_SCALE", 3.0]])

    # 1) Full run on S1 (CHOICE)
    jobs.start_bulk([S1], "P6", *CHOICE.values(), "full", background=False)
    # 2) Full run on S1 with OTHER -> creates a collection + child run (run 002)
    j_child = jobs.start_bulk([S1], "P6", *OTHER.values(), "full", background=False)
    child_sid = jobs.read_job(j_child["job_id"])["sessions"][S1]["target_session"]
    assert child_sid and child_sid != S1
    col_id = _sj(child_sid)["collection"]["id"]

    # 3) Score-only bulk run over [S1, S2] with CHOICE
    j_so = jobs.start_bulk([S1, S2], "P6", *CHOICE.values(), "score_only", background=False)

    # 4) Deuna sessions (expected_verdict fallback, blank CAC) scored via score_only
    _setup_deuna_sessions(env.up)
    _set_verdicts(env, {
        ("deuna_1", "v1"): "SCALE", ("deuna_1", "v2"): "SCALE", ("deuna_1", "v3"): "DO_NOT_SCALE",
        ("deuna_2", "v1"): "SCALE", ("deuna_2", "v2"): "DO_NOT_SCALE", ("deuna_2", "v3"): "DEFER_TO_HUMAN",
    })
    j_deuna = jobs.start_bulk(["deuna_1", "deuna_2"], "P6", *CHOICE.values(), "score_only", background=False)

    env.msgs.calls.clear()
    env.calls["vision"].clear()
    before_tree = _tree(env.up)
    before_open = _digest(env.up / OPEN)

    res = TestClient(app).get("/api/admin/evaluations")
    assert res.status_code == 200, res.text
    body = res.json()

    # Two campaign groups: XTB · 1 (4 runs: S1 full, child full, S1 score_only, S2 score_only) and Deuna · 1 (2 runs)
    assert body["total_campaigns"] == 2
    assert body["total_runs"] == 6
    by_name = {c["campaign_name"]: c for c in body["campaigns"]}
    assert set(by_name) == {"XTB · 1", "Deuna · 1"}

    xtb = by_name["XTB · 1"]
    assert xtb["runs_total"] == 4
    assert xtb["runs_evaluated"] == 4
    assert xtb["videos_scored"] == 12
    assert set(xtb["modes"]) == {"full", "score_only"}
    assert col_id in xtb["collection_ids"]
    xtb_runs = {r["run_id"]: r for r in xtb["runs"]}
    assert f"full:{S1}:1" in xtb_runs
    assert f"full:{child_sid}:2" in xtb_runs
    assert f"score_only:{j_so['job_id']}:{S1}" in xtb_runs
    assert f"score_only:{j_so['job_id']}:{S2}" in xtb_runs
    assert xtb_runs[f"full:{child_sid}:2"]["collection_id"] == col_id
    assert xtb_runs[f"score_only:{j_so['job_id']}:{S1}"]["bulk_job_id"] == j_so["job_id"]

    # XTB primary metric is cac_outcome; all 4 runs got 100% accuracy (TP=4, TN=8, n=12)
    xs = xtb["summary"]
    assert xs["metric_source"] == "cac_outcome"
    assert (xs["accuracy"], xs["precision"], xs["recall"], xs["f1"]) == (1.0, 1.0, 1.0, 1.0)
    assert (xs["mean_accuracy"], xs["min_accuracy"], xs["max_accuracy"]) == (1.0, 1.0, 1.0)
    assert (xs["mean_recall"], xs["min_recall"], xs["max_recall"]) == (1.0, 1.0, 1.0)
    assert (xs["mean_precision"], xs["min_precision"], xs["max_precision"]) == (1.0, 1.0, 1.0)
    assert (xs["mean_f1"], xs["min_f1"], xs["max_f1"]) == (1.0, 1.0, 1.0)
    assert (xs["mean_false_scale"], xs["min_false_scale"], xs["max_false_scale"]) == (0.0, 0, 0)
    assert (xs["mean_winners_caught"], xs["min_winners_caught"], xs["max_winners_caught"]) == (1.0, 1, 1)
    # Human baseline deduplicated per session_id (S1 + S2 = 6 rows, NOT 9!)
    assert xs["human"] is not None
    assert xs["human"]["metric_source"] == "cac_outcome"
    assert xs["human"]["n"] == 6
    assert xs["human"]["reviewers"] == ["Ana", "Bo"]

    # Deuna primary metric falls back to expected_verdict; cac_outcome fields remain None
    deuna = by_name["Deuna · 1"]
    assert deuna["runs_total"] == 2
    assert deuna["summary"]["metric_source"] == "expected_verdict"
    assert deuna["summary"]["accuracy"] == 0.667
    assert deuna["summary"]["mean_recall"] == 0.75
    assert deuna["summary"]["min_recall"] == 0.5
    assert deuna["summary"]["max_recall"] == 1.0
    assert deuna["summary"]["human"] is None
    assert deuna["summary"]["cac_outcome"]["n"] == 0
    for k in ("accuracy", "precision", "recall", "f1", "false_scale", "winners_caught",
              "mean_accuracy", "min_accuracy", "max_accuracy"):
        assert deuna["summary"]["cac_outcome"][k] is None

    # Strictly read-only, zero LLM calls, open session unchanged
    assert env.msgs.calls == [] and env.calls["vision"] == [] and env.calls["forbidden"] == 0
    assert _tree(env.up) == before_tree
    assert _digest(env.up / OPEN) == before_open
    assert config.DATASET_ID == OPEN


def test_pagination_and_all_filters(env):
    # Create 3 distinct campaigns with different prompts, models, modes, and statuses
    pid2 = pv.create("P6", prompts.P6.replace("--- End of examples ---", "TUNED\n--- End of examples ---"))["id"]
    _setup_deuna_sessions(env.up)
    for d in ("deuna_1", "deuna_2"):
        # Make deuna_1 and deuna_2 two distinct campaigns for pagination testing
        camp = "DeunaA" if d == "deuna_1" else "DeunaB"
        _csv(env.up / d / "campaigns.csv", ["campaign_id", "brand"], [[d, camp]])

    # Campaign 1: XTB (full, P6, CHOICE, done) + collection child (full, P6, OTHER, done)
    jobs.start_bulk([S1], "P6", *CHOICE.values(), "full", background=False)
    j_child = jobs.start_bulk([S1], "P6", *OTHER.values(), "full", background=False)
    child_sid = jobs.read_job(j_child["job_id"])["sessions"][S1]["target_session"]
    col_id = _sj(child_sid)["collection"]["id"]

    # Campaign 2: DeunaA (score_only, P6, CHOICE, done)
    jobs.start_bulk(["deuna_1"], "P6", *CHOICE.values(), "score_only", background=False)

    # Campaign 3: DeunaB (score_only, P6.2, CHOICE, partial/stopped on v2)
    env.msgs.hook = lambda sid, vid: jobs.cancel_bulk() if vid == "v1" else None
    jobs.start_bulk(["deuna_2"], pid2, *CHOICE.values(), "score_only", background=False)
    env.msgs.hook = None

    c = TestClient(app)
    # Pagination: 3 campaigns total, limit=2 -> page 1 has 2, page 2 has 1, page 3 has 0
    p1 = c.get("/api/admin/evaluations", params={"page": 1, "limit": 2}).json()
    p2 = c.get("/api/admin/evaluations", params={"page": 2, "limit": 2}).json()
    p3 = c.get("/api/admin/evaluations", params={"page": 3, "limit": 2}).json()
    assert p1["total_campaigns"] == 3 and p1["total_pages"] == 2 and p1["total_runs"] == 4
    assert len(p1["campaigns"]) == 2 and p1["pagination"]["has_next"] is True and p1["pagination"]["has_prev"] is False
    assert len(p2["campaigns"]) == 1 and p2["pagination"]["has_next"] is False and p2["pagination"]["has_prev"] is True
    assert len(p3["campaigns"]) == 0
    seen_keys = [x["campaign_key"] for x in p1["campaigns"] + p2["campaigns"]]
    assert len(set(seen_keys)) == 3

    # Filter: campaign
    f_camp = c.get("/api/admin/evaluations", params={"campaign": "DeunaA"}).json()
    assert f_camp["total_campaigns"] == 1 and f_camp["campaigns"][0]["brand"] == "DeunaA"

    # Filter: collection_id
    f_col = c.get("/api/admin/evaluations", params={"collection_id": col_id}).json()
    assert f_col["total_campaigns"] == 1 and f_col["total_runs"] == 2

    # Filter: prompt_id
    f_prompt = c.get("/api/admin/evaluations", params={"prompt_id": pid2}).json()
    assert f_prompt["total_runs"] == 1 and f_prompt["campaigns"][0]["brand"] == "DeunaB"

    # Filter: model (matches model or provider)
    f_mod = c.get("/api/admin/evaluations", params={"model": OTHER["model"]}).json()
    assert f_mod["total_runs"] == 1 and f_mod["campaigns"][0]["runs"][0]["session_id"] == child_sid
    f_prov = c.get("/api/admin/evaluations", params={"model": "anthropic"}).json()
    assert f_prov["total_runs"] == 4

    # Filter: mode
    assert c.get("/api/admin/evaluations", params={"mode": "full"}).json()["total_runs"] == 2
    assert c.get("/api/admin/evaluations", params={"mode": "score_only"}).json()["total_runs"] == 2

    # Filter: status (partial and stopped alias)
    assert c.get("/api/admin/evaluations", params={"status": "partial"}).json()["total_runs"] == 1
    assert c.get("/api/admin/evaluations", params={"status": "stopped"}).json()["total_runs"] == 1
    assert c.get("/api/admin/evaluations", params={"status": "done"}).json()["total_runs"] == 3

    # Invalid query params -> 422
    assert c.get("/api/admin/evaluations", params={"mode": "invalid"}).status_code == 422
    assert c.get("/api/admin/evaluations", params={"page": 0}).status_code == 422
    assert c.get("/api/admin/evaluations", params={"limit": 0}).status_code == 422


def test_unlocked_gt_unscored_and_mixed_provider_exclusion(env, monkeypatch):
    # Prepare claude_code features on S1 so we can create a mixed-provider run
    orig_cc = llm._ADAPTERS["claude_code"]
    monkeypatch.setitem(
        llm._ADAPTERS,
        "claude_code",
        lambda model, content, *a: {
            "text": _reply("SCALE"), "input_tokens": 10, "output_tokens": 5, "stop_reason": "end_turn"
        },
    )
    for v in VIDEOS:
        src_feat = env.up / S1 / "runs" / v / "llm" / pipeline.llm_slug(CHOICE) / "features.json"
        dst_dir = env.up / S1 / "runs" / v / "llm" / pipeline.llm_slug({"provider": "claude_code", "model": CHOICE["model"]})
        dst_dir.mkdir(parents=True, exist_ok=True)
        (dst_dir / "features.json").write_text(src_feat.read_text())

    try:
        # 1) Mixed score_only run on S1 (anthropic + claude_code)
        env.msgs.hook = lambda sid, vid: jobs.cancel_bulk() if vid == "v1" else None
        j_mixed = jobs.start_bulk([S1], "P6", *CHOICE.values(), "score_only", background=False)
        env.msgs.hook = None
        jobs.resume_bulk(j_mixed["job_id"], provider="claude_code", background=False)

        # 2) Unmixed score_only run on S2 (anthropic) with UNLOCKED ground truth + manual review
        _csv(env.up / S2 / "manual_review.csv",
             ["video_id", "reviewer", "decision", "minutes_spent"],
             [["v1", "Ana", "SCALE", 2.0]])
        s2_meta = _sj(S2)
        s2_meta["ground_truth"] = {"locked_at": None}
        (env.up / S2 / "session.json").write_text(json.dumps(s2_meta))

        # Cancel after S1 so we also get an unscored pending session in a separate job
        j_s2 = jobs.start_bulk([S2], "P6", *CHOICE.values(), "score_only", background=False)
        env.msgs.hook = lambda sid, vid: jobs.cancel_bulk() if vid == "v1" else None
        j_partial = jobs.start_bulk([S1, S2], "P6", *CHOICE.values(), "score_only", background=False)
        env.msgs.hook = None

        env.msgs.calls.clear()
        body = TestClient(app).get("/api/admin/evaluations").json()

        # Mixed run is labeled mixed=True and included in mixed_runs + campaign summary,
        # but EXCLUDED from by_llm single-provider breakdown!
        mixed_id = f"score_only:{j_mixed['job_id']}:{S1}"
        assert mixed_id in body["mixed_runs"]
        runs_by_id = {r["run_id"]: r for c in body["campaigns"] for r in c["runs"]}
        mr = runs_by_id[mixed_id]
        assert mr["mixed"] is True
        assert mr["providers"] == ["anthropic", "claude_code"]
        assert mr["metrics"]["accuracy"] == 1.0

        # S2 (unlocked GT) and S2 in j_partial (pending/unscored) must have None metrics and None human
        ur = runs_by_id[f"score_only:{j_s2['job_id']}:{S2}"]
        assert ur["ground_truth_locked"] is False
        assert ur["metrics"] is None and ur["human"] is None

        pr = runs_by_id[f"score_only:{j_partial['job_id']}:{S2}"]
        assert pr["status"] == "pending" and pr["videos_scored"] == 0
        assert pr["metrics"] is None and pr["human"] is None

        # by_llm only counts unmixed runs (the 1 evaluated unmixed run on S1 in j_partial)
        assert list(body["by_llm"].keys()) == [f"anthropic / {CHOICE['model']}"]
        llm_entry = body["by_llm"][f"anthropic / {CHOICE['model']}"]
        assert llm_entry["mixed_runs"] == 0
        assert llm_entry["runs_evaluated"] == 1
        assert body["summary"]["runs_evaluated"] == 2  # mixed run + S1 in j_partial
    finally:
        monkeypatch.setitem(llm._ADAPTERS, "claude_code", orig_cc)


def test_soft_deleted_and_trashed_excluded(env):
    jobs.start_bulk([S1, S2], "P6", *CHOICE.values(), "full", background=False)
    # Soft-delete marker on S1
    s1 = _sj(S1)
    s1["deleted_at"] = "2026-12-01T00:00:00Z"
    (env.up / S1 / "session.json").write_text(json.dumps(s1))
    # Real trash move on S2
    trash.trash("session", [S2])

    body = TestClient(app).get("/api/admin/evaluations").json()
    assert body["total_campaigns"] == 0 and body["total_runs"] == 0


def test_mtime_cache_hit_and_invalidation(env, monkeypatch):
    jobs.start_bulk([S1], "P6", *CHOICE.values(), "full", background=False)
    eval_calls = []
    orig_run = evaluate.run

    def spy_run(*a, **kw):
        eval_calls.append((config.DATASET_ID, kw.get("prompt_id")))
        return orig_run(*a, **kw)

    monkeypatch.setattr(evaluate, "run", spy_run)
    c = TestClient(app)

    # First call: cache miss -> calls evaluate.run once
    r1 = c.get("/api/admin/evaluations").json()
    assert len(eval_calls) == 1
    assert r1["summary"]["accuracy"] == 1.0

    # Second call with unchanged files: cache hit -> 0 evaluate.run calls
    r2 = c.get("/api/admin/evaluations").json()
    assert len(eval_calls) == 1
    assert r2["summary"] == r1["summary"]

    # Modify ground_truth.csv -> mtime/size changes -> cache invalidated -> recomputes!
    gt_path = env.up / S1 / "ground_truth.csv"
    _csv(gt_path, ["video_id", "expected_verdict", "performed_well_after_scaling", "cac"],
         [["v1", "DO_NOT_SCALE", "no", 50], ["v2", "DEFER_TO_HUMAN", "no", 10], ["v3", "DEFER_TO_HUMAN", "no", 10]])
    # Ensure mtime_ns visibly advances even on coarse filesystems
    st = gt_path.stat()
    os.utime(gt_path, ns=(st.st_atime_ns, st.st_mtime_ns + 1_000_000))

    r3 = c.get("/api/admin/evaluations").json()
    assert len(eval_calls) == 2
    assert r3["summary"]["false_scale"] == 1
    assert r3["summary"]["accuracy"] == 0.667

    # score_only cache hit & invalidation when answers.jsonl changes
    so_calls = []
    orig_so_eval = jobs.so.evaluate_answers

    def spy_so_eval(jid, sid):
        so_calls.append((jid, sid))
        return orig_so_eval(jid, sid)

    monkeypatch.setattr(jobs.so, "evaluate_answers", spy_so_eval)
    env.msgs.hook = lambda sid, vid: jobs.cancel_bulk() if vid == "v1" else None
    j_so = jobs.start_bulk([S2], "P6", *CHOICE.values(), "score_only", background=False)
    env.msgs.hook = None

    c.get("/api/admin/evaluations")
    assert len(so_calls) == 1
    c.get("/api/admin/evaluations")
    assert len(so_calls) == 1  # cached!

    jobs.resume_bulk(j_so["job_id"], background=False)
    r4 = c.get("/api/admin/evaluations").json()
    assert len(so_calls) == 2  # invalidated by answers.jsonl / job.json mtime change
    runs_by_id = {r["run_id"]: r for camp in r4["campaigns"] for r in camp["runs"]}
    assert runs_by_id[f"score_only:{j_so['job_id']}:{S2}"]["videos_scored"] == 3


def test_inferred_legacy_full_session_included(env):
    # Legacy session with score_p6.json on disk and no "run" key in session.json
    default_choice = config.default_llm()
    for v in VIDEOS:
        d = env.up / S1 / "runs" / v / "llm" / pipeline.llm_slug(default_choice)
        d.mkdir(parents=True, exist_ok=True)
        (d / "score_p6.json").write_text(json.dumps({
            "video_id": v, "verdict": "SCALE", "model_verdict": "SCALE",
            "score": 80, "prompt_sha256": pv.get("P6")["sha256"], "reasons": ["a", "b", "c"],
            "raw_output": _reply("SCALE", 80),
        }))

    body = TestClient(app).get("/api/admin/evaluations").json()
    assert body["total_runs"] == 1
    r = body["campaigns"][0]["runs"][0]
    assert r["session_id"] == S1 and r["inferred"] is True and r["mode"] == "full"
    assert r["videos_scored"] == 3 and r["metrics"]["accuracy"] == 1.0


def test_ai_duration_and_human_timing_aggregation(env):
    # S1 has Ana (mean 3.0 min = 180.0 s); S2 has Bo (mean 4.0 min = 240.0 s)
    _csv(env.up / S1 / "manual_review.csv",
         ["video_id", "reviewer", "decision", "minutes_spent"],
         [["v1", "Ana", "SCALE", 4.0], ["v2", "Ana", "SCALE", 2.0], ["v3", "Ana", "DO_NOT_SCALE", 3.0]])
    _csv(env.up / S2 / "manual_review.csv",
         ["video_id", "reviewer", "decision", "minutes_spent"],
         [["v1", "Bo", "SCALE", 5.0], ["v2", "Bo", "DO_NOT_SCALE", 4.0], ["v3", "Bo", "DO_NOT_SCALE", 3.0]])

    # 1) Full run on S1 (CHOICE): 12.0s wall time + per-video timing (6.0s, 9.0s -> mean 7.5s)
    jobs.start_bulk([S1], "P6", *CHOICE.values(), "full", background=False)
    s1_meta = _sj(S1)
    s1_meta["run"]["started_at"] = "2026-12-01T10:00:00+00:00"
    s1_meta["run"]["finished_at"] = "2026-12-01T10:00:12+00:00"
    (env.up / S1 / "session.json").write_text(json.dumps(s1_meta))
    for vid, dur in (("v1", (1.0, 2.0, 3.0)), ("v2", (2.0, 3.0, 4.0))):
        (env.up / S1 / "runs" / vid / "timing.json").write_text(json.dumps({
            "preprocess": dur[0], "analyse": dur[1], "score_p6": dur[2],
        }))

    # 2) Full collection child run on S1 (OTHER): 18.0s wall time + per-video timing (8.5s)
    j_child = jobs.start_bulk([S1], "P6", *OTHER.values(), "full", background=False)
    child_sid = jobs.read_job(j_child["job_id"])["sessions"][S1]["target_session"]
    child_meta = _sj(child_sid)
    child_meta["run"]["started_at"] = "2026-12-01T11:00:00+00:00"
    child_meta["run"]["finished_at"] = "2026-12-01T11:00:18+00:00"
    (env.up / child_sid / "session.json").write_text(json.dumps(child_meta))
    (env.up / child_sid / "runs" / "v1" / "timing.json").write_text(json.dumps({
        "preprocess": 1.5, "analyse": 2.5, "score_p6": 4.5,
    }))

    # 3) Score-only bulk job over [S1, S2] (CHOICE), cancelled on S2 v1 so S1 is timed (6.0s) and S2 is pending (None)
    env.msgs.hook = lambda sid, vid: jobs.cancel_bulk() if sid == S2 and vid == "v1" else None
    j_so = jobs.start_bulk([S1, S2], "P6", *CHOICE.values(), "score_only", background=False)
    env.msgs.hook = None
    ans_s1 = jobs.so.answers_path(j_so["job_id"], S1)
    rows = [json.loads(line) for line in ans_s1.read_text(encoding="utf-8").splitlines() if line.strip()]
    for idx, row in enumerate(rows):
        row["at"] = f"2026-12-01T12:00:0{idx * 3}+00:00"
    ans_s1.write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")

    # 4) Separate evaluated score-only run on S2 (CHOICE) with 12.0s duration for Bo human baseline
    j_s2 = jobs.start_bulk([S2], "P6", *CHOICE.values(), "score_only", background=False)
    ans_s2 = jobs.so.answers_path(j_s2["job_id"], S2)
    rows2 = [json.loads(line) for line in ans_s2.read_text(encoding="utf-8").splitlines() if line.strip()]
    for idx, row in enumerate(rows2):
        row["at"] = f"2026-12-01T13:00:{idx * 6:02d}+00:00"
    ans_s2.write_text("\n".join(json.dumps(r) for r in rows2) + "\n", encoding="utf-8")

    jobs.clear_evaluations_cache()
    env.msgs.calls.clear()
    env.calls["vision"].clear()
    before_tree = _tree(env.up)

    body = TestClient(app).get("/api/admin/evaluations").json()
    assert body["total_campaigns"] == 1
    assert body["total_runs"] == 5

    xtb = body["campaigns"][0]
    runs_by_id = {r["run_id"]: r for r in xtb["runs"]}

    r_full = runs_by_id[f"full:{S1}:1"]
    assert r_full["duration_s"] == 12.0
    assert r_full["mean_per_video_s"] == 7.5
    assert r_full["human"]["mean_minutes"] == 3.0
    assert r_full["human"]["mean_s"] == 180.0

    r_child = runs_by_id[f"full:{child_sid}:2"]
    assert r_child["duration_s"] == 18.0
    assert r_child["mean_per_video_s"] == 8.5

    r_so_s1 = runs_by_id[f"score_only:{j_so['job_id']}:{S1}"]
    assert r_so_s1["duration_s"] == 6.0
    assert r_so_s1["mean_per_video_s"] is None
    assert r_so_s1["human"]["mean_minutes"] == 3.0
    assert r_so_s1["human"]["mean_s"] == 180.0

    r_so_pending = runs_by_id[f"score_only:{j_so['job_id']}:{S2}"]
    assert r_so_pending["duration_s"] is None
    assert r_so_pending["mean_per_video_s"] is None

    r_so_s2 = runs_by_id[f"score_only:{j_s2['job_id']}:{S2}"]
    assert r_so_s2["duration_s"] == 12.0
    assert r_so_s2["mean_per_video_s"] is None
    assert r_so_s2["human"]["mean_minutes"] == 4.0
    assert r_so_s2["human"]["mean_s"] == 240.0

    # Campaign summary and top summary skip the 1 untimed (None) run: timed_runs=4 (12, 18, 6, 12)
    for agg in (xtb["summary"], body["summary"]):
        assert agg["runs_total"] == 5
        assert agg["timed_runs"] == 4
        assert agg["mean_duration_s"] == 12.0
        assert agg["min_duration_s"] == 6.0
        assert agg["max_duration_s"] == 18.0
        assert agg["mean_per_video_s"] == 8.0
        # Deduplicated per-session human pooling across S1 (3,4,2=9) and S2 (5,4,3=12) -> 21/6 = 3.5 min
        assert agg["human"]["n"] == 6
        assert agg["human"]["mean_minutes"] == 3.5
        assert agg["human"]["mean_s"] == 210.0

    # by_llm splits CHOICE (12.0, 6.0, None, 12.0 -> timed=3, mean=10.0, pv=7.5) and OTHER (18.0 -> timed=1, pv=8.5)
    choice_llm = body["by_llm"][f"anthropic / {CHOICE['model']}"]
    assert choice_llm["runs_total"] == 4
    assert choice_llm["timed_runs"] == 3
    assert choice_llm["mean_duration_s"] == 10.0
    assert choice_llm["min_duration_s"] == 6.0
    assert choice_llm["max_duration_s"] == 12.0
    assert choice_llm["mean_per_video_s"] == 7.5
    assert choice_llm["human"]["mean_minutes"] == 3.5
    assert choice_llm["human"]["mean_s"] == 210.0

    other_llm = body["by_llm"][f"anthropic / {OTHER['model']}"]
    assert other_llm["runs_total"] == 1
    assert other_llm["timed_runs"] == 1
    assert other_llm["mean_duration_s"] == 18.0
    assert other_llm["min_duration_s"] == 18.0
    assert other_llm["max_duration_s"] == 18.0
    assert other_llm["mean_per_video_s"] == 8.5

    assert env.msgs.calls == [] and env.calls["vision"] == []
    assert _tree(env.up) == before_tree
    assert config.DATASET_ID == OPEN


def test_zero_timed_runs_and_by_llm_mixed_timing_exclusion(env, monkeypatch):
    # Campaign 1 (XTB): inferred legacy full run with NO timestamps, NO timing.json, and blank human minutes_spent
    _csv(env.up / S1 / "manual_review.csv",
         ["video_id", "reviewer", "decision", "minutes_spent"],
         [["v1", "Ana", "SCALE", ""], ["v2", "Ana", "SCALE", ""], ["v3", "Ana", "DO_NOT_SCALE", ""]])
    default_choice = config.default_llm()
    for v in VIDEOS:
        d = env.up / S1 / "runs" / v / "llm" / pipeline.llm_slug(default_choice)
        d.mkdir(parents=True, exist_ok=True)
        (d / "score_p6.json").write_text(json.dumps({
            "video_id": v, "verdict": "SCALE", "model_verdict": "SCALE",
            "score": 80, "prompt_sha256": pv.get("P6")["sha256"], "reasons": ["a", "b", "c"],
            "raw_output": _reply("SCALE", 80),
        }))

    # Campaign 2 (Deuna): 1 mixed score_only run (30.0s) + 1 unmixed score_only run (10.0s)
    _setup_deuna_sessions(env.up)
    orig_cc = llm._ADAPTERS["claude_code"]
    monkeypatch.setitem(
        llm._ADAPTERS,
        "claude_code",
        lambda model, content, *a: {
            "text": _reply("SCALE"), "input_tokens": 10, "output_tokens": 5, "stop_reason": "end_turn"
        },
    )
    for v in VIDEOS:
        src_feat = env.up / "deuna_1" / "runs" / v / "llm" / pipeline.llm_slug(CHOICE) / "features.json"
        dst_dir = env.up / "deuna_1" / "runs" / v / "llm" / pipeline.llm_slug({"provider": "claude_code", "model": CHOICE["model"]})
        dst_dir.mkdir(parents=True, exist_ok=True)
        (dst_dir / "features.json").write_text(src_feat.read_text())

    try:
        env.msgs.hook = lambda sid, vid: jobs.cancel_bulk() if vid == "v1" else None
        j_mixed = jobs.start_bulk(["deuna_1"], "P6", *CHOICE.values(), "score_only", background=False)
        env.msgs.hook = None
        jobs.resume_bulk(j_mixed["job_id"], provider="claude_code", background=False)
        ans_mixed = jobs.so.answers_path(j_mixed["job_id"], "deuna_1")
        mrows = [json.loads(line) for line in ans_mixed.read_text(encoding="utf-8").splitlines() if line.strip()]
        for idx, row in enumerate(mrows):
            row["at"] = f"2026-12-01T14:00:{idx * 15:02d}+00:00"
        ans_mixed.write_text("\n".join(json.dumps(r) for r in mrows) + "\n", encoding="utf-8")

        j_clean = jobs.start_bulk(["deuna_2"], "P6", *CHOICE.values(), "score_only", background=False)
        ans_clean = jobs.so.answers_path(j_clean["job_id"], "deuna_2")
        crows = [json.loads(line) for line in ans_clean.read_text(encoding="utf-8").splitlines() if line.strip()]
        for idx, row in enumerate(crows):
            row["at"] = f"2026-12-01T15:00:{idx * 5:02d}+00:00"
        ans_clean.write_text("\n".join(json.dumps(r) for r in crows) + "\n", encoding="utf-8")

        jobs.clear_evaluations_cache()
        body = TestClient(app).get("/api/admin/evaluations").json()
        by_name = {c["campaign_name"]: c for c in body["campaigns"]}

        # Zero timed runs -> timed_runs == 0 and all duration stats are None (never 0)
        xtb_s = by_name["XTB · 1"]["summary"]
        assert xtb_s["timed_runs"] == 0
        assert xtb_s["mean_duration_s"] is None
        assert xtb_s["min_duration_s"] is None
        assert xtb_s["max_duration_s"] is None
        assert xtb_s["mean_per_video_s"] is None
        assert xtb_s["human"] is not None
        assert xtb_s["human"]["mean_minutes"] is None
        assert xtb_s["human"]["mean_s"] is None

        # Deuna summary includes mixed run (30s) + clean run (10s) -> mean 20.0s
        deuna_s = by_name["Deuna · 1"]["summary"]
        assert deuna_s["timed_runs"] == 2
        assert deuna_s["mean_duration_s"] == 20.0
        assert deuna_s["min_duration_s"] == 10.0
        assert deuna_s["max_duration_s"] == 30.0

        # by_llm bucket with 0 timed runs (S1 legacy inferred run) returns timed_runs == 0 and None duration stats
        untimed_llm = body["by_llm"][f"{default_choice['provider']} / {default_choice['model']}"]
        assert untimed_llm["runs_total"] == 1
        assert untimed_llm["timed_runs"] == 0
        assert untimed_llm["mean_duration_s"] is None
        assert untimed_llm["min_duration_s"] is None
        assert untimed_llm["max_duration_s"] is None
        assert untimed_llm["mean_per_video_s"] is None

        # by_llm excludes the mixed run on deuna_1 (only counts deuna_2 = 10.0s)
        llm_s = body["by_llm"][f"anthropic / {CHOICE['model']}"]
        assert llm_s["mixed_runs"] == 0
        assert llm_s["runs_total"] == 1
        assert llm_s["timed_runs"] == 1
        assert llm_s["mean_duration_s"] == 10.0
        assert llm_s["min_duration_s"] == 10.0
        assert llm_s["max_duration_s"] == 10.0
        assert llm_s["mean_per_video_s"] is None
    finally:
        monkeypatch.setitem(llm._ADAPTERS, "claude_code", orig_cc)




def test_every_prompt_with_answers_gets_its_own_row(env):
    """A session scored by P5 (baseline), P6 and another version shows one row per prompt, so the
    prompt filter on #/reports offers P5 and every P6-family version, not only the run's prompt."""
    default_choice = config.default_llm()
    v2 = pv.create("P6", pv.text("P6") + "\nExtra line.", note="test")["id"]
    for v in VIDEOS:
        d = env.up / S1 / "runs" / v / "llm" / pipeline.llm_slug(default_choice)
        d.mkdir(parents=True, exist_ok=True)
        for stage, pid in (("score_p6", "P6"), ("score_p5", "P5"), (pv.stage(v2), v2)):
            (d / f"{stage}.json").write_text(json.dumps({
                "video_id": v, "verdict": "SCALE", "model_verdict": "SCALE",
                "score": 80, "prompt_sha256": pv.get(pid)["sha256"], "reasons": ["a", "b", "c"],
                "raw_output": _reply("SCALE", 80),
            }))
    before_tree = _tree(env.up)

    body = TestClient(app).get("/api/admin/evaluations").json()
    rows = {r["prompt_id"]: r for c in body["campaigns"] for r in c["runs"]}
    assert set(rows) == {"P5", "P6", v2}
    assert set(body["available_filters"]["prompts"]) == {"P5", "P6", v2}
    assert rows["P6"]["run_id"] == f"full:{S1}:1" and not rows["P6"].get("companion")
    for pid in ("P5", v2):
        r = rows[pid]
        assert r["companion"] is True and r["run_id"] == f"full:{S1}:1:{pid}"
        assert r["session_id"] == S1 and r["videos_scored"] == 3 and r["metrics"] is not None
        assert r["timing"] is None and r["duration_s"] is None

    only_p5 = TestClient(app).get("/api/admin/evaluations?prompt_id=P5").json()
    assert only_p5["total_runs"] == 1
    assert only_p5["campaigns"][0]["runs"][0]["prompt_id"] == "P5"
    assert _tree(env.up) == before_tree
