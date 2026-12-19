package local.m3utv.android;

import static android.view.ViewGroup.LayoutParams.MATCH_PARENT;
import static android.view.ViewGroup.LayoutParams.WRAP_CONTENT;

import android.content.Context;
import android.content.res.ColorStateList;
import android.graphics.Color;
import android.graphics.Typeface;
import android.graphics.drawable.ColorDrawable;
import android.graphics.drawable.GradientDrawable;
import android.graphics.drawable.RippleDrawable;
import android.text.TextUtils;
import android.view.Gravity;
import android.view.MotionEvent;
import android.view.View;
import android.view.ViewConfiguration;
import android.view.ViewGroup;
import android.widget.AbsListView;
import android.widget.BaseAdapter;
import android.widget.Button;
import android.widget.FrameLayout;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.ListView;
import android.widget.TextView;

import java.text.DateFormat;
import java.util.ArrayList;
import java.util.Collections;
import java.util.Date;
import java.util.List;
import java.util.Locale;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

final class ScheduleGuide extends LinearLayout {
    interface SelectionListener {
        void select(RokuApi.Channel channel, RokuApi.Programme programme);
    }

    private static final int INK = 0xfff0f4fa;
    private static final int MUTED = 0xffadbbce;
    private static final int ACCENT = 0xffb6ea74;
    private static final int STATION_SURFACE = 0xff1c2a3e;
    private static final int PROGRAMME_SURFACE = 0xff1b2739;
    private static final int LIVE_SURFACE = 0xff293a40;
    private static final Pattern LEAGUE = Pattern.compile("\\b(NBA G LEAGUE|UEFA CHAMPIONS LEAGUE|"
            + "PREMIER LEAGUE|FORMULA [123E]|PGA TOUR|LPGA TOUR|LA LIGA|LIV GOLF|INDYCAR|WNBA|NBA|NFL|NHL|"
            + "MLB|MILB|NWSL|MLS|NCAA|UFC|WWE|AEW|OLYMPICS|MOTOGP)\\b", Pattern.CASE_INSENSITIVE);
    private static final Pattern COLLEGE_SPORT = Pattern.compile("\\bCollege (Football|Basketball|Hockey|Baseball|"
            + "Softball|Volleyball|Lacrosse|Soccer|Wrestling)\\b", Pattern.CASE_INSENSITIVE);

    private final SelectionListener selection;
    private final ChannelArtwork artwork = new ChannelArtwork();
    private final DateFormat clock;
    private final DateFormat calendarDate;
    private final int stationWidth;
    private final int slotWidth;
    private final int rowHeight;
    private final int touchSlop;
    private final LinearLayout controls;
    private final FrameLayout clockTrack;
    private final TextView day;
    private final Button earlier;
    private final Button later;
    private final ListView list;
    private final GuideAdapter adapter = new GuideAdapter();

    private GuideTimeline timeline;
    private String server = "";
    private long now;
    private int offset;
    private int displayedDateSlot = -1;
    private float touchX;
    private float touchY;
    private int initialOffset;
    private boolean canDragTime;
    private boolean draggingTime;

    ScheduleGuide(Context context, SelectionListener selection) {
        super(context);
        this.selection = selection;
        clock = android.text.format.DateFormat.getTimeFormat(context);
        calendarDate = android.text.format.DateFormat.getMediumDateFormat(context);
        stationWidth = dp(150);
        slotWidth = dp(174);
        rowHeight = dp(72);
        touchSlop = ViewConfiguration.get(context).getScaledTouchSlop();
        setOrientation(VERTICAL);

        controls = new LinearLayout(context);
        controls.setGravity(Gravity.CENTER_VERTICAL);
        day = text("", 14, MUTED);
        day.setSingleLine(true);
        day.setEllipsize(TextUtils.TruncateAt.END);
        controls.addView(day, new LayoutParams(0, WRAP_CONTENT, 1));
        earlier = navigationButton("Earlier", () -> panTo(offset - pageWidth()));
        navigationButton("Now", this::moveToNow);
        later = navigationButton("Later", () -> panTo(offset + pageWidth()));
        addView(controls, new LayoutParams(MATCH_PARENT, WRAP_CONTENT));

        LinearLayout header = new LinearLayout(context);
        header.setBackgroundColor(STATION_SURFACE);
        TextView stationHeading = text("Channels", 14, INK);
        stationHeading.setGravity(Gravity.CENTER_VERTICAL);
        stationHeading.setPadding(dp(10), 0, 0, 0);
        stationHeading.setTypeface(Typeface.DEFAULT, Typeface.BOLD);
        header.addView(stationHeading, new LayoutParams(stationWidth, MATCH_PARENT));
        FrameLayout clockViewport = new FrameLayout(context);
        clockTrack = new FrameLayout(context);
        clockViewport.addView(clockTrack, new FrameLayout.LayoutParams(0, MATCH_PARENT));
        header.addView(clockViewport, new LayoutParams(0, MATCH_PARENT, 1));
        addView(header, new LayoutParams(MATCH_PARENT, dp(37)));

        list = new ListView(context);
        list.setItemsCanFocus(true);
        list.setDivider(null);
        list.setSelector(new ColorDrawable(Color.TRANSPARENT));
        list.setAdapter(adapter);
        addView(list, new LayoutParams(MATCH_PARENT, 0, 1));
        setVisibility(GONE);
    }

