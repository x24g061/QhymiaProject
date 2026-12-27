from dataclasses import dataclass, field
from heapq import heappush, heappop
from math import isfinite


@dataclass
class NetworkEventQueue:

    _heap: list = field(default_factory=list)
    _sequence: int = 0

    scheduled_count: int = 0
    emitted_count: int = 0
    peak_pending: int = 0

    watermark: float = float("-inf")

    @property
    def pending_count(self):
        return len(self._heap)

    def schedule(self, event):

        timestamp = event.timestamp

        if not isfinite(timestamp):
            raise ValueError("Invalid timestamp")

        if timestamp < self.watermark:
            raise ValueError(
                "Cannot schedule an event in the past"
            )

        heappush(
            self._heap,
            (
                timestamp,
                self._sequence,
                event,
            ),
        )

        self._sequence += 1
        self.scheduled_count += 1

        self.peak_pending = max(
            self.peak_pending,
            len(self._heap),
        )

    def drain_until(self, timestamp, sink):

        if not isfinite(timestamp):
            raise ValueError("Invalid timestamp")

        if timestamp < self.watermark:
            raise ValueError(
                "Cannot move time backwards"
            )

        while (
            self._heap
            and self._heap[0][0] <= timestamp
        ):

            event_time, _, event = heappop(
                self._heap
            )

            self.watermark = event_time

            sink(event)

            self.emitted_count += 1

        self.watermark = timestamp

    def drain_before(self, timestamp, sink):

        if not isfinite(timestamp):
            raise ValueError("Invalid timestamp")

        if timestamp < self.watermark:
            raise ValueError(
                "Cannot move time backwards"
            )

        while (
            self._heap
            and self._heap[0][0] < timestamp
        ):

            self.drain_until(
                self._heap[0][0],
                sink,
            )

        self.watermark = timestamp

    def flush(self, sink):

        while self._heap:

            self.drain_until(
                self._heap[0][0],
                sink,
            )

    def pending_events(self):

        return tuple(
            event
            for _, _, event in sorted(self._heap)
        )
