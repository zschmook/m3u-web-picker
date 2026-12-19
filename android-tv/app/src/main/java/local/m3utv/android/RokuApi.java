package local.m3utv.android;

import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URI;
import java.net.URISyntaxException;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.List;

final class RokuApi {
    private static final String GUIDE_PATH = "/api/roku/guide";
    private static final String PLAYBACK_PATH = "/api/roku/playback";
    private static final int GUIDE_RESPONSE_LIMIT = 24 * 1024 * 1024;
    private static final int PLAYBACK_RESPONSE_LIMIT = 64 * 1024;

    final String address;

    RokuApi(String input) {
        String value = input.trim();
        boolean hasScheme = value.contains("://");
        try {
            URI uri = new URI(hasScheme ? value : "http://" + value).normalize();
            if (!isHttp(uri) || uri.getRawQuery() != null || uri.getRawFragment() != null) {
                throw new URISyntaxException(value, "Invalid server address");
            }
            String origin = uri.getScheme().toLowerCase(java.util.Locale.ROOT) + "://" + uri.getRawAuthority();
            if (!hasScheme && uri.getPort() == -1) origin += ":9999";
            address = origin + uri.getRawPath().replaceFirst("/+$", "");
        } catch (URISyntaxException e) {
            throw new IllegalArgumentException("Enter a valid Picker address, such as http://192.168.1.10:9999.");
        }
    }

    Guide loadGuide() throws IOException {
        JSONObject response = request(GUIDE_PATH, null, 25_000, GUIDE_RESPONSE_LIMIT);
        JSONArray rows = response.optJSONArray("channels");
        if (rows == null) throw new IOException("The server did not return a channel guide.");

        List<Channel> channels = new ArrayList<>();
        for (int i = 0; i < rows.length(); i++) {
            JSONObject row = rows.optJSONObject(i);
            if (row != null && !text(row, "play_url").isEmpty()) channels.add(new Channel(row));
        }
        return new Guide(response.optLong("server_time", System.currentTimeMillis() / 1000),
                response.optInt("window_hours", 8), channels);
    }

    Session startPlayback(Channel channel, String restartUrl) throws IOException {
        JSONObject payload = json(
                "play_url", channel.playUrl,
                "mode", restartUrl.isEmpty() ? "live" : "movie",
                "restart_url", restartUrl,
                "low_latency", channel.sports);
        if (!channel.generatedId.isEmpty()) set(payload, "generated_id", channel.generatedId);

        Session session = new Session(request(PLAYBACK_PATH, payload, 75_000, PLAYBACK_RESPONSE_LIMIT));
        if (!validMediaUrl(session.mediaUrl)) {
            try {
                stop(session);
            } catch (IOException ignored) {
                // The server reaps expired sessions if cleanup cannot reach it.
            }
            throw new IOException("The server did not return a valid video URL.");
        }
        return session;
    }

    boolean heartbeat(Session session) throws IOException {
        return request(PLAYBACK_PATH + "/heartbeat", session.payload(), 5_000, PLAYBACK_RESPONSE_LIMIT)
                .optBoolean("active");
    }

    void stop(Session session) throws IOException {
        if (session.hasLease()) {
            request(PLAYBACK_PATH + "/stop", session.payload(), 5_000, PLAYBACK_RESPONSE_LIMIT);
        }
    }

    private JSONObject request(String path, JSONObject body, int timeout, int limit) throws IOException {
        HttpURLConnection connection = (HttpURLConnection) URI.create(address + path).toURL().openConnection();
        try {
            connection.setRequestProperty("Accept", "application/json");
            connection.setConnectTimeout(7_000);
            connection.setReadTimeout(timeout);
            connection.setUseCaches(false);
            connection.setInstanceFollowRedirects(false);
            if (body != null) {
                byte[] data = body.toString().getBytes(StandardCharsets.UTF_8);
                connection.setRequestMethod("POST");
                connection.setDoOutput(true);
                connection.setRequestProperty("Content-Type", "application/json; charset=utf-8");
                connection.setFixedLengthStreamingMode(data.length);
                try (OutputStream output = connection.getOutputStream()) {
                    output.write(data);
                }
            }

            int status = connection.getResponseCode();
            if (status < 200 || status >= 300) {
                String message = "Picker responded with HTTP " + status + ".";
                try (InputStream stream = connection.getErrorStream()) {
                    if (stream != null) {
                        String error = text(new JSONObject(read(stream, PLAYBACK_RESPONSE_LIMIT)), "error");
                        if (!error.isEmpty() && error.length() <= 300) message = error;
                    }
                } catch (IOException | JSONException ignored) {
                    // The status is still useful for responses from a proxy or older server.
                }
                throw new ResponseException(status, message);
            }
            try (InputStream stream = connection.getInputStream()) {
                return new JSONObject(read(stream, limit));
            } catch (JSONException e) {
                throw new IOException("Picker returned an invalid response.", e);
            }
        } finally {
            connection.disconnect();
        }
    }

