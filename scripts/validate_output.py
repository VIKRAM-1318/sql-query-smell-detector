#!/usr/bin/env python3
"""Validate the output of scripts/main_pipeline.py (stdlib only).

Checks:
  1. JSON file exists and parses, with the required top-level schema.
  2. Every finding has query, severity, category, rule, pattern,
     evidence, and fix (all non-empty); severity is High/Medium/Low.
  3. Findings are ranked: High before Medium before Low, then by
     query name, then by rule.
  4. Findings are non-empty and counts are internally consistent
     (total == len(findings); by_severity sums to total;
     queries_with_findings matches the distinct queries).
  5. The Markdown report exists, contains the findings table, and
     mentions every finding's query and rule.

Usage:
    python3 scripts/validate_output.py --markdown /tmp/sql-out.md --json /tmp/sql-out.json
Exit 0 on success (prints PASS lines); exit 1 on any failure.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

__version__ = "1.1.0"

REQUIRED_FIELDS = ("query", "severity", "category", "rule", "pattern", "evidence", "fix")
SEVERITY_RANK = {"High": 0, "Medium": 1, "Low": 2}


def fail(errors: list[str], msg: str) -> None:
    errors.append(msg)
    print(f"FAIL: {msg}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Validate SQL smell audit pipeline output.")
    parser.add_argument("--markdown", required=True, help="Markdown report from main_pipeline.py")
    parser.add_argument("--json", required=True, help="JSON report from main_pipeline.py")
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    args = parser.parse_args(argv)

    errors: list[str] = []
    md_path, json_path = Path(args.markdown), Path(args.json)

    if not json_path.exists():
        fail(errors, f"JSON output not found: {json_path}")
        print(f"Validation failed: {len(errors)} error(s)")
        return 1
    if not md_path.exists():
        fail(errors, f"Markdown output not found: {md_path}")

    try:
        payload = json.loads(json_path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError) as exc:
        fail(errors, f"JSON output is not valid JSON: {exc}")
        print(f"Validation failed: {len(errors)} error(s)")
        return 1

    if not isinstance(payload, dict):
        fail(errors, "JSON output is not an object")
        print(f"Validation failed: {len(errors)} error(s)")
        return 1

    for key in ("queries_audited", "queries_with_findings", "total_findings",
                "by_severity", "findings"):
        if key not in payload:
            fail(errors, f"JSON missing top-level key: {key}")

    findings = payload.get("findings", [])
    if not isinstance(findings, list):
        fail(errors, "findings is not a list")
        findings = []

    if not findings:
        fail(errors, "findings list is empty — expected at least one finding")

    if payload.get("total_findings") != len(findings):
        fail(errors, f"total_findings ({payload.get('total_findings')}) != len(findings) ({len(findings)})")

    by_sev = payload.get("by_severity", {})
    if not isinstance(by_sev, dict):
        fail(errors, "by_severity is not an object")
    elif not all(isinstance(v, int) for v in by_sev.values()):
        fail(errors, "by_severity contains non-integer counts")
    elif sum(by_sev.values()) != len(findings):
        fail(errors, "by_severity does not sum to total findings")

    distinct = {f.get("query") for f in findings if isinstance(f, dict)}
    if payload.get("queries_with_findings") != len(distinct):
        fail(errors, "queries_with_findings does not match distinct queries in findings")

    for i, f in enumerate(findings, 1):
        if not isinstance(f, dict):
            fail(errors, f"finding {i} is not an object")
            continue
        for field in REQUIRED_FIELDS:
            if not str(f.get(field) or "").strip():
                fail(errors, f"finding {i} ({f.get('query', '?')}): empty field {field}")
        if f.get("severity") not in SEVERITY_RANK:
            fail(errors, f"finding {i}: invalid severity {f.get('severity')!r}")

    keys = [(SEVERITY_RANK.get(f.get("severity"), 99), f.get("query", ""), f.get("rule", ""))
            for f in findings if isinstance(f, dict)]
    if keys != sorted(keys):
        fail(errors, "findings are not in ranked order (severity, then query, then rule)")

    if md_path.exists():
        md = md_path.read_text(encoding="utf-8")
        if "| Rank | Severity | Query |" not in md:
            fail(errors, "Markdown report is missing the ranked findings table header")
        for f in findings:
            if isinstance(f, dict):
                query = str(f.get("query") or "")
                rule = str(f.get("rule") or "")
                if query and query not in md:
                    fail(errors, f"Markdown report does not mention query {query!r}")
                if rule and rule not in md:
                    fail(errors, f"Markdown report does not mention rule {rule!r}")

    if errors:
        print(f"Validation failed: {len(errors)} error(s)")
        return 1

    print(f"PASS: schema OK ({len(findings)} findings, all required fields present)")
    print("PASS: findings are in ranked order (High, then Medium, then Low)")
    print("PASS: findings are non-empty and counts are internally consistent")
    print("PASS: Markdown report contains the findings table and every query/rule")
    print("Validation passed: 0 errors")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
