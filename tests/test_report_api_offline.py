"""Offline tests for admin-only /api/reports/* endpoints (TASK-11-02 / FEAT-013).

Runs strictly offline in temp uploads/ with zero LLM calls and zero writes under uploads/.
"""

import csv
import hashlib
import io
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import auth, config, dataset, ingest, llm, report
from app.auth import Role, User
from app.main import app
from scripts import report_runs
from tests.test_claude_code import _csv
from tests.test_prompt_evidence import CHOICE, VIDEOS, _session

S1 = "20260401-000001-000000"
S2 = "20260401-000002-000000"
OPEN = "20260401-000003-000000"
UNLOCKED = "20260401-000099-000000"
COL = "col-20260401-000000-000000"

ADMIN = User(id="user_admin", email="admin@partgram.ai", name="Admin", role=Role.ADMIN)
BRAND = User(id="user_nike", email="brand@nike.la", name="Nike", role=Role.BRAND, brand_name="Nike")
TESTER = User(id="user_tester_x", email="tester@partgram.ai", name="Tess", role=Role.TESTER)


@pytest.fixture
def real_auth():
    """Clear conftest auto-admin overrides for strict RBAC tests and restore afterwards."""
    saved = dict(app.dependency_overrides)
    for dep in (auth.get_current_user, auth.get_current_user_optional, auth.require_admin):
        app.dependency_overrides.pop(dep, None)
    yield
    app.dependency_overrides.clear()
    app.dependency_overrides.update(saved)


def _client(user=None) -> TestClient:
    if user is None:
        return TestClient(app)
    token = auth.create_access_token(user)
    return TestClient(app, headers={"Authorization": f"Bearer {token}"})


def _snapshot(root: Path):
    files = {
        str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(root.rglob("*"))
        if p.is_file()
    }
    dirs = [str(p.relative_to(root)) for p in sorted(root.rglob("*")) if p.is_dir()]
    return files, dirs


def _write_csvs(d: Path) -> None:
    _csv(d / "campaigns.csv", ["campaign_id", "brand", "target_cac"], [["1", "XTB", 20]])
    _csv(d / "creators.csv", ["creator_id", "handle"], [["c1", "@a"]])
    _csv(
        d / "videos.csv",
        ["video_id", "creator_id", "campaign_id", "hours_since_post", "reach", "views",
         "total_interactions", "saved", "shares"],
        [[v, "c1", "1", 200, 50000, 60000, 3000, 500, 200] for v in VIDEOS],
    )


@pytest.fixture
def env(monkeypatch):
    """Build scored sessions S1/S2, open session OPEN, unlocked session UNLOCKED, and collection COL."""
    up = config.UPLOADS

    for idx, sid in enumerate((S1, S2), start=1):
        _session(up, sid, f"XTB · {idx}", collection={"id": COL, "name": "Test Col", "index": idx})
        d = up / sid
        meta = json.loads((d / "session.json").read_text(encoding="utf-8"))
        meta["llm"] = CHOICE
        meta["ground_truth"] = {"locked_at": "2026-10-18T00:31:37+00:00"}
        (d / "session.json").write_text(json.dumps(meta), encoding="utf-8")
        _write_csvs(d)

    col_dir = up / "_collections" / COL
    col_dir.mkdir(parents=True, exist_ok=True)
    (col_dir / "collection.json").write_text(
        json.dumps({"id": COL, "name": "Test Col", "source": S1, "source_is_run": True, "children": [S2]}),
        encoding="utf-8",
    )

    _session(up, OPEN, "Active Open Session")
    open_dir = up / OPEN
    open_meta = json.loads((open_dir / "session.json").read_text(encoding="utf-8"))
    open_meta["llm"] = CHOICE
    (open_dir / "session.json").write_text(json.dumps(open_meta), encoding="utf-8")
    _write_csvs(open_dir)

    unlocked_dir = up / UNLOCKED
    unlocked_dir.mkdir(parents=True, exist_ok=True)
    (unlocked_dir / "session.json").write_text(
        json.dumps({
            "id": UNLOCKED,
            "name": "Unlocked Campaign",
            "llm": CHOICE,
            "ground_truth": {"rows": {"v1": {"expected_verdict": "SCALE"}}},
        }),
        encoding="utf-8",
    )
    _write_csvs(unlocked_dir)

    config.activate(OPEN)
    ingest.load_inputs.cache_clear()

    monkeypatch.setattr(llm, "complete", lambda *a, **kw: pytest.fail("llm.complete must not be called"))
    monkeypatch.setattr(llm, "client", lambda *a, **kw: pytest.fail("llm.client must not be called"))

    yield up

    monkeypatch.undo()
    config.activate(None)
    ingest.load_inputs.cache_clear()


