from m3u_playlist import apply_channel_number, parse_m3u_text


def test_only_complete_entries_survive_and_keep_their_own_directives():
    channels = parse_m3u_text(
        """#EXTM3U
https://example.test/orphan
#EXTINF:-1 tvg-id="discard",Incomplete
#EXTINF:-1 tvg-id="one" group-title="Local",One
#EXTVLCOPT:http-referrer=https://example.test/

https://example.test/live
#EXTINF:-1,
https://example.test/unnamed
#EXTINF:-1,Unfinished
"""
    )
    first, second = channels
    assert [first["id"], second["id"]] == [0, 1]
    assert first["name"] == "One"
    assert first["group"] == "Local"
    assert first["raw"] == [
        '#EXTINF:-1 tvg-id="one" group-title="Local",One',
        "#EXTVLCOPT:http-referrer=https://example.test/",
        "https://example.test/live",
    ]
    assert second["name"] == second["url"] == "https://example.test/unnamed"
    assert second["attrs"] == {}


def test_renumbering_does_not_change_the_provider_record():
    channel, = parse_m3u_text('#EXTINF:-1 tvg-chno="81",One\nhttps://example.test/live')
    assert apply_channel_number(channel, 7)[0] == '#EXTINF:-1 tvg-chno="7",One'
    assert channel["raw"][0] == '#EXTINF:-1 tvg-chno="81",One'
    assert channel["tvg_chno"] == "81"
