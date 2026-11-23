"""CLI Evaluation Report Command with Tabular Run Performance Metrics.

Computes classification metrics (Accuracy, Precision, Recall, F1, TP, FP, FN, TN)
against ground truth expected verdicts and real CAC outcomes, per-video breakdowns,
content feature accuracy, collection aggregates, and cross-session comparisons,
formatted as Markdown or ASCII tables.

Usage:
    # Single session report
    .venv/bin/python scripts/report_runs.py [session_id] [--format markdown|table|json]

    # Cross-session comparison table
    .venv/bin/python scripts/report_runs.py --by-sessions [--limit 10]
    .venv/bin/python scripts/report_runs.py <session_1> <session_2> ...

    # Collection report
    .venv/bin/python scripts/report_runs.py --collection col-... [--format markdown|table|json]

    # List available sessions
    .venv/bin/python scripts/report_runs.py --list
"""

import argparse
import json
import sys
from pathlib import Path
from statistics import mean
from typing import Any, Dict, List, Optional, Tuple

# Ensure repo root is on sys.path
ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app import collection, config, evaluate, guard, ingest, runs  # noqa: E402


def activate_session(sid: Optional[str]) -> None:
    """Activate session and clear ingest cache."""
    config.activate(sid)
    ingest.load_inputs.cache_clear()


def fmt_val(v: Any, pct: bool = False, digits: int = 3) -> str:
    """Format value adhering strictly to blank-is-not-zero."""
    if v is None:
        return "N/A"
    if isinstance(v, float):
        if pct:
            return f"{v * 100:.1f}%"
        return f"{round(v, digits):.{digits}f}"
    return str(v)


