"""Quick MySQL wiring check."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from sqlalchemy import text

from backend.app.domain.image_generation.style.custom_style_store import list_custom_styles
from backend.app.domain.image_generation.planning.planner_session_store import list_planner_sessions
from backend.app.domain.image_generation.layout.shop_layout_pack_store import ShopLayoutPackStore
from backend.app.domain.image_generation.layout.visual_asset_storage import VisualAssetStorage
from backend.app.repositories.db import SessionLocal


def main() -> None:
    with SessionLocal() as db:
        ops = db.execute(
            text(
                "SELECT operator_id, COUNT(*) AS c FROM planner_sessions "
                "GROUP BY operator_id ORDER BY c DESC LIMIT 5"
            )
        ).fetchall()
        print("operators", [(r[0], r[1]) for r in ops])
        op = next((r[0] for r in ops if r[0]), None) or (ops[0][0] if ops else "")
        print("use", repr(op))

    if not op:
        print("no operator to probe")
        return

    rows = list_planner_sessions(operator_id=op, limit=3)
    print("sessions", len(rows), [r.id for r in rows])
    print("packs", len(ShopLayoutPackStore(operator_id=op).list_packs()))
    print("styles", len(list_custom_styles(op)))
    storage = VisualAssetStorage(operator_id=op)
    print("assets", len(storage.list_layout_assets()))


if __name__ == "__main__":
    main()