    private static String read(InputStream stream, int limit) throws IOException {
        ByteArrayOutputStream output = new ByteArrayOutputStream();
        byte[] buffer = new byte[8192];
        int count;
        while ((count = stream.read(buffer)) != -1) {
            if (count > limit - output.size()) throw new IOException("Picker returned too much data.");
            output.write(buffer, 0, count);
        }
        return output.toString(StandardCharsets.UTF_8.name());
    }

    private static boolean validMediaUrl(String value) {
        try {
            return isHttp(new URI(value));
        } catch (URISyntaxException e) {
            return false;
        }
    }

    private static boolean isHttp(URI uri) {
        String scheme = uri.getScheme();
        int port = uri.getPort();
        return ("http".equalsIgnoreCase(scheme) || "https".equalsIgnoreCase(scheme))
                && uri.getHost() != null && uri.getRawUserInfo() == null
                && (port == -1 || (port >= 1 && port <= 65535));
    }

    private static String text(JSONObject object, String key) {
        Object value = object.opt(key);
        return value instanceof String ? ((String) value).trim() : "";
    }

    private static JSONObject json(Object... pairs) {
        JSONObject object = new JSONObject();
        for (int i = 0; i < pairs.length; i += 2) set(object, (String) pairs[i], pairs[i + 1]);
        return object;
    }

    private static void set(JSONObject object, String key, Object value) {
        try {
            object.put(key, value);
        } catch (JSONException e) {
            throw new IllegalStateException(e);
        }
    }

    static final class ResponseException extends IOException {
        final int status;

        ResponseException(int status, String message) {
            super(message);
            this.status = status;
        }
    }

    static final class Guide {
        final long serverTime;
        final int windowHours;
        final List<Channel> channels;

        Guide(long serverTime, int windowHours, List<Channel> channels) {
            this.serverTime = serverTime;
            this.windowHours = Math.max(1, Math.min(windowHours, 24));
            this.channels = channels;
        }
    }

    static final class Channel {
        final String number;
        final String name;
        final String group;
        final String logo;
        final String playUrl;
        final String generatedId;
        final boolean sports;
        final List<Programme> programmes = new ArrayList<>();

        Channel(JSONObject value) {
            number = text(value, "number");
            String label = text(value, "name");
            name = label.isEmpty() ? "Channel" : label;
            group = text(value, "group");
            logo = text(value, "logo");
            playUrl = text(value, "play_url");
            generatedId = text(value, "generated_id");
            sports = value.optBoolean("is_sports");
            JSONArray schedule = value.optJSONArray("programmes");
            if (schedule == null) return;
            for (int i = 0; i < schedule.length(); i++) {
                JSONObject entry = schedule.optJSONObject(i);
                if (entry != null) programmes.add(new Programme(entry));
            }
        }

        Programme current(long now) {
            for (Programme programme : programmes) {
                if (programme.start <= now && now < programme.end) return programme;
            }
            return null;
        }

        Programme next(long now) {
            for (Programme programme : programmes) {
                if (now < programme.start) return programme;
            }
            return null;
        }
    }

    static final class Programme {
        final String title;
        final String subtitle;
        final String description;
        final String restartUrl;
        final String mediaType;
        final long start;
        final long end;

        Programme(JSONObject value) {
            title = text(value, "title");
            subtitle = text(value, "subtitle");
            description = text(value, "description");
            restartUrl = text(value, "restart_url");
            mediaType = text(value, "media_type");
            start = value.optLong("start");
            end = value.optLong("stop");
        }
    }

    static final class Session {
        final String token;
        final String kind;
        final String lease;
        final String mediaUrl;
        final boolean canPause;
        final long liveDelayMs;

        Session(JSONObject value) {
            token = text(value, "token");
            kind = value.optString("kind", "live");
            lease = text(value, "lease");
            mediaUrl = text(value, "media_url");
            canPause = value.optBoolean("can_pause") || ("movie".equals(kind) && !value.optBoolean("is_live"));
            liveDelayMs = Math.max(0, Math.min(value.optLong("live_delay_seconds"), 180)) * 1000;
        }

        boolean hasLease() {
            return !token.isEmpty();
        }

        JSONObject payload() {
            JSONObject body = json("token", token, "kind", kind);
            if (!lease.isEmpty()) set(body, "lease", lease);
            return body;
        }
    }
}