    void clear() {
        adapter.rows = Collections.emptyList();
        adapter.notifyDataSetChanged();
        timeline = null;
        offset = 0;
        setVisibility(GONE);
    }

    void show(String server, RokuApi.Guide guide, List<RokuApi.Channel> channels, long now) {
        GuideTimeline previous = timeline;
        this.server = server;
        this.now = now;
        timeline = new GuideTimeline(guide.serverTime, guide.windowHours);
        if (previous == null || previous.start != timeline.start || previous.end != timeline.end) {
            buildClock();
            offset = previous == null ? currentSlotOffset()
                    : offset + timeline.position(previous.start, slotWidth);
            displayedDateSlot = -1;
        }
        adapter.rows = channels;
        setVisibility(channels.isEmpty() ? GONE : VISIBLE);
        adapter.notifyDataSetChanged();
        panTo(offset);
    }

    private void moveToNow() {
        if (timeline != null) panTo(currentSlotOffset());
    }

    private int currentSlotOffset() {
        return timeline.position((now / GuideTimeline.SLOT_SECONDS) * GuideTimeline.SLOT_SECONDS, slotWidth);
    }

    private Button navigationButton(String name, Runnable action) {
        Button button = new Button(getContext());
        button.setText(name);
        button.setAllCaps(false);
        button.setMinHeight(dp(48));
        button.setOnClickListener(view -> action.run());
        controls.addView(button, new LayoutParams(WRAP_CONTENT, WRAP_CONTENT));
        return button;
    }

    private void buildClock() {
        clockTrack.removeAllViews();
        FrameLayout.LayoutParams trackLayout = (FrameLayout.LayoutParams) clockTrack.getLayoutParams();
        trackLayout.width = timeline.slotCount() * slotWidth;
        clockTrack.setLayoutParams(trackLayout);
        for (int slot = 0; slot < timeline.slotCount(); slot++) {
            TextView tick = text(time(timeline.start + slot * GuideTimeline.SLOT_SECONDS), 13, INK);
            tick.setGravity(Gravity.CENTER_VERTICAL);
            tick.setPadding(dp(10), 0, 0, 0);
            FrameLayout.LayoutParams position = new FrameLayout.LayoutParams(slotWidth, MATCH_PARENT);
            position.leftMargin = slot * slotWidth;
            clockTrack.addView(tick, position);
        }
    }

    private int pageWidth() {
        return Math.max(slotWidth, (getWidth() - stationWidth) / slotWidth * slotWidth);
    }

    private void panTo(int requested) {
        if (timeline == null) return;
        int viewport = Math.max(0, getWidth() - stationWidth);
        int last = Math.max(0, timeline.slotCount() * slotWidth - viewport);
        offset = Math.max(0, Math.min(last, requested));
        clockTrack.setTranslationX(-offset);
        for (int i = 0; i < list.getChildCount(); i++) {
            View child = list.getChildAt(i);
            if (child instanceof GuideRow) ((GuideRow) child).track.setTranslationX(-offset);
        }
        earlier.setEnabled(offset > 0);
        later.setEnabled(offset < last);
        int firstSlot = offset / slotWidth;
        if (displayedDateSlot != firstSlot) {
            displayedDateSlot = firstSlot;
            long firstTime = timeline.start + firstSlot * GuideTimeline.SLOT_SECONDS;
            day.setText(calendarDate.format(new Date(firstTime * 1000)));
        }
    }

    @Override protected void onSizeChanged(int width, int height, int oldWidth, int oldHeight) {
        super.onSizeChanged(width, height, oldWidth, oldHeight);
        panTo(offset);
    }

