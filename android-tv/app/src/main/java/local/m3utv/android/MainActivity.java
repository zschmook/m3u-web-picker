package local.m3utv.android;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.pm.ActivityInfo;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.os.Build;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.os.SystemClock;
import android.text.Editable;
import android.text.InputType;
import android.text.TextUtils;
import android.text.TextWatcher;
import android.view.Gravity;
import android.view.View;
import android.view.WindowInsets;
import android.view.WindowInsetsController;
import android.view.WindowManager;
import android.view.inputmethod.InputMethodManager;
import android.widget.AdapterView;
import android.widget.ArrayAdapter;
import android.widget.Button;
import android.widget.EditText;
import android.widget.FrameLayout;
import android.widget.LinearLayout;
import android.widget.Spinner;
import android.widget.TextView;

import androidx.media3.common.AudioAttributes;
import androidx.media3.common.MediaItem;
import androidx.media3.common.MimeTypes;
import androidx.media3.common.PlaybackException;
import androidx.media3.common.Player;
import androidx.media3.common.util.UnstableApi;
import androidx.media3.exoplayer.ExoPlayer;
import androidx.media3.ui.PlayerView;

import java.io.IOException;
import java.util.ArrayList;
import java.util.Collections;
import java.util.Date;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Locale;
import java.util.Set;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

@UnstableApi
public final class MainActivity extends Activity {
    private static final int BACKGROUND = 0xff101827;
    private static final int SURFACE = 0xff1c2a3e;
    private static final int INK = 0xfff0f4fa;
    private static final int MUTED = 0xffadbbce;
    private static final int ACCENT = 0xffb6ea74;
    private static final long HEARTBEAT_INTERVAL_MS = 30_000;
    private static final long GUIDE_REFRESH_MS = 5 * 60_000;
    private static final long PLAYBACK_CONTROLS_TIMEOUT_MS = 3_000;

    // Requests can outlive an Activity so a late playback response can still be stopped.
    private static final ExecutorService NETWORK = Executors.newFixedThreadPool(4);
    private static final ExecutorService PLAYBACK_REQUESTS = Executors.newSingleThreadExecutor();

    private final Handler main = new Handler(Looper.getMainLooper());
    private final Runnable heartbeat = this::renewPlayback;
    private final Runnable refreshSchedule = this::refreshSchedule;
    private final Runnable hidePlaybackControls = () -> this.playbackControls.setVisibility(View.GONE);
    private RokuApi api;
    private RokuApi.Guide guide;
    private long guideReceivedAt;
    private long guideGeneration;
    private volatile long playbackGeneration;
    private boolean guideLoading;
    private boolean showingPlayer;
    private boolean destroyed;
    private RokuApi sourceApi;
    private RokuApi.Session session;
    private ExoPlayer player;

    private LinearLayout guideView;
    private FrameLayout playbackView;
    private LinearLayout filters;
    private Spinner groups;
    private EditText search;
    private Button refresh;
    private TextView guideStatus;
    private ScheduleGuide schedule;
    private List<String> categories = Collections.emptyList();

    private PlayerView playerView;
    private LinearLayout playbackControls;
    private View livePlaybackTouch;
    private TextView playerTitle;
    private TextView playbackStatus;
    private Button retry;
    private int guideOrientation;

    @Override
    protected void onCreate(Bundle saved) {
        super.onCreate(saved);
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        FrameLayout root = new FrameLayout(this);
        root.setBackgroundColor(BACKGROUND);
        root.setOnApplyWindowInsetsListener((view, insets) -> {
            if (Build.VERSION.SDK_INT >= 30) {
                android.graphics.Insets area = insets.getInsets(WindowInsets.Type.systemBars()
                        | WindowInsets.Type.displayCutout() | WindowInsets.Type.ime());
                view.setPadding(area.left, area.top, area.right, area.bottom);
            } else {
                view.setPadding(insets.getSystemWindowInsetLeft(), insets.getSystemWindowInsetTop(),
                        insets.getSystemWindowInsetRight(), insets.getSystemWindowInsetBottom());
            }
            return insets;
        });

        buildGuideView();
        buildPlaybackView();
        root.addView(guideView, new FrameLayout.LayoutParams(-1, -1));
        root.addView(playbackView, new FrameLayout.LayoutParams(-1, -1));
        setContentView(root);

        String savedAddress = getPreferences(MODE_PRIVATE).getString("picker_address", "");
        if (savedAddress != null && !savedAddress.isEmpty()) {
            try {
                api = new RokuApi(savedAddress);
            } catch (IllegalArgumentException ignored) {
                // The server can be entered again in setup.
            }
        }
        if (api == null) {
            refresh.setEnabled(false);
            guideStatus.setText("Connect to your M3U Web Picker server to load channels.");
            showServerDialog();
        } else {
            loadGuide();
        }
    }

