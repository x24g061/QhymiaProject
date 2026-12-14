import argparse
from array import array
from bisect import bisect_left, bisect_right
from math import nextafter, inf, sqrt
from random import Random
from time import perf_counter, perf_counter_ns
from statistics import mean

from .player_models import PLAYER_PROFILES
from .bot_models import BOT_PROFILES
from .simulator import simulate_player
from .detectors import (
    DETECTOR_IDS,
    DECAY,
    extract_features,
    fixed_score,
    weighted_score,
    score_all,
)


def generate_dataset(per_class, seed, phase):
    rng = Random(seed)

    dataset = {}
    timings = array("Q")

    started = perf_counter()

    for profiles in (PLAYER_PROFILES, BOT_PROFILES):

        base, remainder = divmod(
            per_class,
            len(profiles),
        )

        for index, profile in enumerate(profiles):

            count = base + int(index < remainder)

            scores = {
                key: array("d")
                for key in DETECTOR_IDS
            }

            for _ in range(count):

                observations = simulate_player(
                    profile,
                    rng,
                )

                start_ns = perf_counter_ns()

                results = score_all(observations)

                timings.append(
                    perf_counter_ns() - start_ns
                )

                for key, result in results.items():
                    scores[key].append(
                        result.peak_score
                    )

            dataset[profile.model_id] = scores

            print(
                f"[{phase}] {profile.model_id} "
                f"{profile.name}: {count:,}人 完了",
                flush=True,
            )

    print(
        f"[{phase}] 処理時間: "
        f"{perf_counter() - started:.2f}秒"
    )

    return dataset, timings


def collect_scores(dataset, key, profiles):
    return [
        score
        for profile in profiles
        for score in dataset[profile.model_id][key]
    ]


def select_threshold(normal_scores, denominator):
    """
    誤検知率が1/denominator未満になる閾値を選ぶ。
    スコアが閾値以上なら検知とする。
    """

    allowed_fp = (
        len(normal_scores) - 1
    ) // denominator

    ordered = sorted(
        normal_scores,
        reverse=True,
    )

    return nextafter(
        ordered[allowed_fp],
        inf,
    )


def evaluate(normal_scores, bot_scores, threshold):

    fp = sum(
        score >= threshold
        for score in normal_scores
    )

    tp = sum(
        score >= threshold
        for score in bot_scores
    )

    return {
        "tp": tp,
        "fp": fp,
        "tn": len(normal_scores) - fp,
        "fn": len(bot_scores) - tp,
        "tpr": tp / len(bot_scores),
        "fpr": fp / len(normal_scores),
    }


def calculate_auc(normal_scores, bot_scores):

    ordered = sorted(normal_scores)

    rank_sum = sum(
        (
            bisect_left(ordered, score)
            + bisect_right(ordered, score)
        ) / 2
        for score in bot_scores
    )

    return rank_sum / (
        len(normal_scores) * len(bot_scores)
    )


def wilson_interval(count, total):
    """比率の概算95%信頼区間。"""

    z = 1.96
    p = count / total

    denominator = 1 + z * z / total

    center = (
        p + z * z / (2 * total)
    ) / denominator

    margin = (
        z * sqrt(
            p * (1 - p) / total
            + z * z / (4 * total * total)
        )
        / denominator
    )

    return (
        max(0, center - margin),
        min(1, center + margin),
    )


def score_single(observations, key):
    """各アルゴリズム単独の処理時間計測用。"""

    previous = 0.0
    peak = 0.0

    for observation in observations:

        features = extract_features(
            observation,
            adaptive=key in ("A4", "A5"),
        )

        value = (
            fixed_score(features)
            if key == "A1"
            else weighted_score(features)
        )

        if key in ("A3", "A5"):
            value = (
                previous * DECAY
                + value * (1 - DECAY)
            )

        previous = value

        peak = max(
            peak,
            min(100.0, max(0.0, value)),
        )

    return peak


def timing_summary(values):
    ordered = sorted(values)

    p95_index = (
        (len(ordered) * 95 + 99) // 100
    ) - 1

    return (
        mean(ordered) / 1_000_000,
        ordered[p95_index] / 1_000_000,
    )


def compare_processing_speed(seed):

    rng = Random(seed)

    traces = [
        simulate_player(profile, rng)
        for profile in PLAYER_PROFILES + BOT_PROFILES
        for _ in range(30)
    ]

    print("\n========== 単独処理速度 ==========")

    for key in DETECTOR_IDS:

        durations = []

        for observations in traces:

            expected = (
                score_all(observations)[key]
                .peak_score
            )

            start_ns = perf_counter_ns()

            actual = score_single(
                observations,
                key,
            )

            durations.append(
                perf_counter_ns() - start_ns
            )

            assert abs(actual - expected) < 1e-9

        average, p95 = timing_summary(durations)

        print(
            f"{key} | 平均: {average:.4f}ms "
            f"| P95: {p95:.4f}ms"
        )


