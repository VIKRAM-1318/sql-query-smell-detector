# Expected Output — Verified Dry Run

Generated from the real run of `scripts/main_pipeline.py` on the fictional `sample_data/sample_input.json` (2026-11-30). Do not edit by hand — re-run the pipeline and replace this file.

```
$ python3 scripts/main_pipeline.py --input sample_data/sample_input.json --output /tmp/sql-out.md --json /tmp/sql-out.json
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

```
$ python3 scripts/validate_output.py --markdown /tmp/sql-out.md --json /tmp/sql-out.json
PASS: schema OK (11 findings, all required fields present)
PASS: findings are in ranked order (High, then Medium, then Low)
PASS: findings are non-empty and counts are internally consistent
PASS: Markdown report contains the findings table and every query/rule
Validation passed: 0 errors
```

---

# SQL Query Smell Audit — Findings

Fictional sample data — no real database or customer data. Static text audit only; no SQL was executed and no database connection was used.

- Queries audited: 8
- Queries with findings: 7
- Total findings: 11
- High: 2 | Medium: 8 | Low: 1

| Rank | Severity | Query | Category | Rule | Pattern |
| --- | --- | --- | --- | --- | --- |
| 1 | High | Customer-order cross report | Cartesian risk | CROSS_JOIN | CROSS JOIN produces a cartesian product — every row paired with every row |
| 2 | High | Purge test products | Destructive risk | NO_WHERE_DESTRUCTIVE | DELETE with no WHERE clause — affects every row in the table |
| 3 | Medium | Customer-order cross report | Unbounded scan | NO_LIMIT_LARGE_SCAN | No LIMIT on a SELECT over a 1,200,000-row table — unbounded result set |
| 4 | Medium | Customer-order cross report | Wasteful read | SELECT_STAR | SELECT * fetches every column, including unneeded large ones |
| 5 | Medium | Export all orders | Unbounded scan | NO_LIMIT_LARGE_SCAN | No LIMIT on a SELECT over a 1,200,000-row table — unbounded result set |
| 6 | Medium | Export all orders | Wasteful read | SELECT_STAR | SELECT * fetches every column, including unneeded large ones |
| 7 | Medium | Find customer by email or phone | Index killer | OR_ACROSS_COLUMNS | OR across different columns — the planner often cannot use either index |
| 8 | Medium | Legacy region report | Hidden join | IMPLICIT_COMMA_JOIN | Comma-separated tables in FROM — join intent is hidden in the WHERE clause |
| 9 | Medium | Orders placed in 2026 | Index killer | FUNCTION_ON_INDEXED_COLUMN | Function YEAR() on a column in WHERE prevents index use |
| 10 | Medium | Orders placed in 2026 | Unbounded scan | NO_LIMIT_LARGE_SCAN | No LIMIT on a SELECT over a 1,200,000-row table — unbounded result set |
| 11 | Low | Unique product names | Dedup band-aid | SELECT_DISTINCT_BANDAID | SELECT DISTINCT — usually papering over duplicate rows from a join |

## Fixes

### 1. Customer-order cross report — CROSS_JOIN (High)

- **Pattern:** CROSS JOIN produces a cartesian product — every row paired with every row
- **Evidence:** `SELECT * FROM orders CROSS JOIN customers;`
- **Fix:** Replace CROSS JOIN with an explicit INNER JOIN ... ON <join condition>, or add a WHERE clause that relates the two tables. If a cartesian product is genuinely intended, say so in a comment and cap it with LIMIT.

### 2. Purge test products — NO_WHERE_DESTRUCTIVE (High)

- **Pattern:** DELETE with no WHERE clause — affects every row in the table
- **Evidence:** `DELETE FROM products;`
- **Fix:** Add a WHERE clause that selects exactly the rows to delete, e.g. DELETE FROM <table> WHERE <condition>; and run it inside a transaction with a SELECT ... WHERE <condition> preview first. Never run a bare DELETE/UPDATE against a production table.

### 3. Customer-order cross report — NO_LIMIT_LARGE_SCAN (Medium)

- **Pattern:** No LIMIT on a SELECT over a 1,200,000-row table — unbounded result set
- **Evidence:** `SELECT * FROM orders CROSS JOIN customers;`
- **Fix:** Add LIMIT (with ORDER BY for determinism) or a WHERE clause that narrows the scan, e.g. ... ORDER BY order_date DESC LIMIT 100. For exports, page through the table in batches instead of one open-ended scan.

### 4. Customer-order cross report — SELECT_STAR (Medium)

- **Pattern:** SELECT * fetches every column, including unneeded large ones
- **Evidence:** `SELECT * FROM orders CROSS JOIN customers;`
- **Fix:** List only the columns the query actually uses, e.g. SELECT order_id, total_amount FROM orders ... — this cuts I/O, lets the planner use covering indexes, and stops schema changes from silently changing the result shape.

### 5. Export all orders — NO_LIMIT_LARGE_SCAN (Medium)

- **Pattern:** No LIMIT on a SELECT over a 1,200,000-row table — unbounded result set
- **Evidence:** `SELECT * FROM orders;`
- **Fix:** Add LIMIT (with ORDER BY for determinism) or a WHERE clause that narrows the scan, e.g. ... ORDER BY order_date DESC LIMIT 100. For exports, page through the table in batches instead of one open-ended scan.

### 6. Export all orders — SELECT_STAR (Medium)

- **Pattern:** SELECT * fetches every column, including unneeded large ones
- **Evidence:** `SELECT * FROM orders;`
- **Fix:** List only the columns the query actually uses, e.g. SELECT order_id, total_amount FROM orders ... — this cuts I/O, lets the planner use covering indexes, and stops schema changes from silently changing the result shape.

### 7. Find customer by email or phone — OR_ACROSS_COLUMNS (Medium)

- **Pattern:** OR across different columns — the planner often cannot use either index
- **Evidence:** `SELECT customer_id FROM customers WHERE email = 'jane.doe@example.com' OR phone = '555-0142';`
- **Fix:** Split into a UNION of two single-column lookups, e.g. SELECT ... WHERE email = ? UNION SELECT ... WHERE phone = ?, or add a composite index covering both columns if the OR is unavoidable.

### 8. Legacy region report — IMPLICIT_COMMA_JOIN (Medium)

- **Pattern:** Comma-separated tables in FROM — join intent is hidden in the WHERE clause
- **Evidence:** `SELECT o.order_id, c.full_name FROM orders o, customers c WHERE o.customer_id = c.customer_id;`
- **Fix:** Rewrite with explicit JOIN syntax, e.g. FROM orders o INNER JOIN customers c ON o.customer_id = c.customer_id. Explicit joins make accidental cartesian products visible in review.

### 9. Orders placed in 2026 — FUNCTION_ON_INDEXED_COLUMN (Medium)

- **Pattern:** Function YEAR() on a column in WHERE prevents index use
- **Evidence:** `SELECT order_id, total_amount FROM orders WHERE YEAR(order_date) = 2026;`
- **Fix:** Rewrite so the column stands alone, e.g. instead of WHERE YEAR(order_date) = 2026 use WHERE order_date >= '2026-01-01' AND order_date < '2027-01-01'. The bare column can then use its index.

### 10. Orders placed in 2026 — NO_LIMIT_LARGE_SCAN (Medium)

- **Pattern:** No LIMIT on a SELECT over a 1,200,000-row table — unbounded result set
- **Evidence:** `SELECT order_id, total_amount FROM orders WHERE YEAR(order_date) = 2026;`
- **Fix:** Add LIMIT (with ORDER BY for determinism) or a WHERE clause that narrows the scan, e.g. ... ORDER BY order_date DESC LIMIT 100. For exports, page through the table in batches instead of one open-ended scan.

### 11. Unique product names — SELECT_DISTINCT_BANDAID (Low)

- **Pattern:** SELECT DISTINCT — usually papering over duplicate rows from a join
- **Evidence:** `SELECT DISTINCT product_name FROM products;`
- **Fix:** Find why rows duplicate (often a join fanning out) and fix the join or aggregate with GROUP BY. Keep DISTINCT only when duplicates are genuinely expected and the set is small.

## Clean queries

Recent order for one customer