    private void buildGuideView() {
        guideView = vertical();
        guideView.setPadding(dp(20), dp(12), dp(20), 0);
        guideView.setFocusableInTouchMode(true);

        LinearLayout header = horizontal();
        header.setGravity(Gravity.CENTER_VERTICAL);
        TextView title = label("M3U TV", 30, INK);
        title.setTypeface(Typeface.DEFAULT, Typeface.BOLD);
        header.addView(title, new LinearLayout.LayoutParams(0, -2, 1));
        refresh = button("Refresh");
        refresh.setOnClickListener(view -> loadGuide());
        header.addView(refresh);
        Button server = button("Server");
        server.setOnClickListener(view -> showServerDialog());
        LinearLayout.LayoutParams serverParams = new LinearLayout.LayoutParams(-2, -2);
        serverParams.leftMargin = dp(8);
        header.addView(server, serverParams);
        guideView.addView(header);

        filters = horizontal();
        filters.setPadding(0, dp(12), 0, 0);
        filters.setVisibility(View.GONE);
        groups = new Spinner(this);
        groups.setContentDescription("Channel category");
        groups.setMinimumHeight(dp(48));
        filters.addView(groups, new LinearLayout.LayoutParams(0, dp(48), 1));
        search = new EditText(this);
        search.setHint("Find a channel or programme");
        search.setSingleLine(true);
        search.setTextSize(16);
        search.setInputType(InputType.TYPE_CLASS_TEXT);
        LinearLayout.LayoutParams searchParams = new LinearLayout.LayoutParams(0, dp(48), 2);
        searchParams.leftMargin = dp(12);
        filters.addView(search, searchParams);
        guideView.addView(filters);

        guideStatus = label("", 14, MUTED);
        guideStatus.setPadding(0, dp(12), 0, dp(8));
        guideStatus.setAccessibilityLiveRegion(View.ACCESSIBILITY_LIVE_REGION_POLITE);
        guideView.addView(guideStatus);

        schedule = new ScheduleGuide(this, (channel, programme) -> {
            ((InputMethodManager) getSystemService(INPUT_METHOD_SERVICE))
                    .hideSoftInputFromWindow(search.getWindowToken(), 0);
            if (programme == null) startPlayback(channel, "");
            else showProgramme(channel, programme);
        });
        guideView.addView(schedule, new LinearLayout.LayoutParams(-1, 0, 1));

        groups.setOnItemSelectedListener(new AdapterView.OnItemSelectedListener() {
            @Override public void onItemSelected(AdapterView<?> parent, View view, int position, long id) {
                filterGuide();
            }
            @Override public void onNothingSelected(AdapterView<?> parent) { }
        });
        search.addTextChangedListener(new TextWatcher() {
            @Override public void beforeTextChanged(CharSequence text, int start, int count, int after) { }
            @Override public void onTextChanged(CharSequence text, int start, int before, int count) {
                filterGuide();
            }
            @Override public void afterTextChanged(Editable text) { }
        });
        guideView.requestFocus();
    }

