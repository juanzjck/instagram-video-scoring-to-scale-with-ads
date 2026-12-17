"""PERF-001: evaluation results are reused only while nothing they depend on changed, also after a restart."""

import json
import os

import pytest
from fastapi.testclient import TestClient

from app import collection, config, evaluate, jobs, store
from app import prompt_versions as pv
from app.main import app
from tests.test_bulk_runs_offline import CHOICE, OPEN, OTHER, S1, _sj, env  # noqa: F401


@pytest.fixture
def saved(monkeypatch):
    """An in-memory stand-in for the eval_cache table."""
    rows = {}
    monkeypatch.setattr(store, "enabled", lambda: True)
    monkeypatch.setattr(store, "eval_cache_load", lambda: [(k, *v) for k, v in rows.items()])
    monkeypatch.setattr(store, "eval_cache_put", lambda k, sig, entry: rows.__setitem__(k, (sig, entry)))
    jobs.clear_evaluations_cache()
    yield rows
    jobs.clear_evaluations_cache()


@pytest.fixture
def evals(monkeypatch):
    """Counts evaluate.run calls."""
    calls, real = [], evaluate.run
    monkeypatch.setattr(evaluate, "run", lambda *a, **k: calls.append(config.DATASET_ID) or real(*a, **k))
    return calls


def _all():
    r = TestClient(app).get("/api/admin/evaluations")
    assert r.status_code == 200, r.text
    return r.json()


def _touch(p, text=None):
    """Rewrite a file with a clearly different mtime."""
    st = p.stat() if p.exists() else None
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text if text is not None else p.read_text(encoding="utf-8"), encoding="utf-8")
    if st:
        os.utime(p, ns=(st.st_atime_ns, st.st_mtime_ns + 5_000_000_000))


def test_saved_results_survive_a_restart_and_are_identical(env, saved, evals):
    jobs.start_bulk([S1], "P6", *CHOICE.values(), "full", background=False)
    evals.clear()
    first = _all()
    assert evals and saved
    evals.clear()
    jobs.clear_evaluations_cache()                           # a new process: memory is empty, the table is not
    assert _all() == first
    assert evals == []


def test_every_input_invalidates(env, saved, evals):
    jobs.start_bulk([S1], "P6", *CHOICE.values(), "full", background=False)
    _all()
    folder = config.UPLOADS / S1
    data_files = [p for p in folder.rglob("*") if p.is_file() and "frames" not in p.parts
                  and p.suffix in (".json", ".csv", ".jsonl", ".txt")]
    assert {"session.json", "ground_truth.csv", "videos.csv", "features.json"} <= {p.name for p in data_files}
    for p in [*data_files, folder / "runs" / "new_note.json", pv._lib_path()]:
        evals.clear()
        _all()
        assert evals == [], "nothing changed, so nothing is computed"
        _touch(p, "{}" if p.name == "new_note.json" else None)
        _all()
        assert evals, f"{p.name} changed but the old result was served"


def test_default_model_and_code_are_part_of_the_signature(env, monkeypatch):
    folder = config.UPLOADS / S1
    sig = jobs.session_sig(folder)
    assert jobs.session_sig(folder) == sig
    monkeypatch.setattr(config, "default_llm", lambda: {"provider": "ollama", "model": "other"})
    assert jobs.session_sig(folder) != sig
    monkeypatch.undo()
    monkeypatch.setattr(jobs, "_code_sig", lambda: "other code")
    assert jobs.session_sig(folder) != sig


def test_collection_reuses_rows_without_opening_the_runs(env, saved, evals, monkeypatch):
    jobs.start_bulk([S1], "P6", *CHOICE.values(), "full", background=False)
    j = jobs.start_bulk([S1], "P6", *OTHER.values(), "full", background=False)
    child = jobs.read_job(j["job_id"])["sessions"][S1]["target_session"]
    cid = _sj(child)["collection"]["id"]
    first = collection.evaluations(cid)
    assert first["evaluated"] == 2
    evals.clear()
    jobs.clear_evaluations_cache()
    opened, real = [], collection.dataset._activate
    monkeypatch.setattr(collection.dataset, "_activate", lambda sid: opened.append(sid) or real(sid))
    assert json.dumps(collection.evaluations(cid)) == json.dumps(first)
    assert evals == [] and opened == []
    _touch(config.UPLOADS / child / "ground_truth.csv")      # one run changed: only that one is evaluated
    collection.evaluations(cid)
    assert evals == [child]
    assert config.DATASET_ID == OPEN


def test_a_failing_cache_table_never_breaks_the_page(env, monkeypatch):
    def down(*_a):
        raise store.StoreDown("db")
    monkeypatch.setattr(store, "enabled", lambda: True)
    monkeypatch.setattr(store, "eval_cache_load", down)
    monkeypatch.setattr(store, "eval_cache_put", down)
    jobs.start_bulk([S1], "P6", *CHOICE.values(), "full", background=False)
    jobs.clear_evaluations_cache()
    assert _all()["total_runs"] == 1


def test_session_value_sees_changes_and_is_never_shared(env):
    p = config.DATA / "session.json"
    s = json.loads(p.read_text(encoding="utf-8"))
    s["thresholds"] = {"min_hours": 10}
    p.write_text(json.dumps(s), encoding="utf-8")
    config._session_value("thresholds")["min_hours"] = 99
    assert config._session_value("thresholds") == {"min_hours": 10}
    s["thresholds"] = {"min_hours": 20}
    p.write_text(json.dumps(s), encoding="utf-8")
    assert config.thresholds()["min_hours"] == 20
    p.unlink()
    assert config._session_value("thresholds") is None
