"""Offline tests for scripts/report_runs.py (evaluation report in table format).

Tests formatters, blank-is-not-zero invariants, classification tables,
per-video breakdown, collection aggregates, and CLI invocation offline.
"""

import builtins
import csv
import hashlib
import io
import json
from pathlib import Path
import pandas as pd
import pytest

from scripts import report_runs
from app import config, dataset, evaluate, ingest, llm, report
from tests.test_claude_code import _csv
from tests.test_prompt_evidence import CHOICE, VIDEOS, _session

S1, S2 = "20260401-000000-000000", "20260401-000001-000000"     # two scored sessions built in the temp uploads/


@pytest.fixture(autouse=True)
def scored_sessions():
    """Two small scored sessions (P5 + P6 caches, locked-style ground truth, minimal CSVs) in the per-test temp
    uploads/ that tests/conftest.py provides; the report used to read real sessions from the user's uploads/."""
    for sid in (S1, S2):
        _session(config.UPLOADS, sid, f"XTB · {sid[-8:]}")
        d = config.UPLOADS / sid
        meta = json.loads((d / "session.json").read_text(encoding="utf-8"))
        (d / "session.json").write_text(json.dumps({**meta, "llm": CHOICE}), encoding="utf-8")
        _csv(d / "campaigns.csv", ["campaign_id", "brand", "target_cac"], [["1", "XTB", 20]])
        _csv(d / "creators.csv", ["creator_id", "handle"], [["c1", "@a"]])
        _csv(d / "videos.csv", ["video_id", "creator_id", "campaign_id", "hours_since_post", "reach", "views",
                                "total_interactions", "saved", "shares"],
             [[v, "c1", "1", 200, 50000, 60000, 3000, 500, 200] for v in VIDEOS])
    yield
    config.activate(None)
    ingest.load_inputs.cache_clear()


def test_fmt_val_adheres_to_blank_is_not_zero():
    assert report_runs.fmt_val(None) == "N/A"
    assert report_runs.fmt_val(0.75, pct=True) == "75.0%"
    assert report_runs.fmt_val(0.12345, digits=2) == "0.12"
    assert report_runs.fmt_val("SCALE") == "SCALE"
    assert report_runs.fmt_val(42) == "42"


def test_render_table_markdown():
    headers = ["Metric", "Value", "Notes"]
    rows = [["Accuracy", 0.85, "High"], ["Recall", None, "Missing"]]
    alignments = ["l", "r", "c"]
    out = report_runs.render_table(headers, rows, alignments, format_type="markdown")
    lines = out.strip().splitlines()
    assert len(lines) == 4
    assert "| Metric" in lines[0] and "| Value" in lines[0]
    assert ":---" in lines[1] and "---:" in lines[1]
    assert "0.85" in lines[2]
    assert "N/A" in lines[3]


def test_render_table_ascii_grid():
    headers = ["Col A", "Col B"]
    rows = [["Value 1", "Value 2"]]
    out = report_runs.render_table(headers, rows, format_type="table")
    assert "+" in out
    assert "=" in out
    assert "| Col A" in out or "|  Col A" in out
    assert "Value 1" in out


def test_format_classification_table_handles_empty_gracefully():
    empty_res = {}
    out = report_runs.format_classification_table(empty_res)
    assert "| Metric" in out
    assert "N/A" in out


def test_format_classification_table_with_metrics():
    res = {
        "classification": {
            "expected_verdict": {
                "all": {
                    "P5 text-only": {"n": 10, "accuracy": 0.7, "precision": 0.5, "recall": 0.667, "f1": 0.571, "tp": 2, "fp": 2, "fn": 1, "tn": 5, "winners": 3},
                    "P6 multimodal": {"n": 10, "accuracy": 0.8, "precision": 0.667, "recall": 0.667, "f1": 0.667, "tp": 2, "fp": 1, "fn": 1, "tn": 6, "winners": 3},
                }
            },
            "cac_outcome": {
                "all": {
                    "P5 text-only": {"n": 10, "accuracy": 0.7, "precision": 0.5, "recall": 0.667, "f1": 0.571, "tp": 2, "fp": 2, "fn": 1, "tn": 5, "winners": 3},
                    "P6 multimodal": {"n": 10, "accuracy": 0.8, "precision": 0.667, "recall": 0.667, "f1": 0.667, "tp": 2, "fp": 1, "fn": 1, "tn": 6, "winners": 3},
                }
            }
        }
    }
    out = report_runs.format_classification_table(res, format_type="markdown")
    assert "70.0%" in out
    assert "80.0%" in out
    assert "2/3 (66.7%)" in out
    assert "False SCALEs (FP)" in out


