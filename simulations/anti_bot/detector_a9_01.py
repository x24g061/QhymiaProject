"""A9-01: Explainable rule-based behavioral detector."""

from math import isfinite

from .detector_base_a9 import (
    DetectionEvidence,
    RawDetection,
)


class RuleBasedDetector:
    detector_id = "A9-01"

    def score(self, behavior, context):

        evidence = []
        observed_groups = 0

        def read(key):
            value = behavior.get(key)

            if value is None:
                return None

            if (
                type(value) not in (int, float)
                or not isfinite(value)
                or value < 0
            ):
                raise ValueError(f"Invalid feature: {key}")

            return value

        def add(key, points, description):
            value = read(key)

            if value is not None and points > 0:
                evidence.append(
                    DetectionEvidence(
                        feature=key,
                        observed_value=value,
                        contribution=points,
                        description=description,
                    )
                )

        # GROUP 1: Timing regularity (25 points)
        timing_candidates = []

        for action in (
            "exploration",
            "arena",
            "fishing",
            "market",
        ):
            key = f"t03_{action}_cv"
            cv = read(key)

            samples = context.get(
                f"t03_{action}_samples", 0
            )

            if cv is None or samples < 30:
                continue

            points = 0

            if cv <= 0.01:
                points = 25
            elif cv <= 0.03:
                points = 18
            elif cv <= 0.08:
                points = 10

            timing_candidates.append((points, key))

        if timing_candidates:
            observed_groups += 1

            points, key = max(timing_candidates)

            add(
                key,
                points,
                "操作間隔のばらつきが極端に小さい",
            )

        # GROUP 2: Independent cooldown violations (25)
        key = "independent_cooldown_rejections_fraction"
        rate = read(key)

        if rate is not None:
            observed_groups += 1

            points = 0

            if rate >= 0.50:
                points = 25
            elif rate >= 0.20:
                points = 18
            elif rate >= 0.05:
                points = 8

            add(
                key,
                points,
                "独立したCT違反要求の割合が高い",
            )

        # GROUP 3: Request concentration (20)
        burst_key = "independent_max_burst_size"
        speed_key = "independent_max_requests_per_second"

        burst = read(burst_key)
        speed = read(speed_key)

        if burst is not None or speed is not None:
            observed_groups += 1

            if burst is not None:
                points = (
                    10 if burst >= 5
                    else 5 if burst >= 3
                    else 0
                )

                add(
                    burst_key,
                    points,
                    "短時間に独立要求が集中している",
                )

            if speed is not None:
                points = (
                    10 if speed >= 5
                    else 5 if speed >= 3
                    else 0
                )

                add(
                    speed_key,
                    points,
                    "独立要求の瞬間的な通信密度が高い",
                )

        # GROUP 4: Sustained activity (15)
        key = "occupied_hour_fraction"
        activity = read(key)

        if activity is not None:
            observed_groups += 1

            points = (
                15 if activity >= 0.90
                else 10 if activity >= 0.75
                else 5 if activity >= 0.60
                else 0
            )

            add(
                key,
                points,
                "観測期間内の活動時間帯が広い",
            )

        # GROUP 5: Fishing behavior (15)
        near_minimum = read("J04")
        duration_cv = read("J09")

        completed = context.get(
            "fishing_completed_sessions"
        ) or 0

        samples = context.get(
            "fishing_duration_samples"
        ) or 0

        fishing_observed = False

        if near_minimum is not None and completed >= 30:
            fishing_observed = True

            points = (
                8 if near_minimum >= 0.90
                else 4 if near_minimum >= 0.70
                else 0
            )

            add(
                "J04",
                points,
                "釣り終了が最短許可時間付近に集中",
            )

        if duration_cv is not None and samples >= 30:
            fishing_observed = True

            points = (
                7 if duration_cv <= 0.01
                else 4 if duration_cv <= 0.03
                else 0
            )

            add(
                "J09",
                points,
                "釣り操作時間のばらつきが小さい",
            )

        if fishing_observed:
            observed_groups += 1

        # Missing observations must not become normal.
        if observed_groups < 3:
            return RawDetection(None)

        score = sum(
            item.contribution for item in evidence
        )

        return RawDetection(
            score=float(score),
            evidence=tuple(
                sorted(
                    evidence,
                    key=lambda e: (
                        -e.contribution,
                        e.feature,
                    ),
                )
            ),
        )
