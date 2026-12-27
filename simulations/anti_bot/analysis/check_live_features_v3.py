from math import isclose
from random import Random
from time import perf_counter
from unittest.mock import patch

from apps.anti_bot.live_features import (
    LiveDay,
    BATTLE_ACTIONS,
    BATTLE_PREFIXES,
    extract_window,
)

from apps.anti_bot.live_volume import (
    VOLUME_KEYS,
    volume_vector,
)

from .. import simulator_v3
from ..dataset_v3 import PROFILES
from ..observation_v3 import EventType, ActionResult
from ..temporal.order_v3 import is_normal_request

from ..temporal.transition_v3 import (
    TransitionStreamingCollector,
)

from ..temporal.unified_features_v3 import (
    extract_unified_features,
)


class ReplayCollector(TransitionStreamingCollector):

    def __init__(self):
        super().__init__()
        self.live_day = LiveDay()

    def consume(self, event, *, transport_only=False):
        super().consume(event, transport_only=transport_only)

        if event.event_type != EventType.REQUEST:
            return

        accepted = None

        if event.action in BATTLE_ACTIONS:
            if is_normal_request(event, transport_only):
                accepted = event.action
            elif event.result != ActionResult.REJECTED:
                raise AssertionError(
                    "Battle request semantics differ from live projection"
                )

        self.live_day.add_request(
            event.timestamp,
            accepted_battle=accepted,
        )


def require(condition, message):
    if not condition:
        raise AssertionError(message)


def compare(expected, actual):
    require(expected.keys() == actual.keys(), "Feature key mismatch")

    for name, value in expected.items():

        other = actual[name]

        if value is None or other is None:
            require(value is other, f"Missing value mismatch: {name}")
        else:
            require(
                isclose(
                    value,
                    other,
                    rel_tol=1e-10,
                    abs_tol=1e-10,
                ),
                f"Feature mismatch: {name}: {value} != {other}",
            )


def check_boundaries():
    days = [LiveDay() for _ in range(14)]

    result = extract_window(
        days, observation_complete=True
    )

    require(len(result) == 318, "Empty schema mismatch")

    require(
        all(result[name] == 0 for name in VOLUME_KEYS),
        "Empty volume mismatch",
    )

    require(
        all(
            value is None
            for name, value in result.items()
            if name.startswith(BATTLE_PREFIXES)
        ),
        "Empty battle data interpreted as observed",
    )

    for window, complete in (
        (days[:7], True),
        (days, False),
    ):
        try:
            extract_window(
                window, observation_complete=complete
            )
        except ValueError:
            pass
        else:
            raise AssertionError("Incomplete window accepted")

    day = LiveDay()

    day.add_request(100, accepted_battle="exploration")
    day.add_request(101)
    day.add_request(140, accepted_battle="exploration")

    require(day.requests == 3, "Request count mismatch")
    require(day.battle_operations == 2, "Battle count mismatch")
    require(day.conservation_valid, "Invalid observation")

    intervals = day.temporal.action_intervals["exploration"]

    require(intervals.count == 1, "Rejected request entered timing")
    require(intervals.mean == 40, "Accepted timing mismatch")

    print("[PASS] Empty data, incomplete windows and rejected operations")


def main():
    started = perf_counter()

    check_boundaries()

    profiles = {profile.model_id: profile for profile in PROFILES}

    selected = (
        "P02",
        "P06",
        "B01",
        "B05",
        "B07",
    )

    print("\n========== PROJECTION EQUIVALENCE ==========")

    total_requests = 0

    for index, name in enumerate(selected):

        with patch.object(
            simulator_v3,
            "SafeStreamingCollector",
            ReplayCollector,
        ):
            observations = simulator_v3.simulate_player_v3(
                profiles[name],
                Random(20261230 + index),
                days=14,
                include_independent=True,
                include_fishing=True,
                protect_fishing_start=False,
                asset_fault_model=None,
            )

        require(
            all(day.events_complete for day in observations),
            "Incomplete source simulation",
        )

        projected = tuple(
            day.collector.live_day
            for day in observations
        )

        for original, live in zip(observations, projected):
            require(
                original.total_requests == live.requests,
                "Request conservation failure",
            )

            require(
                original.collector.hourly_requests
                == live.hourly_requests,
                "Hourly count mismatch",
            )

        reference = extract_unified_features(observations)

        volume = volume_vector(
            [day.total_requests for day in observations],
            sum(
                sum(n > 0 for n in day.collector.hourly_requests)
                for day in observations
            ),
            max(
                sum(n > 0 for n in day.collector.hourly_requests)
                for day in observations
            ),
        )

        expected = dict(zip(VOLUME_KEYS, volume))

        expected.update({
            name: value
            for name, value in reference.behavior.items()
            if name.startswith(BATTLE_PREFIXES)
        })

        actual = extract_window(
            projected,
            observation_complete=True,
        )

        compare(expected, actual)

        requests = sum(day.requests for day in projected)
        total_requests += requests

        print(
            f"[PASS] {name} | "
            f"days=14 | "
            f"features={len(actual)} | "
            f"requests={requests:,}"
        )

    print("\n========== SUMMARY ==========")
    print("Feature schema: 318")
    print("Tested models:", len(selected))
    print("Observation days:", len(selected) * 14)
    print("Requests:", total_requests)
    print("Projection equivalence: PASS")
    print("Actual production log validation: PENDING")
    print("Live inference: DISABLED")
    print(f"Elapsed: {perf_counter()-started:.2f}s")
    print("ALL LIVE FEATURE CHECKS PASSED")


if __name__ == "__main__":
    main()
