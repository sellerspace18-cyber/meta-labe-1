"""Unit tests for snapshot initialization and repository operations."""

from unittest.mock import Mock

import database.database as database
from database import snapshots_repo


def test_init_db_initializes_and_imports_only_once(monkeypatch) -> None:
    initialize = Mock()
    import_accounts = Mock()
    monkeypatch.setattr(database, "_DB_INITIALIZED", False)
    monkeypatch.setattr(database, "_initialize_database", initialize)
    monkeypatch.setattr(database, "_import_accounts_json_once", import_accounts)
    initialize.side_effect = import_accounts

    database.init_db()
    database.init_db()

    initialize.assert_called_once_with()
    import_accounts.assert_called_once_with()


class SnapshotCursor:
    def __init__(self) -> None:
        self.statements: list[tuple[str, object]] = []
        self.lastrowid = 41
        self.rowcount = 1
        self._fetchone = {"account_id": "act_1"}
        self._fetchall: list[dict[str, object]] = []

    def execute(self, query: str, params=()) -> None:
        self.statements.append((query, params))

    def fetchone(self):
        return self._fetchone

    def fetchall(self):
        return self._fetchall


def _mock_mysql(monkeypatch):
    cursor = SnapshotCursor()
    connection = Mock()
    monkeypatch.setattr(snapshots_repo, "_connect", lambda: connection)
    monkeypatch.setattr(snapshots_repo, "_cursor", lambda *_args, **_kwargs: cursor)
    monkeypatch.setattr(snapshots_repo, "_close_cursor", lambda _: None)
    monkeypatch.setattr(snapshots_repo, "_close_connection", lambda _: None)
    return cursor, connection


def test_create_snapshot_preserves_prior_snapshots(monkeypatch) -> None:
    cursor, connection = _mock_mysql(monkeypatch)
    snapshot_id = snapshots_repo.create_snapshot(
        "act_1",
        [{"campaign_id": "campaign_1", "ad_id": "ad_1", "spend": "12.50"}],
    )

    assert snapshot_id == 41
    assert connection.commit.call_count == 1
    assert any("INSERT INTO sync_snapshots" in query for query, _ in cursor.statements)
    item_inserts = [
        (query, params)
        for query, params in cursor.statements
        if "INSERT INTO ads_snapshot_items" in query
    ]
    assert len(item_inserts) == 1
    assert "campaign_1" in item_inserts[0][1]
    assert "DELETE" not in "\n".join(query for query, _ in cursor.statements).upper()


def test_snapshot_listing_comparison_and_item_crud(monkeypatch) -> None:
    cursor, _ = _mock_mysql(monkeypatch)

    assert snapshots_repo.list_snapshots("act_1") == []
    assert "ORDER BY synced_at DESC, id DESC" in cursor.statements[-1][0]
    snapshots_repo.get_snapshot_items(41)
    assert "WHERE snapshot_id = %s" in cursor.statements[-1][0]
    snapshots_repo.compare_snapshots(40, 41)
    assert cursor.statements[-2][1] == (40,)
    assert cursor.statements[-1][1] == (41,)
    assert snapshots_repo.add_snapshot_item(41, {"ad_id": "ad_2"}) == 41
    assert snapshots_repo.get_snapshot_item(41) == {"account_id": "act_1"}
    assert snapshots_repo.update_snapshot_item(41, {"status": "PAUSED"})
    assert "UPDATE ads_snapshot_items" in cursor.statements[-1][0]
    assert snapshots_repo.set_snapshot_item_note(41, "Reviewed")
    assert "user_note" in cursor.statements[-1][0]
    assert snapshots_repo.delete_snapshot_item(41)
    assert "DELETE FROM ads_snapshot_items" in cursor.statements[-1][0]