    @Override public boolean onInterceptTouchEvent(MotionEvent event) {
        switch (event.getActionMasked()) {
            case MotionEvent.ACTION_DOWN:
                touchX = event.getX();
                touchY = event.getY();
                initialOffset = offset;
                canDragTime = touchX >= stationWidth && touchY >= controls.getBottom();
                draggingTime = false;
                break;
            case MotionEvent.ACTION_MOVE:
                float horizontal = event.getX() - touchX;
                if (canDragTime && Math.abs(horizontal) > touchSlop
                        && Math.abs(horizontal) > Math.abs(event.getY() - touchY)) {
                    draggingTime = true;
                    panTo(initialOffset - Math.round(horizontal));
                    return true;
                }
                break;
            case MotionEvent.ACTION_UP:
            case MotionEvent.ACTION_CANCEL:
                canDragTime = false;
                draggingTime = false;
                break;
            default:
                break;
        }
        return super.onInterceptTouchEvent(event);
    }

    @Override public boolean onTouchEvent(MotionEvent event) {
        if (!draggingTime) return super.onTouchEvent(event);
        if (event.getActionMasked() == MotionEvent.ACTION_MOVE) {
            panTo(initialOffset + Math.round(touchX - event.getX()));
        } else if (event.getActionMasked() == MotionEvent.ACTION_UP
                || event.getActionMasked() == MotionEvent.ACTION_CANCEL) {
            draggingTime = false;
            canDragTime = false;
        }
        return true;
    }

    private String time(long epoch) {
        return clock.format(new Date(epoch * 1000));
    }

    private TextView text(String value, int size, int color) {
        TextView view = new TextView(getContext());
        view.setText(value);
        view.setTextSize(size);
        view.setTextColor(color);
        return view;
    }

    private RippleDrawable tile(int color) {
        GradientDrawable shape = new GradientDrawable();
        shape.setColor(color);
        shape.setCornerRadius(dp(5));
        return new RippleDrawable(ColorStateList.valueOf(0x4486b3d7), shape, null);
    }

    private int dp(int value) {
        return Math.round(value * getResources().getDisplayMetrics().density);
    }

    private final class GuideAdapter extends BaseAdapter {
        private List<RokuApi.Channel> rows = Collections.emptyList();

        @Override public int getCount() { return rows.size(); }
        @Override public RokuApi.Channel getItem(int position) { return rows.get(position); }
        @Override public long getItemId(int position) { return position; }

        @Override public View getView(int position, View convertView, ViewGroup parent) {
            GuideRow row = convertView instanceof GuideRow ? (GuideRow) convertView : new GuideRow();
            row.bind(getItem(position));
            return row;
        }
    }

    private final class GuideRow extends LinearLayout {
        final FrameLayout track;
        final LinearLayout station;
        final ImageView logo;
        final TextView number;
        final TextView name;

        GuideRow() {
            super(ScheduleGuide.this.getContext());
            setLayoutParams(new AbsListView.LayoutParams(MATCH_PARENT, rowHeight));

            station = new LinearLayout(getContext());
            station.setGravity(Gravity.CENTER_VERTICAL);
            station.setPadding(dp(8), 0, dp(8), 0);
            station.setBackground(tile(STATION_SURFACE));
            station.setFocusable(true);
            logo = new ImageView(getContext());
            logo.setScaleType(ImageView.ScaleType.FIT_CENTER);
            station.addView(logo, new LayoutParams(dp(43), dp(39)));
            LinearLayout stationText = new LinearLayout(getContext());
            stationText.setOrientation(VERTICAL);
            stationText.setPadding(dp(7), 0, 0, 0);
            number = text("", 12, ACCENT);
            name = text("", 13, INK);
            name.setTypeface(Typeface.DEFAULT, Typeface.BOLD);
            name.setMaxLines(2);
            name.setEllipsize(TextUtils.TruncateAt.END);
            stationText.addView(number, new LayoutParams(MATCH_PARENT, WRAP_CONTENT));
            stationText.addView(name, new LayoutParams(MATCH_PARENT, WRAP_CONTENT));
            station.addView(stationText, new LayoutParams(0, WRAP_CONTENT, 1));
            LayoutParams stationPosition = new LayoutParams(stationWidth, MATCH_PARENT);
            stationPosition.bottomMargin = dp(3);
            addView(station, stationPosition);

            FrameLayout viewport = new FrameLayout(getContext());
            track = new FrameLayout(getContext());
            viewport.addView(track, new FrameLayout.LayoutParams(0, MATCH_PARENT));
            addView(viewport, new LayoutParams(0, MATCH_PARENT, 1));
        }

