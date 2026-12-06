from __future__ import annotations

import csv
import json
import math
import re
import tomllib
from dataclasses import asdict, dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

MAX_FILE_BYTES = 25 * 1024 * 1024
EMAIL_RE = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")


@dataclass(frozen=True)
class Issue:
    severity: str
    code: str
    message: str
    row: int | None = None
    column: str | None = None


@dataclass
class Report:
    source: str
    row_count: int
    issues: list[Issue]

    @property
    def error_count(self) -> int:
        return sum(issue.severity == "error" for issue in self.issues)

    @property
    def warning_count(self) -> int:
        return sum(issue.severity == "warning" for issue in self.issues)

    @property
    def passed(self) -> bool:
        return self.error_count == 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "source": self.source,
            "row_count": self.row_count,
            "passed": self.passed,
            "error_count": self.error_count,
            "warning_count": self.warning_count,
            "issues": [asdict(issue) for issue in self.issues],
        }


def load_schema(path: Path | None) -> dict[str, Any]:
    if path is None:
        return {}
    if path.stat().st_size > 1024 * 1024:
        raise ValueError("Schema file exceeds the 1 MB limit.")
    with path.open("rb") as stream:
        schema = tomllib.load(stream)
    if not isinstance(schema, dict):
        raise ValueError("Schema must be a TOML table.")
    dataset = schema.get("dataset", {})
    columns = schema.get("columns", {})
    if not isinstance(dataset, dict) or not isinstance(columns, dict):
        raise ValueError("[dataset] and [columns] must be TOML tables.")
    allowed_dataset_keys = {"required_columns", "allow_extra_columns", "unique_by", "min_rows", "max_rows"}
    unknown = set(dataset) - allowed_dataset_keys
    if unknown:
        raise ValueError(f"Unknown dataset schema options: {', '.join(sorted(unknown))}")
    allowed_column_keys = {"type", "required", "allowed_values", "pattern", "min_length", "max_length"}
    for name, options in columns.items():
        if not isinstance(options, dict):
            raise ValueError(f"Column '{name}' must be a TOML table.")
        unknown = set(options) - allowed_column_keys
        if unknown:
            raise ValueError(f"Unknown options for column '{name}': {', '.join(sorted(unknown))}")
        kind = options.get("type", "string")
        if kind not in {"string", "integer", "number", "boolean", "email", "url", "date"}:
            raise ValueError(f"Unsupported type '{kind}' for column '{name}'.")
        if "pattern" in options:
            try:
                re.compile(options["pattern"])
            except (TypeError, re.error) as exc:
                raise ValueError(f"Invalid pattern for column '{name}': {exc}") from exc
    return schema


def read_rows(path: Path) -> tuple[list[str], list[dict[str, Any]], list[Issue]]:
    if not path.exists() or not path.is_file():
        raise ValueError(f"Input file does not exist: {path}")
    if path.stat().st_size > MAX_FILE_BYTES:
        raise ValueError("Input file exceeds the 25 MB safety limit.")
    suffix = path.suffix.casefold()
    if suffix == ".csv":
        with path.open("r", encoding="utf-8-sig", newline="") as stream:
            reader = csv.DictReader(stream)
            if reader.fieldnames is None:
                return [], [], [Issue("error", "missing_header", "CSV has no header row.")]
            headers = [str(name).strip() for name in reader.fieldnames]
            rows: list[dict[str, Any]] = []
            for row in reader:
                rows.append({str(key).strip(): value for key, value in row.items() if key is not None})
            return headers, rows, []
    if suffix == ".jsonl":
        headers: list[str] = []
        rows = []
        issues = []
        with path.open("r", encoding="utf-8-sig") as stream:
            for line_number, line in enumerate(stream, start=1):
                if not line.strip():
                    continue
                try:
                    value = json.loads(line)
                except json.JSONDecodeError as exc:
                    issues.append(Issue("error", "invalid_json", f"Invalid JSON on line {line_number}: {exc.msg}", line_number))
                    continue
                if not isinstance(value, dict):
                    issues.append(Issue("error", "invalid_record", "Each JSONL record must be an object.", line_number))
                    continue
                for key in value:
                    if key not in headers:
                        headers.append(str(key))
                rows.append(value)
        return headers, rows, issues
    raise ValueError("Input must be a .csv or .jsonl file.")


def _valid_type(value: str, kind: str) -> bool:
    if kind == "string":
        return True
    if kind == "integer":
        return bool(re.fullmatch(r"[+-]?\d+", value))
    if kind == "number":
        try:
            return math.isfinite(float(value))
        except ValueError:
            return False
    if kind == "boolean":
        return value.casefold() in {"true", "false", "0", "1", "yes", "no"}
    if kind == "email":
        return bool(EMAIL_RE.fullmatch(value))
    if kind == "url":
        parsed = urlparse(value)
        return parsed.scheme in {"http", "https"} and bool(parsed.netloc)
    if kind == "date":
        try:
            date.fromisoformat(value)
            return True
        except ValueError:
            try:
                datetime.fromisoformat(value.replace("Z", "+00:00"))
                return True
            except ValueError:
                return False
    return False


