from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from .core import load_schema, render_markdown, validate


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="rowguard",
        description="Validate CSV and JSONL files before they reach a dashboard, pipeline, or report.",
        epilog="Exit codes: 0 = no errors, 1 = data quality errors, 2 = configuration or input error.",
    )
    parser.add_argument("file", type=Path, help="CSV or JSONL file to inspect")
    parser.add_argument("--schema", "-s", type=Path, help="Optional TOML schema")
    parser.add_argument("--format", choices=("text", "json", "markdown"), default="text", help="Output format")
    parser.add_argument("--github-summary", action="store_true", help="Append a Markdown report to GITHUB_STEP_SUMMARY when available")
    parser.add_argument("--warnings-as-errors", action="store_true", help="Return exit code 1 when warnings are present")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        schema = load_schema(args.schema)
        report = validate(args.file, schema)
    except (OSError, UnicodeError, ValueError) as exc:
        print(f"rowguard: {exc}", file=sys.stderr)
        return 2

    markdown = render_markdown(report)
    if args.format == "json":
        print(json.dumps(report.to_dict(), indent=2, ensure_ascii=False))
    elif args.format == "markdown":
        print(markdown, end="")
    else:
        status = "PASS" if report.passed else "FAIL"
        print(f"{status} {report.source}: {report.row_count} rows, {report.error_count} errors, {report.warning_count} warnings")
        for issue in report.issues:
            location = f"row {issue.row}" if issue.row else "file"
            if issue.column:
                location += f", column {issue.column}"
            print(f"  {issue.severity.upper():7} {issue.code:20} {location}: {issue.message}")

    summary_path = os.environ.get("GITHUB_STEP_SUMMARY")
    if args.github_summary and summary_path:
        with open(summary_path, "a", encoding="utf-8") as summary:
            summary.write(markdown + "\n")
    if not report.passed or (args.warnings_as_errors and report.warning_count):
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
