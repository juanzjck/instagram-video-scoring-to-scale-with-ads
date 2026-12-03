"""Evaluation report builders and table/Markdown/CSV/JSON formatters.

Computes classification metrics (Accuracy, Precision, Recall, F1, TP, FP, FN, TN)
against ground truth expected verdicts and real CAC outcomes, per-video breakdowns,
content feature accuracy, collection aggregates, and cross-session comparisons.

All session evaluations run read-only under ``config.pinned(...)`` with
``evaluate.run(run_missing=False)`` so global ``config.DATA`` / active session state
is never mutated, no LLM is called, and nothing is written under ``uploads/``.
"""

import csv
import io
import json
from statistics import mean
from typing import Any, Dict, List, Optional, Tuple

import pandas as pd

from . import collection, config, dataset, evaluate, runs

VALID_REPORT_TYPES = ("all", "summary", "classification", "videos", "features", "timing", "collection")
VALID_FORMATS = ("markdown", "table", "json", "csv")


def _na_label(format_type: str, na: Optional[str] = None) -> str:
    """Default missing-value label: 'not available' for CSV, 'N/A' for CLI Markdown/ASCII parity."""
    if na is not None:
        return na
    return config.NA if format_type == "csv" else "N/A"


def _validate_format(format_type: str) -> None:
    if format_type not in VALID_FORMATS:
        raise ValueError(f"unknown format {format_type!r}: expected one of {', '.join(VALID_FORMATS)}")


def _validate_report_type(report_type: str) -> None:
    if report_type not in VALID_REPORT_TYPES:
        raise ValueError(f"unknown report type {report_type!r}: expected one of {', '.join(VALID_REPORT_TYPES)}")


def _session_paths(sid: str) -> Dict[str, Any]:
    """Read-only equivalent of config.session_paths(sid): validates without creating directories."""
    if not config.DATASET_ID_RE.match(sid or "") or not (config.UPLOADS / sid).is_dir():
        raise ValueError(f"unknown dataset {sid!r}")
    data = (config.UPLOADS / sid).resolve()
    runs_dir = data / "runs"
    return dict(
        DATASET_ID=sid,
        DATA=data,
        MEDIA=data / "media",
        RUNS=runs_dir,
        DECISIONS_LOG=runs_dir / "decisions.jsonl",
    )


def fmt_val(v: Any, pct: bool = False, digits: int = 3, na: str = "N/A") -> str:
    """Format value adhering strictly to blank-is-not-zero."""
    if v is None:
        return na
    if isinstance(v, float):
        if pct:
            return f"{v * 100:.1f}%"
        return f"{round(v, digits):.{digits}f}"
    return str(v)


def render_csv(headers: List[str], rows: List[List[Any]], na: str = config.NA) -> str:
    """Render headers and rows as RFC-4180 CSV with blank-is-not-zero."""
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow([str(h) for h in headers])
    for r in rows:
        writer.writerow([
            na if cell is None else (cell if isinstance(cell, str) else fmt_val(cell, na=na))
            for cell in r
        ])
    return buf.getvalue().rstrip("\n")


def render_table(
    headers: List[str],
    rows: List[List[Any]],
    alignments: Optional[List[str]] = None,
    format_type: str = "markdown",
    na: Optional[str] = None,
) -> str:
    """Render rows and headers as a GitHub-flavored Markdown, ASCII grid, or CSV table."""
    na_val = _na_label(format_type, na)
    if format_type == "csv":
        return render_csv(headers, rows, na=na_val)

    aligns = alignments or ["l"] * len(headers)
    str_headers = [str(h) for h in headers]
    str_rows = [
        [
            fmt_val(cell, na=na_val)
            if cell is not None and not isinstance(cell, str)
            else (na_val if cell is None else str(cell))
            for cell in r
        ]
        for r in rows
    ]

    col_widths = [len(h) for h in str_headers]
    for r in str_rows:
        for i, cell in enumerate(r):
            if i < len(col_widths):
                col_widths[i] = max(col_widths[i], len(cell))

    if format_type == "markdown":
        lines = []
        hdr_line = "| " + " | ".join(h.ljust(col_widths[i]) for i, h in enumerate(str_headers)) + " |"
        lines.append(hdr_line)
        seps = []
        for i, a in enumerate(aligns):
            w = max(col_widths[i], 3)
            if a == "r":
                seps.append("-" * (w - 1) + ":")
            elif a == "c":
                seps.append(":" + "-" * (w - 2) + ":")
            else:
                seps.append(":" + "-" * (w - 1))
        lines.append("| " + " | ".join(seps) + " |")
        for r in str_rows:
            row_cells = []
            for i, cell in enumerate(r):
                w = col_widths[i]
                a = aligns[i] if i < len(aligns) else "l"
                if a == "r":
                    row_cells.append(cell.rjust(w))
                elif a == "c":
                    row_cells.append(cell.center(w))
                else:
                    row_cells.append(cell.ljust(w))
            lines.append("| " + " | ".join(row_cells) + " |")
        return "\n".join(lines)

    # ASCII table
    sep_top = "+" + "+".join("-" * (w + 2) for w in col_widths) + "+"
    hdr_line = "| " + " | ".join(h.center(col_widths[i]) for i, h in enumerate(str_headers)) + " |"
    sep_mid = "+" + "+".join("=" * (w + 2) for w in col_widths) + "+"
    lines = [sep_top, hdr_line, sep_mid]
    for r in str_rows:
        row_cells = []
        for i, cell in enumerate(r):
            w = col_widths[i]
            a = aligns[i] if i < len(aligns) else "l"
            if a == "r":
                row_cells.append(cell.rjust(w))
            elif a == "c":
                row_cells.append(cell.center(w))
            else:
                row_cells.append(cell.ljust(w))
        lines.append("| " + " | ".join(row_cells) + " |")
    lines.append(sep_top)
    return "\n".join(lines)


