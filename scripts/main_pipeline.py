#!/usr/bin/env python3
"""SQL Query Smell Detector — script-first pipeline (stdlib only).

Reads a JSON file of SQL queries (or a plain .sql file) and emits a
severity-ranked findings report as Markdown (--output) and JSON (--json,
default: <output stem>.json).

Rules are deterministic, regex-based static checks on query *text*.
This tool NEVER executes SQL: it does not connect to any database, does
not run queries, and needs no credentials. Destructive statements
(UPDATE / DELETE without WHERE, TRUNCATE TABLE) are flagged as findings
— they are analysed, never run.

Usage:
    python3 scripts/main_pipeline.py --input sample_data/sample_input.json \
        --output /tmp/sql-out.md
    python3 scripts/main_pipeline.py --input sample_data/sample_input.json \
        --output /tmp/sql-out.md --json /tmp/sql-out.json
    python3 scripts/main_pipeline.py --input queries.sql --output /tmp/sql-out.md
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

__version__ = "1.1.0"

SEVERITY_RANK = {"High": 0, "Medium": 1, "Low": 2}
LARGE_TABLE_ROWS = 100_000

SELECT_STAR_RE = re.compile(r"\bSELECT\s+\*(?!\w)", re.I)
SELECT_DISTINCT_RE = re.compile(r"\bSELECT\s+DISTINCT\b", re.I)
CROSS_JOIN_RE = re.compile(r"\bCROSS\s+JOIN\b", re.I)
DESTRUCTIVE_RE = re.compile(r"^\s*(UPDATE|DELETE)\b", re.I)
TRUNCATE_RE = re.compile(r"^\s*TRUNCATE\s+TABLE\b", re.I)
WHERE_RE = re.compile(r"\bWHERE\b", re.I)
LIMIT_RE = re.compile(r"\bLIMIT\s+\d+", re.I)
SELECT_RE = re.compile(r"^\s*SELECT\b", re.I)
WITH_RE = re.compile(r"^\s*WITH\b", re.I)
# Function wrapped around a column inside a WHERE clause, e.g. YEAR(order_date).
FUNCTION_ON_COLUMN_RE = re.compile(
    r"\b(YEAR|MONTH|DAY|LOWER|UPPER|DATE|CAST|CONVERT|SUBSTRING|LEFT|RIGHT|TRIM)"
    r"\s*\(\s*[a-zA-Z_][\w.]*",
    re.I,
)
OR_RE = re.compile(r"\bOR\b", re.I)
COLUMN_COMPARISON_RE = re.compile(r"([a-zA-Z_][\w.]*)\s*(=|<>|!=|<|>|LIKE)", re.I)


def _strip_comments(sql: str) -> str:
    """Remove -- line comments and /* */ block comments from SQL text.

    Quote-aware: comment markers inside string literals (e.g.
    ``WHERE note = 'a -- b'``) are preserved, and SQL's doubled-quote
    escape (``''``) does not end a string early.
    """
    out: list[str] = []
    i = 0
    n = len(sql)
    while i < n:
        ch = sql[i]
        if ch in ("'", '"'):
            quote = ch
            out.append(ch)
            i += 1
            while i < n:
                out.append(sql[i])
                if sql[i] == quote:
                    # Doubled quote inside a string is an escaped quote.
                    if i + 1 < n and sql[i + 1] == quote:
                        out.append(sql[i + 1])
                        i += 2
                        continue
                    i += 1
                    break
                i += 1
            continue
        if sql.startswith("--", i):
            end = sql.find("\n", i)
            i = n if end == -1 else end
            out.append(" ")
            continue
        if sql.startswith("/*", i):
            end = sql.find("*/", i + 2)
            i = n if end == -1 else end + 2
            out.append(" ")
            continue
        out.append(ch)
        i += 1
    return "".join(out)


def _split_statements(text: str) -> list[str]:
    """Split .sql text on ';' outside string literals.

    A semicolon inside a quoted string (e.g. ``'a;b'``) does not split,
    and SQL's doubled-quote escape (``''``) is honoured.
    """
    statements: list[str] = []
    buf: list[str] = []
    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
        if ch in ("'", '"'):
            quote = ch
            buf.append(ch)
            i += 1
            while i < n:
                buf.append(text[i])
                if text[i] == quote:
                    if i + 1 < n and text[i + 1] == quote:
                        buf.append(text[i + 1])
                        i += 2
                        continue
                    i += 1
                    break
                i += 1
            continue
        if ch == ";":
            stmt = "".join(buf).strip()
            if stmt:
                statements.append(stmt)
            buf = []
            i += 1
            continue
        buf.append(ch)
        i += 1
    tail = "".join(buf).strip()
    if tail:
        statements.append(tail)
    return statements


def _where_clause(sql: str) -> str:
    """Return the text of the WHERE clause (up to GROUP/ORDER/LIMIT/end)."""
    m = WHERE_RE.search(sql)
    if not m:
        return ""
    rest = sql[m.end():]
    end = re.search(r"\b(GROUP\s+BY|ORDER\s+BY|LIMIT|HAVING|UNION|EXCEPT|INTERSECT)\b",
                    rest, re.I)
    return rest[: end.start()] if end else rest


def _from_clause(sql: str) -> str:
    """Return the text of the FROM clause (up to WHERE/GROUP/ORDER/LIMIT/end)."""
    m = re.search(r"\bFROM\b", sql, re.I)
    if not m:
        return ""
    rest = sql[m.end():]
    end = re.search(r"\b(WHERE|GROUP\s+BY|ORDER\s+BY|LIMIT|HAVING|UNION|EXCEPT|INTERSECT)\b",
                    rest, re.I)
    return rest[: end.start()] if end else rest


def _top_level_commas(text: str) -> int:
    """Count commas at parenthesis depth 0 in a clause fragment."""
    depth = 0
    count = 0
    in_quote = False
    quote_char = ""
    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
        if in_quote:
            if ch == quote_char:
                # Doubled quote inside a string is an escaped quote.
                if i + 1 < n and text[i + 1] == quote_char:
                    i += 2
                    continue
                in_quote = False
            i += 1
            continue
        if ch in ("'", '"'):
            in_quote = True
            quote_char = ch
        elif ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
        elif ch == "," and depth == 0:
            count += 1
        i += 1
    return count


def audit_query(query: dict) -> list[dict]:
    """Return findings for one query. Empty list means no finding."""
    name = (query.get("name") or "").strip()
    raw_sql = (query.get("sql") or "").strip()
    sql = _strip_comments(raw_sql)
    try:
        row_count = int(query.get("row_count") or 0)
    except (TypeError, ValueError):
        row_count = 0
    row_count = max(0, row_count)
    findings: list[dict] = []

    def add(severity: str, category: str, rule: str, pattern: str, fix: str) -> None:
        findings.append({
            "query": name,
            "severity": severity,
            "category": category,
            "rule": rule,
            "pattern": pattern,
            "evidence": raw_sql,
            "fix": fix,
        })

    # High: destructive statement with no WHERE — would touch every row.
    destructive = DESTRUCTIVE_RE.search(sql)
    if destructive and not WHERE_RE.search(sql):
        verb = destructive.group(1).upper()
        add(
            "High", "Destructive risk", "NO_WHERE_DESTRUCTIVE",
            f"{verb} with no WHERE clause — affects every row in the table",
            f"Add a WHERE clause that selects exactly the rows to {verb.lower()}, "
            "e.g. DELETE FROM <table> WHERE <condition>; and run it inside a "
            "transaction with a SELECT ... WHERE <condition> preview first. "
            "Never run a bare DELETE/UPDATE against a production table.",
        )

    # High: TRUNCATE TABLE — empties the whole table; it cannot take a WHERE.
    if TRUNCATE_RE.search(sql):
        add(
            "High", "Destructive risk", "NO_WHERE_DESTRUCTIVE",
            "TRUNCATE TABLE empties the whole table — it cannot take a WHERE clause",
            "Use DELETE FROM <table> WHERE <condition> inside a transaction "
            "instead, after a SELECT ... WHERE <condition> preview, so only "
            "the intended rows are removed. Reserve TRUNCATE for a deliberate, "
            "reviewed full-table reset.",
        )

    # High: CROSS JOIN — cartesian product of two tables.
    if CROSS_JOIN_RE.search(sql):
        add(
            "High", "Cartesian risk", "CROSS_JOIN",
            "CROSS JOIN produces a cartesian product — every row paired with every row",
            "Replace CROSS JOIN with an explicit INNER JOIN ... ON <join condition>, "
            "or add a WHERE clause that relates the two tables. If a cartesian "
            "product is genuinely intended, say so in a comment and cap it with LIMIT.",
        )

    # Medium: SELECT * — pulls every column, including ones nobody needs.
    if SELECT_STAR_RE.search(sql):
        add(
            "Medium", "Wasteful read", "SELECT_STAR",
            "SELECT * fetches every column, including unneeded large ones",
            "List only the columns the query actually uses, e.g. "
            "SELECT order_id, total_amount FROM orders ... — this cuts I/O, "
            "lets the planner use covering indexes, and stops schema changes "
            "from silently changing the result shape.",
        )

    # Medium: function wrapped around a column in WHERE — kills index use.
    where = _where_clause(sql)
    fn = FUNCTION_ON_COLUMN_RE.search(where)
    if fn:
        add(
            "Medium", "Index killer", "FUNCTION_ON_INDEXED_COLUMN",
            f"Function {fn.group(1).upper()}() on a column in WHERE prevents index use",
            "Rewrite so the column stands alone, e.g. instead of "
            "WHERE YEAR(order_date) = 2026 use WHERE order_date >= '2026-01-01' "
            "AND order_date < '2027-01-01'. The bare column can then use its index.",
        )

    # Medium: no LIMIT on an unbounded scan of a large table. A point
    # lookup (WHERE with an equality comparison) is not flagged — it is
    # expected to return few rows. An open scan with no narrowing WHERE
    # is the smell. CTEs (WITH ... SELECT) count as SELECTs here.
    if ((SELECT_RE.search(sql) or WITH_RE.search(sql))
            and not LIMIT_RE.search(sql)
            and row_count >= LARGE_TABLE_ROWS
            and not COLUMN_COMPARISON_RE.search(where)):
        add(
            "Medium", "Unbounded scan", "NO_LIMIT_LARGE_SCAN",
            f"No LIMIT on a SELECT over a {row_count:,}-row table — unbounded result set",
            f"Add LIMIT (with ORDER BY for determinism) or a WHERE clause that "
            "narrows the scan, e.g. ... ORDER BY order_date DESC LIMIT 100. "
            "For exports, page through the table in batches instead of one open-ended scan.",
        )

    # Medium: implicit comma join — join intent hidden in WHERE.
    from_clause = _from_clause(sql)
    if _top_level_commas(from_clause) >= 1 and not re.search(r"\bJOIN\b", from_clause, re.I):
        add(
            "Medium", "Hidden join", "IMPLICIT_COMMA_JOIN",
            "Comma-separated tables in FROM — join intent is hidden in the WHERE clause",
            "Rewrite with explicit JOIN syntax, e.g. FROM orders o "
            "INNER JOIN customers c ON o.customer_id = c.customer_id. "
            "Explicit joins make accidental cartesian products visible in review.",
        )

    # Medium: OR across different columns — the planner often cannot use either index.
    if OR_RE.search(where):
        columns = COLUMN_COMPARISON_RE.findall(where)
        distinct_cols = {c[0].lower() for c in columns}
        if len(distinct_cols) >= 2:
            add(
                "Medium", "Index killer", "OR_ACROSS_COLUMNS",
                "OR across different columns — the planner often cannot use either index",
                "Split into a UNION of two single-column lookups, e.g. "
                "SELECT ... WHERE email = ? UNION SELECT ... WHERE phone = ?, "
                "or add a composite index covering both columns if the OR is unavoidable.",
            )

    # Low: SELECT DISTINCT used as a dedup band-aid.
    if SELECT_DISTINCT_RE.search(sql):
        add(
            "Low", "Dedup band-aid", "SELECT_DISTINCT_BANDAID",
            "SELECT DISTINCT — usually papering over duplicate rows from a join",
            "Find why rows duplicate (often a join fanning out) and fix the join "
            "or aggregate with GROUP BY. Keep DISTINCT only when duplicates are "
            "genuinely expected and the set is small.",
        )

    return findings


def load_queries(path: Path) -> list[dict]:
    """Load queries from a JSON file ({"queries": [...]} or a bare list),
    or from a plain .sql file (one statement per query, split on ';'
    outside string literals)."""
    text = path.read_text(encoding="utf-8")
    if path.suffix.lower() == ".json":
        data = json.loads(text)
        if isinstance(data, dict):
            if "queries" not in data:
                raise ValueError(
                    "JSON input object must contain a 'queries' list "
                    f"(got keys: {sorted(data)})")
            items = data["queries"]
        else:
            items = data
        if not isinstance(items, list):
            raise ValueError("JSON input must be a list of queries or an object with a 'queries' list")
        queries = []
        for i, item in enumerate(items, 1):
            if not isinstance(item, dict) or not (item.get("sql") or "").strip():
                raise ValueError(f"Query {i} is missing a non-empty 'sql' field")
            q = dict(item)
            q.setdefault("name", f"query_{i}")
            q.setdefault("row_count", 0)
            queries.append(q)
        return queries
    # Plain .sql: split on semicolons outside string literals.
    statements = _split_statements(text)
    return [
        {"name": f"query_{i}", "sql": stmt + ";", "row_count": 0, "table": "", "context": ""}
        for i, stmt in enumerate(statements, 1)
    ]


def _cell(value: str) -> str:
    """Escape one Markdown table cell: pipes and backticks would break the table."""
    return str(value).replace("|", "\\|").replace("`", "'").replace("\n", " ")


def render_markdown(queries: list[dict], findings: list[dict]) -> str:
    by_sev = {s: sum(1 for x in findings if x["severity"] == s)
              for s in ("High", "Medium", "Low")}
    affected = sorted({x["query"] for x in findings})
    lines = [
        "# SQL Query Smell Audit — Findings",
        "",
        "Fictional sample data — no real database or customer data. "
        "Static text audit only; no SQL was executed and no database "
        "connection was used.",
        "",
        f"- Queries audited: {len(queries)}",
        f"- Queries with findings: {len(affected)}",
        f"- Total findings: {len(findings)}",
        f"- High: {by_sev['High']} | Medium: {by_sev['Medium']} | Low: {by_sev['Low']}",
        "",
        "| Rank | Severity | Query | Category | Rule | Pattern |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for i, f in enumerate(findings, 1):
        lines.append(
            f"| {i} | {_cell(f['severity'])} | {_cell(f['query'])} | "
            f"{_cell(f['category'])} | {_cell(f['rule'])} | {_cell(f['pattern'])} |"
        )
    lines += ["", "## Fixes", ""]
    for i, f in enumerate(findings, 1):
        lines.append(f"### {i}. {f['query']} — {f['rule']} ({f['severity']})")
        lines.append("")
        lines.append(f"- **Pattern:** {f['pattern']}")
        lines.append(f"- **Evidence:** `{_cell(f['evidence'])}`")
        lines.append(f"- **Fix:** {f['fix']}")
        lines.append("")
    lines.append("## Clean queries")
    lines.append("")
    clean = [q["name"] for q in queries if q["name"] not in affected]
    lines.append(", ".join(clean) if clean else "None — every query had a finding.")
    lines.append("")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Audit SQL queries for smells: SELECT *, destructive statements without WHERE, cartesian joins, index killers, and unbounded scans.")
    parser.add_argument("--input", required=True, help="Input JSON file of queries (or a plain .sql file)")
    parser.add_argument("--output", required=True, help="Output Markdown report path")
    parser.add_argument("--json", default=None, help="Output JSON path (default: <output stem>.json)")
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    args = parser.parse_args(argv)

    in_path = Path(args.input)
    out_path = Path(args.output)
    json_path = Path(args.json) if args.json else out_path.with_suffix(".json")
    if not in_path.exists():
        print(f"error: input not found: {in_path}", file=sys.stderr)
        return 2

    try:
        queries = load_queries(in_path)
    except (ValueError, OSError) as exc:
        print(f"error: cannot load input {in_path}: {exc}", file=sys.stderr)
        return 2

    findings: list[dict] = []
    for q in queries:
        findings.extend(audit_query(q))
    findings.sort(key=lambda f: (SEVERITY_RANK[f["severity"]], f["query"], f["rule"]))

    out_path.parent.mkdir(parents=True, exist_ok=True)
    json_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(render_markdown(queries, findings), encoding="utf-8")
    payload = {
        "queries_audited": len(queries),
        "queries_with_findings": len({f["query"] for f in findings}),
        "total_findings": len(findings),
        "by_severity": {s: sum(1 for f in findings if f["severity"] == s)
                        for s in ("High", "Medium", "Low")},
        "findings": findings,
    }
    json_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    print(f"Queries audited: {len(queries)}")
    print(f"Queries with findings: {payload['queries_with_findings']}")
    print(f"Total findings: {len(findings)}")
    print(f"High: {payload['by_severity']['High']} | Medium: {payload['by_severity']['Medium']} | Low: {payload['by_severity']['Low']}")
    for i, f in enumerate(findings, 1):
        print(f"{i}. [{f['severity']}] {f['query']} — {f['rule']} ({f['category']})")
    print(f"Markdown: {out_path}")
    print(f"JSON: {json_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
