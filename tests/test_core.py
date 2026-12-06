from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from rowguard.core import load_schema, render_markdown, validate


SCHEMA = """
[dataset]
required_columns = ["id", "email", "status"]
allow_extra_columns = false
unique_by = ["id"]

[columns.id]
type = "integer"
required = true

[columns.email]
type = "email"
required = true

[columns.status]
type = "string"
allowed_values = ["active", "paused"]
"""


class RowGuardTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.schema_path = self.root / "schema.toml"
        self.schema_path.write_text(SCHEMA, encoding="utf-8")
        self.schema = load_schema(self.schema_path)

    def tearDown(self) -> None:
        self.temp.cleanup()

    def test_valid_csv_passes(self) -> None:
        data = self.root / "valid.csv"
        data.write_text("id,email,status\n1,a@example.com,active\n2,b@example.org,paused\n", encoding="utf-8")
        report = validate(data, self.schema)
        self.assertTrue(report.passed)
        self.assertEqual(report.row_count, 2)

    def test_schema_reports_duplicate_and_invalid_values(self) -> None:
        data = self.root / "bad.csv"
        data.write_text("id,email,status,extra\n1,nope,unknown,x\n1,b@example.com,active,y\n", encoding="utf-8")
        report = validate(data, self.schema)
        codes = {issue.code for issue in report.issues}
        self.assertFalse(report.passed)
        self.assertTrue({"unexpected_column", "invalid_type", "invalid_value", "duplicate_key"}.issubset(codes))

    def test_missing_required_columns_are_reported(self) -> None:
        data = self.root / "missing.csv"
        data.write_text("id\n1\n", encoding="utf-8")
        report = validate(data, self.schema)
        self.assertIn("missing_column", {issue.code for issue in report.issues})

    def test_jsonl_reports_malformed_lines(self) -> None:
        data = self.root / "events.jsonl"
        data.write_text('{"id":1}\nnot json\n', encoding="utf-8")
        report = validate(data, {})
        self.assertEqual(report.row_count, 1)
        self.assertIn("invalid_json", {issue.code for issue in report.issues})

    def test_markdown_summary_is_readable(self) -> None:
        data = self.root / "valid.csv"
        data.write_text("id,email,status\n1,a@example.com,active\n", encoding="utf-8")
        markdown = render_markdown(validate(data, self.schema))
        self.assertIn("RowGuard: PASS", markdown)
        self.assertIn("Rows checked: **1**", markdown)

    def test_jsonl_records_must_be_objects(self) -> None:
        data = self.root / "events.jsonl"
        data.write_text(json.dumps([1, 2]) + "\n", encoding="utf-8")
        report = validate(data, {})
        self.assertIn("invalid_record", {issue.code for issue in report.issues})


if __name__ == "__main__":
    unittest.main()