def render_table(
    headers: List[str],
    rows: List[List[Any]],
    alignments: Optional[List[str]] = None,
    format_type: str = "markdown",
) -> str:
    """Render rows and headers as a GitHub-flavored Markdown or ASCII grid table."""
    aligns = alignments or ["l"] * len(headers)
    str_headers = [str(h) for h in headers]
    str_rows = [
        [
            fmt_val(cell) if cell is not None and not isinstance(cell, str) else ("N/A" if cell is None else str(cell))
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
        # Header
        hdr_line = "| " + " | ".join(h.ljust(col_widths[i]) for i, h in enumerate(str_headers)) + " |"
        lines.append(hdr_line)
        # Separator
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
        # Rows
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
    for d in sorted(config.UPLOADS.iterdir()):
        if not d.is_dir() or not config.DATASET_ID_RE.match(d.name) or d.name.startswith("_"):
            continue
        runs_dir = d / "runs"
        scored_vids = 0
        total_vids = 0
        has_gt = (d / "ground_truth.csv").exists()
        if (d / "videos.csv").exists():
            try:
                import pandas as pd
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


def format_classification_table(res: Dict[str, Any], format_type: str = "markdown") -> str:
    """Format confusion matrix and classification metrics table."""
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
                return "N/A"
            v = d.get(key)
            if v is None:
                return "N/A"
            if is_pct:
                return f"{v * 100:.1f}%"
            if isinstance(v, float):
                return f"{v:.3f}"
            return str(v)

        def get_ratio(d: Dict[str, Any]) -> str:
            if not d or d.get("n", 0) == 0:
                return "N/A"
            tp = d.get("tp")
            w = d.get("winners")
            if tp is None or w is None:
                return "N/A"
            rec = d.get("recall")
            rec_str = f" ({rec * 100:.1f}%)" if rec is not None else ""
            return f"{tp}/{w}{rec_str}"

        fn = get_ratio if is_ratio else get_val
        row = [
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

    return render_table(headers, rows, alignments=aligns, format_type=format_type)


def format_videos_table(res: Dict[str, Any], format_type: str = "markdown") -> str:
    """Format per-video verdict details and ground truth comparison."""
    videos = res.get("videos") or []
    if not videos:
        return "No video evaluation rows found."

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

    rows = []
    for v in videos:
        vid = v.get("video_id")
        scen = v.get("scenario") or "N/A"
        exp = v.get("expected_multimodal") or v.get("expected") or "N/A"

        p5_v = v.get("p5_final")
        p5_score = v.get("p5_score")
        p5_str = f"{p5_v} ({p5_score})" if p5_v and p5_score is not None else (p5_v or "N/A")

        p6_v = v.get("p6_final")
        p6_score = v.get("p6_score")
        p6_str = f"{p6_v} ({p6_score})" if p6_v and p6_score is not None else (p6_v or "N/A")

        guard_override = "OVERRIDE" if v.get("p6_rule_override") else ("OK" if p6_v else "N/A")

        cac_val = v.get("cac")
        cac_str = f"${cac_val:.2f}" if isinstance(cac_val, (int, float)) else "N/A"
        cac_call = v.get("cac_call") or "N/A"

        # Match check for P6 against expected
        if p6_v and exp and exp != "N/A":
            match_str = "MATCH" if p6_v == exp else "MISMATCH"
        else:
            match_str = "N/A"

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

    return render_table(headers, rows, alignments=aligns, format_type=format_type)


def format_features_table(res: Dict[str, Any], format_type: str = "markdown") -> str:
    """Format content features extraction accuracy table."""
    feats = res.get("feature_accuracy") or {}
    if not feats:
        return "No content features extraction evaluation recorded."

    headers = ["Feature", "Correct", "Evaluated (n)", "Accuracy"]
    aligns = ["l", "r", "r", "r"]
    rows = []
    for name, stats in sorted(feats.items()):
        acc = stats.get("accuracy")
        acc_str = f"{acc * 100:.1f}%" if acc is not None else "N/A"
        rows.append([
            name,
            stats.get("correct", "N/A"),
            stats.get("n", "N/A"),
            acc_str,
        ])
    return render_table(headers, rows, alignments=aligns, format_type=format_type)


def format_collection_aggregate_table(res: Dict[str, Any], format_type: str = "markdown") -> str:
    """Format collection aggregate performance metrics."""
    agg = res.get("aggregate") or {}
    if not agg:
        return "No collection aggregate data available."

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
    rows = []

    for stage, measures in agg.items():
        for measure_name, stats in measures.items():
            runs = stats.get("runs", 0)
            if runs == 0:
                rows.append([stage, measure_name, 0, "N/A", "N/A", "N/A", "N/A"])
                continue

            mean_acc = stats.get("mean_accuracy")
            min_acc = stats.get("min_accuracy")
            max_acc = stats.get("max_accuracy")
            mean_rec = stats.get("mean_recall")

            rows.append([
                stage,
                measure_name,
                runs,
                f"{mean_acc * 100:.1f}%" if mean_acc is not None else "N/A",
                f"{min_acc * 100:.1f}%" if min_acc is not None else "N/A",
                f"{max_acc * 100:.1f}%" if max_acc is not None else "N/A",
                f"{mean_rec * 100:.1f}%" if mean_rec is not None else "N/A",
            ])

    return render_table(headers, rows, alignments=aligns, format_type=format_type)


def format_timing_table(res: Dict[str, Any], format_type: str = "markdown") -> str:
    """Format pipeline timing and human review timing."""
    pipe = res.get("pipeline_timing") or {}
    stages = pipe.get("stages") or {}
    if not stages:
        return "No timing statistics recorded."

    headers = ["Stage", "Samples (n)", "Mean Time (s)", "Median Time (s)", "Total Time (s)"]
    aligns = ["l", "r", "r", "r", "r"]
    rows = []
    for s, st in sorted(stages.items()):
        n = st.get("n", 0)
        if n == 0:
            continue
        rows.append([
            s,
            n,
            fmt_val(st.get("mean_s")),
            fmt_val(st.get("median_s")),
            fmt_val(st.get("total_s")),
        ])

    e2e = pipe.get("end_to_end") or {}
    if e2e.get("n", 0) > 0:
        rows.append([
            "End-to-End Pipeline",
            e2e.get("n"),
            fmt_val(e2e.get("mean_s")),
            fmt_val(e2e.get("median_s")),
            fmt_val(e2e.get("total_s")),
        ])

    human = pipe.get("human") or {}
    if human.get("n", 0) > 0:
        rows.append([
            "Human Reviewer (per video)",
            human.get("n"),
            fmt_val(human.get("mean_s")),
            fmt_val(human.get("median_s")),
            "N/A",
        ])

    return render_table(headers, rows, alignments=aligns, format_type=format_type)


def generate_session_report(
    session_id: str,
    prompt_id: Optional[str] = None,
    report_type: str = "all",
    format_type: str = "markdown",
) -> str:
    """Build full tabular report for a single session."""
    activate_session(session_id)
    gt_exists = (config.DATA / "ground_truth.csv").exists()
    pid_to_run = prompt_id or runs.view_prompt()
    res = evaluate.run(run_missing=False, prompt_id=pid_to_run)

    llm_info = res.get("llm") or {}
    provider = llm_info.get("provider", "N/A")
    model = llm_info.get("model", "N/A")
    pid = res.get("prompt") or prompt_id or "P6 (active)"
    scored_n = (res.get("prompt_info") or {}).get("scored", 0)
    total_n = (res.get("prompt_info") or {}).get("videos", len(res.get("videos") or []))

    sections = []

    # Title / Metadata
    if format_type == "markdown":
        sections.append(f"# Evaluation Report: `{session_id}`\n")
        sections.append(f"- **LLM Infrastructure:** `{provider}` · `{model}`")
        sections.append(f"- **Evaluated Prompt:** `{pid}`")
        sections.append(f"- **Scored Videos:** {scored_n} / {total_n}")
        sections.append(f"- **Ground Truth:** {'Available (locked)' if gt_exists else 'NOT AVAILABLE (Warning)'}\n")
    else:
        sections.append("=" * 80)
        sections.append(f"EVALUATION REPORT: {session_id}")
        sections.append(f"Model: {provider} ({model}) | Prompt: {pid} | Coverage: {scored_n}/{total_n} | Ground Truth: {'YES' if gt_exists else 'NO'}")
        sections.append("=" * 80 + "\n")

    if not gt_exists:
        warn = (
            "> [!WARNING]\n"
            "> **Ground Truth is Missing:** Accuracy, Recall, and Confusion metrics require ground_truth.csv.\n"
            if format_type == "markdown"
            else "[WARNING] Ground Truth is missing! Metrics against ground truth cannot be computed.\n"
        )
        sections.append(warn)

    # Classification Metrics Table
    if report_type in ("all", "summary"):
        if format_type == "markdown":
            sections.append("## 1. Classification & Business Outcome Performance\n")
        else:
            sections.append("--- CLASSIFICATION & BUSINESS OUTCOME PERFORMANCE ---")
        sections.append(format_classification_table(res, format_type=format_type) + "\n")

    # Per-Video Breakdown Table
    if report_type in ("all", "videos"):
        if format_type == "markdown":
            sections.append("## 2. Per-Video Verdict Details\n")
        else:
            sections.append("--- PER-VIDEO VERDICT DETAILS ---")
        sections.append(format_videos_table(res, format_type=format_type) + "\n")

    # Content Features Accuracy Table
    if report_type in ("all", "features"):
        if format_type == "markdown":
            sections.append("## 3. Content Features Extraction Accuracy\n")
        else:
            sections.append("--- CONTENT FEATURES EXTRACTION ACCURACY ---")
        sections.append(format_features_table(res, format_type=format_type) + "\n")

    # Timing Table
    if report_type in ("all", "timing"):
        if format_type == "markdown":
            sections.append("## 4. Pipeline & Review Timing\n")
        else:
            sections.append("--- PIPELINE & REVIEW TIMING ---")
        sections.append(format_timing_table(res, format_type=format_type) + "\n")

    return "\n".join(sections)


def generate_sessions_report(
    session_ids: Optional[List[str]] = None,
    prompt_id: Optional[str] = None,
    limit: int = 10,
    format_type: str = "markdown",
) -> str:
    """Build comparative tabular report across multiple sessions (by sessions)."""
    # If no sessions explicitly specified, discover scored sessions in uploads/
    targets = session_ids or []
    if not targets:
        candidates = []
        for d in config.UPLOADS.iterdir():
            if not d.is_dir() or not config.DATASET_ID_RE.match(d.name) or d.name.startswith("_"):
                continue
            runs_dir = d / "runs"
            if not runs_dir.exists():
                continue
            # Check if there is at least one score JSON
            has_scores = any(runs_dir.rglob("score_*.json"))
            if has_scores:
                candidates.append(d)

        # Sort by modification time descending
        candidates.sort(key=lambda p: p.stat().st_mtime, reverse=True)
        if limit > 0:
            candidates = candidates[:limit]
        targets = [c.name for c in candidates]

    if not targets:
        return "No scored sessions found in uploads/ to compare."

    rows = []
    p5_accs, p6_accs, p6_cac_accs, p6_recs, p6_f1s = [], [], [], [], []
    total_p5_fp, total_p6_fp = 0, 0
    p6_beats_count = 0
    evaluated_count = 0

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

    for sid in targets:
        try:
            activate_session(sid)
            pid_to_run = prompt_id or runs.view_prompt()
            res = evaluate.run(run_missing=False, prompt_id=pid_to_run)
            evaluated_count += 1

            llm_info = res.get("llm") or {}
            model = llm_info.get("model", "N/A")
            pid = res.get("prompt") or prompt_id or "P6"
            scored_n = (res.get("prompt_info") or {}).get("scored", 0)
            total_n = (res.get("prompt_info") or {}).get("videos", len(res.get("videos") or []))

            clf = res.get("classification") or {}
            ev = (clf.get("expected_verdict") or {}).get("all") or {}
            cac = (clf.get("cac_outcome") or {}).get("all") or {}

            p5_ev = ev.get("P5 text-only") or {}
            p6_ev = ev.get("P6 multimodal") or {}
            p5_cac = cac.get("P5 text-only") or {}
            p6_cac = cac.get("P6 multimodal") or {}

            p5_acc = p5_ev.get("accuracy")
            p6_acc = p6_ev.get("accuracy")
            p6_cac_acc = p6_cac.get("accuracy")
            p6_rec = p6_ev.get("recall")
            p6_f1 = p6_ev.get("f1")
            p5_fp = p5_ev.get("fp")
            p6_fp = p6_ev.get("fp")

            # Collect metrics for summary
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

            # Adoption gate: evaluate.beats
            beats = evaluate.beats(p6_ev, p5_ev) if (p6_ev and p5_ev) else None
            if beats is True:
                beats_str = "YES"
                p6_beats_count += 1
            elif beats is False:
                beats_str = "NO"
            else:
                beats_str = "TIE" if (p6_ev.get("n", 0) > 0 and p5_ev.get("n", 0) > 0) else "N/A"

            rows.append([
                sid,
                pid,
                model,
                f"{scored_n}/{total_n}",
                f"{p5_acc * 100:.1f}%" if p5_acc is not None else "N/A",
                f"{p6_acc * 100:.1f}%" if p6_acc is not None else "N/A",
                f"{p6_cac_acc * 100:.1f}%" if p6_cac_acc is not None else "N/A",
                f"{p6_rec * 100:.1f}%" if p6_rec is not None else "N/A",
                f"{p6_f1:.3f}" if p6_f1 is not None else "N/A",
                p5_fp if p5_fp is not None else "N/A",
                p6_fp if p6_fp is not None else "N/A",
                beats_str,
            ])
        except Exception as e:
            rows.append([sid, "ERROR", str(e), "N/A", "N/A", "N/A", "N/A", "N/A", "N/A", "N/A", "N/A", "N/A"])

    # Aggregate summary row
    if evaluated_count > 0:
        mean_p5_acc = f"{mean(p5_accs) * 100:.1f}%" if p5_accs else "N/A"
        mean_p6_acc = f"{mean(p6_accs) * 100:.1f}%" if p6_accs else "N/A"
        mean_p6_cac = f"{mean(p6_cac_accs) * 100:.1f}%" if p6_cac_accs else "N/A"
        mean_p6_rec = f"{mean(p6_recs) * 100:.1f}%" if p6_recs else "N/A"
        mean_p6_f1 = f"{mean(p6_f1s):.3f}" if p6_f1s else "N/A"
        win_rate = f"{p6_beats_count}/{evaluated_count} ({p6_beats_count / evaluated_count * 100:.1f}%)"

        rows.append([
            "---", "---", "---", "---", "---", "---", "---", "---", "---", "---", "---", "---"
        ])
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

    sections = []
    if format_type == "markdown":
        sections.append(f"# Cross-Session Evaluation Report (Evaluated Sessions: {evaluated_count})\n")
        sections.append(render_table(headers, rows, alignments=aligns, format_type=format_type) + "\n")
        if evaluated_count > 0:
            sections.append("### Summary Insights:")
            sections.append(f"- **Sessions Evaluated:** {evaluated_count}")
            sections.append(f"- **P6 Mean Accuracy:** {mean(p6_accs) * 100:.1f}% (vs P5: {mean(p5_accs) * 100:.1f}%)" if p6_accs and p5_accs else "")
            sections.append(f"- **P6 Win Rate vs P5 Baseline:** {win_rate}")
            sections.append(f"- **Total False SCALEs (FP):** P6={total_p6_fp} vs P5={total_p5_fp} (fewer false budget wastes is better)\n")
    else:
        sections.append("=" * 80)
        sections.append(f"CROSS-SESSION EVALUATION REPORT ({evaluated_count} sessions)")
        sections.append("=" * 80 + "\n")
        sections.append(render_table(headers, rows, alignments=aligns, format_type=format_type) + "\n")

    return "\n".join(s for s in sections if s)


def generate_collection_report(
    collection_id: str,
    format_type: str = "markdown",
) -> str:
    """Build tabular report for a collection across all runs."""
    res = collection.evaluations(collection_id)
    cid = res.get("id", collection_id)
    name = res.get("name", "Unnamed")
    evaluated = res.get("evaluated", 0)
    failed = res.get("failed", 0)
    runs_total = len(res.get("runs", []))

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

    sections.append(format_collection_aggregate_table(res, format_type=format_type) + "\n")

    # Per-run overview table
    run_headers = ["Run Index", "Child Session ID", "Videos", "Scored", "P6 Accuracy", "P5 Accuracy", "Status"]
    run_aligns = ["r", "l", "r", "r", "r", "r", "l"]
    run_rows = []
    for r in res.get("runs", []):
        err = r.get("error")
        st = f"FAILED: {err}" if err else "OK"
        va = r.get("verdict_accuracy") or {}
        p6_acc = (va.get("P6 multimodal, after rule guard") or {}).get("accuracy")
        p5_acc = (va.get("P5 text-only, after rule guard") or {}).get("accuracy")
        run_rows.append([
            r.get("index"),
            r.get("id"),
            r.get("videos"),
            r.get("scored"),
            f"{p6_acc * 100:.1f}%" if p6_acc is not None else "N/A",
            f"{p5_acc * 100:.1f}%" if p5_acc is not None else "N/A",
            st,
        ])

    if format_type == "markdown":
        sections.append("## 2. Per-Run Overview\n")
    else:
        sections.append("--- PER-RUN OVERVIEW ---")
    sections.append(render_table(run_headers, run_rows, alignments=run_aligns, format_type=format_type) + "\n")

    return "\n".join(sections)


def find_default_target() -> Tuple[str, bool]:
    """Find active session/collection or most recently scored dataset."""
    if config.DATASET_ID:
        return config.DATASET_ID, False

    # Check collections
    col_dir = config.UPLOADS / "_collections"
    if col_dir.exists():
        cols = sorted(col_dir.iterdir(), key=lambda p: p.stat().st_mtime, reverse=True)
        for cd in cols:
            if (cd / "collection.json").exists():
                return cd.name, True

    # Scan uploads for scored session
    sessions = sorted(
        [
            p
            for p in config.UPLOADS.iterdir()
            if p.is_dir() and config.DATASET_ID_RE.match(p.name) and not p.name.startswith("_")
        ],
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    for s in sessions:
        if (s / "runs").exists():
            return s.name, False

    if sessions:
        return sessions[0].name, False
    raise ValueError("No session or collection found in uploads/.")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("targets", nargs="*", help="One or more Session IDs (or Collection ID)")
    parser.add_argument("-c", "--collection", dest="collection_id", help="Explicit Collection ID to evaluate")
    parser.add_argument(
        "-s", "--by-sessions", "--sessions",
        action="store_true",
        dest="by_sessions",
        help="Generate comparative evaluation report across multiple sessions",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=10,
        help="Maximum sessions to evaluate when scanning in multi-session mode (default: 10, use 0 for all)",
    )
    parser.add_argument(
        "-f", "--format",
        choices=["markdown", "table", "json"],
        default="markdown",
        help="Output format: markdown (default), table (ASCII grid), or json",
    )
    parser.add_argument(
        "-t", "--type",
        choices=["all", "summary", "videos", "features", "timing", "collection"],
        default="all",
        help="Report section to include (default: all)",
    )
    parser.add_argument("-p", "--prompt", help="P6-family prompt version to evaluate (e.g. P6, P6.2)")
    parser.add_argument("-o", "--out", help="Output file path (prints to stdout if omitted)")
    parser.add_argument("-l", "--list", action="store_true", help="List available sessions and collections")

    args = parser.parse_args()

    if args.list:
        data = list_sessions_and_collections()
        if args.format == "json":
            out_str = json.dumps(data, indent=2)
        else:
            lines = ["# Available Evaluation Sessions & Collections\n", "## Sessions"]
            s_headers = ["Session ID", "Videos", "Scored", "Ground Truth"]
            s_rows = [
                [s["id"], s["videos"], s["scored"], "Yes" if s["ground_truth"] else "No"]
                for s in data["sessions"][:20]
            ]
            lines.append(render_table(s_headers, s_rows, alignments=["l", "r", "r", "c"], format_type=args.format))
            lines.append(f"\n*(Showing {min(len(data['sessions']), 20)} of {len(data['sessions'])} sessions)*\n")
            lines.append("## Collections")
            c_headers = ["Collection ID", "Name", "Source Dataset", "Runs"]
            c_rows = [[c["id"], c["name"], c["source"], c["runs"]] for c in data["collections"]]
            lines.append(render_table(c_headers, c_rows, alignments=["l", "l", "l", "r"], format_type=args.format))
            out_str = "\n".join(lines)

        if args.out:
            Path(args.out).write_text(out_str, encoding="utf-8")
            print(f"Report written to {args.out}")
        else:
            print(out_str)
        return

    # Check if cross-session comparison is requested (by-sessions flag or multiple targets)
    if args.by_sessions or len(args.targets) > 1:
        try:
            if args.format == "json":
                # For json, evaluate sessions and output list of dictionaries
                results = []
                targets = args.targets
                if not targets:
                    candidates = [
                        p.name
                        for p in sorted(config.UPLOADS.iterdir(), key=lambda p: p.stat().st_mtime, reverse=True)
                        if p.is_dir() and config.DATASET_ID_RE.match(p.name) and not p.name.startswith("_") and (p / "runs").exists()
                    ]
                    targets = candidates[:args.limit] if args.limit > 0 else candidates
                for sid in targets:
                    try:
                        activate_session(sid)
                        pid_to_run = args.prompt or runs.view_prompt()
                        data = evaluate.run(run_missing=False, prompt_id=pid_to_run)
                        results.append({"session_id": sid, "evaluation": data})
                    except Exception as err:
                        results.append({"session_id": sid, "error": str(err)})
                out_str = json.dumps(results, indent=2)
            else:
                out_str = generate_sessions_report(
                    session_ids=args.targets if args.targets else None,
                    prompt_id=args.prompt,
                    limit=args.limit,
                    format_type=args.format,
                )
        except Exception as e:
            print(f"Error generating cross-session report: {e}", file=sys.stderr)
            sys.exit(1)

        if args.out:
            Path(args.out).write_text(out_str, encoding="utf-8")
            print(f"Report successfully saved to {args.out}")
        else:
            print(out_str)
        return

    # Determine single target ID
    target = args.collection_id or (args.targets[0] if args.targets else None)
    is_col = False
    if target:
        if target.startswith("col-") or (config.UPLOADS / "_collections" / target).is_dir():
            is_col = True
    else:
        try:
            target, is_col = find_default_target()
        except Exception as e:
            print(f"Error determining evaluation target: {e}", file=sys.stderr)
            sys.exit(1)

    try:
        if is_col:
            if args.format == "json":
                data = collection.evaluations(target)
                out_str = json.dumps(data, indent=2)
            else:
                out_str = generate_collection_report(target, format_type=args.format)
        else:
            if args.format == "json":
                activate_session(target)
                pid_to_run = args.prompt or runs.view_prompt()
                data = evaluate.run(run_missing=False, prompt_id=pid_to_run)
                out_str = json.dumps(data, indent=2)
            else:
                out_str = generate_session_report(
                    target,
                    prompt_id=args.prompt,
                    report_type=args.type,
                    format_type=args.format,
                )
    except Exception as e:
        print(f"Error generating evaluation report for '{target}': {e}", file=sys.stderr)
        sys.exit(1)

    if args.out:
        Path(args.out).write_text(out_str, encoding="utf-8")
        print(f"Report successfully saved to {args.out}")
    else:
        print(out_str)


if __name__ == "__main__":
    main()
