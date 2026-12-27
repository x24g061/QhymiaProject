from collections import defaultdict
from dataclasses import dataclass
from random import Random
from time import perf_counter

from .. import simulator_v3
from ..streaming_v3_safe import SafeStreamingCollector
from ..observation_v3 import ActionResult, EventType
from ..dataset_v3 import PROFILES
from ..features_a9 import extract_a9_features


@dataclass
class OrderStatistics:
    count: int = 0
    inversions: int = 0
    equal_times: int = 0
    max_backward: float = 0.0
    total_backward: float = 0.0
    last: float | None = None
    high_water: float | None = None

    def consume(self, timestamp):
        self.count += 1

        if self.last is not None:
            difference = timestamp - self.last

            if difference < 0:
                self.inversions += 1
                self.total_backward += -difference

            elif difference == 0:
                self.equal_times += 1

        if self.high_water is not None:
            self.max_backward = max(
                self.max_backward,
                self.high_water - timestamp,
            )

        self.high_water = (
            timestamp
            if self.high_water is None
            else max(self.high_water, timestamp)
        )

        self.last = timestamp


class TemporalAuditCollector(SafeStreamingCollector):

    def __init__(self):
        super().__init__()
        self.order = defaultdict(OrderStatistics)

    def consume(self, event, *, transport_only=False):
        timestamp = event.timestamp

        self.order["all_events"].consume(timestamp)

        if event.event_type == EventType.REQUEST:

            self.order["all_requests"].consume(timestamp)

            if (
                not transport_only
                and not event.is_retry
                and not event.is_parallel
                and event.result != ActionResult.REJECTED
            ):
                self.order["normal_requests"].consume(
                    timestamp
                )

                self.order[
                    f"action_{event.action}"
                ].consume(timestamp)

        super().consume(
            event,
            transport_only=transport_only,
        )


def require(condition, message):
    if not condition:
        raise AssertionError(message)


def merge(target, source):
    target.count += source.count
    target.inversions += source.inversions
    target.equal_times += source.equal_times

    target.max_backward = max(
        target.max_backward,
        source.max_backward,
    )

    target.total_backward += source.total_backward


def check_logic():
    stats = OrderStatistics()

    for timestamp in (1, 2, 2, 1, 3):
        stats.consume(timestamp)

    require(stats.count == 5, "Count mismatch")
    require(stats.inversions == 1, "Inversion mismatch")
    require(stats.equal_times == 1, "Tie mismatch")
    require(stats.max_backward == 1, "Backward mismatch")

    print("[PASS] Order statistics logic")


def main():
    started = perf_counter()

    check_logic()

    totals = defaultdict(OrderStatistics)

    players = 0
    days = 0
    events = 0
    requests = 0
    operations = 0

    original = simulator_v3.SafeStreamingCollector

    simulator_v3.SafeStreamingCollector = (
        TemporalAuditCollector
    )

    try:
        for profile in PROFILES:

            model_stats = defaultdict(OrderStatistics)

            for seed in (127, 939):

                observations = (
                    simulator_v3.simulate_player_v3(
                        profile,
                        Random(seed),
                        days=7,
                        include_independent=True,
                        include_fishing=True,
                        protect_fishing_start=False,
                    )
                )

                features = extract_a9_features(
                    observations
                )

                require(
                    len(features.behavior) == 57,
                    "Behavior schema mismatch",
                )

                require(
                    len(features.context) == 32,
                    "Context schema mismatch",
                )

                require(
                    len(features.asset) == 58,
                    "Asset schema mismatch",
                )

                players += 1

                for day in observations:

                    collector = day.collector

                    require(
                        day.events_complete,
                        "Incomplete observation",
                    )

                    require(
                        collector.order["all_events"].count
                        == day.total_events,
                        "Event count mismatch",
                    )

                    require(
                        collector.order["all_requests"].count
                        == day.total_requests,
                        "Request count mismatch",
                    )

                    normal_count = collector.order[
                        "normal_requests"
                    ].count

                    action_count = sum(
                        stats.count
                        for key, stats in collector.order.items()
                        if key.startswith("action_")
                    )

                    require(
                        normal_count == action_count,
                        "Action count mismatch",
                    )

                    require(
                        normal_count <= day.total_operations,
                        "Normal request count mismatch",
                    )

                    days += 1
                    events += day.total_events
                    requests += day.total_requests
                    operations += day.total_operations

                    for key, stats in collector.order.items():
                        merge(totals[key], stats)
                        merge(model_stats[key], stats)

            normal = model_stats["normal_requests"]

            print(
                f"[PASS] {profile.model_id} "
                f"requests={normal.count:,} "
                f"inversions={normal.inversions:,} "
                f"max_backward={normal.max_backward:.6f}s",
                flush=True,
            )

    finally:
        simulator_v3.SafeStreamingCollector = original

    require(players == 72, "Player count mismatch")
    require(days == 504, "Day count mismatch")

    print("\n========== ORDER SUMMARY ==========")

    for key, stats in sorted(totals.items()):

        rate = (
            stats.inversions / stats.count
            if stats.count else 0
        )

        print(f"\n{key}")
        print(f"  Observations: {stats.count:,}")
        print(f"  Inversions: {stats.inversions:,}")
        print(f"  Inversion rate: {rate:.8%}")
        print(f"  Equal timestamps: {stats.equal_times:,}")
        print(
            f"  Maximum backward: "
            f"{stats.max_backward:.9f}s"
        )
        print(
            f"  Total adjacent backward: "
            f"{stats.total_backward:.9f}s"
        )

    print("\n========== FINAL SUMMARY ==========")
    print(f"Players: {players:,}")
    print(f"Days: {days:,}")
    print(f"Events: {events:,}")
    print(f"Requests: {requests:,}")
    print(f"Operations: {operations:,}")
    print("Raw events retained: 0")
    print("Existing feature schema: 147")
    print(f"Elapsed: {perf_counter()-started:.3f}s")
    print("ALL EVENT ORDER AUDIT CHECKS PASSED")


if __name__ == "__main__":
    main()