def list_sessions_and_collections() -> Dict[str, Any]:
    """Scan and list available sessions and collections with scoring stats."""
    sessions = []
    if config.UPLOADS.exists():
        for d in sorted(config.UPLOADS.iterdir()):
            if not d.is_dir() or not config.DATASET_ID_RE.match(d.name) or d.name.startswith("_"):
                continue
            runs_dir = d / "runs"
            scored_vids = 0
            total_vids = 0
            has_gt = evaluate.has_ground_truth(d)
            if (d / "videos.csv").exists():
                try:
                    total_vids = len(pd.read_csv(d / "videos.csv"))
                except Exception:
                    pass
            if runs_dir.exists():
                for vid_dir in runs_dir.iterdir():
                    if vid_dir.is_dir() and (vid_dir / "llm").exists():
                        scored_vids += 1
            sessions.append({
                "id": d.name,
                "videos": total_vids,
                "scored": scored_vids,
                "ground_truth": has_gt,
            })

    collections = []
    col_dir = config.UPLOADS / "_collections"
    if col_dir.exists():
        for cd in sorted(col_dir.iterdir()):
            cf = cd / "collection.json"
            if cf.exists():
                try:
                    cdata = json.loads(cf.read_text(encoding="utf-8"))
                    collections.append({
                        "id": cdata.get("id", cd.name),
                        "name": cdata.get("name", "Unnamed"),
                        "source": cdata.get("source", "N/A"),
                        "runs": len(cdata.get("children", [])),
                    })
                except Exception:
                    pass
    return {"sessions": sessions, "collections": collections}


def format_list_report(
    data: Optional[Dict[str, Any]] = None,
    format_type: str = "markdown",
    na: Optional[str] = None,
) -> str:
    """Format available sessions and collections in markdown, table, json, or csv."""
    _validate_format(format_type)
    data = list_sessions_and_collections() if data is None else data
    if format_type == "json":
        return json.dumps(data, indent=2)

    s_headers = ["Session ID", "Videos", "Scored", "Ground Truth"]
    s_rows = [
        [s["id"], s["videos"], s["scored"], "Yes" if s["ground_truth"] else "No"]
        for s in data["sessions"][:20]
    ]
    c_headers = ["Collection ID", "Name", "Source Dataset", "Runs"]
    c_rows = [[c["id"], c["name"], c["source"], c["runs"]] for c in data["collections"]]

    if format_type == "csv":
        na_val = _na_label(format_type, na)
        all_s_rows = [
            [s["id"], s["videos"], s["scored"], "Yes" if s["ground_truth"] else "No"]
            for s in data["sessions"]
        ]
        parts = [
            "# Sessions\n" + render_csv(s_headers, all_s_rows, na=na_val),
            "# Collections\n" + render_csv(c_headers, c_rows, na=na_val),
        ]
        return "\n\n".join(parts)

    lines = ["# Available Evaluation Sessions & Collections\n", "## Sessions"]
    lines.append(render_table(s_headers, s_rows, alignments=["l", "r", "r", "c"], format_type=format_type, na=na))
    lines.append(f"\n*(Showing {min(len(data['sessions']), 20)} of {len(data['sessions'])} sessions)*\n")
    lines.append("## Collections")
    lines.append(render_table(c_headers, c_rows, alignments=["l", "l", "l", "r"], format_type=format_type, na=na))
    return "\n".join(lines)


