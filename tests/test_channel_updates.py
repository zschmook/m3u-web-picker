"""Integration boundaries for saved selections and sports refreshes."""

from contextlib import closing
from threading import Event, Lock
from unittest.mock import Mock

import pytest

import core


def test_one_legacy_channel_can_migrate_in_multiple_groups(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "DB_PATH", tmp_path / "channels.db")
    channels = core.parse_m3u_text(
        '#EXTINF:-1 tvg-id="one",One\nhttps://example.test/shared\n'
        '#EXTINF:-1 tvg-id="two",Two\nhttps://example.test/shared\n'
    )
    monkeypatch.setattr(core, "channels", channels)
    url = channels[1]["url"]
    with closing(core.db_connect()) as conn:
        conn.executemany(
            "INSERT INTO custom_groups (id, name, slug, created_at) VALUES (?, ?, ?, ?)",
            [(1, "Local", "local", "today"), (2, "News", "news", "today")],
        )
        conn.executemany(
            "INSERT INTO group_channels (group_id, channel_key, url, tvg_id) VALUES (?, ?, ?, ?)",
            [(1, url, url, "two"), (2, url, url, "two"), (2, "offline", "offline", "missing")],
        )
        conn.commit()

    assert core.migrate_saved_manual_keys() == 2
    assert core.migrate_saved_manual_keys() == 0
    with closing(core.db_connect()) as conn:
        rows = conn.execute("SELECT group_id, channel_key FROM group_channels").fetchall()
    key = channels[1]["key"]
    assert set(rows) == {(1, key), (2, key), (2, "offline")}


def test_cancellation_during_indexing_releases_scan_without_publishing(monkeypatch):
    monkeypatch.setattr(core, "channels", [{"id": 1}])
    monkeypatch.setattr(core, "provider_sources", [])
    monkeypatch.setattr(core, "last_source_url", "")
    monkeypatch.setattr(core, "epg_sources", [])
    monkeypatch.setattr(core, "public_epg_enabled_codes", set())
    monkeypatch.setattr(core, "scan_lock", Lock())
    monkeypatch.setattr(core, "scan_cancel_event", Event())
    monkeypatch.setattr(core, "_valid_xmltv_file", lambda path: False)
    monkeypatch.setattr(core.sports, "get_settings", lambda db: {"enabled": True})
    for name in (
        "begin_scan_state", "update_scan_stage", "record_scan_cancelled",
        "finish_scan_state", "scan_channels", "refresh_schedule_api_if_due",
    ):
        monkeypatch.setattr(core.sports, name, Mock(return_value={}))
    monkeypatch.setattr(core, "write_current_playlist", Mock())
    monkeypatch.setattr(
        core.sports, "discover_catalog_from_channels", lambda *_: core.scan_cancel_event.set()
    )

    with pytest.raises(core.SportsScanCancelled):
        core.run_sports_scan()

    core.sports.scan_channels.assert_not_called()
    core.write_current_playlist.assert_not_called()
    core.sports.record_scan_cancelled.assert_called_once()
    core.sports.finish_scan_state.assert_called_once()
    assert not core.scan_cancel_event.is_set()
    assert not core.scan_lock.locked()