def test_reports_rbac_401_403_200(env, real_auth):
    endpoints = (
        f"/api/reports/session/{S1}",
        f"/api/reports/sessions?ids={S1},{S2}",
        f"/api/reports/collection/{COL}",
    )
    before = _snapshot(env)

    # 401 unauthenticated
    anon = _client(None)
    for url in endpoints:
        assert anon.get(url).status_code == 401

    # 403 brand and tester
    for user in (BRAND, TESTER):
        c = _client(user)
        for url in endpoints:
            assert c.get(url).status_code == 403

    # 200 admin
    adm = _client(ADMIN)
    for url in endpoints:
        r = adm.get(url)
        assert r.status_code == 200, (url, r.text)

    assert _snapshot(env) == before


def test_reports_markdown_json_csv_and_download_headers(env):
    c = TestClient(app)

    # Markdown output has key classification metrics
    md_res = c.get(f"/api/reports/session/{S1}")
    assert md_res.status_code == 200
    assert md_res.headers["content-type"].startswith("text/markdown")
    assert "content-disposition" not in md_res.headers
    md_text = md_res.text
    for expected_tok in (
        "Accuracy",
        "Precision",
        "Recall",
        "F1",
        "TP",
        "FP",
        "FN",
        "TN",
        f"# Evaluation Report: `{S1}`",
    ):
        assert expected_tok in md_text

    # JSON parses cleanly across all 3 endpoints
    r_s_json = c.get(f"/api/reports/session/{S1}", params={"format": "json"})
    assert r_s_json.status_code == 200
    assert r_s_json.headers["content-type"].startswith("application/json")
    s_json = r_s_json.json()
    assert "classification" in s_json and "videos" in s_json

    r_ss_json = c.get("/api/reports/sessions", params={"ids": f"{S1},{S2}", "format": "json"})
    assert r_ss_json.status_code == 200
    ss_json = r_ss_json.json()
    assert isinstance(ss_json, list) and [x["session_id"] for x in ss_json] == [S1, S2]

    r_c_json = c.get(f"/api/reports/collection/{COL}", params={"format": "json"})
    assert r_c_json.status_code == 200
    c_json = r_c_json.json()
    assert c_json["id"] == COL and "aggregate" in c_json

    # CSV parses cleanly across all 3 endpoints
    r_s_csv = c.get(f"/api/reports/session/{S1}", params={"type": "classification", "format": "csv"})
    assert r_s_csv.status_code == 200
    assert r_s_csv.headers["content-type"].startswith("text/csv")
    clf_rows = list(csv.reader(io.StringIO(r_s_csv.text)))
    assert clf_rows[0][:5] == ["Metric", "P5 vs Expected", "P5 vs CAC", "P6 vs Expected", "P6 vs CAC"]
    assert len(clf_rows) >= 9

    r_ss_csv = c.get("/api/reports/sessions", params={"ids": f"{S1},{S2}", "format": "csv"})
    assert r_ss_csv.status_code == 200
    ss_rows = list(csv.reader(io.StringIO(r_ss_csv.text)))
    assert ss_rows[0][0] == "Session ID"
    assert any(row[0] == S1 for row in ss_rows)

    r_c_csv = c.get(f"/api/reports/collection/{COL}", params={"format": "csv"})
    assert r_c_csv.status_code == 200
    assert "# Multi-Run Aggregate Performance" in r_c_csv.text
    assert "# Per-Run Overview" in r_c_csv.text

    # download=1 sets Content-Disposition: attachment with appropriate filename
    dl_cases = [
        (f"/api/reports/session/{S1}", {"format": "markdown", "download": 1}, f'attachment; filename="report-{S1}.md"'),
        (f"/api/reports/session/{S1}", {"format": "csv", "download": "true"}, f'attachment; filename="report-{S1}.csv"'),
        (f"/api/reports/session/{S1}", {"format": "json", "download": 1}, f'attachment; filename="report-{S1}.json"'),
        ("/api/reports/sessions", {"ids": S1, "format": "markdown", "download": 1}, 'attachment; filename="report-sessions.md"'),
        (f"/api/reports/collection/{COL}", {"format": "csv", "download": 1}, f'attachment; filename="report-{COL}.csv"'),
    ]
    for url, params, expected_cd in dl_cases:
        resp = c.get(url, params=params)
        assert resp.status_code == 200
        assert resp.headers.get("content-disposition") == expected_cd


def test_reports_validation_422_and_not_found_404(env):
    c = TestClient(app)

    # 422 on invalid type/format/prompt_id/limit
    for url in (
        f"/api/reports/session/{S1}",
        "/api/reports/sessions",
        f"/api/reports/collection/{COL}",
    ):
        assert c.get(url, params={"type": "invalid_type"}).status_code == 422
        assert c.get(url, params={"format": "xml"}).status_code == 422
        assert c.get(url, params={"format": "table"}).status_code == 422
        assert c.get(url, params={"prompt_id": "P5"}).status_code == 422
        assert c.get(url, params={"prompt_id": "P6.999"}).status_code == 422

    assert c.get("/api/reports/sessions", params={"limit": -1}).status_code == 422

    # 404 on unknown session or collection
    assert c.get("/api/reports/session/nonexistent-session").status_code == 404
    assert c.get("/api/reports/session/../etc").status_code == 404
    assert c.get("/api/reports/sessions", params={"ids": f"{S1},nonexistent-session"}).status_code == 404
    assert c.get("/api/reports/collection/col-nonexistent").status_code == 404


