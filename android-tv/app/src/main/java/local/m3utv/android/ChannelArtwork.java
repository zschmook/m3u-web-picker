package local.m3utv.android;

import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.os.Handler;
import android.os.Looper;
import android.util.LruCache;
import android.widget.ImageView;

import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.lang.ref.WeakReference;
import java.net.HttpURLConnection;
import java.net.URI;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

final class ChannelArtwork {
    private static final ExecutorService NETWORK = Executors.newFixedThreadPool(3);
    private static final int MAX_IMAGE_BYTES = 2 * 1024 * 1024;
    private static final int MAX_DECODE_DIMENSION = 200;
    private static final int MAX_REDIRECTS = 3;

    private final Handler main = new Handler(Looper.getMainLooper());
    private final Map<URI, List<WeakReference<ImageView>>> pending = new HashMap<>();
    private final LruCache<URI, Bitmap> bitmaps = new LruCache<URI, Bitmap>(4 * 1024 * 1024) {
        @Override protected int sizeOf(URI key, Bitmap value) {
            return value.getByteCount();
        }
    };
    private final LruCache<URI, Long> failures = new LruCache<>(256);

    void show(ImageView image, String server, String path, int fallback) {
        URI source = resolve(server, path);
        image.setTag(source);
        image.setImageResource(fallback);
        if (source == null) return;
        Bitmap cached = bitmaps.get(source);
        if (cached != null) {
            image.setImageBitmap(cached);
            return;
        }
        Long failedAt = failures.get(source);
        if (failedAt != null && android.os.SystemClock.elapsedRealtime() - failedAt < 60_000) return;
        List<WeakReference<ImageView>> waiting = pending.get(source);
        if (waiting != null) {
            waiting.add(new WeakReference<>(image));
            return;
        }
        waiting = new ArrayList<>();
        waiting.add(new WeakReference<>(image));
        pending.put(source, waiting);
        NETWORK.execute(() -> {
            Bitmap logo = load(source);
            main.post(() -> {
                List<WeakReference<ImageView>> targets = pending.remove(source);
                if (logo == null) {
                    failures.put(source, android.os.SystemClock.elapsedRealtime());
                    return;
                }
                bitmaps.put(source, logo);
                for (WeakReference<ImageView> reference : targets) {
                    ImageView target = reference.get();
                    if (target != null && source.equals(target.getTag())) target.setImageBitmap(logo);
                }
            });
        });
    }

    private static URI resolve(String server, String path) {
        if (path.isEmpty() || path.startsWith("//")) return null;
        try {
            URI uri = URI.create(path);
            if (!uri.isAbsolute()) uri = URI.create(server + (path.startsWith("/") ? path : "/" + path));
            if (uri.getHost() != null && uri.getRawUserInfo() == null
                    && ("http".equalsIgnoreCase(uri.getScheme()) || "https".equalsIgnoreCase(uri.getScheme()))) {
                return uri;
            }
        } catch (IllegalArgumentException ignored) {
            // Keep the station's fallback icon when the provider sends an invalid URL.
        }
        return null;
    }

    private static Bitmap load(URI source) {
        URI current = source;
        try {
            for (int redirects = 0; redirects <= MAX_REDIRECTS; redirects++) {
                HttpURLConnection connection = (HttpURLConnection) current.toURL().openConnection();
                try {
                    connection.setConnectTimeout(3_500);
                    connection.setReadTimeout(3_500);
                    connection.setInstanceFollowRedirects(false);
                    int status = connection.getResponseCode();
                    if (status == HttpURLConnection.HTTP_OK) return decode(connection);
                    if (status != 301 && status != 302 && status != 303 && status != 307 && status != 308) return null;
                    String location = connection.getHeaderField("Location");
                    if (location == null) return null;
                    URI target = current.resolve(location);
                    if (target.getRawUserInfo() != null || target.getHost() == null
                            || !source.getScheme().equalsIgnoreCase(target.getScheme())
                            || !source.getRawAuthority().equalsIgnoreCase(target.getRawAuthority())) return null;
                    current = target;
                } finally {
                    connection.disconnect();
                }
            }
        } catch (IOException | IllegalArgumentException ignored) {
            // Keep using the station or sports fallback when image delivery fails.
        }
        return null;
    }

    private static Bitmap decode(HttpURLConnection connection) throws IOException {
        try (InputStream input = connection.getInputStream()) {
            ByteArrayOutputStream output = new ByteArrayOutputStream();
            byte[] buffer = new byte[8192];
            int count;
            while ((count = input.read(buffer)) != -1) {
                if (count > MAX_IMAGE_BYTES - output.size()) return null;
                output.write(buffer, 0, count);
            }
            byte[] data = output.toByteArray();
            BitmapFactory.Options options = new BitmapFactory.Options();
            options.inJustDecodeBounds = true;
            BitmapFactory.decodeByteArray(data, 0, data.length, options);
            int dimension = Math.max(options.outWidth, options.outHeight);
            if (dimension <= 0) return null;
            options.inJustDecodeBounds = false;
            options.inSampleSize = 1;
            while (dimension / options.inSampleSize > MAX_DECODE_DIMENSION) options.inSampleSize *= 2;
            return BitmapFactory.decodeByteArray(data, 0, data.length, options);
        }
    }
}