        void bind(RokuApi.Channel channel) {
            number.setText(channel.number);
            number.setVisibility(channel.number.isEmpty() ? GONE : VISIBLE);
            name.setText(channel.name);
            station.setContentDescription((channel.number + " " + channel.name).trim());
            station.setOnClickListener(view -> selection.select(channel, null));
            artwork.show(logo, server, channel.logo,
                    channel.sports ? R.drawable.ic_guide_sports : R.drawable.m3u_tv);

            track.removeAllViews();
            FrameLayout.LayoutParams layout = (FrameLayout.LayoutParams) track.getLayoutParams();
            layout.width = timeline.slotCount() * slotWidth;
            track.setLayoutParams(layout);
            long previousEnd = timeline.start;
            for (RokuApi.Programme programme : channel.programmes) {
                GuideTimeline.Span span = timeline.visibleSpan(programme.start, programme.end, previousEnd);
                if (span == null) continue;
                previousEnd = span.end;
                int x = timeline.position(span.start, slotWidth);
                int width = timeline.position(span.end, slotWidth) - x;
                if (width <= dp(3)) continue;
                boolean current = programme.start <= now && now < programme.end;
                FrameLayout.LayoutParams position = new FrameLayout.LayoutParams(width - dp(3), rowHeight - dp(3));
                position.leftMargin = x + dp(3);
                track.addView(programmeView(channel, programme, current, width), position);
            }
            if (timeline.includes(now)) {
                View line = new View(getContext());
                line.setBackgroundColor(0xb0b6ea74);
                line.setImportantForAccessibility(IMPORTANT_FOR_ACCESSIBILITY_NO);
                FrameLayout.LayoutParams position = new FrameLayout.LayoutParams(dp(2), rowHeight - dp(3));
                position.leftMargin = timeline.position(now, slotWidth);
                track.addView(line, position);
            }
            track.setTranslationX(-offset);
        }

        private View programmeView(RokuApi.Channel channel, RokuApi.Programme programme, boolean current, int width) {
            LinearLayout cell = new LinearLayout(getContext());
            cell.setGravity(Gravity.CENTER_VERTICAL);
            cell.setPadding(dp(8), dp(4), dp(7), dp(4));
            cell.setBackground(tile(current ? LIVE_SURFACE : PROGRAMME_SURFACE));
            cell.setOnClickListener(view -> selection.select(channel, programme));
            cell.setFocusable(true);
            String timeRange = time(programme.start) + " – " + time(programme.end);
            Matcher match = LEAGUE.matcher(programme.title + " " + programme.subtitle + " " + channel.name);
            String league = match.find() ? match.group()
                    : COLLEGE_SPORT.matcher(programme.title).find() ? "NCAA" : "";
            boolean sports = !"movie".equals(programme.mediaType) && (channel.sports || !league.isEmpty());
            cell.setContentDescription(programme.title + ", " + channel.name + ", " + timeRange
                    + (current ? ", on now" : "") + (sports ? ", sports" : ""));
            if (sports && width >= dp(88)) {
                String badgePath = league.isEmpty() ? "" : "/static/icons/leagues/"
                        + league.toLowerCase(Locale.ROOT).replace(' ', '-') + ".png";
                ImageView badge = new ImageView(getContext());
                badge.setScaleType(ImageView.ScaleType.FIT_CENTER);
                badge.setImportantForAccessibility(IMPORTANT_FOR_ACCESSIBILITY_NO);
                artwork.show(badge, server, badgePath, R.drawable.ic_guide_sports);
                LayoutParams badgePosition = new LayoutParams(dp(22), dp(22));
                badgePosition.rightMargin = dp(6);
                cell.addView(badge, badgePosition);
            }
            LinearLayout info = new LinearLayout(getContext());
            info.setOrientation(VERTICAL);
            info.setImportantForAccessibility(IMPORTANT_FOR_ACCESSIBILITY_NO_HIDE_DESCENDANTS);
            TextView title = text(programme.title, 14, INK);
            title.setTypeface(Typeface.DEFAULT, Typeface.BOLD);
            title.setMaxLines(2);
            title.setEllipsize(TextUtils.TruncateAt.END);
            info.addView(title);
            if (width >= dp(74)) {
                TextView hours = text(timeRange, 11, current ? ACCENT : MUTED);
                hours.setSingleLine(true);
                hours.setEllipsize(TextUtils.TruncateAt.END);
                info.addView(hours);
            }
            cell.addView(info, new LayoutParams(0, WRAP_CONTENT, 1));
            return cell;
        }
    }
}
