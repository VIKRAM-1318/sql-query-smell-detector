# SQL Query Smell Detector

**Free skill** · by Vikram R · [Agensi creator profile](https://www.agensi.io/creators/agensi-io-creators-vikram-r) · [LinkedIn](https://www.linkedin.com/in/vikram1318) · [GitHub](https://github.com/VIKRAM-1318)

Audit SQL queries for the smells that make databases slow or dangerous — `SELECT *`, a `DELETE` with no `WHERE`, a `CROSS JOIN`, a function on a column in `WHERE` — and get a ranked findings table with a concrete fix for every finding. It never executes SQL.

**A `DELETE FROM products;` with no `WHERE` deletes every product.** That one line is the #1 symptom this audit catches — and it is the kind of line that passes code review because it looks like a cleanup script.

## The 30-second check

Read every `UPDATE` and `DELETE` in your codebase and ask: does it have a `WHERE`? If one doesn't, you have a table-wipe waiting for a bad day. This skill automates that instinct across every query you hand it.

## The problem

SQL queries grow one copy-paste at a time, and four failure modes keep showing up:

1. **Destructive statements** — an `UPDATE` or `DELETE` with no `WHERE` touches every row in the table. The most expensive single line in most codebases.
2. **Cartesian products** — a `CROSS JOIN`, or a comma join whose condition was forgotten, pairs every row with every row. On a 1.2M-row orders table joined to 250k customers, that is 300 billion rows.
3. **Index killers** — `YEAR(order_date) = 2026` or `email = ? OR phone = ?` stops the planner from using the index you already built, so it scans the whole table instead.
4. **Wasteful reads** — `SELECT *` with no `LIMIT` on a large table fetches every column of every row, including columns nobody asked for.

Each one is cheap to fix once found and expensive to debug in production. This skill finds them before production does.

## How it works

Script-first, stdlib-only, no database connection:

1. You supply a JSON file of queries (`name`, `sql`, plus `table`, `row_count`, `context` where known) — or a plain `.sql` file, one statement per query.
2. `scripts/main_pipeline.py` runs deterministic regex-based static checks and emits a ranked findings report as Markdown and JSON (High first, then Medium, then Low).
3. `scripts/validate_output.py` checks the output: schema, ranked order, non-empty findings, internally consistent counts.
4. You get the table, a fix per finding, and the clean queries listed separately.

No query text leaves your machine. No credentials. **No SQL is ever executed** — destructive statements are flagged as text, never run.

## File tree

```text
sql-query-smell-detector/
├── SKILL.md                        # Skill definition (frontmatter + gated workflow)
├── README.md                       # This file
├── CHANGELOG.md
├── LICENSE                         # MIT
├── requirements.txt                # Stdlib only — no third-party deps
├── listing-sheet.md                # Marketplace listing copy
├── linkedin-post-draft.md          # LinkedIn draft for this skill
├── scripts/
│   ├── main_pipeline.py            # The audit (CLI, argparse)
│   └── validate_output.py          # Output validator (CLI, argparse)
├── references/
│   ├── decision_matrix.md          # Senior heuristics / trade-off rules
│   └── failure_modes.md            # Common traps & recovery
├── templates/
│   └── output_template.md          # Findings report scaffold
├── sample_data/
│   ├── sample_input.json           # Fictional sample queries
│   └── expected_output.md          # Verified dry-run output
├── github-showcase/
│   └── README.md                   # Public showcase README
└── sql-query-smell-detector.zip    # Clean package
```

## Quick start

```bash
python3 scripts/main_pipeline.py --input sample_data/sample_input.json --output /tmp/sql-out.md
python3 scripts/validate_output.py --markdown /tmp/sql-out.md --json /tmp/sql-out.json
```

## Before / after — the verified sample

**Before** — the smelly input (fictional US e-commerce queries, `sample_data/sample_input.json`):

```sql
DELETE FROM products;                                          -- no WHERE
SELECT * FROM orders CROSS JOIN customers;                     -- cartesian + SELECT *
SELECT * FROM orders;                                          -- no LIMIT, 1.2M rows
SELECT order_id, total_amount FROM orders
  WHERE YEAR(order_date) = 2026;                               -- function on indexed column
SELECT o.order_id, c.full_name FROM orders o, customers c
  WHERE o.customer_id = c.customer_id;                         -- implicit comma join
SELECT customer_id FROM customers
  WHERE email = 'jane.doe@example.com' OR phone = '555-0142'; -- OR across columns
SELECT DISTINCT product_name FROM products;                    -- DISTINCT band-aid
```

**After** — real dry run on those 8 fictional queries, 2026-11-30:

```text
Queries audited: 8
Queries with findings: 7
Total findings: 11
High: 2 | Medium: 8 | Low: 1
1. [High] Customer-order cross report — CROSS_JOIN (Cartesian risk)
2. [High] Purge test products — NO_WHERE_DESTRUCTIVE (Destructive risk)
3. [Medium] Customer-order cross report — NO_LIMIT_LARGE_SCAN (Unbounded scan)
4. [Medium] Customer-order cross report — SELECT_STAR (Wasteful read)
5. [Medium] Export all orders — NO_LIMIT_LARGE_SCAN (Unbounded scan)
6. [Medium] Export all orders — SELECT_STAR (Wasteful read)
7. [Medium] Find customer by email or phone — OR_ACROSS_COLUMNS (Index killer)
8. [Medium] Legacy region report — IMPLICIT_COMMA_JOIN (Hidden join)
9. [Medium] Orders placed in 2026 — FUNCTION_ON_INDEXED_COLUMN (Index killer)
10. [Medium] Orders placed in 2026 — NO_LIMIT_LARGE_SCAN (Unbounded scan)
11. [Low] Unique product names — SELECT_DISTINCT_BANDAID (Dedup band-aid)
```

Validator result: `Validation passed: 0 errors`. Clean query: Recent order for one customer. Full report: `sample_data/expected_output.md`.

## Limits

- Static text checks only — they catch common shapes, not every slow query. Confirm slow patterns with `EXPLAIN` / `EXPLAIN ANALYZE` before rewriting a production query.
- Row counts come from the input file; if the input row count is wrong, the large-scan severity is wrong.
- No live database connection, no SQL execution, no credentials required.
