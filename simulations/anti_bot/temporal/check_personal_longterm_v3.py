from collections import Counter, defaultdict
from hashlib import sha256
from random import Random
from time import perf_counter

from .. import simulator_v3

from ..dataset_v3 import (
    PROFILES,
    source_fingerprint,
)

from .transition_v3 import (
    TransitionStreamingCollector,
)

from .personal_daily_v3 import (
    extract_daily_history,
)

from .personal_features_v3 import (
    extract_personal_features,
    evaluate_personal_days,
)

from .check_optimized_pairs_v3 import (
    EXPECTED_FINGERPRINT,
    require,
)


SELECTED = {
    "P01", "P02", "P05",
    "P06", "P14",
    "B01", "B02", "B07", "B16",
}

PERIODS = (7, 14, 21, 30)
BASE_SEEDS = (20261226, 20261227)

# 模倣型BOTとの等価性検証のため、
# 対応する正常モデルと同一シードを使用。
MIMIC_PAIRS = {
    "B07": "P02",
    "B16": "P14",
}


def make_seed(base_seed, model_id):

    identity = MIMIC_PAIRS.get(
        model_id,
        model_id,
    )

    payload = (
        f"personal-longterm:"
        f"{base_seed}:{identity}"
    ).encode()

    return int.from_bytes(
        sha256(payload).digest()[:8],
        "big",
    )


def simulate(profile, seed):

    original = (
        simulator_v3.SafeStreamingCollector
    )

    try:

        simulator_v3.SafeStreamingCollector = (
            TransitionStreamingCollector
        )

        return simulator_v3.simulate_player_v3(
            profile,
            Random(seed),
            days=30,
            include_independent=True,
            include_fishing=True,
            protect_fishing_start=False,
        )

    finally:

        simulator_v3.SafeStreamingCollector = (
            original
        )


def main():

    started = perf_counter()

    require(
        source_fingerprint()
        == EXPECTED_FINGERPRINT,
        "Source fingerprint changed",
    )

    totals = defaultdict(Counter)
    results = {}

    players = 0
    observation_days = 0
    events = 0

    print(
        "========== PERSONAL LONGTERM CHECK ==========",
        flush=True,
    )

    for base_seed in BASE_SEEDS:

        for profile in PROFILES:

            model_id = profile.model_id

            if model_id not in SELECTED:
                continue

            seed = make_seed(
                base_seed,
                model_id,
            )

            t0 = perf_counter()

            observations = simulate(
                profile,
                seed,
            )

            require(
                len(observations) == 30,
                "Observation length mismatch",
            )

            history = extract_daily_history(
                observations
            )

            evaluated = evaluate_personal_days(
                history
            )

            print(
                f"\n========== {model_id} "
                f"base_seed={base_seed} ==========",
                flush=True,
            )

            print(f"Player seed: {seed}")

            idle_days = sum(
                day.context[
                    "personal_daily_operations"
                ] == 0
                for day in history
            )

            insufficient_days = sum(
                day.context[
                    "personal_daily_operations"
                ] < 30
                for day in history
            )

            print(f"Idle days: {idle_days}")
            print(
                f"Insufficient days: "
                f"{insufficient_days}"
            )

            for period in PERIODS:

                prefix = history[:period]

                features, context = (
                    extract_personal_features(
                        prefix
                    )
                )

                require(
                    len(features) == 96
                    and len(context) == 31,
                    "Personal schema mismatch",
                )

                require(
                    evaluated[:period]
                    == evaluate_personal_days(
                        prefix
                    ),
                    "Future information leakage",
                )

                valid = sum(
                    value is not None
                    for value in features.values()
                )

                category = (
                    "normal"
                    if model_id.startswith("P")
                    else "bot"
                )

                for group in ("all", category):

                    summary = totals[
                        (period, group)
                    ]

                    summary["players"] += 1
                    summary["valid"] += valid
                    summary["possible"] += 96

                    summary["covered"] += int(
                        valid > 0
                    )

                    summary["full_coverage"] += int(
                        valid == 96
                    )

                    summary["evaluated_days"] += (
                        context[
                            "personal_evaluated_days"
                        ]
                    )

                    summary["mature_days"] += (
                        context[
                            "personal_mature_days"
                        ]
                    )

                    summary["held_days"] += (
                        context[
                            "personal_held_days"
                        ]
                    )

                    summary["skipped_days"] += (
                        context[
                            "personal_skipped_days"
                        ]
                    )

                results[
                    (base_seed, model_id, period)
                ] = (features, context)

                print(
                    f"period={period:2d} "
                    f"valid={valid:2d}/96 "
                    f"evaluated="
                    f"{context['personal_evaluated_days']} "
                    f"mature="
                    f"{context['personal_mature_days']} "
                    f"held="
                    f"{context['personal_held_days']} "
                    f"skipped="
                    f"{context['personal_skipped_days']}",
                    flush=True,
                )

            players += 1
            observation_days += len(observations)

            events += sum(
                day.total_events
                for day in observations
            )

            print(
                f"Runtime: "
                f"{perf_counter() - t0:.4f}s",
                flush=True,
            )

            del observations, history, evaluated

    mimic_checks = 0

    for base_seed in BASE_SEEDS:

        for bot, player in MIMIC_PAIRS.items():

            for period in PERIODS:

                require(
                    results[
                        (base_seed, player, period)
                    ]
                    == results[
                        (base_seed, bot, period)
                    ],
                    "Mimic equivalence failure",
                )

                mimic_checks += 1

    require(
        players == 18,
        "Player count mismatch",
    )

    require(
        observation_days == 540,
        "Observation day count mismatch",
    )

    require(
        source_fingerprint()
        == EXPECTED_FINGERPRINT,
        "Source fingerprint changed",
    )

    print(
        "\n========== PERIOD COMPARISON =========="
    )

    for period in PERIODS:

        for category in (
            "all",
            "normal",
            "bot",
        ):

            row = totals[(period, category)]

            availability = (
                row["valid"]
                / row["possible"]
                * 100
            )

            coverage = (
                row["covered"]
                / row["players"]
                * 100
            )

            print(
                f"period={period:2d} "
                f"group={category:6s} "
                f"players={row['players']} "
                f"availability={availability:.2f}% "
                f"coverage={coverage:.2f}% "
                f"full={row['full_coverage']} "
                f"evaluated={row['evaluated_days']} "
                f"mature={row['mature_days']} "
                f"held={row['held_days']} "
                f"skipped={row['skipped_days']}"
            )

    print(
        "\n========== FINAL SUMMARY =========="
    )

    print(f"Players: {players}")
    print(f"Observation days: {observation_days}")
    print(f"Events: {events:,}")
    print(f"Mimic checks: {mimic_checks}/16")
    print("Future information leakage checks: PASS")
    print("Threshold changes: 0")
    print("Production changes: 0")

    print(
        f"Elapsed: "
        f"{perf_counter() - started:.3f}s"
    )

    print("ALL PERSONAL LONGTERM CHECKS PASSED")


if __name__ == "__main__":
    main()
