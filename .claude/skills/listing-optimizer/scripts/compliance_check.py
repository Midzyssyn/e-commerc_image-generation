#!/usr/bin/env python3
"""CLI wrapper for listing compliance checks (logic in src.listing.compliance)."""

from __future__ import annotations

import argparse
import json
import sys

from src.listing.compliance import format_report, run_compliance


def main() -> int:
    parser = argparse.ArgumentParser(description="Listing compliance checker")
    parser.add_argument("--file", type=str, help="JSON file with listing draft")
    parser.add_argument("--stdin", action="store_true", help="Read JSON from stdin")
    parser.add_argument(
        "--llm",
        action="store_true",
        help="Run LLM semantic review after rules (uses env API or project LLM if run from repo root)",
    )
    args = parser.parse_args()

    if args.file:
        with open(args.file, encoding="utf-8") as f:
            payload = json.load(f)
    elif args.stdin:
        payload = json.load(sys.stdin)
    else:
        parser.error("Provide --file or --stdin")
        return 2

    result = run_compliance(payload, use_llm=args.llm)
    report = format_report(result)
    print(report)

    summary = {
        "passed": result.passed(),
        "error_count": len(result.errors),
        "warning_count": len(result.warnings),
        "llm_review": result.llm_review,
    }
    print(json.dumps(summary, ensure_ascii=False), file=sys.stderr)

    return 0 if result.passed() else 1


if __name__ == "__main__":
    sys.exit(main())
