#!/usr/bin/env python3
"""PartGram Backlog Management CLI and Module.

Manages backlog tickets in backlog/backlog.json and generates backlog/BACKLOG.md.

Tickets have a type (feature, bug, chore, ...); each type has its own ID prefix
and counter (FEAT-001, BUG-001, CHORE-001, ...). Tickets live under the
"features" key for backward compatibility with scripts/sprint.py; entries
without a "type" are features.
"""
from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

REPO_ROOT = Path(__file__).resolve().parent.parent
BACKLOG_DIR = REPO_ROOT / "backlog"
BACKLOG_JSON = BACKLOG_DIR / "backlog.json"
BACKLOG_MD = BACKLOG_DIR / "BACKLOG.md"

VALID_STATUSES = {
    "proposed",
    "needs_clarification",
    "ready_for_sprint",
    "in_sprint",
    "completed",
    "rejected",
}

# type -> ID prefix
TICKET_TYPES: Dict[str, str] = {
    "feature": "FEAT",
    "bug": "BUG",
    "chore": "CHORE",
    "refactor": "REF",
    "docs": "DOC",
    "test": "TEST",
    "spike": "SPIKE",
    "security": "SEC",
    "perf": "PERF",
}
SEVERITIES = ("critical", "high", "medium", "low")
PRIORITIES = ("P0", "P1", "P2", "P3")


def ticket_type(item: Dict[str, Any]) -> str:
    return item.get("type") or "feature"


def ensure_backlog_dir() -> None:
    BACKLOG_DIR.mkdir(parents=True, exist_ok=True)
    if not BACKLOG_JSON.exists():
        initial_data: Dict[str, Any] = {
            "version": 1,
            "updated_at": datetime.now(timezone.utc).isoformat(),
            "features": [],
        }
        BACKLOG_JSON.write_text(json.dumps(initial_data, indent=2), encoding="utf-8")


def load_backlog() -> Dict[str, Any]:
    ensure_backlog_dir()
    try:
        return json.loads(BACKLOG_JSON.read_text(encoding="utf-8"))
    except Exception:
        return {"version": 1, "updated_at": datetime.now(timezone.utc).isoformat(), "features": []}


def save_backlog(data: Dict[str, Any]) -> None:
    ensure_backlog_dir()
    data["updated_at"] = datetime.now(timezone.utc).isoformat()
    BACKLOG_JSON.write_text(json.dumps(data, indent=2), encoding="utf-8")
    render_markdown(data)


def next_ticket_id(features: List[Dict[str, Any]], ttype: str = "feature") -> str:
    prefix = TICKET_TYPES[ttype]
    highest = 0
    for feat in features:
        fid = feat.get("id", "")
        if fid.startswith(prefix + "-"):
            try:
                num = int(fid.split("-")[1])
                if num > highest:
                    highest = num
            except ValueError:
                pass
    return f"{prefix}-{highest + 1:03d}"


def next_feature_id(features: List[Dict[str, Any]]) -> str:
    return next_ticket_id(features, "feature")


def add_feature(
    title: str,
    description: str,
    dev1_perspective: str = "",
    dev2_perspective: str = "",
    qa_perspective: str = "",
    agreed_strategy: str = "",
    acceptance_criteria: Optional[List[str]] = None,
    test_plan: Optional[List[str]] = None,
    open_questions: Optional[List[str]] = None,
    status: str = "ready_for_sprint",
    feature_id: Optional[str] = None,
    ticket_type: str = "feature",
    priority: Optional[str] = None,
    severity: Optional[str] = None,
    repro_steps: Optional[List[str]] = None,
    expected: str = "",
    actual: str = "",
    affected: Optional[List[str]] = None,
    related: Optional[List[str]] = None,
) -> Dict[str, Any]:
    if status not in VALID_STATUSES:
        raise ValueError(f"Invalid status '{status}'. Must be one of {VALID_STATUSES}")
    if ticket_type not in TICKET_TYPES:
        raise ValueError(f"Invalid type '{ticket_type}'. Must be one of {sorted(TICKET_TYPES)}")
    if priority is not None and priority not in PRIORITIES:
        raise ValueError(f"Invalid priority '{priority}'. Must be one of {PRIORITIES}")
    if severity is not None and severity not in SEVERITIES:
        raise ValueError(f"Invalid severity '{severity}'. Must be one of {SEVERITIES}")

    data = load_backlog()
    features = data.get("features", [])

    fid = feature_id or next_ticket_id(features, ticket_type)
    now = datetime.now(timezone.utc).isoformat()

    new_feat = {
        "id": fid,
        "type": ticket_type,
        "priority": priority,
        "title": title.strip(),
        "description": description.strip(),
        "status": status,
        "created_at": now,
        "updated_at": now,
        "deliberation": {
            "dev1_perspective": dev1_perspective.strip(),
            "dev2_perspective": dev2_perspective.strip(),
            "qa_perspective": qa_perspective.strip(),
            "agreed_strategy": agreed_strategy.strip(),
        },
        "acceptance_criteria": acceptance_criteria or [],
        "test_plan": test_plan or [],
        "open_questions": open_questions or [],
        "sprint_id": None,
    }
    if ticket_type in ("bug", "security") or severity or repro_steps or expected or actual:
        new_feat["bug"] = {
            "severity": severity,
            "repro_steps": repro_steps or [],
            "expected": expected.strip(),
            "actual": actual.strip(),
        }
    if affected:
        new_feat["affected"] = affected
    if related:
        new_feat["related"] = related

    # Replace if ID exists, otherwise append
    existing_idx = next((i for i, f in enumerate(features) if f.get("id") == fid), None)
    if existing_idx is not None:
        features[existing_idx] = new_feat
    else:
        features.append(new_feat)

    data["features"] = features
    save_backlog(data)
    return new_feat


