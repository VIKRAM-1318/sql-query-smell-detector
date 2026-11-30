# Failure Modes — Common Traps & Recovery

## 1. The `DELETE` that ran in production
- **Trap:** A cleanup script with a bare `DELETE FROM products;` — written for a test table, copied into a migration, run against production. There is no undo without a backup.
- **Recovery:** Restore from backup, then add the missing `WHERE`, wrap the statement in a transaction, and preview with `SELECT ... WHERE <condition>` before running it. Add the `NO_WHERE_DESTRUCTIVE` check to code review so it cannot recur.

## 2. "It was fast in dev, slow in production"
- **Trap:** Dev tests against a small sample; production hits the full table. A `YEAR(order_date)` filter or an `OR` across columns that felt fine locally scans 1.2M rows in production.
- **Recovery:** Audit with real row counts in the input file, confirm with `EXPLAIN ANALYZE`, and rewrite the filter so the indexed column stands alone.

## 3. A report returns far more rows than expected
- **Trap:** A comma join whose `WHERE` condition was dropped in an edit, or a `CROSS JOIN` nobody noticed, silently multiplies the result. The report looks plausible — just much bigger.
- **Recovery:** Check for `CROSS_JOIN` and `IMPLICIT_COMMA_JOIN` findings. Rewrite with explicit `INNER JOIN ... ON`, and add a row-count sanity check to the report job.

## 4. Duplicates appear after a join change
- **Trap:** A join starts fanning out after a new relationship is added, and someone "fixes" it with `SELECT DISTINCT` instead of fixing the join.
- **Recovery:** Treat `SELECT_DISTINCT_BANDAID` as a symptom. Find which join duplicates rows, fix the join or aggregate with `GROUP BY`, and only then remove the `DISTINCT`.

## 5. The audit flags a query that is actually fine
- **Trap:** A `SELECT *` in a migration that genuinely needs every column, or an `OR` across columns that the planner handles well with a bitmap index scan, can be flagged by a regex that cannot see the query plan.
- **Recovery:** Treat every finding as a candidate. Read the SQL, check the decision matrix, and if the pattern is genuinely safe, note it as a reviewed false positive — do not silently delete the finding from the report.

## 6. Row counts in the input are stale
- **Trap:** The input file's `row_count` came from an old schema snapshot, so large-scan severity is wrong.
- **Recovery:** Refresh the row counts before auditing. If a count cannot be verified, tag large-scan findings `[ASSUMPTION]`.

## 7. Auditing the wrong file
- **Trap:** Auditing a `.sql` file from a different service, or a query dump that predates the latest fixes — the report then "finds" issues that are already fixed.
- **Recovery:** Confirm the file's source and date before running Stage 1. Record the source in the report header.
