# SQL Query Smell Audit — Findings

> Source queries: [fill in — file name and date]
> Audited by: sql-query-smell-detector v1.0.0
> Date: [YYYY-MM-DD]

## Summary

- Queries audited: [N]
- Queries with findings: [N]
- Total findings: [N]
- High: [N] | Medium: [N] | Low: [N]

## Ranked findings

| Rank | Severity | Query | Category | Rule | Pattern |
| --- | --- | --- | --- | --- | --- |
| 1 | [High/Medium/Low] | [Query name] | [Destructive risk / Cartesian risk / Index killer / Wasteful read / Unbounded scan / Hidden join / Dedup band-aid] | [RULE_NAME] | [Pattern in one line] |

## Fixes

### 1. [Query name] — [RULE_NAME] ([Severity])

- **Pattern:** [What the pattern is]
- **Evidence:** `[SQL text]`
- **Fix:** [Concrete fix]

## Clean queries

[List queries with no findings, or "None — every query had a finding."]

## Notes & limits

- Static text audit only; no SQL was executed and no database connection was used.
- Findings are candidates — confirm slow patterns with `EXPLAIN` / `EXPLAIN ANALYZE` before rewriting a production query.
- [ASSUMPTION] [Any unverified input, e.g. row counts not confirmed against the live database.]