def get_feature(feature_id: str) -> Optional[Dict[str, Any]]:
    data = load_backlog()
    for f in data.get("features", []):
        if f.get("id") == feature_id:
            return f
    return None


def update_feature_status(
    feature_id: str,
    status: str,
    sprint_id: Optional[str] = None,
) -> Dict[str, Any]:
    if status not in VALID_STATUSES:
        raise ValueError(f"Invalid status '{status}'. Must be one of {VALID_STATUSES}")
    data = load_backlog()
    found = None
    for f in data.get("features", []):
        if f.get("id") == feature_id:
            f["status"] = status
            f["updated_at"] = datetime.now(timezone.utc).isoformat()
            if sprint_id is not None:
                f["sprint_id"] = sprint_id
            found = f
            break
    if not found:
        raise KeyError(f"Feature {feature_id} not found in backlog")
    save_backlog(data)
    return found


def render_markdown(data: Optional[Dict[str, Any]] = None) -> str:
    if data is None:
        data = load_backlog()
    features = data.get("features", [])
    updated = data.get("updated_at", "N/A")

    lines = [
        "# PartGram Product Backlog",
        "",
        f"*Last updated: {updated}*",
        "",
        "## Summary",
        "",
        "| ID | Type | Priority | Title | Status | Sprint | Criteria |",
        "| :--- | :--- | :--- | :--- | :--- | :--- | :--- |",
    ]

    for f in features:
        fid = f.get("id", "")
        title = f.get("title", "")
        status = f.get("status", "")
        sprint = f.get("sprint_id") or "-"
        crit_count = len(f.get("acceptance_criteria", []))
        lines.append(
            f"| **{fid}** | {ticket_type(f)} | {f.get('priority') or '-'} | {title} "
            f"| `{status}` | {sprint} | {crit_count} criteria |"
        )

    lines.append("")
    lines.append("## Ticket Details")
    lines.append("")

    for f in features:
        fid = f.get("id", "")
        title = f.get("title", "")
        desc = f.get("description", "")
        status = f.get("status", "")
        delib = f.get("deliberation", {})
        ac = f.get("acceptance_criteria", [])
        tp = f.get("test_plan", [])
        oq = f.get("open_questions", [])

        lines.extend([
            f"### {fid}: {title}",
            f"- **Type:** {ticket_type(f)}",
            f"- **Priority:** {f.get('priority') or 'Unset'}",
            f"- **Status:** `{status}`",
            f"- **Sprint:** {f.get('sprint_id') or 'Unassigned'}",
            f"- **Description:** {desc}",
        ])
        if f.get("affected"):
            lines.append(f"- **Affected:** {', '.join(f['affected'])}")
        if f.get("related"):
            lines.append(f"- **Related:** {', '.join(f['related'])}")
        bug = f.get("bug")
        if bug:
            lines.extend([
                "",
                "#### Bug Report",
                f"- **Severity:** {bug.get('severity') or 'Unset'}",
                f"- **Expected:** {bug.get('expected') or 'N/A'}",
                f"- **Actual:** {bug.get('actual') or 'N/A'}",
                "- **Steps to reproduce:**",
            ])
            steps = bug.get("repro_steps") or []
            for n, step in enumerate(steps, 1):
                lines.append(f"  {n}. {step}")
            if not steps:
                lines.append("  *(None specified)*")
        lines.extend([
            "",
            "#### Deliberation Summary",
            f"- **Dev 1 (Architecture & Strategy):** {delib.get('dev1_perspective') or 'N/A'}",
            f"- **Dev 2 (Invariants & Edge Cases):** {delib.get('dev2_perspective') or 'N/A'}",
            f"- **QA (Testability & Acceptance):** {delib.get('qa_perspective') or 'N/A'}",
            f"- **Agreed Technical Strategy:** {delib.get('agreed_strategy') or 'N/A'}",
            "",
            "#### Acceptance Criteria",
        ])
        if ac:
            for item in ac:
                lines.append(f"- [ ] {item}")
        else:
            lines.append("- *(None specified)*")

        lines.append("")
        lines.append("#### Test Plan")
        if tp:
            for item in tp:
                lines.append(f"- {item}")
        else:
            lines.append("- *(Standard offline pytest suite)*")

        if oq:
            lines.append("")
            lines.append("#### Open Questions")
            for item in oq:
                lines.append(f"- ❓ {item}")

        lines.append("")
        lines.append("---")
        lines.append("")

    content = "\n".join(lines)
    ensure_backlog_dir()
    BACKLOG_MD.write_text(content, encoding="utf-8")
    return content