    private void buildPlaybackView() {
        playbackView = new FrameLayout(this);
        playbackView.setBackgroundColor(0xff000000);
        playbackView.setVisibility(View.GONE);
        playerView = new PlayerView(this);
        playerView.setUseController(false);
        playbackView.addView(playerView, new FrameLayout.LayoutParams(-1, -1));

        livePlaybackTouch = new View(this);
        livePlaybackTouch.setContentDescription("Show playback controls");
        livePlaybackTouch.setOnClickListener(view -> showPlaybackControls());
        playbackView.addView(livePlaybackTouch, new FrameLayout.LayoutParams(-1, -1));

        LinearLayout header = horizontal();
        playbackControls = header;
        header.setGravity(Gravity.CENTER_VERTICAL);
        header.setPadding(dp(12), dp(6), dp(12), dp(6));
        header.setBackgroundColor(0xd0131820);
        Button back = button("Guide");
        back.setOnClickListener(view -> closePlayback());
        header.addView(back);
        playerTitle = label("", 19, INK);
        playerTitle.setTypeface(Typeface.DEFAULT, Typeface.BOLD);
        playerTitle.setSingleLine(true);
        playerTitle.setEllipsize(TextUtils.TruncateAt.END);
        playerTitle.setPadding(dp(16), 0, dp(10), 0);
        header.addView(playerTitle, new LinearLayout.LayoutParams(0, -2, 1));
        retry = button("Retry");
        retry.setVisibility(View.GONE);
        header.addView(retry);
        playbackView.addView(header, new FrameLayout.LayoutParams(-1, -2, Gravity.TOP));
        playbackStatus = label("", 17, INK);
        playbackStatus.setGravity(Gravity.CENTER);
        playbackStatus.setMaxWidth(dp(460));
        playbackStatus.setPadding(dp(16), dp(12), dp(16), dp(12));
        playbackStatus.setBackground(rounded(0xec101827, 10));
        playbackStatus.setAccessibilityLiveRegion(View.ACCESSIBILITY_LIVE_REGION_POLITE);
        playbackView.addView(playbackStatus, new FrameLayout.LayoutParams(-2, -2, Gravity.CENTER));
        playerView.setControllerVisibilityListener((PlayerView.ControllerVisibilityListener) visibility -> {
            if (livePlaybackTouch.getVisibility() == View.GONE && playbackStatus.getVisibility() == View.GONE) {
                playbackControls.setVisibility(visibility);
            }
        });
    }

