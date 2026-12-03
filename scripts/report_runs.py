"""CLI Evaluation Report Command with Tabular Run Performance Metrics.

Thin argparse wrapper over ``app.report``. Computes classification metrics
(Accuracy, Precision, Recall, F1, TP, FP, FN, TN) against ground truth expected
verdicts and real CAC outcomes, per-video breakdowns, content feature accuracy,
collection aggregates, and cross-session comparisons, formatted as Markdown,
ASCII tables, CSV, or JSON.

Usage:
    # Single session report
    .venv/bin/python scripts/report_runs.py [session_id] [--format markdown|table|json|csv]

    # Cross-session comparison table
    .venv/bin/python scripts/report_runs.py --by-sessions [--limit 10]
    .venv/bin/python scripts/report_runs.py <session_1> <session_2> ...

    # Collection report
    .venv/bin/python scripts/report_runs.py --collection col-... [--format markdown|table|json|csv]

    # List available sessions
    .venv/bin/python scripts/report_runs.py --list
"""

import argparse
import sys
from pathlib import Path

# Ensure repo root is on sys.path
ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app import config  # noqa: E402
from app.report import (  # noqa: E402, F401
    discover_scored_sessions,
    evaluate_collection,
    evaluate_session,
    find_default_target,
    fmt_val,
    format_classification_table,
    format_collection_aggregate_table,
    format_features_table,
    format_list_report,
    format_timing_table,
    format_videos_table,
    generate_collection_report,
    generate_session_report,
    generate_sessions_report,
    list_sessions_and_collections,
    render_csv,
    render_table,
)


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
        choices=["markdown", "table", "json", "csv"],
        default="markdown",
        help="Output format: markdown (default), table (ASCII grid), json, or csv",
    )
    parser.add_argument(
        "-t", "--type",
        choices=["all", "summary", "classification", "videos", "features", "timing", "collection"],
        default="all",
        help="Report section to include (default: all)",
    )
    parser.add_argument("-p", "--prompt", help="P6-family prompt version to evaluate (e.g. P6, P6.2)")
    parser.add_argument("-o", "--out", help="Output file path (prints to stdout if omitted)")
    parser.add_argument("-l", "--list", action="store_true", help="List available sessions and collections")

    args = parser.parse_args()

    if args.list:
        out_str = format_list_report(format_type=args.format)
        if args.out:
            Path(args.out).write_text(out_str, encoding="utf-8")
            print(f"Report written to {args.out}")
        else:
            print(out_str)
        return

    if args.by_sessions or len(args.targets) > 1:
        try:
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
            out_str = generate_collection_report(target, format_type=args.format)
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
