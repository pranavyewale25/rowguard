# RowGuard

RowGuard checks CSV and JSONL data before it reaches a report, dashboard, or import job. It catches missing fields, invalid values, duplicate keys, schema drift, and malformed JSONL records. It runs locally, uses only the Python standard library, and can add a Markdown summary to a GitHub Actions run.

**Owner and maintainer:** Pranav Rakesh Yewale. Initial implementation created with AI-assisted coding.

**GitHub:** [@pranavyewale25](https://github.com/pranavyewale25) · [Portfolio repository](https://github.com/pranavyewale25/portfolio).

## Quick start

Requires Python 3.11 or newer.

```sh
python -m pip install -e .
rowguard examples/orders.csv --schema examples/orders.schema.toml
```

For a single-use check without installation:

```sh
python -m rowguard.cli examples/orders.csv --schema examples/orders.schema.toml
```

RowGuard exits with `0` when there are no errors, `1` when data checks fail, and `2` for invalid inputs or schemas. It never edits the input data.

## Schema example

```toml
[dataset]
required_columns = ["order_id", "customer_email", "status"]
allow_extra_columns = false
unique_by = ["order_id"]

[columns.customer_email]
type = "email"
required = true

[columns.status]
type = "string"
allowed_values = ["paid", "pending", "refunded"]
```

Supported column types are `string`, `integer`, `number`, `boolean`, `email`, `url`, and ISO `date`. Columns can also use `pattern`, `min_length`, and `max_length`. Dataset settings support `required_columns`, `allow_extra_columns`, `unique_by`, `min_rows`, and `max_rows`.

## GitHub Actions

Use the published action from your workflow:

```yaml
- name: Check orders data
  uses: pranavyewale25/rowguard@main
  with:
    file: data/orders.csv
    schema: data/orders.schema.toml
```

The action writes its Markdown report to the workflow summary. It fails the workflow when errors are found.

For a local action before release, copy the repository root `action.yml` and package files into the action directory, or run the CLI directly in your workflow.

## Output formats

```sh
rowguard data/orders.csv --schema data/orders.schema.toml --format json
rowguard data/orders.csv --schema data/orders.schema.toml --format markdown
rowguard data/orders.csv --warnings-as-errors
```

RowGuard supports `.csv` and `.jsonl` files up to 25 MB. JSONL is checked for malformed records and objects. Schema-based checks apply to both formats.

## Development

```sh
python -m unittest discover -s tests -v
```

## License

MIT. Copyright (c) 2026 Pranav Rakesh Yewale. See [LICENSE](LICENSE).