def _classification_table_data(
    res: Dict[str, Any], na_val: str
) -> Tuple[List[str], List[List[Any]], List[str]]:
    clf = res.get("classification") or {}
    ev_all = (clf.get("expected_verdict") or {}).get("all") or {}
    cac_all = (clf.get("cac_outcome") or {}).get("all") or {}

    p5_ev = ev_all.get("P5 text-only") or {}
    p6_ev = ev_all.get("P6 multimodal") or {}
    hum_ev = ev_all.get("Human (blind)") or {}

    p5_cac = cac_all.get("P5 text-only") or {}
    p6_cac = cac_all.get("P6 multimodal") or {}
    hum_cac = cac_all.get("Human (blind)") or {}

    has_human = bool(hum_ev.get("n"))

    headers = [
        "Metric",
        "P5 vs Expected",
        "P5 vs CAC",
        "P6 vs Expected",
        "P6 vs CAC",
    ]
    aligns = ["l", "r", "r", "r", "r"]
    if has_human:
        headers.extend(["Human vs Expected", "Human vs CAC"])
        aligns.extend(["r", "r"])

    def metric_row(name: str, key: str, is_pct: bool = False, is_ratio: bool = False) -> List[Any]:
        def get_val(d: Dict[str, Any]) -> str:
            if not d or d.get("n", 0) == 0:
                return na_val
            v = d.get(key)
            if v is None:
                return na_val
            if is_pct:
                return f"{v * 100:.1f}%"
            if isinstance(v, float):
                return f"{v:.3f}"
            return str(v)

        def get_ratio(d: Dict[str, Any]) -> str:
            if not d or d.get("n", 0) == 0:
                return na_val
            tp = d.get("tp")
            w = d.get("winners")
            if tp is None or w is None:
                return na_val
            rec = d.get("recall")
            rec_str = f" ({rec * 100:.1f}%)" if rec is not None else ""
            return f"{tp}/{w}{rec_str}"

        fn = get_ratio if is_ratio else get_val
        row: List[Any] = [
            name,
            fn(p5_ev),
            fn(p5_cac),
            fn(p6_ev),
            fn(p6_cac),
        ]
        if has_human:
            row.extend([fn(hum_ev), fn(hum_cac)])
        return row

    rows = [
        metric_row("Evaluated Samples (n)", "n"),
        metric_row("Accuracy", "accuracy", is_pct=True),
        metric_row("Precision", "precision", is_pct=True),
        metric_row("Recall", "recall", is_pct=True),
        metric_row("F1 Score", "f1"),
        metric_row("Winners Caught (TP/Winners)", "recall", is_ratio=True),
        metric_row("False SCALEs (FP)", "fp"),
        metric_row("Missed Winners (FN)", "fn"),
        metric_row("Correct Rejections (TN)", "tn"),
    ]
    return headers, rows, aligns


def format_classification_table(
    res: Dict[str, Any], format_type: str = "markdown", na: Optional[str] = None
) -> str:
    """Format confusion matrix and classification metrics table."""
    na_val = _na_label(format_type, na)
    headers, rows, aligns = _classification_table_data(res, na_val)
    return render_table(headers, rows, alignments=aligns, format_type=format_type, na=na_val)


def _videos_table_data(
    res: Dict[str, Any], na_val: str
) -> Tuple[List[str], List[List[Any]], List[str]]:
    headers = [
        "Video ID",
        "Scenario",
        "Expected Verdict",
        "P5 Verdict",
        "P6 Verdict",
        "Rule Guard",
        "Real CAC ($)",
        "CAC Outcome",
        "P6 Match",
    ]
    aligns = ["l", "l", "c", "c", "c", "c", "r", "c", "c"]
    videos = res.get("videos") or []
    rows = []
    for v in videos:
        vid = v.get("video_id")
        scen = v.get("scenario") or na_val
        exp = v.get("expected_multimodal") or v.get("expected") or na_val

        p5_v = v.get("p5_final")
        p5_score = v.get("p5_score")
        p5_str = f"{p5_v} ({p5_score})" if p5_v and p5_score is not None else (p5_v or na_val)

        p6_v = v.get("p6_final")
        p6_score = v.get("p6_score")
        p6_str = f"{p6_v} ({p6_score})" if p6_v and p6_score is not None else (p6_v or na_val)

        guard_override = "OVERRIDE" if v.get("p6_rule_override") else ("OK" if p6_v else na_val)

        cac_val = v.get("cac")
        cac_str = (
            f"${cac_val:.2f}"
            if isinstance(cac_val, (int, float)) and not isinstance(cac_val, bool)
            else na_val
        )
        cac_call = v.get("cac_call") or na_val

        if p6_v and exp and exp != na_val:
            match_str = "MATCH" if p6_v == exp else "MISMATCH"
        else:
            match_str = na_val

        rows.append([
            vid,
            scen,
            exp,
            p5_str,
            p6_str,
            guard_override,
            cac_str,
            cac_call,
            match_str,
        ])
    return headers, rows, aligns


def format_videos_table(
    res: Dict[str, Any], format_type: str = "markdown", na: Optional[str] = None
) -> str:
    """Format per-video verdict details and ground truth comparison."""
    na_val = _na_label(format_type, na)
    headers, rows, aligns = _videos_table_data(res, na_val)
    if not rows and format_type != "csv":
        return "No video evaluation rows found."
    return render_table(headers, rows, alignments=aligns, format_type=format_type, na=na_val)