def test_format_videos_table():
    res = {
        "videos": [
            {
                "video_id": "vid_001",
                "scenario": "clear_winner",
                "expected": "SCALE",
                "expected_multimodal": "SCALE",
                "p5_final": "SCALE",
                "p5_score": 75,
                "p6_final": "SCALE",
                "p6_score": 82,
                "p6_rule_override": False,
                "cac": 12.50,
                "cac_call": "SCALE",
            },
            {
                "video_id": "vid_002",
                "scenario": "under_48h",
                "expected": "DO_NOT_SCALE",
                "expected_multimodal": "DO_NOT_SCALE",
                "p5_final": "DO_NOT_SCALE",
                "p5_score": 40,
                "p6_final": "DEFER_TO_HUMAN",
                "p6_score": 50,
                "p6_rule_override": True,
                "cac": None,
                "cac_call": None,
            }
        ]
    }
    out = report_runs.format_videos_table(res, format_type="markdown")
    assert "vid_001" in out
    assert "SCALE (82)" in out
    assert "MATCH" in out
    assert "OVERRIDE" in out
    assert "$12.50" in out
    assert "vid_002" in out


def test_format_features_table():
    empty_out = report_runs.format_features_table({})
    assert "No content features" in empty_out

    res = {
        "feature_accuracy": {
            "hook_strength": {"correct": 8, "n": 10, "accuracy": 0.8},
            "brand_match": {"correct": 9, "n": 10, "accuracy": 0.9},
        }
    }
    out = report_runs.format_features_table(res)
    assert "hook_strength" in out
    assert "80.0%" in out
    assert "90.0%" in out


def test_format_collection_aggregate_table():
    empty_out = report_runs.format_collection_aggregate_table({})
    assert "No collection aggregate" in empty_out

    res = {
        "aggregate": {
            "P6 multimodal, after rule guard": {
                "expected_verdict": {
                    "runs": 5,
                    "mean_accuracy": 0.74,
                    "min_accuracy": 0.60,
                    "max_accuracy": 0.90,
                    "mean_recall": 0.50,
                }
            }
        }
    }
    out = report_runs.format_collection_aggregate_table(res)
    assert "P6 multimodal, after rule guard" in out
    assert "74.0%" in out
    assert "60.0%" in out
    assert "90.0%" in out


def test_format_timing_table():
    empty_out = report_runs.format_timing_table({})
    assert "No timing statistics" in empty_out

    res = {
        "pipeline_timing": {
            "stages": {
                "score_p6": {"n": 10, "mean_s": 12.5, "median_s": 12.0, "total_s": 125.0}
            },
            "end_to_end": {"n": 10, "mean_s": 45.0, "median_s": 44.0, "total_s": 450.0},
            "human": {"n": 5, "mean_s": 30.0, "median_s": 25.0}
        }
    }
    out = report_runs.format_timing_table(res)
    assert "score_p6" in out
    assert "12.500" in out
    assert "End-to-End Pipeline" in out


def test_cli_list_invocation(capsys):
    report_runs.main_args = ["--list"]
    with pytest.MonkeyPatch.context() as m:
        m.setattr("sys.argv", ["report_runs.py", "--list"])
        report_runs.main()
    captured = capsys.readouterr()
    assert "# Available Evaluation Sessions & Collections" in captured.out
    assert "Sessions" in captured.out


def test_cli_out_file_and_json(tmp_path, capsys):
    out_file = tmp_path / "report.json"
    target = S1
    with pytest.MonkeyPatch.context() as m:
        m.setattr("sys.argv", ["report_runs.py", target, "--format", "json", "--out", str(out_file)])
        report_runs.main()
    assert out_file.exists()
    data = json.loads(out_file.read_text(encoding="utf-8"))
    assert "verdict_accuracy" in data
    assert "videos" in data


def test_cli_nonexistent_session_exits_nonzero(capsys):
    with pytest.MonkeyPatch.context() as m:
        m.setattr("sys.argv", ["report_runs.py", "nonexistent_session_id_xyz"])
        with pytest.raises(SystemExit) as exc:
            report_runs.main()
        assert exc.value.code != 0
    captured = capsys.readouterr()
    assert "Error generating evaluation report" in captured.err


def test_generate_sessions_report():
    out = report_runs.generate_sessions_report(
        session_ids=[S1, S2],
        format_type="markdown",
    )
    assert "# Cross-Session Evaluation Report" in out
    assert S1 in out
    assert S2 in out
    assert "MEAN / TOTAL" in out
    assert "P6 Mean Accuracy" in out


def test_cli_by_sessions_flag(capsys):
    with pytest.MonkeyPatch.context() as m:
        m.setattr("sys.argv", ["report_runs.py", "--by-sessions", "--limit", "2"])
        report_runs.main()
    captured = capsys.readouterr()
    assert "# Cross-Session Evaluation Report" in captured.out
    assert "Coverage" in captured.out


