from dataclasses import dataclass
from math import isfinite

from ..features_a9 import extract_a9_features

from .distribution_v3 import (
    extract_distribution_features,
)

from .periodicity_v3 import (
    extract_periodicity_features,
)

from .session_features_v3 import (
    extract_session_features,
)

from .transition_features_v3 import (
    extract_transition_features,
)


MIN_OPERATIONS = 30


@dataclass(frozen=True)
class DailyBehavior:
    day: int
    behavior: dict
    context: dict


def merge_unique(target, source):

    overlap = target.keys() & source.keys()

    if overlap:
        raise ValueError(
            f"Duplicate feature names: {overlap}"
        )

    target.update(source)


def extract_daily_behavior(observation):

    if not observation.events_complete:
        raise ValueError("Incomplete observation")

    days = (observation,)

    a9 = extract_a9_features(days)

    behavior = dict(a9.behavior)
    context = dict(a9.context)

    for extractor in (
        extract_distribution_features,
        extract_periodicity_features,
        extract_session_features,
        extract_transition_features,
    ):

        features, metadata = extractor(days)

        merge_unique(behavior, features)
        merge_unique(context, metadata)

    collector = observation.collector

    temporal = collector.temporal

    if not temporal.conservation_valid:
        raise ValueError("Invalid temporal statistics")

    operations = temporal.normal_count

    session = collector.observed_sessions.groups[300]

    active_seconds = session.active_seconds

    behavior.update({
        "personal_daily_operations": operations,

        "personal_daily_requests":
            observation.total_requests,

        "personal_daily_active_seconds":
            active_seconds,

        "personal_daily_observed_span":
            temporal.observed_span,

        "personal_daily_occupied_hours":
            sum(v > 0 for v in temporal.hourly_actions),

        "personal_daily_session_count":
            session.session_count,

        "personal_daily_longest_session":
            session.longest_session_seconds,

        "personal_daily_rest_count":
            session.rests.count,

        "personal_daily_rest_mean": (
            session.rests.mean
            if session.rests.count >= 5
            else None
        ),

        "personal_daily_active_density": (
            (operations - session.session_count)
            * 3600 / active_seconds
            if active_seconds > 0
            and operations >= MIN_OPERATIONS
            else None
        ),

        "personal_daily_switch_fraction": (
            temporal.action_switches / (operations - 1)
            if operations >= MIN_OPERATIONS
            else None
        ),
    })

    context.update({
        "personal_daily_operations": operations,

        "personal_daily_debug": int(
            observation.exploration_cooldown_seconds == 0
        ),

        "personal_daily_beginner": int(
            observation.beginner_active
        ),

        "personal_daily_exploration_ct":
            observation.exploration_cooldown_seconds,

        "personal_daily_arena_ct":
            observation.arena_cooldown_seconds,

        "personal_daily_sufficient": int(
            operations >= MIN_OPERATIONS
        ),
    })

    # 少数の操作から算出した比率や規則性を
    # 個人基準として使用しない。
    for name in behavior:

        if name.startswith("personal_daily_"):
            continue

        if operations < MIN_OPERATIONS:
            behavior[name] = None

    # 従来A9の操作間隔にもサンプル数制限を適用。
    for name in tuple(behavior):

        if not name.startswith(
            ("t01_", "t03_", "t04_", "t06_")
        ):
            continue

        key = name.rsplit("_", 1)[0]

        if context.get(f"{key}_samples", 0) < 30:
            behavior[name] = None

    # 釣りの成功率や時間の少数観測を除外。
    for name in ("J03", "J04"):

        if (
            context.get("fishing_completed_sessions")
            or 0
        ) < 30:
            behavior[name] = None

    for name in ("J08", "J09"):

        if (
            context.get("fishing_duration_samples")
            or 0
        ) < 30:
            behavior[name] = None

    if (
        context.get("fishing_interval_samples")
        or 0
    ) < 30:
        behavior["J10"] = None

    for group in (behavior, context):

        for name, value in group.items():

            if value is None:
                continue

            if type(value) not in (int, float):
                raise ValueError(
                    f"Invalid numeric type: {name}"
                )

            if not isfinite(value):
                raise ValueError(
                    f"Non-finite value: {name}"
                )

    return DailyBehavior(
        day=observation.day,
        behavior=behavior,
        context=context,
    )


def extract_daily_history(observations):

    observations = tuple(observations)

    if not observations:
        raise ValueError("No observations")

    for previous, current in zip(
        observations,
        observations[1:],
    ):

        if current.day != previous.day + 1:
            raise ValueError("Non-consecutive days")

    history = tuple(
        extract_daily_behavior(day)
        for day in observations
    )

    expected_behavior = history[0].behavior.keys()
    expected_context = history[0].context.keys()

    for day in history:

        if day.behavior.keys() != expected_behavior:
            raise ValueError("Behavior schema changed")

        if day.context.keys() != expected_context:
            raise ValueError("Context schema changed")

    return history