def _features_table_data(
    res: Dict[str, Any], na_val: str
) -> Tuple[List[str], List[List[Any]], List[str]]:
    headers = ["Feature", "Correct", "Evaluated (n)", "Accuracy"]
    aligns = ["l", "r", "r", "r"]
    feats = res.get("feature_accuracy") or {}
    rows = []
    for name, stats in sorted(feats.items()):
        acc = stats.get("accuracy")
        acc_str = f"{acc * 100:.1f}%" if acc is not None else na_val
        correct = stats.get("correct")
        n_val = stats.get("n")
        rows.append([
            name,
            correct if correct is not None else na_val,
            n_val if n_val is not None else na_val,
            acc_str,
        ])
    return headers, rows, aligns


def format_features_table(
    res: Dict[str, Any], format_type: str = "markdown", na: Optional[str] = None
) -> str:
    """Format content features extraction accuracy table."""
    na_val = _na_label(format_type, na)
    headers, rows, aligns = _features_table_data(res, na_val)
    if not rows and format_type != "csv":
        return "No content features extraction evaluation recorded."
    return render_table(headers, rows, alignments=aligns, format_type=format_type, na=na_val)


def _collection_aggregate_table_data(
    res: Dict[str, Any], na_val: str
) -> Tuple[List[str], List[List[Any]], List[str]]:
    headers = [
        "Prompt / Pipeline Stage",
        "Target Measure",
        "Runs",
        "Mean Accuracy",
        "Min Accuracy",
        "Max Accuracy",
        "Mean Recall",
    ]
    aligns = ["l", "l", "r", "r", "r", "r", "r"]
    agg = res.get("aggregate") or {}
    rows = []
    for stage, measures in agg.items():
        for measure_name, stats in measures.items():
            run_count = stats.get("runs", 0)
            if run_count == 0:
                rows.append([stage, measure_name, 0, na_val, na_val, na_val, na_val])
                continue

            mean_acc = stats.get("mean_accuracy")
            min_acc = stats.get("min_accuracy")
            max_acc = stats.get("max_accuracy")
            mean_rec = stats.get("mean_recall")

            rows.append([
                stage,
                measure_name,
                run_count,
                f"{mean_acc * 100:.1f}%" if mean_acc is not None else na_val,
                f"{min_acc * 100:.1f}%" if min_acc is not None else na_val,
                f"{max_acc * 100:.1f}%" if max_acc is not None else na_val,
                f"{mean_rec * 100:.1f}%" if mean_rec is not None else na_val,
            ])
    return headers, rows, aligns


def format_collection_aggregate_table(
    res: Dict[str, Any], format_type: str = "markdown", na: Optional[str] = None
) -> str:
    """Format collection aggregate performance metrics."""
    na_val = _na_label(format_type, na)
    headers, rows, aligns = _collection_aggregate_table_data(res, na_val)
    if not rows and format_type != "csv":
        return "No collection aggregate data available."
    return render_table(headers, rows, alignments=aligns, format_type=format_type, na=na_val)


def _timing_table_data(
    res: Dict[str, Any], na_val: str
) -> Tuple[List[str], List[List[Any]], List[str]]:
    headers = ["Stage", "Samples (n)", "Mean Time (s)", "Median Time (s)", "Total Time (s)"]
    aligns = ["l", "r", "r", "r", "r"]
    pipe = res.get("pipeline_timing") or {}
    stages = pipe.get("stages") or {}
    if not stages:
        return headers, [], aligns

    rows = []
    for s, st in sorted(stages.items()):
        n = st.get("n", 0)
        if n == 0:
            continue
        rows.append([
            s,
            n,
            fmt_val(st.get("mean_s"), na=na_val),
            fmt_val(st.get("median_s"), na=na_val),
            fmt_val(st.get("total_s"), na=na_val),
        ])

    e2e = pipe.get("end_to_end") or {}
    if e2e.get("n", 0) > 0:
        rows.append([
            "End-to-End Pipeline",
            e2e.get("n"),
            fmt_val(e2e.get("mean_s"), na=na_val),
            fmt_val(e2e.get("median_s"), na=na_val),
            fmt_val(e2e.get("total_s"), na=na_val),
        ])

    human = pipe.get("human") or {}
    if human.get("n", 0) > 0:
        rows.append([
            "Human Reviewer (per video)",
            human.get("n"),
            fmt_val(human.get("mean_s"), na=na_val),
            fmt_val(human.get("median_s"), na=na_val),
            na_val,
        ])
    return headers, rows, aligns


def format_timing_table(
    res: Dict[str, Any], format_type: str = "markdown", na: Optional[str] = None
) -> str:
    """Format pipeline timing and human review timing."""
    na_val = _na_label(format_type, na)
    headers, rows, aligns = _timing_table_data(res, na_val)
    pipe = res.get("pipeline_timing") or {}
    if not (pipe.get("stages") or {}) and format_type != "csv":
        return "No timing statistics recorded."
    return render_table(headers, rows, alignments=aligns, format_type=format_type, na=na_val)