def test_cli_multiple_sessions_positional(capsys):
    with pytest.MonkeyPatch.context() as m:
        m.setattr("sys.argv", ["report_runs.py", S1, S2])
        report_runs.main()
    captured = capsys.readouterr()
    assert "# Cross-Session Evaluation Report" in captured.out
    assert S1 in captured.out
    assert S2 in captured.out
    assert "Beats P5?" in captured.out


def test_cli_multi_sessions_json(capsys):
    with pytest.MonkeyPatch.context() as m:
        m.setattr("sys.argv", ["report_runs.py", S1, "--format", "json", "-s"])
        report_runs.main()
    captured = capsys.readouterr()
    data = json.loads(captured.out)
    assert isinstance(data, list)
    assert data[0]["session_id"] == S1
    assert "evaluation" in data[0]


def _make_collection(col_id: str = "col-20260401-000000-000000") -> str:
    """Create a collection grouping S1 (source_is_run) and S2 in temp uploads/."""
    for idx, sid in enumerate((S1, S2), start=1):
        sf = config.UPLOADS / sid / "session.json"
        meta = json.loads(sf.read_text(encoding="utf-8"))
        meta["collection"] = {"id": col_id, "name": "Test Col", "index": idx}
        sf.write_text(json.dumps(meta), encoding="utf-8")
    col_dir = config.UPLOADS / "_collections" / col_id
    col_dir.mkdir(parents=True, exist_ok=True)
    (col_dir / "collection.json").write_text(
        json.dumps({"id": col_id, "name": "Test Col", "source": S1, "source_is_run": True, "children": [S2]}),
        encoding="utf-8",
    )
    return col_id


def _uploads_snapshot(root: Path):
    """Return sorted (files_with_sha256, dirs) under uploads/ to assert zero writes."""
    files = {
        str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(root.rglob("*"))
        if p.is_file()
    }
    dirs = [str(p.relative_to(root)) for p in sorted(root.rglob("*")) if p.is_dir()]
    return files, dirs


def test_parity_session_report_cli_vs_app_report(capsys):
    for fmt in ("markdown", "table", "json", "csv"):
        for rtype in ("all", "classification", "videos", "features", "timing"):
            with pytest.MonkeyPatch.context() as m:
                m.setattr("sys.argv", ["report_runs.py", S1, "--type", rtype, "--format", fmt])
                report_runs.main()
            cli_out = capsys.readouterr().out
            api_out = report.generate_session_report(S1, report_type=rtype, format_type=fmt)
            assert cli_out == api_out + "\n"


def test_parity_collection_report_cli_vs_app_report(capsys):
    col_id = _make_collection()
    for fmt in ("markdown", "table", "json", "csv"):
        with pytest.MonkeyPatch.context() as m:
            m.setattr("sys.argv", ["report_runs.py", "--collection", col_id, "--format", fmt])
            report_runs.main()
        cli_out = capsys.readouterr().out
        api_out = report.generate_collection_report(col_id, format_type=fmt)
        assert cli_out == api_out + "\n"


def test_active_session_invariance_zero_llm_and_zero_writes():
    col_id = _make_collection()
    config.activate(S1)
    before_id = config.DATASET_ID
    before_data = config.DATA
    before_snap = _uploads_snapshot(config.UPLOADS)

    with pytest.MonkeyPatch.context() as m:
        m.setattr(config, "activate", lambda *a, **kw: pytest.fail("config.activate must not be called"))
        m.setattr(dataset, "_activate", lambda *a, **kw: pytest.fail("dataset._activate must not be called"))
        m.setattr(llm, "complete", lambda *a, **kw: pytest.fail("llm.complete must not be called"))
        m.setattr(llm, "client", lambda *a, **kw: pytest.fail("llm.client must not be called"))

        s_rep = report.generate_session_report(S2)
        ss_rep = report.generate_sessions_report([S2])
        c_rep = report.generate_collection_report(col_id)
        listing = report.list_sessions_and_collections()

    assert S2 in s_rep
    assert S2 in ss_rep
    assert col_id in c_rep
    assert any(s["id"] == S2 for s in listing["sessions"])
    assert config.DATASET_ID == before_id == S1
    assert config.DATA == before_data
    assert _uploads_snapshot(config.UPLOADS) == before_snap


