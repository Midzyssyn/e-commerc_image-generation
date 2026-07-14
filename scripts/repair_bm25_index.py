"""Repair BM25 sparse index by removing orphan postings.

Orphan postings reference chunk IDs that no longer exist in ChromaDB
(e.g. after document delete before BM25 sync was fixed).

Usage:
    python scripts/repair_bm25_index.py --collection default
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

_SCRIPT_DIR = Path(__file__).resolve().parent
_REPO_ROOT = _SCRIPT_DIR.parent
sys.path.insert(0, str(_REPO_ROOT))

from src.core.settings import load_settings
from src.observability.dashboard.services.data_service import DataService


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Prune orphan BM25 postings missing from ChromaDB.",
    )
    parser.add_argument(
        "--collection",
        "-c",
        default="default",
        help="Collection to repair (default: default)",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    load_settings()
    svc = DataService()
    result = svc.repair_bm25_index(args.collection)
    removed = result.get("orphan_postings_removed", 0)
    print(
        f"Repaired BM25 index for collection '{result.get('collection')}': "
        f"removed {removed} orphan posting(s)."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