def evaluate_session(
    session_id: str, prompt_id: Optional[str] = None
) -> Tuple[Dict[str, Any], bool]:
    """Evaluate a single session read-only using config.pinned (no LLM calls, no uploads/ writes)."""
    paths = _session_paths(session_id)
    with config.pinned(paths):
        gt_exists = evaluate.has_ground_truth(paths["DATA"])
        pid_to_run = prompt_id or runs.view_prompt()
        res = evaluate.run(run_missing=False, prompt_id=pid_to_run)
    return res, gt_exists


def generate_session_report(
    session_id: str,
    prompt_id: Optional[str] = None,
    report_type: str = "all",
    format_type: str = "markdown",
    na: Optional[str] = None,
) -> str:
    """Build tabular, JSON, or CSV evaluation report for a single session without mutating config.DATA."""
    _validate_format(format_type)
    _validate_report_type(report_type)
    na_val = _na_label(format_type, na)

    res, gt_exists = evaluate_session(session_id, prompt_id=prompt_id)

    if format_type == "json":
        if report_type in ("all", "summary", "collection"):
            return json.dumps(res, indent=2)
        if report_type == "classification":
            payload = {
                "session_id": session_id,
                "prompt": res.get("prompt"),
                "llm": res.get("llm"),
                "ground_truth": gt_exists,
                "classification": res.get("classification"),
                "verdict_accuracy": res.get("verdict_accuracy"),
            }
        elif report_type == "videos":
            payload = {
                "session_id": session_id,
                "prompt": res.get("prompt"),
                "llm": res.get("llm"),
                "ground_truth": gt_exists,
                "videos": res.get("videos"),
            }
        elif report_type == "features":
            payload = {
                "session_id": session_id,
                "prompt": res.get("prompt"),
                "llm": res.get("llm"),
                "ground_truth": gt_exists,
                "feature_accuracy": res.get("feature_accuracy"),
            }
        else:  # timing
            payload = {
                "session_id": session_id,
                "prompt": res.get("prompt"),
                "llm": res.get("llm"),
                "pipeline_timing": res.get("pipeline_timing"),
                "reviewer_timing": res.get("reviewer_timing"),
            }
        return json.dumps(payload, indent=2)

    if format_type == "csv":
        if report_type in ("summary", "classification"):
            return format_classification_table(res, format_type="csv", na=na_val)
        if report_type == "videos":
            return format_videos_table(res, format_type="csv", na=na_val)
        if report_type == "features":
            return format_features_table(res, format_type="csv", na=na_val)
        if report_type == "timing":
            return format_timing_table(res, format_type="csv", na=na_val)
        csv_sections = [
            "# Classification & Business Outcome Performance\n"
            + format_classification_table(res, format_type="csv", na=na_val),
            "# Per-Video Verdict Details\n"
            + format_videos_table(res, format_type="csv", na=na_val),
            "# Content Features Extraction Accuracy\n"
            + format_features_table(res, format_type="csv", na=na_val),
            "# Pipeline & Review Timing\n"
            + format_timing_table(res, format_type="csv", na=na_val),
        ]
        return "\n\n".join(csv_sections)

    llm_info = res.get("llm") or {}
    provider = llm_info.get("provider") or na_val
    model = llm_info.get("model") or na_val
    pid = res.get("prompt") or prompt_id or "P6 (active)"
    scored_n = (res.get("prompt_info") or {}).get("scored", 0)
    total_n = (res.get("prompt_info") or {}).get("videos", len(res.get("videos") or []))

    sections = []

    if format_type == "markdown":
        sections.append(f"# Evaluation Report: `{session_id}`\n")
        sections.append(f"- **LLM Infrastructure:** `{provider}` · `{model}`")
        sections.append(f"- **Evaluated Prompt:** `{pid}`")
        sections.append(f"- **Scored Videos:** {scored_n} / {total_n}")
        sections.append(f"- **Ground Truth:** {'Available (locked)' if gt_exists else 'NOT AVAILABLE (Warning)'}\n")
    else:
        sections.append("=" * 80)
        sections.append(f"EVALUATION REPORT: {session_id}")
        sections.append(
            f"Model: {provider} ({model}) | Prompt: {pid} | Coverage: {scored_n}/{total_n} | "
            f"Ground Truth: {'YES' if gt_exists else 'NO'}"
        )
        sections.append("=" * 80 + "\n")

    if not gt_exists:
        warn = (
            "> [!WARNING]\n"
            "> **Ground Truth is Missing:** Accuracy, Recall, and Confusion metrics require ground_truth.csv.\n"
            if format_type == "markdown"
            else "[WARNING] Ground Truth is missing! Metrics against ground truth cannot be computed.\n"
        )
        sections.append(warn)

    if report_type in ("all", "summary", "classification"):
        if format_type == "markdown":
            sections.append("## 1. Classification & Business Outcome Performance\n")
        else:
            sections.append("--- CLASSIFICATION & BUSINESS OUTCOME PERFORMANCE ---")
        sections.append(format_classification_table(res, format_type=format_type, na=na_val) + "\n")

    if report_type in ("all", "videos"):
        if format_type == "markdown":
            sections.append("## 2. Per-Video Verdict Details\n")
        else:
            sections.append("--- PER-VIDEO VERDICT DETAILS ---")
        sections.append(format_videos_table(res, format_type=format_type, na=na_val) + "\n")

    if report_type in ("all", "features"):
        if format_type == "markdown":
            sections.append("## 3. Content Features Extraction Accuracy\n")
        else:
            sections.append("--- CONTENT FEATURES EXTRACTION ACCURACY ---")
        sections.append(format_features_table(res, format_type=format_type, na=na_val) + "\n")

    if report_type in ("all", "timing"):
        if format_type == "markdown":
            sections.append("## 4. Pipeline & Review Timing\n")
        else:
            sections.append("--- PIPELINE & REVIEW TIMING ---")
        sections.append(format_timing_table(res, format_type=format_type, na=na_val) + "\n")

    return "\n".join(sections)