def test_missing_unlocked_metrics_render_not_available_and_gt_isolated(monkeypatch):
    unlocked_sid = "20260401-000099-000000"
    d = config.UPLOADS / unlocked_sid
    d.mkdir(parents=True, exist_ok=True)
    # Unlocked ground truth draft in session.json, NO ground_truth.csv, NO runs/ directory
    (d / "session.json").write_text(
        json.dumps({
            "id": unlocked_sid,
            "name": "Unlocked Campaign",
            "llm": CHOICE,
            "ground_truth": {"rows": {"v1": {"expected_verdict": "SCALE"}}},
        }),
        encoding="utf-8",
    )
    _csv(d / "campaigns.csv", ["campaign_id", "brand", "target_cac"], [["1", "XTB", 20]])
    _csv(d / "creators.csv", ["creator_id", "handle"], [["c1", "@a"]])
    _csv(
        d / "videos.csv",
        ["video_id", "creator_id", "campaign_id", "hours_since_post", "reach", "views",
         "total_interactions", "saved", "shares"],
        [[v, "c1", "1", 200, 50000, 60000, 3000, 500, 200] for v in VIDEOS],
    )

    before_snap = _uploads_snapshot(config.UPLOADS)
    monkeypatch.setattr(llm, "complete", lambda *a, **kw: pytest.fail("llm.complete must not be called"))

    # Verify ground_truth* files are only checked/opened inside app/evaluate.py
    inside_eval = [False]
    bad_gt_access = []
    for attr in ("has_ground_truth", "_key", "run", "truth"):
        orig = getattr(evaluate, attr)

        def _wrap(fn):
            def _wrapped(*a, **kw):
                inside_eval[0] = True
                try:
                    return fn(*a, **kw)
                finally:
                    inside_eval[0] = False
            return _wrapped

        monkeypatch.setattr(evaluate, attr, _wrap(orig))

    def _spy(fn):
        def _wrapped(p, *a, **kw):
            if "ground_truth" in str(p) and not inside_eval[0]:
                bad_gt_access.append(str(p))
            return fn(p, *a, **kw)
        return _wrapped

    monkeypatch.setattr(builtins, "open", _spy(builtins.open))
    monkeypatch.setattr(pd, "read_csv", _spy(pd.read_csv))
    for name in ("open", "read_text", "read_bytes", "exists"):
        monkeypatch.setattr(Path, name, _spy(getattr(Path, name)))

    json_payload = json.loads(report.generate_session_report(unlocked_sid, format_type="json"))
    p6_all = json_payload["classification"]["expected_verdict"]["all"]["P6 multimodal"]
    assert p6_all["accuracy"] is None
    assert p6_all["precision"] is None
    assert p6_all["recall"] is None
    assert p6_all["f1"] is None
    assert json_payload["verdict_accuracy"]["P6 multimodal, after rule guard"]["accuracy"] is None
    assert all(v["expected"] is None and v["cac"] is None for v in json_payload["videos"])

    md_out = report.generate_session_report(unlocked_sid, format_type="markdown", na=config.NA)
    assert "NOT AVAILABLE (Warning)" in md_out
    assert "not available" in md_out
    assert "0.0%" not in md_out

    csv_clf = report.generate_session_report(unlocked_sid, report_type="classification", format_type="csv")
    rows = list(csv.reader(io.StringIO(csv_clf)))
    assert rows[0][:5] == ["Metric", "P5 vs Expected", "P5 vs CAC", "P6 vs Expected", "P6 vs CAC"]
    for row in rows[1:]:
        assert row[1:] == ["not available"] * 4

    csv_vid = report.generate_session_report(unlocked_sid, report_type="videos", format_type="csv")
    vid_rows = list(csv.reader(io.StringIO(csv_vid)))
    assert len(vid_rows) == 1 + len(VIDEOS)
    for row in vid_rows[1:]:
        assert row[2] == "not available"   # Expected Verdict
        assert row[6] == "not available"   # Real CAC ($)
        assert row[7] == "not available"   # CAC Outcome
        assert row[8] == "not available"   # P6 Match

    listing = report.list_sessions_and_collections()
    unlocked_entry = next(s for s in listing["sessions"] if s["id"] == unlocked_sid)
    assert unlocked_entry["ground_truth"] is False

    monkeypatch.undo()
    assert bad_gt_access == []
    assert _uploads_snapshot(config.UPLOADS) == before_snap


def test_report_types_and_validation():
    for rtype in ("all", "classification", "videos", "features", "timing"):
        out = report.generate_session_report(S1, report_type=rtype, format_type="markdown")
        assert S1 in out
    assert "## 1. Classification" in report.generate_session_report(S1, report_type="classification")
    assert "## 2. Per-Video" in report.generate_session_report(S1, report_type="videos")
    assert "## 3. Content Features" in report.generate_session_report(S1, report_type="features")
    assert "## 4. Pipeline & Review Timing" in report.generate_session_report(S1, report_type="timing")

    with pytest.raises(ValueError):
        report.generate_session_report(S1, report_type="invalid_type")
    with pytest.raises(ValueError):
        report.generate_session_report(S1, format_type="xml")
