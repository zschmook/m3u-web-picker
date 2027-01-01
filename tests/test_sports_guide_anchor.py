from datetime import datetime, timedelta, timezone
from xml.etree import ElementTree
from zoneinfo import ZoneInfo

import pytest

from sports.event_merge import _merge_schedule_api_group
from sports.guide import _serialize_epg_programme, build_sports_xmltv


@pytest.mark.parametrize("hour,delay,expected", [
    (12, 70, "120000"), (16, 70, "160000"),
    (16, 10, "161000"), (12, -15, "114500"), (12, 0, "120000"),
])
def test_confirmed_game_guide(hour, delay, expected):
    start = datetime(2027, 1, 1, hour, tzinfo=ZoneInfo("America/New_York"))
    anchor = dict(start=start, timing_source="schedule_api",
                  has_schedule_api_anchor=True, source_channels=[])
    def broadcast(minutes, replay=False):
        begin = start.astimezone(timezone.utc) + timedelta(minutes=minutes)
        end = begin + timedelta(minutes=210)
        return dict(start=begin, end=end, timing_source="xmltv", source_channels=[],
                    epg_programme=dict(start=begin, stop=end, title="Bowl game",
                                       is_live=not replay, is_replay=replay))

    event = _merge_schedule_api_group(
        [anchor, broadcast(delay), broadcast(480, True)], include_replays=True)
    item = dict(tvg_id="sports.8000", event_title="Bowl game",
                event_start=start.isoformat(), epg_programme=_serialize_epg_programme(event))
    xml = ElementTree.fromstring(build_sports_xmltv(
        [item], {}, generated_at=start.replace(hour=3)))
    upcoming, game = xml.findall("programme")[:2]
    assert upcoming.get("stop") == game.get("start") == f"20270101{expected} -0500"
    assert game.findtext("title") == "Bowl game"
    assert any(p.get("start") == (start + timedelta(hours=8)).strftime("%Y%m%d%H%M%S %z")
               for p in xml.findall("programme"))