def report(calibration, test, denominator):

    target = 100 / denominator

    print(
        f"\n========== "
        f"誤検知率 {target:.1f}%未満 目標 "
        f"=========="
    )

    for key in DETECTOR_IDS:

        calibration_normal = collect_scores(
            calibration,
            key,
            PLAYER_PROFILES,
        )

        calibration_bot = collect_scores(
            calibration,
            key,
            BOT_PROFILES,
        )

        test_normal = collect_scores(
            test,
            key,
            PLAYER_PROFILES,
        )

        test_bot = collect_scores(
            test,
            key,
            BOT_PROFILES,
        )

        threshold = select_threshold(
            calibration_normal,
            denominator,
        )

        cal = evaluate(
            calibration_normal,
            calibration_bot,
            threshold,
        )

        result = evaluate(
            test_normal,
            test_bot,
            threshold,
        )

        auc = calculate_auc(
            test_normal,
            test_bot,
        )

        lower, upper = wilson_interval(
            result["fp"],
            len(test_normal),
        )

        print(f"\n---------- {key} ----------")
        print(f"判定閾値: {threshold:.17g}")

        if threshold > 100:
            print(
                "注意: 100点を超える閾値のため "
                "実質的に検知停止"
            )

        print(
            f"調整時検知率: "
            f"{cal['tpr'] * 100:.4f}%"
        )

        print(
            f"調整時誤検知率: "
            f"{cal['fpr'] * 100:.4f}%"
        )

        print(
            f"評価時検知率: "
            f"{result['tpr'] * 100:.4f}%"
        )

        print(
            f"評価時誤検知率: "
            f"{result['fpr'] * 100:.4f}%"
        )

        print(
            f"誤検知率95%概算区間: "
            f"{lower * 100:.4f}% ～ "
            f"{upper * 100:.4f}%"
        )

        print(f"AUC: {auc:.6f}")

        print(
            f"TP={result['tp']:,} "
            f"FP={result['fp']:,} "
            f"TN={result['tn']:,} "
            f"FN={result['fn']:,}"
        )

        if denominator == 1000:

            print("\n正常モデル別誤検知率:")

            for profile in PLAYER_PROFILES:
                scores = test[profile.model_id][key]

                flagged = sum(
                    score >= threshold
                    for score in scores
                )

                print(
                    f"  {profile.model_id} "
                    f"{profile.name}: "
                    f"{flagged / len(scores) * 100:.4f}% "
                    f"({flagged:,}/{len(scores):,})"
                )

            print("\nBOTモデル別検知率:")

            for profile in BOT_PROFILES:
                scores = test[profile.model_id][key]

                flagged = sum(
                    score >= threshold
                    for score in scores
                )

                print(
                    f"  {profile.model_id} "
                    f"{profile.name}: "
                    f"{flagged / len(scores) * 100:.4f}% "
                    f"({flagged:,}/{len(scores):,})"
                )


def main():

    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--per-class",
        type=int,
        default=100000,
    )

    parser.add_argument(
        "--seed",
        type=int,
        default=20261214,
    )

    args = parser.parse_args()

    if args.per_class < 40:
        parser.error("--per-class は40以上")

    calibration_count = args.per_class // 2
    evaluation_count = (
        args.per_class - calibration_count
    )

    started = perf_counter()

    print("========== BOT BENCHMARK ==========")
    print(f"総人数: {args.per_class * 2:,}")
    print(f"調整人数: {calibration_count * 2:,}")
    print(f"評価人数: {evaluation_count * 2:,}")
    print(f"乱数シード: {args.seed}")

    calibration, _ = generate_dataset(
        calibration_count,
        args.seed,
        "CALIBRATION",
    )

    test, timings = generate_dataset(
        evaluation_count,
        args.seed + 1,
        "EVALUATION",
    )

    # 本命: 誤検知率0.1%未満
    report(calibration, test, 1000)

    # 参考: 誤検知率1%未満
    report(calibration, test, 100)

    average, p95 = timing_summary(timings)

    print("\n========== 5方式一括処理速度 ==========")
    print(f"平均: {average:.4f}ms")
    print(f"P95: {p95:.4f}ms")

    compare_processing_speed(args.seed + 2)

    print("\n========== COMPLETE ==========")
    print(
        f"総処理時間: "
        f"{perf_counter() - started:.2f}秒"
    )


if __name__ == "__main__":
    main()
