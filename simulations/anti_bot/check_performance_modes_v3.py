from random import Random
from time import perf_counter
from statistics import median
import gc

from .player_models_v3 import PLAYER_PROFILES_V3
from .bot_models_v3 import BOT_PROFILES_V3
from .simulator_v3 import simulate_player_v3
from .features_a9 import extract_a9_features


PROFILES = (
    tuple(PLAYER_PROFILES_V3)
    + tuple(BOT_PROFILES_V3)
)

DAYS = 2
SEED = 20261217
REPEATS = 2


def run_mode(asset_mode):
    results = {}
    operations = 0
    requests = 0
    events = 0

    gc.collect()
    started = perf_counter()

    for index, profile in enumerate(PROFILES):
        observations = simulate_player_v3(
            profile,
            Random(SEED + index),
            days=DAYS,
            include_independent=True,
            include_fishing=True,
            protect_fishing_start=False,
            asset_fault_model=asset_mode,
        )

        features = extract_a9_features(observations)

        results[profile.model_id] = (
            features.behavior,
            features.context,
            tuple(
                (
                    day.total_operations,
                    day.total_requests,
                    day.total_events,
                    day.rewards.exp_earned,
                    day.rewards.gold_earned,
                    day.rewards.gold_spent,
                    day.rewards.items_earned,
                    day.cooldown_ready_at_end,
                )
                for day in observations
            ),
        )

        operations += sum(
            day.total_operations for day in observations
        )

        requests += sum(
            day.total_requests for day in observations
        )

        events += sum(
            day.total_events for day in observations
        )

        print(
            f"{profile.model_id}: "
            f"operations={operations:,} "
            f"elapsed={perf_counter() - started:.2f}s",
            flush=True,
        )

    elapsed = perf_counter() - started

    return elapsed, results, operations, requests, events


def main():
    print("V3 PERFORMANCE MODE COMPARISON")
    print(f"Models: {len(PROFILES)}")
    print(f"Days per player: {DAYS}")
    print(f"Repeats: {REPEATS}")

    times = {"FULL": [], "BEHAVIOR": []}
    reference = None
    counts = None

    for repeat in range(REPEATS):

        modes = (
            (("FULL", "E00"), ("BEHAVIOR", None))
            if repeat % 2 == 0
            else (("BEHAVIOR", None), ("FULL", "E00"))
        )

        for name, asset_mode in modes:
            print(f"\n=== RUN {repeat + 1}: {name} ===")

            elapsed, results, ops, reqs, events = run_mode(
                asset_mode
            )

            times[name].append(elapsed)

            if reference is None:
                reference = results
                counts = (ops, reqs, events)
            else:
                assert counts == (ops, reqs, events)

                for model_id in reference:
                    assert reference[model_id] == results[model_id], (
                        f"Result mismatch: {model_id}"
                    )

            print(f"Elapsed: {elapsed:.3f}s")
            print(f"Operations: {ops:,}")
            print(f"Requests: {reqs:,}")
            print(f"Events: {events:,}")
            print("Result consistency: PASS")

    full = median(times["FULL"])
    behavior = median(times["BEHAVIOR"])

    print("\n=== FINAL RESULTS ===")
    print(f"Full audit median: {full:.3f}s")
    print(f"Behavior only median: {behavior:.3f}s")
    print(f"Speedup: {full / behavior:.3f}x")
    print(f"Time reduction: {(1 - behavior / full) * 100:.2f}%")
    print("Behavior features: IDENTICAL")
    print("Context features: IDENTICAL")
    print("Operation counts: IDENTICAL")
    print("Request counts: IDENTICAL")
    print("Event counts: IDENTICAL")
    print("Gameplay rewards: IDENTICAL")
    print("Cooldown state: IDENTICAL")
    print("ALL CHECKS PASSED")


if __name__ == "__main__":
    main()