def discover_scored_sessions(limit: int = 10) -> List[str]:
    """Find scored session IDs under uploads/ sorted by modification time descending."""
    if not config.UPLOADS.exists():
        return []
    candidates = []
    for d in config.UPLOADS.iterdir():
        if not d.is_dir() or not config.DATASET_ID_RE.match(d.name) or d.name.startswith("_"):
            continue
        runs_dir = d / "runs"
        if not runs_dir.exists():
            continue
        if any(runs_dir.rglob("score_*.json")):
            candidates.append(d)
    candidates.sort(key=lambda p: p.stat().st_mtime, reverse=True)
    if limit > 0:
        candidates = candidates[:limit]
    return [c.name for c in candidates]


def generate_sessions_report(
    session_ids: Optional[List[str]] = None,
    prompt_id: Optional[str] = None,
    limit: int = 10,
    format_type: str = "markdown",
    na: Optional[str] = None,
) -> str:
    """Build comparative evaluation report across multiple sessions without mutating config.DATA."""
    _validate_format(format_type)
    na_val = _na_label(format_type, na)

    targets = session_ids or discover_scored_sessions(limit=limit)

    if format_type == "json":
        results = []
        for sid in targets:
            try:
                data, _ = evaluate_session(sid, prompt_id=prompt_id)
                results.append({"session_id": sid, "evaluation": data})
            except Exception as err:
                results.append({"session_id": sid, "error": str(err)})
        return json.dumps(results, indent=2)

    headers = [
        "Session ID",
        "Prompt",
        "Model",
        "Coverage",
        "P5 Acc",
        "P6 Acc",
        "P6 CAC Acc",
        "P6 Recall",
        "P6 F1",
        "P5 FP",
        "P6 FP",
        "Beats P5?",
    ]
    aligns = ["l", "c", "l", "c", "r", "r", "r", "r", "r", "r", "r", "c"]

    if not targets:
        if format_type == "csv":
            return render_csv(headers, [], na=na_val)
        return "No scored sessions found in uploads/ to compare."

    rows: List[List[Any]] = []
    p5_accs, p6_accs, p6_cac_accs, p6_recs, p6_f1s = [], [], [], [], []
    total_p5_fp, total_p6_fp = 0, 0
    p6_beats_count = 0
    evaluated_count = 0

    for sid in targets:
        try:
            res, _ = evaluate_session(sid, prompt_id=prompt_id)
            evaluated_count += 1

            llm_info = res.get("llm") or {}
            model = llm_info.get("model") or na_val
            pid = res.get("prompt") or prompt_id or "P6"
            scored_n = (res.get("prompt_info") or {}).get("scored", 0)
            total_n = (res.get("prompt_info") or {}).get("videos", len(res.get("videos") or []))

            clf = res.get("classification") or {}
            ev = (clf.get("expected_verdict") or {}).get("all") or {}
            cac = (clf.get("cac_outcome") or {}).get("all") or {}

            p5_ev = ev.get("P5 text-only") or {}
            p6_ev = ev.get("P6 multimodal") or {}
            p6_cac = cac.get("P6 multimodal") or {}

            p5_acc = p5_ev.get("accuracy")
            p6_acc = p6_ev.get("accuracy")
            p6_cac_acc = p6_cac.get("accuracy")
            p6_rec = p6_ev.get("recall")
            p6_f1 = p6_ev.get("f1")
            p5_fp = p5_ev.get("fp")
            p6_fp = p6_ev.get("fp")

            if p5_acc is not None:
                p5_accs.append(p5_acc)
            if p6_acc is not None:
                p6_accs.append(p6_acc)
            if p6_cac_acc is not None:
                p6_cac_accs.append(p6_cac_acc)
            if p6_rec is not None:
                p6_recs.append(p6_rec)
            if p6_f1 is not None:
                p6_f1s.append(p6_f1)
            if p5_fp is not None:
                total_p5_fp += p5_fp
            if p6_fp is not None:
                total_p6_fp += p6_fp

            beats = evaluate.beats(p6_ev, p5_ev) if (p6_ev and p5_ev) else None
            if beats is True:
                beats_str = "YES"
                p6_beats_count += 1
            elif beats is False:
                beats_str = "NO"
            else:
                beats_str = "TIE" if (p6_ev.get("n", 0) > 0 and p5_ev.get("n", 0) > 0) else na_val

            rows.append([
                sid,
                pid,
                model,
                f"{scored_n}/{total_n}",
                f"{p5_acc * 100:.1f}%" if p5_acc is not None else na_val,
                f"{p6_acc * 100:.1f}%" if p6_acc is not None else na_val,
                f"{p6_cac_acc * 100:.1f}%" if p6_cac_acc is not None else na_val,
                f"{p6_rec * 100:.1f}%" if p6_rec is not None else na_val,
                f"{p6_f1:.3f}" if p6_f1 is not None else na_val,
                p5_fp if p5_fp is not None else na_val,
                p6_fp if p6_fp is not None else na_val,
                beats_str,
            ])
        except Exception as e:
            rows.append([sid, "ERROR", str(e)] + [na_val] * 9)

    win_rate = ""
    if evaluated_count > 0:
        mean_p5_acc = f"{mean(p5_accs) * 100:.1f}%" if p5_accs else na_val
        mean_p6_acc = f"{mean(p6_accs) * 100:.1f}%" if p6_accs else na_val
        mean_p6_cac = f"{mean(p6_cac_accs) * 100:.1f}%" if p6_cac_accs else na_val
        mean_p6_rec = f"{mean(p6_recs) * 100:.1f}%" if p6_recs else na_val
        mean_p6_f1 = f"{mean(p6_f1s):.3f}" if p6_f1s else na_val
        win_rate = f"{p6_beats_count}/{evaluated_count} ({p6_beats_count / evaluated_count * 100:.1f}%)"

        if format_type != "csv":
            rows.append(["---"] * 12)
        rows.append([
            f"MEAN / TOTAL (n={evaluated_count})",
            "ALL",
            "-",
            "-",
            mean_p5_acc,
            mean_p6_acc,
            mean_p6_cac,
            mean_p6_rec,
            mean_p6_f1,
            total_p5_fp,
            total_p6_fp,
            win_rate,
        ])

    if format_type == "csv":
        return render_csv(headers, rows, na=na_val)

    sections = []
    if format_type == "markdown":
        sections.append(f"# Cross-Session Evaluation Report (Evaluated Sessions: {evaluated_count})\n")
        sections.append(render_table(headers, rows, alignments=aligns, format_type=format_type, na=na_val) + "\n")
        if evaluated_count > 0:
            sections.append("### Summary Insights:")
            sections.append(f"- **Sessions Evaluated:** {evaluated_count}")
            sections.append(
                f"- **P6 Mean Accuracy:** {mean(p6_accs) * 100:.1f}% (vs P5: {mean(p5_accs) * 100:.1f}%)"
                if p6_accs and p5_accs
                else ""
            )
            sections.append(f"- **P6 Win Rate vs P5 Baseline:** {win_rate}")
            sections.append(
                f"- **Total False SCALEs (FP):** P6={total_p6_fp} vs P5={total_p5_fp} "
                f"(fewer false budget wastes is better)\n"
            )
    else:
        sections.append("=" * 80)
        sections.append(f"CROSS-SESSION EVALUATION REPORT ({evaluated_count} sessions)")
        sections.append("=" * 80 + "\n")
        sections.append(render_table(headers, rows, alignments=aligns, format_type=format_type, na=na_val) + "\n")

    return "\n".join(s for s in sections if s)


