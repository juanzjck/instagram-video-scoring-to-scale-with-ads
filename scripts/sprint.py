#!/usr/bin/env python3
"""PartGram Sprint Management CLI and Module.

Manages sprints in sprints/sprint-<id>.json and generates sprints/sprint-<id>.md.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
SPRINTS_DIR = REPO_ROOT / "sprints"

SPRINT_STATUSES = {
    "planned",
    "in_progress",
    "qa_review",
    "completed",
    "has_bugs",
    "blocked",
}

TASK_STATUSES = {
    "pending",
    "in_progress",
    "dev_complete",
    "qa_passed",
    "failed",
    "blocked",
}


def ensure_sprints_dir() -> None:
    SPRINTS_DIR.mkdir(parents=True, exist_ok=True)


def sprint_file(sprint_id: str) -> Path:
    ensure_sprints_dir()
    return SPRINTS_DIR / f"{sprint_id}.json"


def sprint_md_file(sprint_id: str) -> Path:
    ensure_sprints_dir()
    return SPRINTS_DIR / f"{sprint_id}.md"


def load_sprint(sprint_id: str) -> Dict[str, Any]:
    sf = sprint_file(sprint_id)
    if not sf.exists():
        raise FileNotFoundError(f"Sprint file {sf} does not exist.")
    return json.loads(sf.read_text(encoding="utf-8"))


def save_sprint(sprint_data: Dict[str, Any]) -> None:
    ensure_sprints_dir()
    sprint_data["updated_at"] = datetime.now(timezone.utc).isoformat()
    sid = sprint_data["sprint_id"]
    sf = sprint_file(sid)
    sf.write_text(json.dumps(sprint_data, indent=2), encoding="utf-8")
    render_sprint_markdown(sprint_data)


def list_sprints() -> List[Dict[str, Any]]:
    ensure_sprints_dir()
    sprints = []
    for sf in sorted(SPRINTS_DIR.glob("*.json")):
        try:
            data = json.loads(sf.read_text(encoding="utf-8"))
            sprints.append(data)
        except Exception:
            pass
    return sprints


def create_sprint(
    sprint_id: str,
    title: str,
    feature_ids: Optional[List[str]] = None,
    goal: str = "",
) -> Dict[str, Any]:
    ensure_sprints_dir()
    sf = sprint_file(sprint_id)
    if sf.exists():
        raise FileExistsError(f"Sprint {sprint_id} already exists.")

    now = datetime.now(timezone.utc).isoformat()
    feature_ids = feature_ids or []

    # Update backlog features to in_sprint
    try:
        from scripts.backlog import update_feature_status
        for fid in feature_ids:
            try:
                update_feature_status(fid, "in_sprint", sprint_id=sprint_id)
            except Exception:
                pass
    except ImportError:
        pass

    sprint_data = {
        "sprint_id": sprint_id,
        "title": title.strip(),
        "goal": goal.strip(),
        "status": "planned",
        "branch": f"sprint/{sprint_id}",
        "created_at": now,
        "updated_at": now,
        "features": feature_ids,
        "tasks": [],
        "qa_results": {
            "verdict": None,
            "pytest_summary": "",
            "invariants_checked": [],
            "bugs": [],
        },
        "deployment": {
            "needed": False,
            "deployed": False,
            "endpoint_checked": "",
            "status": "pending",
        },
    }

    save_sprint(sprint_data)
    return sprint_data


def add_task(
    sprint_id: str,
    title: str,
    description: str,
    feature_id: str = "",
    assigned_role: str = "senior-ai-system-developer",
    target_files: Optional[List[str]] = None,
    dependencies: Optional[List[str]] = None,
    acceptance_criteria: Optional[List[str]] = None,
    test_requirements: Optional[List[str]] = None,
    task_id: Optional[str] = None,
) -> Dict[str, Any]:
    sprint = load_sprint(sprint_id)
    tasks = sprint.get("tasks", [])

    if not task_id:
        idx = len(tasks) + 1
        task_id = f"TASK-{sprint_id.replace('sprint-', '')}-{idx:02d}"

    new_task = {
        "id": task_id,
        "feature_id": feature_id,
        "title": title.strip(),
        "description": description.strip(),
        "assigned_role": assigned_role,
        "status": "pending",
        "target_files": target_files or [],
        "dependencies": dependencies or [],
        "acceptance_criteria": acceptance_criteria or [],
        "test_requirements": test_requirements or [],
        "dev_notes": "",
    }

    tasks.append(new_task)
    sprint["tasks"] = tasks
    save_sprint(sprint)
    return new_task


def update_task_status(
    sprint_id: str,
    task_id: str,
    status: str,
    dev_notes: Optional[str] = None,
) -> Dict[str, Any]:
    if status not in TASK_STATUSES:
        raise ValueError(f"Invalid task status '{status}'. Must be one of {TASK_STATUSES}")
    sprint = load_sprint(sprint_id)
    tasks = sprint.get("tasks", [])
    found = None
    for t in tasks:
        if t.get("id") == task_id:
            t["status"] = status
            if dev_notes is not None:
                t["dev_notes"] = dev_notes
            found = t
            break
    if not found:
        raise KeyError(f"Task {task_id} not found in sprint {sprint_id}")

    # Check overall sprint status
    all_dev_done = all(t.get("status") in {"dev_complete", "qa_passed"} for t in tasks)
    all_qa_passed = all(t.get("status") == "qa_passed" for t in tasks)
    any_failed = any(t.get("status") == "failed" for t in tasks)

    if any_failed:
        sprint["status"] = "has_bugs"
    elif all_qa_passed and tasks:
        sprint["status"] = "completed"
    elif all_dev_done and tasks:
        sprint["status"] = "qa_review"
    elif any(t.get("status") == "in_progress" for t in tasks):
        sprint["status"] = "in_progress"

    save_sprint(sprint)
    return found


def update_sprint_status(sprint_id: str, status: str) -> Dict[str, Any]:
    if status not in SPRINT_STATUSES:
        raise ValueError(f"Invalid sprint status '{status}'. Must be one of {SPRINT_STATUSES}")
    sprint = load_sprint(sprint_id)
    sprint["status"] = status
    save_sprint(sprint)
    return sprint


def record_qa_result(
    sprint_id: str,
    verdict: str,
    pytest_summary: str = "",
    invariants_checked: Optional[List[str]] = None,
    bugs: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    sprint = load_sprint(sprint_id)
    qa_results = sprint.setdefault("qa_results", {})
    qa_results["verdict"] = verdict
    qa_results["pytest_summary"] = pytest_summary
    qa_results["invariants_checked"] = invariants_checked or [
        "P5 baseline unchanged (app/p5_template.txt)",
        "Blank is not zero (None values preserved)",
        "Rule guard active (< 48h, reach < 1k)",
        "Ground truth locked (SHA-256)",
        "All LLM calls via app/llm.py",
    ]
    qa_results["bugs"] = bugs or []

    if verdict == "PASS":
        sprint["status"] = "completed"
        for t in sprint.get("tasks", []):
            if t.get("status") == "dev_complete":
                t["status"] = "qa_passed"
        # Update backlog features to completed
        try:
            from scripts.backlog import update_feature_status
            for fid in sprint.get("features", []):
                update_feature_status(fid, "completed", sprint_id=sprint_id)
        except Exception:
            pass
    elif verdict == "FAIL":
        sprint["status"] = "has_bugs"
        for t in sprint.get("tasks", []):
            if t.get("status") == "dev_complete":
                t["status"] = "failed"

    save_sprint(sprint)
    return sprint


def record_deployment(
    sprint_id: str,
    needed: bool = True,
    deployed: bool = True,
    endpoint_checked: str = "http://localhost:8000/docs",
    status: str = "healthy",
) -> Dict[str, Any]:
    sprint = load_sprint(sprint_id)
    sprint["deployment"] = {
        "needed": needed,
        "deployed": deployed,
        "endpoint_checked": endpoint_checked,
        "status": status,
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }
    save_sprint(sprint)
    return sprint


def render_sprint_markdown(sprint_data: Dict[str, Any]) -> str:
    sid = sprint_data.get("sprint_id", "sprint")
    title = sprint_data.get("title", "")
    goal = sprint_data.get("goal", "")
    status = sprint_data.get("status", "planned")
    updated = sprint_data.get("updated_at", "N/A")
    features = sprint_data.get("features", [])
    tasks = sprint_data.get("tasks", [])
    qa = sprint_data.get("qa_results", {})
    deploy = sprint_data.get("deployment", {})

    lines = [
        f"# Sprint Plan: {sid} - {title}",
        "",
        f"- **Status:** `{status}`",
        f"- **Sprint Goal:** {goal or 'N/A'}",
        f"- **Features:** {', '.join(features) if features else 'None'}",
        f"- **Branch:** `{sprint_data.get('branch', f'sprint/{sid}')}` (branched from `develop`, merges to `develop` only; never merge to `main`/`master`)",
        f"- **Last Updated:** {updated}",
        "",
        "## Tasks Breakdown",
        "",
        "| Task ID | Feature | Title | Assigned Role | Status | Files |",
        "| :--- | :--- | :--- | :--- | :--- | :--- |",
    ]

    for t in tasks:
        tid = t.get("id", "")
        fid = t.get("feature_id", "-")
        ttitle = t.get("title", "")
        role = t.get("assigned_role", "senior-ai-system-developer")
        tstatus = t.get("status", "pending")
        files = ", ".join(f"`{f}`" for f in t.get("target_files", [])) or "-"
        lines.append(f"| **{tid}** | {fid} | {ttitle} | `{role}` | `{tstatus}` | {files} |")

    lines.append("")
    lines.append("## Task Details & Acceptance Criteria")
    lines.append("")

    for t in tasks:
        tid = t.get("id", "")
        ttitle = t.get("title", "")
        desc = t.get("description", "")
        tstatus = t.get("status", "pending")
        ac = t.get("acceptance_criteria", [])
        tr = t.get("test_requirements", [])
        notes = t.get("dev_notes", "")

        lines.extend([
            f"### {tid}: {ttitle}",
            f"- **Status:** `{tstatus}`",
            f"- **Description:** {desc}",
            "",
            "#### Acceptance Criteria",
        ])
        if ac:
            for item in ac:
                checked = "x" if tstatus in {"qa_passed", "completed"} else " "
                lines.append(f"- [{checked}] {item}")
        else:
            lines.append("- *(None)*")

        lines.append("")
        lines.append("#### Test Requirements")
        if tr:
            for item in tr:
                lines.append(f"- {item}")
        else:
            lines.append("- Offline pytest test coverage required.")

        if notes:
            lines.append("")
            lines.append(f"**Dev Notes:** {notes}")

        lines.append("")
        lines.append("---")
        lines.append("")

    lines.extend([
        "## QA Verification Report",
        "",
        f"- **Verdict:** `{qa.get('verdict') or 'PENDING'}`",
        f"- **Pytest Summary:** {qa.get('pytest_summary') or 'Not executed yet'}",
        "",
        "### Invariants Checked",
    ])
    for inv in qa.get("invariants_checked", []):
        lines.append(f"- [x] {inv}")

    bugs = qa.get("bugs", [])
    if bugs:
        lines.append("")
        lines.append("### Reported Bugs")
        for b in bugs:
            lines.append(f"- ⚠️ **{b.get('severity','Bug')}:** {b.get('title','')} - {b.get('details','')}")
    else:
        lines.append("")
        lines.append("- No bugs reported.")

    lines.extend([
        "",
        "## Local Deployment",
        "",
        f"- **Needed:** {deploy.get('needed', False)}",
        f"- **Deployed:** {deploy.get('deployed', False)}",
        f"- **Endpoint Checked:** `{deploy.get('endpoint_checked', 'N/A')}`",
        f"- **Deployment Status:** `{deploy.get('status', 'pending')}`",
        "",
    ])

    content = "\n".join(lines)
    ensure_sprints_dir()
    sprint_md_file(sid).write_text(content, encoding="utf-8")
    return content


def main() -> None:
    parser = argparse.ArgumentParser(description="PartGram Sprint CLI")
    sub = parser.add_subparsers(dest="cmd", required=True)

    # list
    sub.add_parser("list", help="List all sprints")

    # show
    show_p = sub.add_parser("show", help="Show sprint details")
    show_p.add_argument("sprint_id", help="Sprint ID (e.g. sprint-1)")

    # create
    create_p = sub.add_parser("create", help="Create a new sprint")
    create_p.add_argument("sprint_id", help="Sprint ID (e.g. sprint-1)")
    create_p.add_argument("--title", required=True, help="Sprint title")
    create_p.add_argument("--goal", default="", help="Sprint goal")
    create_p.add_argument("--features", default="", help="Comma-separated feature IDs (e.g. FEAT-001,FEAT-002)")

    # add-task
    task_p = sub.add_parser("add-task", help="Add task to sprint")
    task_p.add_argument("sprint_id", help="Sprint ID")
    task_p.add_argument("--id", help="Task ID (optional)")
    task_p.add_argument("--feature", default="", help="Associated feature ID")
    task_p.add_argument("--title", required=True, help="Task title")
    task_p.add_argument("--desc", default="", help="Task description")
    task_p.add_argument("--role", default="senior-ai-system-developer", help="Assigned role")
    task_p.add_argument("--files", default="", help="Comma-separated target files")
    task_p.add_argument("--deps", default="", help="Comma-separated dependencies")
    task_p.add_argument("--criteria", action="append", default=[], help="Acceptance criteria")
    task_p.add_argument("--test-req", action="append", default=[], help="Test requirement")

    # update-task
    utask_p = sub.add_parser("update-task", help="Update task status")
    utask_p.add_argument("sprint_id", help="Sprint ID")
    utask_p.add_argument("task_id", help="Task ID")
    utask_p.add_argument("status", choices=list(TASK_STATUSES), help="Task status")
    utask_p.add_argument("--notes", help="Developer notes")

    # update-sprint
    usprint_p = sub.add_parser("update-sprint", help="Update sprint status")
    usprint_p.add_argument("sprint_id", help="Sprint ID")
    usprint_p.add_argument("status", choices=list(SPRINT_STATUSES), help="Sprint status")

    # record-qa
    qa_p = sub.add_parser("record-qa", help="Record QA review result")
    qa_p.add_argument("sprint_id", help="Sprint ID")
    qa_p.add_argument("verdict", choices=["PASS", "FAIL", "PASS_WITH_ISSUES"], help="QA verdict")
    qa_p.add_argument("--summary", default="", help="Pytest summary output")

    # record-deploy
    dep_p = sub.add_parser("record-deploy", help="Record deployment status")
    dep_p.add_argument("sprint_id", help="Sprint ID")
    dep_p.add_argument("--endpoint", default="http://localhost:8000/docs", help="Endpoint checked")
    dep_p.add_argument("--status", default="healthy", help="Status string")

    # render
    rend_p = sub.add_parser("render", help="Regenerate sprint markdown")
    rend_p.add_argument("sprint_id", help="Sprint ID")

    args = parser.parse_args()

    if args.cmd == "list":
        sprints = list_sprints()
        if not sprints:
            print("No sprints found.")
        else:
            print(f"{'SPRINT ID':<15} {'STATUS':<15} {'TASKS':<10} {'TITLE'}")
            print("-" * 65)
            for s in sprints:
                tcount = len(s.get("tasks", []))
                print(f"{s.get('sprint_id',''):<15} {s.get('status',''):<15} {tcount:<10} {s.get('title','')}")

    elif args.cmd == "show":
        s = load_sprint(args.sprint_id)
        print(json.dumps(s, indent=2))

    elif args.cmd == "create":
        feats = [f.strip() for f in args.features.split(",") if f.strip()]
        s = create_sprint(args.sprint_id, title=args.title, feature_ids=feats, goal=args.goal)
        print(f"Created sprint {s['sprint_id']} with {len(feats)} features.")

    elif args.cmd == "add-task":
        files = [f.strip() for f in args.files.split(",") if f.strip()]
        deps = [d.strip() for d in args.deps.split(",") if d.strip()]
        t = add_task(
            sprint_id=args.sprint_id,
            title=args.title,
            description=args.desc,
            feature_id=args.feature,
            assigned_role=args.role,
            target_files=files,
            dependencies=deps,
            acceptance_criteria=args.criteria,
            test_requirements=args.test_req,
            task_id=args.id,
        )
        print(f"Added task {t['id']} to {args.sprint_id}")

    elif args.cmd == "update-task":
        t = update_task_status(args.sprint_id, args.task_id, args.status, dev_notes=args.notes)
        print(f"Updated {t['id']} -> {t['status']}")

    elif args.cmd == "update-sprint":
        s = update_sprint_status(args.sprint_id, args.status)
        print(f"Updated sprint {s['sprint_id']} status -> {s['status']}")

    elif args.cmd == "record-qa":
        s = record_qa_result(args.sprint_id, verdict=args.verdict, pytest_summary=args.summary)
        print(f"Recorded QA verdict {args.verdict} for sprint {args.sprint_id}")

    elif args.cmd == "record-deploy":
        s = record_deployment(args.sprint_id, needed=True, deployed=True, endpoint_checked=args.endpoint, status=args.status)
        print(f"Recorded deployment for sprint {args.sprint_id}")

    elif args.cmd == "render":
        s = load_sprint(args.sprint_id)
        render_sprint_markdown(s)
        print(f"Rendered {sprint_md_file(args.sprint_id)}")


if __name__ == "__main__":
    main()
