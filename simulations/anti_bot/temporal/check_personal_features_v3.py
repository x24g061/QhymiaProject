from math import isfinite
from time import perf_counter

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
    FEATURE_COUNT,
    CONTEXT_COUNT,
    evaluate_personal_days,
    extract_personal_features,
    summarize_scores,
)

from .check_personal_update_v3 import daily

from .check_autocorrelation_v3 import run_player

from .check_optimized_pairs_v3 import (
    EXPECTED_FINGERPRINT,
    require,
    snapshot,
)

from .check_transition_features_v3 import (
    existing_features,
)

from .transition_features_v3 import (
    extract_transition_features,
)


def full_existing(observations):

    transition, context = (
        extract_transition_features(observations)
    )

    return {
        **existing_features(observations),
        **transition,
        **context,
    }


def unit_checks():

    require(
        all(
            value is None
            for value in summarize_scores([]).values()
        ),
        "Empty group mismatch",
    )

    require(
        all(
            value is None
            for value in summarize_scores(
                [90, 95]
            ).values()
        ),
        "Insufficient group mismatch",
    )

    scores = summarize_scores(
        [0, 30, 90]
    )

    require(
        scores["maximum"] == 90
        and scores["mean"] == 40
        and scores["top3"] == 40
        and scores["high_fraction"] == 1 / 3,
        "Score summary mismatch",
    )

    normal = tuple(
        daily(day)
        for day in range(30)
    )

    features, context = (
        extract_personal_features(normal)
    )

    require(
        len(features) == FEATURE_COUNT,
        "Unit feature count mismatch",
    )

    require(
        len(context) == CONTEXT_COUNT,
        "Unit context count mismatch",
    )

    require(
        context["personal_provisional_days"] == 5,
        "Cold-start count mismatch",
    )

    require(
        context["personal_accepted_days"] == 25,
        "Normal update count mismatch",
    )

    require(
        context["personal_mature_days"] == 16,
        "Mature day count mismatch",
    )

    require(
        features[
            "personal_activity_mean_mean"
        ] == 0,
        "Normal activity score mismatch",
    )

    abnormal = normal[:14] + tuple(
        daily(day, 6.0)
        for day in range(14, 30)
    )

    features, context = (
        extract_personal_features(abnormal)
    )

    require(
        context["personal_held_days"] == 16,
        "Contamination hold mismatch",
    )

    require(
        features[
            "personal_activity_maximum_max"
        ] >= 80,
        "Anomaly aggregation mismatch",
    )

    evaluated = evaluate_personal_days(
        abnormal
    )

    require(
        evaluated[:14]
        == evaluate_personal_days(
            abnormal[:14]
        ),
        "Future information leakage",
    )

    _, warning_context = (
        extract_personal_features(
            normal,
            warning_days=(20,),
        )
    )

    require(
        warning_context[
            "personal_held_days"
        ] == 1,
        "External warning mismatch",
    )

    empty_features, empty_context = (
        extract_personal_features(())
    )

    require(
        all(
            value is None
            for value in empty_features.values()
        ),
        "Empty history features mismatch",
    )

    require(
        empty_context[
            "personal_observation_days"
        ] == 0,
        "Empty history context mismatch",
    )

    print("[PASS] Personal feature unit checks")


