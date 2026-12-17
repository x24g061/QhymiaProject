"""Common detection contract for A9 algorithms."""

from dataclasses import dataclass
from enum import Enum
from math import isfinite
from typing import Protocol

from .features_a9 import A9Features


DETECTOR_IDS = tuple(
    f"A9-{i:02d}" for i in range(1, 9)
)


class DetectionStatus(str, Enum):
    INSUFFICIENT = "insufficient"
    NORMAL = "normal"
    REVIEW = "review"


def validate_score(value):
    if (
        type(value) not in (int, float)
        or not isfinite(value)
        or not 0 <= value <= 100
    ):
        raise ValueError("Score must be finite and within 0-100")


@dataclass(frozen=True, slots=True)
class DetectionConfig:
    threshold: float = 80.0
    min_days: int = 3
    min_operations: int = 30

    def __post_init__(self):
        validate_score(self.threshold)

        for value in (self.min_days, self.min_operations):
            if type(value) is not int or value < 1:
                raise ValueError("Invalid observation requirement")


@dataclass(frozen=True, slots=True)
class DetectionEvidence:
    feature: str
    observed_value: float
    contribution: float
    description: str

    def __post_init__(self):
        if not self.feature or not self.description:
            raise ValueError("Missing evidence description")

        for value in (self.observed_value, self.contribution):
            if type(value) not in (int, float) or not isfinite(value):
                raise ValueError("Invalid evidence value")


@dataclass(frozen=True, slots=True)
class RawDetection:
    score: float | None
    evidence: tuple[DetectionEvidence, ...] = ()

    def __post_init__(self):
        if self.score is not None:
            validate_score(self.score)

        if not isinstance(self.evidence, tuple):
            raise ValueError("Evidence must be a tuple")

        if not all(
            isinstance(e, DetectionEvidence)
            for e in self.evidence
        ):
            raise ValueError("Invalid evidence")


@dataclass(frozen=True, slots=True)
class AssetAuditResult:
    coverage: float | None
    violations: int | None
    status: str


@dataclass(frozen=True, slots=True)
class DetectionResult:
    detector_id: str
    status: DetectionStatus
    score: float | None
    threshold: float
    evidence: tuple[DetectionEvidence, ...]
    asset_audit: AssetAuditResult
    insufficient_reason: str | None = None


class A9Detector(Protocol):
    detector_id: str

    def score(
        self,
        behavior: dict,
        context: dict,
    ) -> RawDetection:
        ...


def read_count(data, key):
    value = data.get(key)

    if type(value) is not int or value < 0:
        raise ValueError(f"Invalid count: {key}")

    return value


def evaluate_asset_audit(asset):
    coverage = asset.get("asset_audit_coverage")
    violations = asset.get("asset_integrity_violations")

    if coverage is not None:
        if (
            type(coverage) not in (int, float)
            or not isfinite(coverage)
            or not 0 <= coverage <= 1
        ):
            raise ValueError("Invalid audit coverage")

    if violations is not None:
        if type(violations) is not int or violations < 0:
            raise ValueError("Invalid asset violation count")

    if violations is not None and violations > 0:
        status = "anomaly"

    elif coverage is None or coverage == 0:
        status = "unobserved"

    elif coverage < 1 or violations is None:
        status = "incomplete"

    else:
        status = "no_observed_anomaly"

    return AssetAuditResult(
        coverage=coverage,
        violations=violations,
        status=status,
    )


def evaluate_detector(
    detector: A9Detector,
    features: A9Features,
    config: DetectionConfig | None = None,
) -> DetectionResult:

    config = config or DetectionConfig()

    if detector.detector_id not in DETECTOR_IDS:
        raise ValueError("Unknown A9 detector ID")

    audit = evaluate_asset_audit(features.asset)

    days = read_count(features.context, "days")
    operations = read_count(
        features.context,
        "total_operations",
    )

    reason = None
    raw = RawDetection(None)

    if days < config.min_days:
        reason = "insufficient_days"

    elif operations < config.min_operations:
        reason = "insufficient_operations"

    else:
        # Asset audit and simulation labels are not passed
        # to the behavioral detector.
        raw = detector.score(
            dict(features.behavior),
            dict(features.context),
        )

        if not isinstance(raw, RawDetection):
            raise TypeError("Invalid detector result")

        if raw.score is None:
            reason = "insufficient_features"

        for evidence in raw.evidence:
            if evidence.feature not in features.behavior:
                raise ValueError("Unknown evidence feature")

            if (
                features.behavior[evidence.feature]
                != evidence.observed_value
            ):
                raise ValueError("Evidence value mismatch")

    if reason is not None:
        status = DetectionStatus.INSUFFICIENT

    elif raw.score >= config.threshold:
        status = DetectionStatus.REVIEW

    else:
        status = DetectionStatus.NORMAL

    return DetectionResult(
        detector_id=detector.detector_id,
        status=status,
        score=raw.score,
        threshold=config.threshold,
        evidence=raw.evidence,
        asset_audit=audit,
        insufficient_reason=reason,
    )