def evaluate_collection(collection_id: str) -> Dict[str, Any]:
    """Evaluate every run of a collection read-only via config.pinned (never mutates config.DATA)."""
    rec = collection._read(collection_id)
    run_rows = []
    for child in collection._children_present(rec):
        row: Dict[str, Any] = {"id": child, "name": None, "index": None, "llm": {}}
        try:
            s = dataset._load_session(config.UPLOADS / child)
            row.update(
                name=s.get("name"),
                index=(s.get("collection") or {}).get("index"),
                llm=config.resolve_llm(s.get("llm")),
            )
            with config.pinned(_session_paths(child)):
                info = runs.current()
                e = evaluate.run(run_missing=False, prompt_id=runs.view_prompt())
            pid = e["prompt"]
            row.update(mixed=bool(e.get("mixed")), providers=e.get("providers") or [])
            row.update(
                scored=sum(1 for v in e["videos"] if v["p6_final"]),
                videos=len(e["videos"]),
                error=None,
                run=dict(info or {}, prompt_id=pid) if info or pid else None,
                verdict_accuracy={
                    (pid + k[2:] if k.startswith("P6") else k): v
                    for k, v in e["verdict_accuracy"].items()
                },
            )
        except Exception as ex:
            row.update(
                scored=None,
                videos=None,
                verdict_accuracy=None,
                run=None,
                mixed=None,
                providers=None,
                error=f"{type(ex).__name__}: {ex}",
            )
        run_rows.append(row)

    run_rows.sort(key=lambda r: r["index"] or 0)
    ok = [r for r in run_rows if not r["error"]]
    plain = [r for r in ok if not r.get("mixed")]
    by_llm: Dict[str, List[Dict[str, Any]]] = {}
    for r in plain:
        by_llm.setdefault(f"{r['llm'].get('provider')} / {r['llm'].get('model')}", []).append(r)

    return {
        "id": rec["id"],
        "name": rec["name"],
        "runs": run_rows,
        "evaluated": len(ok),
        "failed": len(run_rows) - len(ok),
        "aggregate": collection._aggregate(ok),
        "aggregate_by_llm": {k: collection._aggregate(v) for k, v in by_llm.items()},
        "mixed_runs": [r["id"] for r in ok if r.get("mixed")],
        "removed_count": len(collection._removed(rec)),
        "removed_runs": collection._removed(rec),
    }


