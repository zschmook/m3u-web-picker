package local.m3utv.android;

final class GuideTimeline {
    static final long SLOT_SECONDS = 30 * 60;

    final long start;
    final long end;

    GuideTimeline(long serverTime, int windowHours) {
        start = (serverTime / SLOT_SECONDS) * SLOT_SECONDS;
        long cutoff = serverTime + windowHours * 3600L;
        end = ((cutoff + SLOT_SECONDS - 1) / SLOT_SECONDS) * SLOT_SECONDS;
    }

    int slotCount() {
        return (int) ((end - start) / SLOT_SECONDS);
    }

    int position(long time, int slotWidth) {
        return (int) Math.round((time - start) * (double) slotWidth / SLOT_SECONDS);
    }

    boolean includes(long time) {
        return start <= time && time < end;
    }

    Span visibleSpan(long programmeStart, long programmeEnd, long previousEnd) {
        long left = Math.max(Math.max(start, previousEnd), programmeStart);
        long right = Math.min(end, programmeEnd);
        return left < right ? new Span(left, right) : null;
    }

    static final class Span {
        final long start;
        final long end;

        Span(long start, long end) {
            this.start = start;
            this.end = end;
        }
    }
}
