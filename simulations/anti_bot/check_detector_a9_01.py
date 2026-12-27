from dataclasses import replace
from math import nan, inf

from .features_a9 import A9Features, extract_a9_features

from .detector_base_a9 import (
    DetectionConfig,
    DetectionStatus,
    evaluate_detector,
)

from .detector_a9_01 import RuleBasedDetector

from .check_a9_features import simulate
from .player_models_v3 import PLAYER_PROFILES_V3
from .bot_models_v3 import BOT_PROFILES_V3


def main():

    passed = 0
    detector = RuleBasedDetector()

    config = DetectionConfig(
        threshold=80,
        min_days=2,
        min_operations=30,
    )

    def check(name, condition):
        nonlocal passed
        assert condition, name
        passed += 1
        print(f"[PASS] {name}")

    def evaluate(features):
        return evaluate_detector(
            detector,
            features,
            config,
        )

    normal = A9Features(
        behavior={
            "t03_exploration_cv": 0.5,
            "independent_cooldown_rejections_fraction": 0,
            "independent_max_burst_size": 0,
            "independent_max_requests_per_second": 0,
            "occupied_hour_fraction": 0.2,
            "J04": 0.1,
            "J09": 0.4,
        },
        context={
            "days": 7,
            "total_operations": 1000,
            "t03_exploration_samples": 500,
            "fishing_completed_sessions": 100,
            "fishing_duration_samples": 100,
        },
        asset={
            "asset_audit_coverage": 1.0,
            "asset_integrity_violations": 0,
        },
    )

    def modify(**changes):
        return replace(
            normal,
            behavior={
                **normal.behavior,
                **changes,
            },
        )

    print("========== A9-01 RULE TEST ==========")

    result = evaluate(normal)

    check(
        "normal observation",
        result.score == 0
        and result.status == DetectionStatus.NORMAL,
    )

    for key, value, expected in (
        ("t03_exploration_cv", 0.01, 25),
        ("t03_exploration_cv", 0.03, 18),
        ("t03_exploration_cv", 0.08, 10),
        ("independent_cooldown_rejections_fraction", 0.50, 25),
        ("independent_cooldown_rejections_fraction", 0.20, 18),
        ("independent_cooldown_rejections_fraction", 0.05, 8),
        ("independent_max_burst_size", 5, 10),
        ("independent_max_requests_per_second", 5, 10),
        ("occupied_hour_fraction", 0.90, 15),
        ("occupied_hour_fraction", 0.75, 10),
        ("occupied_hour_fraction", 0.60, 5),
        ("J04", 0.90, 8),
        ("J09", 0.01, 7),
    ):
        result = evaluate(modify(**{key: value}))

        check(
            f"{key}={value}: score={expected}",
            result.score == expected
            and result.status == DetectionStatus.NORMAL,
        )

    maximum = modify(
        t03_exploration_cv=0.001,
        independent_cooldown_rejections_fraction=0.80,
        independent_max_burst_size=10,
        independent_max_requests_per_second=10,
        occupied_hour_fraction=1.0,
        J04=1.0,
        J09=0.001,
    )

    result = evaluate(maximum)

    check(
        "maximum score",
        result.score == 100
        and result.status == DetectionStatus.REVIEW,
    )

    check(
        "evidence sum",
        sum(e.contribution for e in result.evidence)
        == result.score,
    )

    sparse = replace(
        normal,
        behavior={"occupied_hour_fraction": 1.0},
    )

    check(
        "missing observations",
        evaluate(sparse).status
        == DetectionStatus.INSUFFICIENT,
    )

    small_sample = replace(
        modify(t03_exploration_cv=0.001),
        context={
            **normal.context,
            "t03_exploration_samples": 29,
        },
    )

    check(
        "small timing sample excluded",
        evaluate(small_sample).score == 0,
    )

    fishing_small = replace(
        modify(J04=1.0, J09=0.001),
        context={
            **normal.context,
            "fishing_completed_sessions": 29,
            "fishing_duration_samples": 29,
        },
    )

    check(
        "small fishing sample excluded",
        evaluate(fishing_small).score == 0,
    )

    network = replace(
        normal,
        context={
            **normal.context,
            "retry_requests_fraction": 0.9,
            "parallel_requests_fraction": 0.9,
            "debug_days": 7,
        },
    )

    check(
        "network and debug alone do not add points",
        evaluate(network).score == 0,
    )

    asset = replace(
        normal,
        asset={
            "asset_audit_coverage": 1.0,
            "asset_integrity_violations": 100,
        },
    )

    result = evaluate(asset)

    check(
        "asset anomaly remains independent",
        result.score == 0
        and result.asset_audit.status == "anomaly",
    )

    for value in (-1, nan, inf, True):

        try:
            evaluate(modify(t03_exploration_cv=value))
        except ValueError:
            check(f"invalid feature rejected: {value}", True)
        else:
            raise AssertionError("Invalid feature accepted")

    print("\n========== ALL 36 BEHAVIOR MODELS ==========")

    profiles = PLAYER_PROFILES_V3 + BOT_PROFILES_V3
    results = {}

    for profile in profiles:

        observations = simulate(profile, "E00")
        features = extract_a9_features(observations)

        result = evaluate(features)

        assert (
            result.score is None
            or 0 <= result.score <= 100
        )

        if result.score is not None:
            assert sum(
                e.contribution for e in result.evidence
            ) == result.score

        results[profile.model_id] = result

        check(
            f"{profile.model_id} | "
            f"score={result.score} | "
            f"status={result.status.value}",
            True,
        )

    check(
        "identical P02/B07",
        results["P02"] == results["B07"],
    )

    check(
        "identical P14/B16",
        results["P14"] == results["B16"],
    )

    print("\n========== SUMMARY ==========")
    print(f"Passed conditions: {passed}")
    print("ALL CHECKS PASSED")


if __name__ == "__main__":
    main()
