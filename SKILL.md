---
name: sql-query-smell-detector
description: Statically audit SQL queries for smells — SELECT *, UPDATE/DELETE without WHERE, CROSS JOIN, functions on columns in WHERE, unbounded scans, implicit joins, OR across columns, DISTINCT band-aids — and output a severity-ranked findings report with a concrete fix for each finding. Never executes SQL.
when_to_use:
  triggers:
    - User supplies SQL queries (a JSON file, a .sql file, or pasted query text) and asks for an audit, review, or cleanup
    - User reports slow queries, a query that deleted too many rows, or a report that returns duplicates or the wrong row count
    - User wants a prioritised list of SQL fixes before a release, a migration, or a code review
  do_not_trigger:
    - User asks to run queries against a live database, connect to a database, or migrate data (this skill is a static text audit only — it never executes SQL)
    - User asks to write a whole new application or design a database schema from scratch
    - User asks for general SQL tutoring with no queries supplied
allowed-tools:
  - read files (the supplied query JSON / .sql file)
  - write files (the findings report, in the working directory only)
  - run Python 3 scripts in this skill folder (scripts/main_pipeline.py, scripts/validate_output.py)
version: 1.0.0
---

# SQL Query Smell Detector

Audit SQL queries for the smells that make databases slow or dangerous — and hand back a ranked findings table where every finding has a fix.

## Rules

- **Script-first.** Do not audit by hand-waving. Run `scripts/main_pipeline.py`, then `scripts/validate_output.py`. The scripts are the audit; your job is to run them, read the ranked output, and present it.
- **Never execute SQL.** This skill reads SQL *text*. It does not connect to a database, does not run queries, and does not need any credentials. A `DELETE` or `UPDATE` in the input is analysed as text and flagged — it is never run. If the user asks you to run a query, refuse that part and offer the static audit instead.
- **[ASSUMPTION] discipline.** Tag anything you could not verify as `[ASSUMPTION]`. Never invent metrics, URLs, file paths, row counts, or customer results. If the input is missing a row count, the large-scan check is skipped for that query — say so and do not guess the table size.
- **Security.** No hardcoded secrets. No external exfiltration — no query text leaves the machine. No `eval`/`exec` on untrusted input; SQL text is treated as data, matched with regexes only. Never run shell commands constructed from query text.

## Workflow

### Stage 1 — Collect the input
1. Ask for (or locate) the queries: a JSON file with `queries` (each with `name`, `sql`, plus `table`, `row_count`, and `context` where known), or a plain `.sql` file with one statement per query.
2. If no file exists, use `sample_data/sample_input.json` as the demo input and say so explicitly.
3. **Gate — Pass:** file exists, parses, and contains at least one non-empty SQL statement. **Fail:** report exactly what is missing and stop; do not invent queries.

### Stage 2 — Run the audit pipeline
1. Run:
   ```bash
   python3 scripts/main_pipeline.py --input <input.json> --output <report.md> --json <report.json>
   ```
2. Record the stdout counts: queries audited, queries with findings, total findings, and the High / Medium / Low split.
3. **Gate — Pass:** exit code 0 and the Markdown + JSON outputs exist. **Fail:** report the error verbatim and stop; do not hand-write a findings table.

### Stage 3 — Validate the output
1. Run:
   ```bash
   python3 scripts/validate_output.py --markdown <report.md> --json <report.json>
   ```
2. **Gate — Pass:** `Validation passed: 0 errors`. **Fail:** report the validator's failures, fix the input or the script invocation, and re-run Stages 2–3. Never present unvalidated output as final.

### Stage 4 — Present the ranked findings
1. Present the ranked table (High first, then Medium, then Low) with, per finding: query, category, rule, pattern, and fix.
2. Name the clean queries separately — a query with no finding is a result, not an omission.
3. For each High finding, add one sentence of context from `references/decision_matrix.md` (why this pattern is dangerous or expensive, and what the safe shape is).
4. **Gate — Pass:** every finding in the JSON appears in the presented table, and no finding has been added, reworded into a different severity, or dropped. **Fail:** re-check against the JSON and correct before delivering.

### Stage 5 — Hand over the report
1. Deliver the Markdown report (and JSON if requested) using `templates/output_template.md` as the scaffold for any extra commentary.
2. State the limits plainly: static text checks only; a finding is a *candidate* — confirm slow patterns with `EXPLAIN` / `EXPLAIN ANALYZE` before rewriting a production query.
3. If a trap in `references/failure_modes.md` matches the user's situation, flag it with its recovery step.

## What the checks catch

| Rule | Category | Severity |
| --- | --- | --- |
| `NO_WHERE_DESTRUCTIVE` — UPDATE / DELETE with no WHERE | Destructive risk | High |
| `CROSS_JOIN` — CROSS JOIN (cartesian product) | Cartesian risk | High |
| `SELECT_STAR` — SELECT * | Wasteful read | Medium |
| `FUNCTION_ON_INDEXED_COLUMN` — function on a column in WHERE | Index killer | Medium |
| `NO_LIMIT_LARGE_SCAN` — no LIMIT on a scan of a ≥ 100,000-row table | Unbounded scan | Medium |
| `IMPLICIT_COMMA_JOIN` — comma-separated tables in FROM | Hidden join | Medium |
| `OR_ACROSS_COLUMNS` — OR across different columns in WHERE | Index killer | Medium |
| `SELECT_DISTINCT_BANDAID` — SELECT DISTINCT as a dedup fix | Dedup band-aid | Low |

## Limits

- Regex-based static checks: they catch common shapes, not every slow query. They cannot see query plans, index definitions, or table statistics.
- Row counts come from the input file; if the input row count is wrong, the large-scan severity is wrong — tag it `[ASSUMPTION]` when the source is unverified.
- Dialect-agnostic by design (works on standard SQL shapes); dialect-specific functions outside the checked list are not flagged.
- No live database connection, no SQL execution, no credentials.
