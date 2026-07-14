"""Unit tests for listing session persistence."""

from __future__ import annotations

from pathlib import Path

import pytest

from src.listing.listing_session_store import (
    LISTING_HISTORY_UI_LIMIT,
    clear_listing_sessions,
    create_listing_session_id,
    delete_listing_session,
    get_listing_session,
    list_listing_sessions,
    save_listing_session,
)

TEST_OPERATOR = "alice"
OTHER_OPERATOR = "bob"


@pytest.fixture
def listing_store_tmp(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    db_path = tmp_path / "listing_sessions.db"
    monkeypatch.setattr(
        "src.listing.listing_session_store.LISTING_SESSIONS_DB_PATH",
        db_path,
    )
    clear_listing_sessions()
    yield tmp_path
    clear_listing_sessions()


def _sample_snapshot(session_id: str | None = None) -> dict:
    sid = session_id or create_listing_session_id()
    return {
        "id": sid,
        "title": "Insulated Water Bottle",
        "created_at": "2026-01-01T00:00:00+00:00",
        "updated_at": "2026-01-01T00:00:00+00:00",
        "input": {
            "product": "Insulated Water Bottle",
            "features": "32oz, BPA-free",
            "keywords": "insulated bottle",
            "platform": "Amazon",
            "collection": "default",
            "top_k": 5,
            "compliance_llm": False,
            "skip_rag": False,
        },
        "result": {
            "text": "# Listing output",
            "passed": True,
            "sections": {"titles": "Title One"},
            "product": "Insulated Water Bottle",
            "platform": "Amazon",
            "collection": "default",
            "download_name": "listing_Insulated_Water_Bottle.md",
            "rag_evidence": {
                "query": "Amazon listing copy",
                "collection": "default",
                "hit_count": 2,
                "chunks": [{"source": "rules.pdf", "score": 0.9, "snippet": "snippet"}],
                "skipped": False,
            },
        },
    }


class TestListingSessionStore:
    def test_create_and_get_session(self, listing_store_tmp: Path) -> None:
        snapshot = _sample_snapshot()
        record = save_listing_session(snapshot, operator_id=TEST_OPERATOR)
        loaded = get_listing_session(record.id, operator_id=TEST_OPERATOR)

        assert loaded is not None
        assert loaded.title == "Insulated Water Bottle"
        assert loaded.operator_id == TEST_OPERATOR
        assert loaded.snapshot["input"]["product"] == "Insulated Water Bottle"
        assert loaded.snapshot["result"]["rag_evidence"]["hit_count"] == 2

    def test_list_sessions_sorted_by_updated_at(self, listing_store_tmp: Path) -> None:
        first = save_listing_session(_sample_snapshot(), operator_id=TEST_OPERATOR)
        second_snapshot = _sample_snapshot()
        second_snapshot["updated_at"] = "2026-01-02T00:00:00+00:00"
        second = save_listing_session(second_snapshot, operator_id=TEST_OPERATOR)

        rows = list_listing_sessions(
            operator_id=TEST_OPERATOR,
            limit=LISTING_HISTORY_UI_LIMIT,
        )
        assert [row.id for row in rows[:2]] == [second.id, first.id]

    def test_delete_session(self, listing_store_tmp: Path) -> None:
        record = save_listing_session(_sample_snapshot(), operator_id=TEST_OPERATOR)
        delete_listing_session(record.id, operator_id=TEST_OPERATOR)
        assert get_listing_session(record.id, operator_id=TEST_OPERATOR) is None

    def test_save_assigns_id_when_missing(self, listing_store_tmp: Path) -> None:
        snapshot = _sample_snapshot()
        snapshot.pop("id", None)
        record = save_listing_session(snapshot, operator_id=TEST_OPERATOR)

        assert record.id
        assert record.snapshot["id"] == record.id

    def test_operator_isolation(self, listing_store_tmp: Path) -> None:
        alice = save_listing_session(_sample_snapshot(), operator_id=TEST_OPERATOR)
        bob = save_listing_session(_sample_snapshot(), operator_id=OTHER_OPERATOR)

        alice_rows = list_listing_sessions(operator_id=TEST_OPERATOR)
        bob_rows = list_listing_sessions(operator_id=OTHER_OPERATOR)
        assert [row.id for row in alice_rows] == [alice.id]
        assert [row.id for row in bob_rows] == [bob.id]

        assert get_listing_session(alice.id, operator_id=OTHER_OPERATOR) is None
        delete_listing_session(alice.id, operator_id=OTHER_OPERATOR)
        assert get_listing_session(alice.id, operator_id=TEST_OPERATOR) is not None