def main():

    started = perf_counter()

    unit_checks()

    require(
        source_fingerprint()
        == EXPECTED_FINGERPRINT,
        "Source fingerprint changed",
    )

    players = 0
    days = 0
    events = 0

    available = 0
    missing = 0

    evaluated_days = 0
    mature_days = 0
    held_days = 0

    extraction_time = 0.0

    results = {}

    for seed in (127, 939):

        for profile in PROFILES:

            observations, state, elapsed = (
                run_player(
                    profile,
                    seed,
                    TransitionStreamingCollector,
                )
            )

            before = [
                snapshot(vars(day.collector))
                for day in observations
            ]

            old = full_existing(observations)

            require(
                len(old) == 1504,
                "Existing feature count mismatch",
            )

            history = extract_daily_history(
                observations
            )

            t0 = perf_counter()

            features, context = (
                extract_personal_features(history)
            )

            extraction_time += (
                perf_counter() - t0
            )

            require(
                len(features) == 96
                and len(context) == 31,
                "Personal schema mismatch",
            )

            require(
                not (
                    old.keys() & features.keys()
                    or old.keys() & context.keys()
                    or features.keys()
                    & context.keys()
                ),
                "Duplicate feature name",
            )

            combined = {
                **old,
                **features,
                **context,
            }

            require(
                len(combined) == 1631,
                "Combined schema mismatch",
            )

            require(
                (features, context)
                == extract_personal_features(
                    history
                ),
                "Non-deterministic features",
            )

            evaluated = evaluate_personal_days(
                history
            )

            require(
                evaluated[:5]
                == evaluate_personal_days(
                    history[:5]
                ),
                "Future information leakage",
            )

            require(
                all(
                    row.decision.day == day.day
                    for row, day in zip(
                        evaluated,
                        history,
                    )
                ),
                "Day identity mismatch",
            )

            require(
                sum(
                    context[
                        f"personal_{status}_days"
                    ]
                    for status in (
                        "provisional",
                        "accepted",
                        "held",
                        "skipped",
                    )
                ) == len(history),
                "Update decision conservation",
            )

            for value in features.values():

                if value is None:

                    missing += 1

                else:

                    require(
                        isfinite(value)
                        and 0 <= value <= 100,
                        "Invalid personal feature",
                    )

                    available += 1

            require(
                old == full_existing(observations),
                "Existing feature mutation",
            )

            require(
                before == [
                    snapshot(vars(day.collector))
                    for day in observations
                ],
                "Observation mutation",
            )

            evaluated_days += context[
                "personal_evaluated_days"
            ]

            mature_days += context[
                "personal_mature_days"
            ]

            held_days += context[
                "personal_held_days"
            ]

            results[
                (profile.model_id, seed)
            ] = (features, context)

            players += 1
            days += len(observations)

            events += sum(
                day.total_events
                for day in observations
            )

            valid = sum(
                value is not None
                for value in features.values()
            )

            print(
                f"[PASS] {profile.model_id} "
                f"seed={seed} "
                f"valid={valid}/96 "
                f"evaluated_days="
                f"{context['personal_evaluated_days']} "
                f"held="
                f"{context['personal_held_days']} "
                f"runtime={elapsed:.4f}s",
                flush=True,
            )

            del observations, before

    mimic_checks = 0

    for seed in (127, 939):

        for player, bot in (
            ("P02", "B07"),
            ("P14", "B16"),
        ):

            require(
                results[(player, seed)]
                == results[(bot, seed)],
                "Mimic equivalence failure",
            )

            mimic_checks += 1

            print(
                f"[PASS] Mimic {player}/{bot} "
                f"seed={seed}"
            )

    require(players == 72, "Player count mismatch")
    require(days == 504, "Day count mismatch")

    require(
        available + missing == players * 96,
        "Feature value conservation",
    )

    require(
        mature_days == 0,
        "Unexpected mature reference",
    )

    require(
        source_fingerprint()
        == EXPECTED_FINGERPRINT,
        "Source fingerprint changed",
    )

    print("\n========== FINAL SUMMARY ==========")

    print(f"Players: {players}")
    print(f"Observation days: {days}")
    print(f"Events: {events:,}")

    print("Existing features: 1504")
    print("Personal behavior features: 96")
    print("Personal context features: 31")
    print("Combined features: 1631")

    print(f"Available values: {available:,}")
    print(f"Missing values: {missing:,}")

    print(
        f"Availability: "
        f"{available / (available + missing) * 100:.2f}%"
    )

    print(f"Evaluated days: {evaluated_days}")
    print(f"Mature days: {mature_days}")
    print(f"Held days: {held_days}")

    print(f"Mimic checks: {mimic_checks}/4")
    print(f"Extraction runtime: {extraction_time:.6f}s")

    print("Existing feature changes: 0")
    print("Observation mutations: 0")
    print("Future information leakage checks: PASS")
    print("Automatic bans: 0")
    print("Production changes: 0")

    print(f"Elapsed: {perf_counter() - started:.3f}s")

    print("ALL PERSONAL FEATURE CHECKS PASSED")


if __name__ == "__main__":
    main()
