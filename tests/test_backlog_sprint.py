"""Tests for backlog and sprint management CLI and modules."""
from __future__ import annotations

import json
from pathlib import Path
import pytest

from scripts import backlog, sprint


def test_backlog_lifecycle(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    test_json = tmp_path / "backlog.json"
    test_md = tmp_path / "BACKLOG.md"
    monkeypatch.setattr(backlog, "BACKLOG_DIR", tmp_path)
    monkeypatch.setattr(backlog, "BACKLOG_JSON", test_json)
    monkeypatch.setattr(backlog, "BACKLOG_MD", test_md)

    # 1. Initially empty
    data = backlog.load_backlog()
    assert data["features"] == []

    # 2. Add feature
    feat = backlog.add_feature(
        title="Add multi-model vision scoring",
        description="Support gemini and openai alongside claude for keyframe vision",
        dev1_perspective="Integrate into app/vision.py with provider switch",
        dev2_perspective="Preserve runs/ caching and offline test mocks",
        qa_perspective="Verify offline fakes exist for all vision providers",
        agreed_strategy="Update app/vision.py to call app/llm.py provider gateway",
        acceptance_criteria=["Offline tests pass", "Cache key includes vision provider"],
        test_plan=["test_vision_offline.py"],
        open_questions=["Should fallback to claude if vision fails?"],
        status="ready_for_sprint",
    )

    assert feat["id"] == "FEAT-001"
    assert feat["status"] == "ready_for_sprint"
    assert test_json.exists()
    assert test_md.exists()
    assert "FEAT-001" in test_md.read_text(encoding="utf-8")

    # 3. Retrieve feature
    found = backlog.get_feature("FEAT-001")
    assert found is not None
    assert found["title"] == "Add multi-model vision scoring"

    # 4. Update status
    updated = backlog.update_feature_status("FEAT-001", "in_sprint", sprint_id="sprint-1")
    assert updated["status"] == "in_sprint"
    assert updated["sprint_id"] == "sprint-1"

    # 5. Invalid status raises
    with pytest.raises(ValueError):
        backlog.update_feature_status("FEAT-001", "invalid_status")


def test_sprint_lifecycle(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sprint, "SPRINTS_DIR", tmp_path)
    b_json = tmp_path / "backlog.json"
    b_md = tmp_path / "BACKLOG.md"
    monkeypatch.setattr(backlog, "BACKLOG_DIR", tmp_path)
    monkeypatch.setattr(backlog, "BACKLOG_JSON", b_json)
    monkeypatch.setattr(backlog, "BACKLOG_MD", b_md)

    # Add feature to backlog
    backlog.add_feature(title="Test Feature", description="Test Desc")

    # 1. Create sprint
    s = sprint.create_sprint(
        sprint_id="sprint-01",
        title="Vision Provider Enhancement",
        feature_ids=["FEAT-001"],
        goal="Enable offline multi-provider vision pipeline",
    )
    assert s["sprint_id"] == "sprint-01"
    assert s["status"] == "planned"
    assert (tmp_path / "sprint-01.json").exists()
    assert (tmp_path / "sprint-01.md").exists()

    # 2. Add tasks
    t1 = sprint.add_task(
        sprint_id="sprint-01",
        title="Refactor vision provider calls",
        description="Route calls via app/llm.py",
        feature_id="FEAT-001",
        target_files=["app/vision.py"],
        acceptance_criteria=["Offline mock passes"],
    )
    assert t1["id"] == "TASK-01-01"
    assert t1["status"] == "pending"

    # 3. Update task status
    sprint.update_task_status("sprint-01", "TASK-01-01", "in_progress", dev_notes="Refactoring started")
    s_loaded = sprint.load_sprint("sprint-01")
    assert s_loaded["status"] == "in_progress"

    sprint.update_task_status("sprint-01", "TASK-01-01", "dev_complete", dev_notes="Done with unit tests")
    s_loaded = sprint.load_sprint("sprint-01")
    assert s_loaded["status"] == "qa_review"

    # 4. Record QA result PASS
    s_passed = sprint.record_qa_result(
        "sprint-01",
        verdict="PASS",
        pytest_summary="288 passed in 10s",
        invariants_checked=["P5 intact", "Blank is None"],
    )
    assert s_passed["status"] == "completed"
    assert s_passed["tasks"][0]["status"] == "qa_passed"

    # Backlog feature should now be completed
    f = backlog.get_feature("FEAT-001")
    assert f["status"] == "completed"

    # 5. Record deployment
    s_deploy = sprint.record_deployment(
        "sprint-01",
        needed=True,
        deployed=True,
        endpoint_checked="http://localhost:8000/docs",
        status="healthy",
    )
    assert s_deploy["deployment"]["deployed"] is True
    assert "healthy" in s_deploy["deployment"]["status"]


def test_ticket_types_ids_and_bug_fields(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(backlog, "BACKLOG_DIR", tmp_path)
    monkeypatch.setattr(backlog, "BACKLOG_JSON", tmp_path / "backlog.json")
    monkeypatch.setattr(backlog, "BACKLOG_MD", tmp_path / "BACKLOG.md")

    f1 = backlog.add_feature(title="F", description="d")
    b1 = backlog.add_feature(
        title="Crash", description="d", ticket_type="bug", priority="P0", severity="critical",
        repro_steps=["open card", "click scale"], expected="200", actual="500",
        affected=["app/main.py"], related=["FEAT-001"],
    )
    b2 = backlog.add_feature(title="Crash 2", description="d", ticket_type="bug")
    c1 = backlog.add_feature(title="Bump deps", description="d", ticket_type="chore")

    assert [f1["id"], b1["id"], b2["id"], c1["id"]] == ["FEAT-001", "BUG-001", "BUG-002", "CHORE-001"]
    assert b1["bug"]["severity"] == "critical" and b1["bug"]["repro_steps"] == ["open card", "click scale"]
    assert "bug" not in c1
    assert backlog.ticket_type({"id": "FEAT-009"}) == "feature"  # legacy entries default to feature

    md = (tmp_path / "BACKLOG.md").read_text(encoding="utf-8")
    assert "BUG-001" in md and "#### Bug Report" in md and "1. open card" in md

    with pytest.raises(ValueError):
        backlog.add_feature(title="x", description="d", ticket_type="epic")
    with pytest.raises(ValueError):
        backlog.add_feature(title="x", description="d", ticket_type="bug", severity="urgent")