def generate_collection_report(
    collection_id: str,
    format_type: str = "markdown",
    na: Optional[str] = None,
) -> str:
    """Build tabular, JSON, or CSV evaluation report for a collection across all runs."""
    _validate_format(format_type)
    na_val = _na_label(format_type, na)

    res = evaluate_collection(collection_id)
    if format_type == "json":
        return json.dumps(res, indent=2)

    cid = res.get("id", collection_id)
    name = res.get("name", "Unnamed")
    evaluated = res.get("evaluated", 0)
    failed = res.get("failed", 0)
    runs_total = len(res.get("runs", []))

    run_headers = ["Run Index", "Child Session ID", "Videos", "Scored", "P6 Accuracy", "P5 Accuracy", "Status"]
    run_aligns = ["r", "l", "r", "r", "r", "r", "l"]
    run_rows = []
    for r in res.get("runs", []):
        err = r.get("error")
        st = f"FAILED: {err}" if err else "OK"
        va = r.get("verdict_accuracy") or {}
        # Run verdict_accuracy keys start with the run's prompt id (e.g. "P6 multimodal, after rule guard"
        # or "P6.2 multimodal, after rule guard"). Fall back to prefix match if custom version id.
        p6_entry = va.get("P6 multimodal, after rule guard")
        if p6_entry is None:
            p6_entry = next(
                (v for k, v in va.items() if k.endswith("multimodal, after rule guard")),
                {},
            )
        p6_acc = (p6_entry or {}).get("accuracy")
        p5_acc = (va.get("P5 text-only, after rule guard") or {}).get("accuracy")
        run_rows.append([
            r.get("index"),
            r.get("id"),
            r.get("videos"),
            r.get("scored"),
            f"{p6_acc * 100:.1f}%" if p6_acc is not None else na_val,
            f"{p5_acc * 100:.1f}%" if p5_acc is not None else na_val,
            st,
        ])

    if format_type == "csv":
        parts = [
            "# Multi-Run Aggregate Performance\n"
            + format_collection_aggregate_table(res, format_type="csv", na=na_val),
            "# Per-Run Overview\n" + render_csv(run_headers, run_rows, na=na_val),
        ]
        return "\n\n".join(parts)

    sections = []
    if format_type == "markdown":
        sections.append(f"# Collection Evaluation Report: `{name}` (`{cid}`)\n")
        sections.append(f"- **Evaluated Runs:** {evaluated} / {runs_total} (Failed: {failed})\n")
        sections.append("## 1. Multi-Run Aggregate Performance\n")
    else:
        sections.append("=" * 80)
        sections.append(f"COLLECTION REPORT: {name} ({cid})")
        sections.append(f"Evaluated Runs: {evaluated}/{runs_total} (Failed: {failed})")
        sections.append("=" * 80 + "\n")
        sections.append("--- MULTI-RUN AGGREGATE PERFORMANCE ---")

    sections.append(format_collection_aggregate_table(res, format_type=format_type, na=na_val) + "\n")

    if format_type == "markdown":
        sections.append("## 2. Per-Run Overview\n")
    else:
        sections.append("--- PER-RUN OVERVIEW ---")
    sections.append(render_table(run_headers, run_rows, alignments=run_aligns, format_type=format_type, na=na_val) + "\n")

    return "\n".join(sections)


def find_default_target() -> Tuple[str, bool]:
    """Find active session/collection or most recently scored dataset."""
    if config.DATASET_ID:
        return config.DATASET_ID, False

    col_dir = config.UPLOADS / "_collections"
    if col_dir.exists():
        cols = sorted(col_dir.iterdir(), key=lambda p: p.stat().st_mtime, reverse=True)
        for cd in cols:
            if (cd / "collection.json").exists():
                return cd.name, True

    sessions = (
        sorted(
            [
                p
                for p in config.UPLOADS.iterdir()
                if p.is_dir() and config.DATASET_ID_RE.match(p.name) and not p.name.startswith("_")
            ],
            key=lambda p: p.stat().st_mtime,
            reverse=True,
        )
        if config.UPLOADS.exists()
        else []
    )
    for s in sessions:
        if (s / "runs").exists():
            return s.name, False

    if sessions:
        return sessions[0].name, False
    raise ValueError("No session or collection found in uploads/.")
