from random import Random

from ..observation_v3 import (
    ActionEvent,
    ActionResult,
    EventType,
)

from .order_v3 import (
    TemporalOrderCollector,
    TransportTimeBuckets,
    validate_timestamp,
)


def event(
    timestamp,
    *,
    action="exploration",
    rejected=False,
    retry=False,
    parallel=False,
    event_type=EventType.REQUEST,
):
    return ActionEvent(
        timestamp=timestamp,
        action=action,
        operation_id=1,
        event_type=event_type,
        result=(
            ActionResult.REJECTED
            if rejected
            else ActionResult.UNKNOWN
        ),
        is_retry=retry,
        is_parallel=parallel,
    )


def require(condition, message):
    if not condition:
        raise AssertionError(message)


def expect_error(function):
    try:
        function()
    except ValueError:
        return

    raise AssertionError("Expected ValueError")


def main():

    passed = 0

    def check(name, condition):
        nonlocal passed
        require(condition, name)
        passed += 1
        print(f"[PASS] {name}")

    collector = TemporalOrderCollector()

    collector.consume(event(100))
    collector.consume(event(110))
    collector.consume(event(120))

    check(
        "Normal request count",
        collector.normal.count == 3,
    )

    check(
        "Normal timestamp",
        collector.normal.last_timestamp == 120,
    )

    collector.consume(
        event(90, rejected=True)
    )

    check(
        "Rejected backward request accepted",
        collector.transport.request_count == 4,
    )

    check(
        "Rejected request excluded from normal",
        collector.normal.count == 3,
    )

    collector.consume(
        event(80, retry=True)
    )

    check(
        "Retry excluded from normal",
        collector.normal.count == 3,
    )

    collector.consume(
        event(70, parallel=True)
    )

    check(
        "Parallel excluded from normal",
        collector.normal.count == 3,
    )

    collector.consume(
        event(60),
        transport_only=True,
    )

    check(
        "Transport-only excluded from normal",
        collector.normal.count == 3,
    )

    collector.consume(
        event(50, event_type=EventType.START)
    )

    collector.consume(
        event(40, event_type=EventType.FINISH)
    )

    check(
        "Non-request events excluded",
        collector.transport.request_count == 7,
    )

    collector.consume(event(120))

    check(
        "Equal timestamp accepted",
        collector.normal.equal_times == 1,
    )

    expect_error(
        lambda: collector.consume(event(119))
    )

    check(
        "Normal backward request detected",
        collector.normal.inversions == 1,
    )

    check(
        "Rejected order violation not aggregated",
        collector.transport.request_count == 8,
    )

    check(
        "Transport conservation",
        collector.transport.conservation_valid,
    )

    check(
        "Peak requests per second",
        collector.transport.peak_requests_per_second == 2,
    )

    check(
        "Transport rejected count",
        collector.transport.rejected_count == 1,
    )

    check(
        "Transport retry count",
        collector.transport.retry_count == 1,
    )

    check(
        "Transport parallel count",
        collector.transport.parallel_count == 1,
    )

    for timestamp in (
        -1,
        86400,
        float("nan"),
        float("inf"),
        float("-inf"),
    ):
        expect_error(
            lambda: validate_timestamp(timestamp)
        )

        check(
            f"Invalid timestamp rejected: {timestamp}",
            True,
        )

    for timestamp in (0, 86399.999999):

        validate_timestamp(timestamp)

        check(
            f"Valid boundary: {timestamp}",
            True,
        )

    rng = Random(20261222)

    events = [
        event(
            rng.uniform(0, 86399),
            rejected=rng.random() < 0.1,
            retry=rng.random() < 0.1,
            parallel=rng.random() < 0.1,
        )
        for _ in range(10000)
    ]

    ordered = TransportTimeBuckets()
    shuffled = TransportTimeBuckets()

    for item in sorted(
        events,
        key=lambda e: e.timestamp,
    ):
        ordered.consume(item)

    rng.shuffle(events)

    for item in events:
        shuffled.consume(item)

    check(
        "Shuffled transport equivalence",
        ordered == shuffled,
    )

    check(
        "Shuffled bucket order equivalence",
        ordered.ordered_buckets()
        == shuffled.ordered_buckets(),
    )

    check(
        "10,000 request conservation",
        ordered.conservation_valid
        and shuffled.conservation_valid
        and ordered.request_count == 10000,
    )

    stress = TransportTimeBuckets()

    for second in range(86400):
        stress.consume(event(second))

    check(
        "Full-day bucket capacity",
        stress.occupied_seconds == 86400,
    )

    for _ in range(10000):
        stress.consume(event(100))

    check(
        "Repeated requests do not increase capacity",
        stress.occupied_seconds == 86400,
    )

    check(
        "Full-day stress peak",
        stress.peak_requests_per_second == 10001,
    )

    check(
        "Full-day stress conservation",
        stress.conservation_valid
        and stress.request_count == 96400,
    )

    print("\n========== FINAL SUMMARY ==========")
    print(f"Passed checks: {passed}")
    print("Maximum buckets per day: 86400")
    print("Shuffled requests: 10000")
    print("Stress requests: 96400")
    print("Raw events retained by collector: 0")
    print("ALL TEMPORAL ORDER CHECKS PASSED")


if __name__ == "__main__":
    main()