def test_reports_parity_with_app_report_and_cli(env, capsys):
    c = TestClient(app)

    for fmt in ("markdown", "json", "csv"):
        for rtype in ("all", "summary", "classification", "videos", "features", "timing", "collection"):
            r = c.get(f"/api/reports/session/{S1}", params={"type": rtype, "format": fmt})
            assert r.status_code == 200
            expected = report.generate_session_report(S1, report_type=rtype, format_type=fmt, na=config.NA)
            assert r.text == expected

        rc = c.get(f"/api/reports/collection/{COL}", params={"format": fmt})
        assert rc.status_code == 200
        assert rc.text == report.generate_collection_report(COL, format_type=fmt, na=config.NA)

        rss = c.get("/api/reports/sessions", params={"ids": f"{S1},{S2}", "format": fmt})
        assert rss.status_code == 200
        assert rss.text == report.generate_sessions_report([S1, S2], limit=20, format_type=fmt, na=config.NA)

    # CLI parity for json & csv (which share config.NA default)
    for fmt in ("json", "csv"):
        with pytest.MonkeyPatch.context() as m:
            m.setattr("sys.argv", ["report_runs.py", S1, "--format", fmt])
            report_runs.main()
        cli_s = capsys.readouterr().out
        assert c.get(f"/api/reports/session/{S1}", params={"format": fmt}).text + "\n" == cli_s

        with pytest.MonkeyPatch.context() as m:
            m.setattr("sys.argv", ["report_runs.py", "--collection", COL, "--format", fmt])
            report_runs.main()
        cli_c = capsys.readouterr().out
        assert c.get(f"/api/reports/collection/{COL}", params={"format": fmt}).text + "\n" == cli_c


def test_reports_read_only_active_session_unchanged_and_zero_llm(env, monkeypatch):
    c = TestClient(app)
    before_id = config.DATASET_ID
    before_data = config.DATA
    before_snap = _snapshot(env)

    monkeypatch.setattr(config, "activate", lambda *a, **kw: pytest.fail("config.activate must not be called"))
    monkeypatch.setattr(dataset, "_activate", lambda *a, **kw: pytest.fail("dataset._activate must not be called"))

    for fmt in ("markdown", "json", "csv"):
        assert c.get(f"/api/reports/session/{S2}", params={"format": fmt}).status_code == 200
        assert c.get("/api/reports/sessions", params={"ids": f"{S1},{S2}", "format": fmt}).status_code == 200
        assert c.get(f"/api/reports/collection/{COL}", params={"format": fmt}).status_code == 200

    assert config.DATASET_ID == before_id == OPEN
    assert config.DATA == before_data
    assert _snapshot(env) == before_snap


def test_missing_and_unlocked_metrics_render_not_available_and_none(env):
    c = TestClient(app)

    # Markdown: renders "not available", never "0.0%"
    md_resp = c.get(f"/api/reports/session/{UNLOCKED}", params={"format": "markdown"})
    assert md_resp.status_code == 200
    assert "NOT AVAILABLE (Warning)" in md_resp.text
    assert "not available" in md_resp.text
    assert "0.0%" not in md_resp.text

    # CSV: renders "not available" for missing metrics, never "0"
    csv_clf = c.get(f"/api/reports/session/{UNLOCKED}", params={"type": "classification", "format": "csv"})
    assert csv_clf.status_code == 200
    rows = list(csv.reader(io.StringIO(csv_clf.text)))
    assert rows[0][:5] == ["Metric", "P5 vs Expected", "P5 vs CAC", "P6 vs Expected", "P6 vs CAC"]
    for row in rows[1:]:
        assert row[1:] == ["not available"] * 4

    csv_vid = c.get(f"/api/reports/session/{UNLOCKED}", params={"type": "videos", "format": "csv"})
    assert csv_vid.status_code == 200
    vid_rows = list(csv.reader(io.StringIO(csv_vid.text)))
    assert len(vid_rows) == 1 + len(VIDEOS)
    for row in vid_rows[1:]:
        assert row[2] == "not available"
        assert row[6] == "not available"
        assert row[7] == "not available"
        assert row[8] == "not available"

    # JSON: missing metrics remain None (never 0)
    json_resp = c.get(f"/api/reports/session/{UNLOCKED}", params={"format": "json"})
    assert json_resp.status_code == 200
    payload = json_resp.json()
    p6_all = payload["classification"]["expected_verdict"]["all"]["P6 multimodal"]
    assert p6_all["accuracy"] is None
    assert p6_all["precision"] is None
    assert p6_all["recall"] is None
    assert p6_all["f1"] is None
    assert payload["verdict_accuracy"]["P6 multimodal, after rule guard"]["accuracy"] is None
    assert all(v["expected"] is None and v["cac"] is None for v in payload["videos"])
