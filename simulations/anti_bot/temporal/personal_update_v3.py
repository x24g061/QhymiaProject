from dataclasses import dataclass, field
from math import isfinite

from .personal_baseline_v3 import (
    MIN_HISTORY,
    MAX_HISTORY_DAYS,
    context_signature,
    eligible_day,
    evaluate_personal_day,
)


HOLD_THRESHOLD = 80.0
MIN_EVALUATED_FEATURES = 5

# 暫定的な更新判定用の特徴量。
# 重複する特徴量を大量に使うことを避ける。
UPDATE_FEATURES = (
    "personal_daily_operations",
    "personal_daily_active_seconds",
    "personal_daily_active_density",
    "personal_daily_session_count",
    "personal_daily_longest_session",
    "distribution_all_cv",
    "transition_raw_n2_conditional_entropy",
)


@dataclass(frozen=True)
class UpdateDecision:
    day: int
    status: str
    reason: str
    score: float | None
    evaluated_features: int
    reference_days: int


@dataclass
class PersonalReferenceManager:

    accepted: dict = field(default_factory=dict)
    pending: dict = field(default_factory=dict)
    decisions: dict = field(default_factory=dict)

    initialized_contexts: set = field(
        default_factory=set
    )

    last_day: int | None = None

    def references(self, target):

        signature = context_signature(target)

        return tuple(
            daily
            for day, daily in sorted(
                self.accepted.items()
            )
            if target.day - MAX_HISTORY_DAYS
            <= day < target.day

            and context_signature(daily)
            == signature
        )

    def process(
        self,
        target,
        *,
        external_warning=False,
    ):

        if (
            self.last_day is not None
            and target.day <= self.last_day
        ):
            raise ValueError(
                "Non-chronological update"
            )

        reference = self.references(target)
        signature = context_signature(target)

        score = None
        evaluated = 0

        if not eligible_day(target):

            status = "SKIPPED"
            reason = "insufficient_observation"

        elif external_warning:

            status = "HELD"
            reason = "external_warning"

        elif len(reference) < MIN_HISTORY:

            if signature in self.initialized_contexts:

                status = "HELD"
                reason = "expired_reference"

            else:

                status = "PROVISIONAL"
                reason = "cold_start"

        else:

            deviations = evaluate_personal_day(
                reference,
                target,
            )

            scores = [
                deviations[name].score
                for name in UPDATE_FEATURES
                if name in deviations
            ]

            evaluated = len(scores)

            if scores:

                # 単一の変化だけで保留しない。
                # 上位3項目の平均を利用する。
                highest = sorted(
                    scores,
                    reverse=True,
                )[:3]

                score = sum(highest) / len(highest)

                if not isfinite(score):
                    raise ValueError(
                        "Invalid update score"
                    )

            if evaluated < MIN_EVALUATED_FEATURES:

                status = "HELD"
                reason = "insufficient_comparison"

            elif score >= HOLD_THRESHOLD:

                status = "HELD"
                reason = "behavioral_deviation"

            else:

                status = "ACCEPTED"
                reason = "within_reference"

        decision = UpdateDecision(
            day=target.day,
            status=status,
            reason=reason,
            score=score,
            evaluated_features=evaluated,
            reference_days=len(reference),
        )

        if status in (
            "ACCEPTED",
            "PROVISIONAL",
        ):

            self.accepted[target.day] = target

            if len(reference) + 1 >= MIN_HISTORY:

                self.initialized_contexts.add(
                    signature
                )

        elif status == "HELD":

            self.pending[target.day] = target

        self.decisions[target.day] = decision
        self.last_day = target.day

        return decision

    def approve(self, day):

        if day not in self.pending:

            raise ValueError(
                "No pending observation"
            )

        target = self.pending[day]

        if (
            self.last_day - day
            >= MAX_HISTORY_DAYS
        ):
            raise ValueError(
                "Observation expired"
            )

        if not eligible_day(target):

            raise ValueError(
                "Ineligible observation"
            )

        self.accepted[day] = target
        del self.pending[day]

        signature = context_signature(target)

        count = sum(
            context_signature(daily) == signature
            and self.last_day - MAX_HISTORY_DAYS
            < daily.day <= self.last_day

            for daily in self.accepted.values()
        )

        if count >= MIN_HISTORY:

            self.initialized_contexts.add(
                signature
            )

        return target
