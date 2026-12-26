from ..streaming_v3_safe import SafeStreamingCollector

from .order_v3 import is_normal_request

from .optimized_pairs_v3 import (
    OptimizedPairStreamingCollector,
)


class OptimizedEventStreamingCollector(
    OptimizedPairStreamingCollector
):

    def consume(self, event, *, transport_only=False):

        self.temporal.consume(
            event,
            transport_only=transport_only,
        )

        SafeStreamingCollector.consume(
            self,
            event,
            transport_only=transport_only,
        )

        if not is_normal_request(
            event,
            transport_only=transport_only,
        ):
            return

        timestamp = event.timestamp
        action = event.action

        self.autocorrelation.consume(
            timestamp,
            action,
        )

        self.repetition.consume(
            timestamp,
            action,
        )
