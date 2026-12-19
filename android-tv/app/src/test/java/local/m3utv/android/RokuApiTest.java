package local.m3utv.android;

import okhttp3.mockwebserver.MockResponse;
import okhttp3.mockwebserver.MockWebServer;
import okhttp3.mockwebserver.RecordedRequest;
import org.json.JSONException;
import org.json.JSONObject;
import org.junit.After;
import org.junit.Before;
import org.junit.Test;

import java.io.IOException;
import java.util.concurrent.TimeUnit;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertNotNull;
import static org.junit.Assert.assertThrows;
import static org.junit.Assert.assertTrue;

public final class RokuApiTest {
    private MockWebServer server;
    private RokuApi api;
    private String address;

    @Before public void startFixture() throws IOException {
        server = new MockWebServer();
        server.start();
        address = server.url("/").toString();
        api = new RokuApi(address);
        respond(200, """
                {"server_time":130,"window_hours":6,"channels":[{
                  "number":"205","name":"Example Sports","group":"Sports","play_url":"/guide/play/sports/205",
                  "logo":"/static/example-sports.png",
                  "generated_id":"event-205","is_sports":true,"programmes":[
                    {"start":120,"stop":140,"title":"Live match","restart_url":"/guide/play/restart/test"},
                    {"start":140,"stop":160,"title":"Postgame"}
                  ]
                }]}
                """);
    }

    @After public void stopFixture() throws IOException {
        if (server != null) server.shutdown();
    }

    @Test public void sportsIdentityAndLeaseSurviveThePlaybackLifecycle() throws Exception {
        playbackResponse("""
                {"token":"live-token","lease":"live-lease","kind":"live","live_delay_seconds":4}
                """);
        respond(200, "{\"active\":true}");
        respond(200, "{\"stopped\":true}");
        RokuApi.Guide guide = api.loadGuide();
        RecordedRequest guideRequest = nextRequest();
        assertEquals("GET", guideRequest.getMethod());
        assertEquals("/api/roku/guide", guideRequest.getPath());
        assertEquals(130, guide.serverTime);
        assertEquals(6, guide.windowHours);
        assertEquals(1, guide.channels.size());
        RokuApi.Channel channel = guide.channels.get(0);
        assertEquals("/static/example-sports.png", channel.logo);
        assertEquals("Live match", channel.current(130).title);
        assertEquals("Postgame", channel.next(130).title);
        assertEquals("Postgame", channel.current(140).title);

        RokuApi.Session session = api.startPlayback(channel, "");
        JSONObject play = receive("/api/roku/playback");
        assertEquals("/guide/play/sports/205", play.getString("play_url"));
        assertEquals("event-205", play.getString("generated_id"));
        assertEquals("live", play.getString("mode"));
        assertTrue(play.getBoolean("low_latency"));
        assertEquals(4_000, session.liveDelayMs);
        assertFalse(session.canPause);
        assertTrue(api.heartbeat(session));
        api.stop(session);
        for (String action : new String[] {"heartbeat", "stop"}) {
            JSONObject lease = receive("/api/roku/playback/" + action);
            assertEquals("live-token", lease.getString("token"));
            assertEquals("live-lease", lease.getString("lease"));
            assertEquals("live", lease.getString("kind"));
        }
        assertEquals(4, server.getRequestCount());
    }

    @Test public void movieRestartUsesTheServerTicketAndMovieSessionKind() throws Exception {
        playbackResponse("""
                {"token":"movie-token","kind":"movie","is_live":false,"can_pause":true}
                """);
        respond(200, "{\"stopped\":true}");
        RokuApi.Channel channel = api.loadGuide().channels.get(0);
        nextRequest();
        RokuApi.Session session = api.startPlayback(channel, channel.current(130).restartUrl);
        JSONObject play = receive("/api/roku/playback");
        assertEquals("movie", play.getString("mode"));
        assertEquals("/guide/play/restart/test", play.getString("restart_url"));
        assertTrue(session.canPause);
        api.stop(session);
        JSONObject stop = receive("/api/roku/playback/stop");
        assertEquals("movie", stop.getString("kind"));
        assertEquals("movie-token", stop.getString("token"));
        assertFalse(stop.has("lease"));
    }

    @Test public void pickerAddressAcceptsLanHostAndPreservesProxyPrefix() {
        assertEquals("http://192.168.1.4:9999", new RokuApi(" 192.168.1.4 ").address);
        assertEquals("http://localhost:9876", new RokuApi("localhost:9876").address);
        assertEquals("https://picker.example/picker", new RokuApi("https://picker.example/picker/").address);
        assertThrows(IllegalArgumentException.class, () -> new RokuApi("file:///local"));
        assertThrows(IllegalArgumentException.class, () -> new RokuApi("https://user@example.com"));
    }

    @Test public void staleGeneratedChannelIsAnExplicitServerError() throws IOException {
        respond(410, "{\"error\":\"This generated feed has changed.\"}");
        RokuApi.Channel channel = api.loadGuide().channels.get(0);
        RokuApi.ResponseException error = assertThrows(RokuApi.ResponseException.class,
                () -> api.startPlayback(channel, ""));
        assertEquals(410, error.status);
        assertEquals("This generated feed has changed.", error.getMessage());
    }

    private RecordedRequest nextRequest() throws InterruptedException {
        RecordedRequest request = server.takeRequest(2, TimeUnit.SECONDS);
        assertNotNull(request);
        return request;
    }

    private JSONObject receive(String path) throws InterruptedException, JSONException {
        RecordedRequest request = nextRequest();
        assertEquals("POST", request.getMethod());
        assertEquals(path, request.getPath());
        return new JSONObject(request.getBody().readUtf8());
    }

    private void playbackResponse(String data) throws JSONException {
        respond(200, new JSONObject(data).put("media_url", address + "stream.m3u8").toString());
    }

    private void respond(int code, String value) {
        server.enqueue(new MockResponse().setResponseCode(code).addHeader("Content-Type", "application/json")
                .setBody(value));
    }
}