def validate(path: Path, schema: dict[str, Any] | None = None) -> Report:
    schema = schema or {}
    dataset = schema.get("dataset", {})
    columns = schema.get("columns", {})
    headers, rows, issues = read_rows(path)

    seen_headers: set[str] = set()
    for header in headers:
        if not header:
            issues.append(Issue("error", "empty_header", "Column names cannot be empty."))
        elif header in seen_headers:
            issues.append(Issue("error", "duplicate_header", f"Column '{header}' appears more than once.", column=header))
        seen_headers.add(header)

    required_columns = dataset.get("required_columns", [])
    if not isinstance(required_columns, list) or any(not isinstance(name, str) for name in required_columns):
        raise ValueError("dataset.required_columns must be an array of strings.")
    for name in required_columns:
        if name not in headers:
            issues.append(Issue("error", "missing_column", f"Required column '{name}' is missing.", column=name))

    if dataset.get("allow_extra_columns", True) is False:
        expected = set(columns) | set(required_columns)
        for name in headers:
            if name not in expected:
                issues.append(Issue("warning", "unexpected_column", f"Unexpected column '{name}'.", column=name))

    minimum = dataset.get("min_rows")
    maximum = dataset.get("max_rows")
    if minimum is not None and len(rows) < int(minimum):
        issues.append(Issue("error", "too_few_rows", f"Expected at least {minimum} rows; found {len(rows)}."))
    if maximum is not None and len(rows) > int(maximum):
        issues.append(Issue("error", "too_many_rows", f"Expected at most {maximum} rows; found {len(rows)}."))

    for column, options in columns.items():
        if column not in headers:
            continue
        for row_number, row in enumerate(rows, start=2):
            raw = row.get(column)
            value = "" if raw is None else str(raw).strip()
            if not value:
                if options.get("required", False):
                    issues.append(Issue("error", "missing_value", "Required value is empty.", row_number, column))
                continue
            kind = options.get("type", "string")
            if not _valid_type(value, kind):
                issues.append(Issue("error", "invalid_type", f"Expected {kind}; found '{value[:80]}'.", row_number, column))
            allowed_values = options.get("allowed_values")
            if allowed_values is not None and value not in allowed_values:
                issues.append(Issue("error", "invalid_value", f"Value must be one of: {', '.join(map(str, allowed_values))}.", row_number, column))
            if "pattern" in options and re.search(str(options["pattern"]), value) is None:
                issues.append(Issue("error", "pattern_mismatch", "Value does not match the required pattern.", row_number, column))
            if "min_length" in options and len(value) < int(options["min_length"]):
                issues.append(Issue("error", "too_short", f"Value must be at least {options['min_length']} characters.", row_number, column))
            if "max_length" in options and len(value) > int(options["max_length"]):
                issues.append(Issue("error", "too_long", f"Value must be at most {options['max_length']} characters.", row_number, column))

    unique_by = dataset.get("unique_by", [])
    if not isinstance(unique_by, list) or any(not isinstance(name, str) for name in unique_by):
        raise ValueError("dataset.unique_by must be an array of strings.")
    missing_unique = [name for name in unique_by if name not in headers]
    for name in missing_unique:
        issues.append(Issue("error", "missing_unique_column", f"Unique key column '{name}' is missing.", column=name))
    if unique_by and not missing_unique:
        seen: set[tuple[str, ...]] = set()
        for row_number, row in enumerate(rows, start=2):
            key = tuple(str(row.get(name, "")).strip() for name in unique_by)
            if key in seen:
                issues.append(Issue("error", "duplicate_key", f"Duplicate key: {', '.join(key)}.", row_number, ", ".join(unique_by)))
            else:
                seen.add(key)

    return Report(source=path.name, row_count=len(rows), issues=issues)


def render_markdown(report: Report) -> str:
    status = "PASS" if report.passed else "FAIL"
    lines = [
        f"## RowGuard: {status} - `{report.source}`",
        "",
        f"Rows checked: **{report.row_count}**  ",
        f"Errors: **{report.error_count}** | Warnings: **{report.warning_count}**",
        "",
    ]
    if report.issues:
        lines.extend(["| Severity | Code | Row | Column | Details |", "|---|---|---:|---|---|"])
        for issue in report.issues:
            details = issue.message.replace("|", "\\|").replace("\n", " ")
            lines.append(f"| {issue.severity.upper()} | `{issue.code}` | {issue.row or '-'} | {issue.column or '-'} | {details} |")
    else:
        lines.append("No issues found.")
    return "\n".join(lines) + "\n"
