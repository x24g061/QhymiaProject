from dataclasses import replace
from math import inf, nan

from .features_a9 import A9Features
from .detector_base_a9 import (
    DETECTOR_IDS,
    DetectionConfig,
    DetectionEvidence,
    DetectionStatus,
    RawDetection,
    evaluate_detector,
)


class TestDetector:
    detector_id = "A9-01"

    def __init__(self, score):
        self.value = score
        self.calls = 0

    def score(self, behavior, context):
        self.calls += 1

        if self.value is None:
            return RawDetection(None)

        return RawDetection(
            self.value,
            (
                DetectionEvidence(
                    "test_feature",
                    behavior["test_feature"],
                    self.value,
                    "Synthetic contract test",
                ),
            ),
        )


def main():

    passed = 0

    def check(name, condition):
        nonlocal passed
        assert condition, name
        passed += 1
        print(f"[PASS] {name}")

    def rejects(name, callback):
        try:
            callback()
        except (ValueError, TypeError):
            check(name, True)
        else:
            raise AssertionError(name)

    features = A9Features(
        behavior={"test_feature": 0.5},
        context={
            "days": 7,
            "total_operations": 100,
        },
        asset={
            "asset_audit_coverage": 1.0,
            "asset_integrity_violations": 0,
        },
    )

    print("========== A9 DETECTOR CONTRACT ==========")

    check("8 detector IDs", len(set(DETECTOR_IDS)) == 8)

    for score in (0, 50, 79.999, 80, 100):

        result = evaluate_detector(
            TestDetector(score),
            features,
        )

        expected = (
            DetectionStatus.REVIEW
            if score >= 80
            else DetectionStatus.NORMAL
        )

        check(
            f"threshold boundary: {score}",
            result.status == expected
            and result.score == score,
        )

    for value in (-1, 101, nan, inf, True):

        rejects(
            f"invalid score: {value}",
            lambda: RawDetection(value),
        )

        rejects(
            f"invalid threshold: {value}",
            lambda: DetectionConfig(threshold=value),
        )

    print("\n========== OBSERVATION REQUIREMENTS ==========")

    for key, value, reason in (
        ("days", 0, "insufficient_days"),
        ("days", 2, "insufficient_days"),
        ("total_operations", 0, "insufficient_operations"),
        ("total_operations", 29, "insufficient_operations"),
    ):

        context = dict(features.context)
        context[key] = value

        detector = TestDetector(100)

        result = evaluate_detector(
            detector,
            replace(features, context=context),
        )

        check(
            f"{key}={value}",
            result.status == DetectionStatus.INSUFFICIENT
            and result.score is None
            and result.insufficient_reason == reason
            and detector.calls == 0,
        )

    result = evaluate_detector(
        TestDetector(None),
        features,
    )

    check(
        "missing detector features",
        result.status == DetectionStatus.INSUFFICIENT,
    )

    result = evaluate_detector(
        TestDetector(60),
        features,
        DetectionConfig(threshold=60),
    )

    check(
        "custom threshold",
        result.status == DetectionStatus.REVIEW,
    )

    print("\n========== ASSET AUDIT SEPARATION ==========")

    baseline = evaluate_detector(
        TestDetector(50),
        features,
    )

    for coverage, violations, expected in (
        (1.0, 0, "no_observed_anomaly"),
        (1.0, 10, "anomaly"),
        (0.5, 0, "incomplete"),
        (0.5, 10, "anomaly"),
        (0.0, None, "unobserved"),
        (None, None, "unobserved"),
    ):

        modified = replace(
            features,
            asset={
                "asset_audit_coverage": coverage,
                "asset_integrity_violations": violations,
            },
        )

        result = evaluate_detector(
            TestDetector(50),
            modified,
        )

        check(
            f"audit status: {expected}",
            result.asset_audit.status == expected
            and result.score == baseline.score
            and result.status == baseline.status
            and result.evidence == baseline.evidence,
        )

    print("\n========== ALL DETECTOR IDS ==========")

    for detector_id in DETECTOR_IDS:

        detector = TestDetector(80)
        detector.detector_id = detector_id

        result = evaluate_detector(detector, features)

        check(
            detector_id,
            result.detector_id == detector_id
            and result.status == DetectionStatus.REVIEW,
        )

    detector = TestDetector(80)
    detector.detector_id = "UNKNOWN"

    rejects(
        "unknown detector ID",
        lambda: evaluate_detector(detector, features),
    )

    print("\n========== SUMMARY ==========")
    print(f"Passed conditions: {passed}")
    print("ALL CHECKS PASSED")


if __name__ == "__main__":
    main()