    private void showServerDialog() {
        EditText address = new EditText(this);
        address.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_URI);
        address.setSingleLine(true);
        address.setHint("http://192.168.1.10:9999");
        if (api != null) address.setText(api.address);
        LinearLayout form = vertical();
        form.setPadding(dp(22), dp(12), dp(22), 0);
        form.addView(address, new LinearLayout.LayoutParams(-1, -2));
        AlertDialog dialog = new AlertDialog.Builder(this)
                .setTitle("M3U Web Picker server")
                .setView(form)
                .setNegativeButton("Cancel", null)
                .setPositiveButton("Connect", null)
                .create();
        dialog.setOnShowListener(ignored -> dialog.getButton(AlertDialog.BUTTON_POSITIVE)
                .setOnClickListener(ignoredButton -> {
                    RokuApi chosen;
                    try {
                        chosen = new RokuApi(address.getText().toString());
                    } catch (IllegalArgumentException error) {
                        address.setError(error.getMessage());
                        return;
                    }
                    if (api == null || !api.address.equals(chosen.address)) {
                        api = chosen;
                        guide = null;
                        setCategories();
                        schedule.clear();
                        getPreferences(MODE_PRIVATE).edit().putString("picker_address", api.address).apply();
                    }
                    dialog.dismiss();
                    loadGuide();
                }));
        dialog.show();
    }

    private void loadGuide() {
        if (api == null) return;
        RokuApi requestedApi = api;
        long generation = ++guideGeneration;
        guideLoading = true;
        refresh.setEnabled(false);
        guideStatus.setText("Loading guide…");
        NETWORK.execute(() -> {
            try {
                RokuApi.Guide result = requestedApi.loadGuide();
                runOnUiThread(() -> {
                    if (destroyed || generation != guideGeneration) return;
                    guide = result;
                    guideReceivedAt = SystemClock.elapsedRealtime();
                    guideLoading = false;
                    refresh.setEnabled(true);
                    setCategories();
                    filterGuide();
                });
            } catch (IOException error) {
                runOnUiThread(() -> {
                    if (destroyed || generation != guideGeneration) return;
                    guideLoading = false;
                    refresh.setEnabled(true);
                    guideStatus.setText(message(error, "Could not reach Picker. Check the server address and Wi-Fi."));
                });
            }
        });
    }

    private void refreshSchedule() {
        if (!showingPlayer && !guideLoading) loadGuide();
        main.postDelayed(refreshSchedule, GUIDE_REFRESH_MS);
    }

    private void setCategories() {
        int previous = groups.getSelectedItemPosition();
        String chosen = previous > 0 && previous < categories.size() ? categories.get(previous) : "";
        Set<String> names = new LinkedHashSet<>();
        if (guide != null) {
            for (RokuApi.Channel channel : guide.channels) {
                if (!channel.group.isEmpty()) names.add(channel.group);
            }
        }
        categories = new ArrayList<>();
        categories.add("All channels");
        categories.addAll(names);
        ArrayAdapter<String> adapter = new ArrayAdapter<>(this, android.R.layout.simple_spinner_item, categories);
        adapter.setDropDownViewResource(android.R.layout.simple_spinner_dropdown_item);
        groups.setAdapter(adapter);
        int selected = chosen.isEmpty() ? 0 : categories.subList(1, categories.size()).indexOf(chosen) + 1;
        groups.setSelection(selected);
        filters.setVisibility(guide == null || guide.channels.isEmpty() ? View.GONE : View.VISIBLE);
    }

    private void filterGuide() {
        if (guide == null) return;
        int selected = groups.getSelectedItemPosition();
        String category = selected > 0 && selected < categories.size() ? categories.get(selected) : "";
        String query = search.getText().toString().trim().toLowerCase(Locale.ROOT);
        List<RokuApi.Channel> visible = new ArrayList<>();
        long now = guideNow();
        for (RokuApi.Channel channel : guide.channels) {
            if (!category.isEmpty() && !category.equals(channel.group)) continue;
            String terms = channel.number + " " + channel.name + " " + channel.group;
            if (terms.toLowerCase(Locale.ROOT).contains(query)) {
                visible.add(channel);
                continue;
            }
            for (RokuApi.Programme programme : channel.programmes) {
                if (programme.end > now && programme.title.toLowerCase(Locale.ROOT).contains(query)) {
                    visible.add(channel);
                    break;
                }
            }
        }
        schedule.show(api.address, guide, visible, now);
        if (guideLoading) return;
        if (guide.channels.isEmpty()) guideStatus.setText("No channels in the Picker guide.");
        else if (visible.isEmpty()) guideStatus.setText("No matching channels.");
        else guideStatus.setText(visible.size() + (visible.size() == 1 ? " channel" : " channels"));
    }

    private long guideNow() {
        return guide == null ? System.currentTimeMillis() / 1000
                : guide.serverTime + (SystemClock.elapsedRealtime() - guideReceivedAt) / 1000;
    }

    private void showProgramme(RokuApi.Channel channel, RokuApi.Programme selected) {
        long now = guideNow();
        boolean canWatchLive = selected.start <= now && now < selected.end;
        StringBuilder details = new StringBuilder(selected.title);
        if (!selected.subtitle.isEmpty()) details.append("\n").append(selected.subtitle);
        details.append("\n").append(android.text.format.DateFormat.getMediumDateFormat(this)
                .format(new Date(selected.start * 1000)))
                .append(" · ").append(programmeTime(selected.start)).append(" – ")
                .append(programmeTime(selected.end));
        if (!selected.description.isEmpty()) details.append("\n\n").append(selected.description);
        AlertDialog.Builder dialog = new AlertDialog.Builder(this)
                .setTitle(channel.name)
                .setMessage(details.toString());
        if (canWatchLive) {
            dialog.setNegativeButton("Cancel", null)
                    .setPositiveButton("Watch live", (ignored, which) -> startPlayback(channel, ""));
            if (!selected.restartUrl.isEmpty()) {
                dialog.setNeutralButton("Start over", (ignored, which) -> startPlayback(channel, selected.restartUrl));
            }
        } else {
            dialog.setPositiveButton("Close", null);
        }
        dialog.show();
    }

    private void startPlayback(RokuApi.Channel channel, String restartUrl) {
        if (api == null) return;
        releasePlayback();
        if (!showingPlayer) {
            guideOrientation = getRequestedOrientation();
            showingPlayer = true;
            setRequestedOrientation(ActivityInfo.SCREEN_ORIENTATION_SENSOR_LANDSCAPE);
            setFullscreenPlayback(true);
        }
        guideView.setVisibility(View.GONE);
        playbackView.setVisibility(View.VISIBLE);
        livePlaybackTouch.setVisibility(View.VISIBLE);
        playerView.setUseController(false);
        playerTitle.setText(channel.name);
        retry.setVisibility(View.GONE);
        retry.setOnClickListener(view -> startPlayback(channel, restartUrl));
        setPlaybackStatus("Opening channel…");

        RokuApi requestedApi = api;
        long generation = playbackGeneration;
        PLAYBACK_REQUESTS.execute(() -> {
            if (generation != playbackGeneration) return;
            try {
                RokuApi.Session result = requestedApi.startPlayback(channel, restartUrl);
                if (generation != playbackGeneration) {
                    sendStop(requestedApi, result);
                    return;
                }
                runOnUiThread(() -> {
                    if (destroyed || generation != playbackGeneration) {
                        stopSession(requestedApi, result);
                        return;
                    }
                    sourceApi = requestedApi;
                    session = result;
                    openPlayer(result);
                });
            } catch (IOException error) {
                runOnUiThread(() -> {
                    if (destroyed || generation != playbackGeneration) return;
                    if (error instanceof RokuApi.ResponseException
                            && ((RokuApi.ResponseException) error).status == 410) {
                        setPlaybackStatus("This channel has changed. Return to the guide and refresh.");
                    } else {
                        playbackFailed(message(error, "Could not start playback. Check the server and try again."));
                    }
                });
            }
        });
    }

    private void openPlayer(RokuApi.Session result) {
        MediaItem.Builder item = new MediaItem.Builder().setUri(result.mediaUrl).setMimeType(MimeTypes.APPLICATION_M3U8);
        if (result.liveDelayMs > 0) {
            item.setLiveConfiguration(new MediaItem.LiveConfiguration.Builder().setTargetOffsetMs(result.liveDelayMs).build());
        }
        try {
            ExoPlayer current = new ExoPlayer.Builder(this).build();
            player = current;
            current.setAudioAttributes(AudioAttributes.DEFAULT, true);
            current.setHandleAudioBecomingNoisy(true);
            livePlaybackTouch.setVisibility(result.canPause ? View.GONE : View.VISIBLE);
            playerView.setUseController(result.canPause);
            playerView.setPlayer(current);
            current.addListener(new Player.Listener() {
                @Override public void onPlaybackStateChanged(int state) {
                    if (player != current) return;
                    if (state == Player.STATE_READY) setPlaybackStatus("");
                    if (state == Player.STATE_BUFFERING) setPlaybackStatus("Buffering…");
                    if (state == Player.STATE_ENDED) playbackFailed("Playback finished.");
                }

                @Override public void onPlayerError(PlaybackException error) {
                    if (player == current) playbackFailed("Playback failed (" + error.getErrorCodeName() + ").");
                }
            });
            current.setMediaItem(item.build());
            current.prepare();
            current.play();
            if (result.hasLease()) renewPlayback();
        } catch (RuntimeException error) {
            playbackFailed("The tablet could not open the video player.");
        }
    }

    private void renewPlayback() {
        RokuApi requestApi = sourceApi;
        RokuApi.Session requestSession = session;
        if (requestApi == null || requestSession == null || !requestSession.hasLease()) return;
        NETWORK.execute(() -> {
            try {
                boolean active = requestApi.heartbeat(requestSession);
                runOnUiThread(() -> {
                    if (session != requestSession) return;
                    if (active) main.postDelayed(heartbeat, HEARTBEAT_INTERVAL_MS);
                    else playbackFailed("The playback session expired. Tap Retry to reconnect.");
                });
            } catch (IOException ignored) {
                runOnUiThread(() -> {
                    if (session == requestSession) main.postDelayed(heartbeat, 5_000);
                });
            }
        });
    }

    private void playbackFailed(String reason) {
        releasePlayback();
        setPlaybackStatus(reason);
        retry.setVisibility(View.VISIBLE);
    }

    private void setPlaybackStatus(String status) {
        playbackStatus.setText(status);
        playbackStatus.setVisibility(status.isEmpty() ? View.GONE : View.VISIBLE);
        if (!status.isEmpty() || livePlaybackTouch.getVisibility() == View.VISIBLE) {
            showPlaybackControls();
        } else {
            playbackControls.setVisibility(playerView.isControllerFullyVisible() ? View.VISIBLE : View.GONE);
        }
    }

    private void showPlaybackControls() {
        main.removeCallbacks(hidePlaybackControls);
        playbackControls.setVisibility(View.VISIBLE);
        if (playbackStatus.getVisibility() == View.GONE) {
            main.postDelayed(hidePlaybackControls, PLAYBACK_CONTROLS_TIMEOUT_MS);
        }
    }

    private void setFullscreenPlayback(boolean fullscreen) {
        if (Build.VERSION.SDK_INT >= 30) {
            WindowInsetsController controller = getWindow().getInsetsController();
            if (controller == null) return;
            if (fullscreen) {
                controller.setSystemBarsBehavior(WindowInsetsController.BEHAVIOR_SHOW_TRANSIENT_BARS_BY_SWIPE);
                controller.hide(WindowInsets.Type.statusBars() | WindowInsets.Type.navigationBars());
            } else {
                controller.show(WindowInsets.Type.statusBars() | WindowInsets.Type.navigationBars());
            }
            return;
        }
        View decor = getWindow().getDecorView();
        int flags = View.SYSTEM_UI_FLAG_IMMERSIVE_STICKY | View.SYSTEM_UI_FLAG_FULLSCREEN
                | View.SYSTEM_UI_FLAG_HIDE_NAVIGATION;
        int visibility = decor.getSystemUiVisibility();
        decor.setSystemUiVisibility(fullscreen ? visibility | flags : visibility & ~flags);
    }

    private void closePlayback() {
        releasePlayback();
        showingPlayer = false;
        main.removeCallbacks(hidePlaybackControls);
        setFullscreenPlayback(false);
        setRequestedOrientation(guideOrientation);
        playbackView.setVisibility(View.GONE);
        guideView.setVisibility(View.VISIBLE);
        filterGuide();
    }

    private void releasePlayback() {
        playbackGeneration++;
        main.removeCallbacks(heartbeat);
        if (player != null) {
            ExoPlayer previous = player;
            player = null;
            playerView.setPlayer(null);
            previous.release();
        }
        if (session != null) {
            stopSession(sourceApi, session);
            sourceApi = null;
            session = null;
        }
    }

    private static void stopSession(RokuApi source, RokuApi.Session previous) {
        if (source == null || !previous.hasLease()) return;
        PLAYBACK_REQUESTS.execute(() -> sendStop(source, previous));
    }

    private static void sendStop(RokuApi source, RokuApi.Session previous) {
        try {
            source.stop(previous);
        } catch (IOException ignored) {
            // The existing backend expires abandoned playback sessions.
        }
    }

    @Override public void onBackPressed() {
        if (showingPlayer) closePlayback();
        else super.onBackPressed();
    }

    @Override protected void onStart() {
        super.onStart();
        main.postDelayed(refreshSchedule, GUIDE_REFRESH_MS);
    }

    @Override protected void onStop() {
        super.onStop();
        main.removeCallbacks(refreshSchedule);
        if (showingPlayer) closePlayback();
    }

    @Override protected void onDestroy() {
        destroyed = true;
        main.removeCallbacks(hidePlaybackControls);
        releasePlayback();
        super.onDestroy();
    }

    private String programmeTime(long epoch) {
        return android.text.format.DateFormat.getTimeFormat(this).format(new Date(epoch * 1000));
    }

    private static String message(IOException error, String fallback) {
        if (error instanceof RokuApi.ResponseException) return error.getMessage();
        return fallback;
    }

    private LinearLayout vertical() {
        LinearLayout view = new LinearLayout(this);
        view.setOrientation(LinearLayout.VERTICAL);
        return view;
    }

    private LinearLayout horizontal() {
        LinearLayout view = new LinearLayout(this);
        view.setOrientation(LinearLayout.HORIZONTAL);
        return view;
    }

    private TextView label(String value, int size, int color) {
        TextView view = new TextView(this);
        view.setText(value);
        view.setTextSize(size);
        view.setTextColor(color);
        return view;
    }

    private Button button(String title) {
        Button button = new Button(this);
        button.setText(title);
        button.setAllCaps(false);
        button.setMinimumHeight(dp(48));
        return button;
    }

    private GradientDrawable rounded(int color, int radius) {
        GradientDrawable background = new GradientDrawable();
        background.setColor(color);
        background.setCornerRadius(dp(radius));
        return background;
    }

    private int dp(int value) {
        return Math.round(value * getResources().getDisplayMetrics().density);
    }
}
