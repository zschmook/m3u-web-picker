package local.m3utv.android;

import org.junit.Test;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertNull;
import static org.junit.Assert.assertTrue;

public final class GuideTimelineTest {
    @Test public void roundsTheGuideWindowToHalfHoursAndPositionsProgrammeBoundaries() {
        GuideTimeline timeline = new GuideTimeline(4500, 2);

        assertEquals(3600, timeline.start);
        assertEquals(12600, timeline.end);
        assertEquals(5, timeline.slotCount());
        assertEquals(90, timeline.position(4500, 180));
        assertEquals(180, timeline.position(5400, 180));
        assertTrue(timeline.includes(3600));
        assertFalse(timeline.includes(12600));
    }

    @Test public void clipsProgrammeBlocksAtTheWindowAndPreviousProgramme() {
        GuideTimeline timeline = new GuideTimeline(4500, 2);

        GuideTimeline.Span opening = timeline.visibleSpan(3000, 5400, timeline.start);
        assertEquals(3600, opening.start);
        assertEquals(5400, opening.end);
        GuideTimeline.Span closing = timeline.visibleSpan(5000, 13000, opening.end);
        assertEquals(5400, closing.start);
        assertEquals(12600, closing.end);
        assertNull(timeline.visibleSpan(12600, 14000, closing.end));
    }
}
