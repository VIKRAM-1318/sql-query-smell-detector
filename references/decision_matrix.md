# Decision Matrix — SQL Query Smell Heuristics

Opinionated senior heuristics for judging SQL patterns. Use these to add context to a finding, not to override the pipeline's severity.

## Destructive risk

| Pattern | Prefer | Avoid | Why |
| --- | --- | --- | --- |
| Deleting / updating rows | `DELETE FROM products WHERE is_test = 1;` inside a transaction, after a `SELECT` preview of the same `WHERE` | Bare `DELETE FROM products;` | A missing `WHERE` is a table wipe. The preview `SELECT` is the only cheap proof the condition selects the right rows |
| Bulk updates | `UPDATE ... WHERE <narrow condition>` with `LIMIT` where the dialect supports it, run in a transaction | `UPDATE` with no `WHERE` | Same failure as bare `DELETE`, but it corrupts data instead of removing it — worse, because it looks fine until someone reads the rows |

## Cartesian risk

| Pattern | Prefer | Avoid | Why |
| --- | --- | --- | --- |
| Joining two tables | `INNER JOIN ... ON <condition>` | `CROSS JOIN`, or a comma join with the condition forgotten | A cartesian product multiplies row counts: 1.2M orders × 250k customers is 300 billion rows before any filter |
| Intentional cartesian | Explicit `CROSS JOIN` with a comment saying why, plus `LIMIT` | A comma join that only *looks* intentional | If the intent is not written down, the next reader cannot tell a deliberate cross product from a missing `ON` clause |

## Index killers

| Pattern | Prefer | Avoid | Why |
| --- | --- | --- | --- |
| Filtering by date part | `WHERE order_date >= '2026-01-01' AND order_date < '2027-01-01'` | `WHERE YEAR(order_date) = 2026` | A function on the column forces a full scan — the index on `order_date` cannot be used when the column is wrapped |
| OR across columns | `... WHERE email = ? UNION ... WHERE phone = ?` | `WHERE email = ? OR phone = ?` | The planner usually cannot use either single-column index for an `OR` across columns, so it scans |
| Case-insensitive match | A case-insensitive collation or a functional index on `LOWER(email)` | `WHERE LOWER(email) = '...'` on a plain index | Same rule: the bare column must stand alone for the index to apply |

## Wasteful reads

| Pattern | Prefer | Avoid | Why |
| --- | --- | --- | --- |
| Column list | List only the columns used | `SELECT *` | `SELECT *` pulls unneeded (sometimes large) columns, blocks covering-index use, and silently changes the result shape when the schema changes |
| Result size | `LIMIT` with `ORDER BY`, or keyset pagination for exports | An open-ended `SELECT` over a large table | An unbounded result set is a memory and network spike waiting for a busy hour |

## Dedup band-aids

| Pattern | Prefer | Avoid | Why |
| --- | --- | --- | --- |
| Duplicate rows | Fix the join that fans out, or aggregate with `GROUP BY` | `SELECT DISTINCT` to hide the duplicates | `DISTINCT` sorts and dedups at query time and hides the real problem — usually a join producing more rows than the author expected |

## Trade-off rules

1. **Safety before speed.** Fix destructive statements first in a review; a fast query that wipes a table is worse than a slow query that doesn't. The pipeline ranks by severity, not by this rule — apply this rule when you prioritise fixes with the user.
2. **Confirm with EXPLAIN before rewriting.** A flagged pattern is a candidate, not a verdict. Run `EXPLAIN` / `EXPLAIN ANALYZE` on the real database, then rewrite.
3. **Fix the query, not the symptom.** If the same `SELECT *` or comma join appears in five queries, the fix belongs in a shared view or a code-review checklist, not in five one-off patches.
4. **Never trust a row count you did not verify.** Large-scan severity depends on the input file's `row_count`. If that number is unverified, tag the finding `[ASSUMPTION]`.
