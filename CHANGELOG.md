# Changelog

## v1.0.0 — 2026-11-30

Initial release.

- SQL query smell audit for destructive statements, cartesian products, index killers, wasteful reads, and dedup band-aids, with a ranked findings table and a fix per finding.
- Script-first pipeline: `scripts/main_pipeline.py` (Markdown + JSON output, deterministic) and `scripts/validate_output.py` (schema, ranked order, count consistency).
- Eight deterministic checks: `NO_WHERE_DESTRUCTIVE`, `CROSS_JOIN`, `SELECT_STAR`, `FUNCTION_ON_INDEXED_COLUMN`, `NO_LIMIT_LARGE_SCAN`, `IMPLICIT_COMMA_JOIN`, `OR_ACROSS_COLUMNS`, `SELECT_DISTINCT_BANDAID`.
- Never executes SQL — static text audit only; destructive statements are flagged, never run.
- Fictional sample data (8 queries against fictional US e-commerce tables) with a verified dry run: 8 audited, 11 findings (2 High, 8 Medium, 1 Low), validator 0 errors.
- References (`decision_matrix.md`, `failure_modes.md`), output template, listing sheet, LinkedIn draft, and GitHub showcase README.
