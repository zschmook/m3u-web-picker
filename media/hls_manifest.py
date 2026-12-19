"""Keep receiver discontinuity epochs stable without modifying encoder input."""
from __future__ import annotations

from dataclasses import dataclass


_DISCONTINUITY = "#EXT-X-DISCONTINUITY"
_DISCONTINUITY_SEQUENCE = "#EXT-X-DISCONTINUITY-SEQUENCE:"
_MEDIA_SEQUENCE = "#EXT-X-MEDIA-SEQUENCE:"
_SEGMENT_TAGS = (
    "#EXTINF:", "#EXT-X-PROGRAM-DATE-TIME:", "#EXT-X-BYTERANGE:",
    "#EXT-X-KEY:", "#EXT-X-MAP:",
)


@dataclass(frozen=True)
class _Segment:
    sequence: int
    uri: str
    start_line: int
    markers: int

    @property
    def identity(self) -> tuple[int, str]:
        return self.sequence, self.uri


def _parse_segments(lines: list[str]) -> tuple[list[_Segment], int, int]:
    """Track each URI's first tag and cumulative discontinuity count."""
    sequence, raw_base, markers = 0, 0, 0
    header_line = 1 if lines and lines[0].strip() == "#EXTM3U" else 0
    pending_start: int | None = None
    segments: list[_Segment] = []
    for index, raw_line in enumerate(lines):
        line = raw_line.strip()
        if line.startswith(_MEDIA_SEQUENCE):
            sequence = max(0, int(line.partition(":")[2]))
            header_line = index + 1
        elif line.startswith(_DISCONTINUITY_SEQUENCE):
            raw_base = max(0, int(line.partition(":")[2]))
        elif line == _DISCONTINUITY or line.startswith(_SEGMENT_TAGS):
            if line == _DISCONTINUITY:
                markers += 1
            if pending_start is None:
                pending_start = index
        elif line and not line.startswith("#"):
            start_line = index if pending_start is None else pending_start
            segments.append(_Segment(sequence, line, start_line, markers))
            sequence += 1
            pending_start = None
    return segments, raw_base, header_line


def _anchored_epochs(segments: list[_Segment], known: dict[int, int]) -> list[int]:
    """Preserve published epochs and reconstruct any gaps between them."""
    # A growing EVENT playlist can start before our oldest remembered segment.
    # Work backwards from the first anchor using the original marker counts.
    anchors = iter(known)  # In playlist order.
    first = next(anchors)
    base = known[first] - segments[first].markers
    epochs = [max(0, base + segments[i].markers) for i in range(first)]

    next_anchor: int | None = first
    for index in range(first, len(segments)):
        if index == next_anchor:
            epochs.append(known[index])
            next_anchor = next(anchors, None)
            continue

        added_markers = segments[index].markers - segments[index - 1].markers
        epoch = epochs[-1] + added_markers
        # A redundant marker cannot advance us beyond a later known epoch.
        if next_anchor is not None:
            epoch = min(epoch, known[next_anchor])
        epochs.append(epoch)
    return epochs


def _rewrite_discontinuities(
    lines: list[str],
    header_line: int,
    segments: list[_Segment],
    epochs: list[int],
) -> str:
    """Replace only discontinuity tags, preserving every other line in order."""
    insertions: dict[int, int] = {}
    for index in range(1, len(segments)):
        count = epochs[index] - epochs[index - 1]
        if count > 0:
            insertions[segments[index].start_line] = count
    output: list[str] = []
    for index in range(len(lines) + 1):
        if index == header_line:
            output.append(f"{_DISCONTINUITY_SEQUENCE}{epochs[0]}")
        output.extend([_DISCONTINUITY] * insertions.get(index, 0))
        if index == len(lines):
            break
        line = lines[index].strip()
        if line == _DISCONTINUITY or line.startswith(_DISCONTINUITY_SEQUENCE):
            continue
        output.append(lines[index])
    return "\n".join(output) + "\n"


class HlsManifestNormalizer:
    """Normalize one session's media playlists; callers serialize access.

    FFmpeg may drop a discontinuity as its window advances, or add a leading
    marker when importing old media after recovery. Segment identities anchor
    their already-published epochs. New suffixes inherit the last anchor plus
    genuine subsequent markers. ``generation`` identifies encoder recoveries
    when no segment from the previous window survives.

    ``retain_window=False`` bounds the identity ledger for growing EVENT
    playlists. Their older entries are reconstructed from the recent anchors
    and retained internal markers instead of storing every identity forever.
    """

    def __init__(self, max_entries: int = 40, *, retain_window: bool = True) -> None:
        self.max_entries = max(1, int(max_entries))
        self.retain_window = retain_window
        self._epochs: dict[tuple[int, str], int] = {}
        self._last_epoch: int | None = None
        self._generation: int | None = None

    @property
    def tracked_segments(self) -> int:
        return len(self._epochs)

    def normalize(self, playlist: str, generation: int = 0) -> str:
        lines = playlist.splitlines()
        segments, raw_base, header_line = _parse_segments(lines)
        if not segments:
            return playlist

        epochs = self._segment_epochs(segments, raw_base, generation)
        normalized = _rewrite_discontinuities(lines, header_line, segments, epochs)
        self._remember_epochs(segments, epochs, generation)
        return normalized

    def _segment_epochs(
        self, segments: list[_Segment], raw_base: int, generation: int
    ) -> list[int]:
        known = {
            index: self._epochs[segment.identity]
            for index, segment in enumerate(segments)
            if segment.identity in self._epochs
        }
        if known:
            return _anchored_epochs(segments, known)

        # With no overlap, a restart can be the only evidence of a boundary.
        leading_markers = segments[0].markers
        first_epoch = raw_base + leading_markers
        if self._last_epoch is not None:
            generation_delta = max(0, generation - (self._generation or 0))
            boundary = generation_delta or leading_markers
            first_epoch = max(first_epoch, self._last_epoch + boundary)
        return [first_epoch + segment.markers - leading_markers for segment in segments]

    def _remember_epochs(
        self, segments: list[_Segment], epochs: list[int], generation: int
    ) -> None:
        current = {segment.identity: epoch for segment, epoch in zip(segments, epochs)}
        if not self.retain_window and len(current) > self.max_entries:
            current = dict(list(current.items())[-self.max_entries:])
        limit = max(self.max_entries, len(current))
        recent = [(key, value) for key, value in self._epochs.items() if key not in current]
        remaining = limit - len(current)
        self._epochs = dict(recent[-remaining:]) if remaining else {}
        self._epochs.update(current)
        self._last_epoch = epochs[-1]
        self._generation = generation