def main() -> None:
    parser = argparse.ArgumentParser(description="PartGram Backlog CLI")
    sub = parser.add_subparsers(dest="cmd", required=True)

    # list
    list_p = sub.add_parser("list", help="List backlog features")
    list_p.add_argument("--status", choices=list(VALID_STATUSES), help="Filter by status")
    list_p.add_argument("--type", choices=sorted(TICKET_TYPES), help="Filter by ticket type")
    list_p.add_argument("--json", action="store_true", help="Output as JSON")

    # show
    show_p = sub.add_parser("show", help="Show feature details")
    show_p.add_argument("id", help="Feature ID (e.g. FEAT-001)")

    # add
    add_p = sub.add_parser("add", help="Add or update a ticket")
    add_p.add_argument("--id", help="Explicit ticket ID (optional)")
    add_p.add_argument("--type", default="feature", choices=sorted(TICKET_TYPES), help="Ticket type")
    add_p.add_argument("--priority", choices=PRIORITIES, help="P0 (urgent) .. P3 (low)")
    add_p.add_argument("--severity", choices=SEVERITIES, help="Bug/security severity")
    add_p.add_argument("--repro", action="append", default=[], help="Bug repro step (repeatable, in order)")
    add_p.add_argument("--expected", default="", help="Bug: expected behaviour")
    add_p.add_argument("--actual", default="", help="Bug: actual behaviour")
    add_p.add_argument("--affected", action="append", default=[], help="Affected file/module/endpoint")
    add_p.add_argument("--related", action="append", default=[], help="Related ticket ID")
    add_p.add_argument("--title", required=True, help="Feature title")
    add_p.add_argument("--desc", required=True, help="Feature description")
    add_p.add_argument("--dev1", default="", help="Dev 1 deliberation summary")
    add_p.add_argument("--dev2", default="", help="Dev 2 deliberation summary")
    add_p.add_argument("--qa", default="", help="QA deliberation summary")
    add_p.add_argument("--strategy", default="", help="Agreed technical strategy")
    add_p.add_argument("--criteria", action="append", default=[], help="Acceptance criteria item")
    add_p.add_argument("--test-plan", action="append", default=[], help="Test plan item")
    add_p.add_argument("--question", action="append", default=[], help="Open question item")
    add_p.add_argument("--status", default="ready_for_sprint", choices=list(VALID_STATUSES))

    # status
    status_p = sub.add_parser("status", help="Update feature status")
    status_p.add_argument("id", help="Feature ID")
    status_p.add_argument("status", choices=list(VALID_STATUSES), help="New status")
    status_p.add_argument("--sprint", help="Assigned sprint ID")

    # render
    sub.add_parser("render", help="Regenerate BACKLOG.md")

    args = parser.parse_args()

    if args.cmd == "list":
        data = load_backlog()
        feats = data.get("features", [])
        if args.status:
            feats = [f for f in feats if f.get("status") == args.status]
        if args.type:
            feats = [f for f in feats if ticket_type(f) == args.type]
        if args.json:
            print(json.dumps(feats, indent=2))
        else:
            if not feats:
                print("No tickets in backlog.")
            else:
                print(f"{'ID':<11} {'TYPE':<9} {'PRI':<4} {'STATUS':<20} {'SPRINT':<12} {'TITLE'}")
                print("-" * 80)
                for f in feats:
                    print(
                        f"{f.get('id',''):<11} {ticket_type(f):<9} {f.get('priority') or '-':<4} "
                        f"{f.get('status',''):<20} {str(f.get('sprint_id') or '-'):<12} {f.get('title','')}"
                    )

    elif args.cmd == "show":
        feat = get_feature(args.id)
        if not feat:
            print(f"Ticket {args.id} not found.")
            exit(1)
        print(json.dumps(feat, indent=2))

    elif args.cmd == "add":
        feat = add_feature(
            title=args.title,
            description=args.desc,
            dev1_perspective=args.dev1,
            dev2_perspective=args.dev2,
            qa_perspective=args.qa,
            agreed_strategy=args.strategy,
            acceptance_criteria=args.criteria,
            test_plan=args.test_plan,
            open_questions=args.question,
            status=args.status,
            feature_id=args.id,
            ticket_type=args.type,
            priority=args.priority,
            severity=args.severity,
            repro_steps=args.repro,
            expected=args.expected,
            actual=args.actual,
            affected=args.affected,
            related=args.related,
        )
        print(f"Added {feat['type']}: {feat['id']} - {feat['title']} [{feat['status']}]")

    elif args.cmd == "status":
        feat = update_feature_status(args.id, args.status, sprint_id=args.sprint)
        print(f"Updated {feat['id']} status to {feat['status']}")

    elif args.cmd == "render":
        render_markdown()
        print(f"Rendered {BACKLOG_MD}")


if __name__ == "__main__":
    main()
