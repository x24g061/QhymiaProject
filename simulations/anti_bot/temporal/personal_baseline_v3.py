from dataclasses import dataclass
from math import isfinite
from statistics import median


MIN_HISTORY = 5
RECOMMENDED_HISTORY = 14
MAX_HISTORY_DAYS = 30

MAD_FACTOR = 1.4826
RELATIVE_SCALE_FLOOR = 0.05
ABSOLUTE_SCALE_FLOOR = 1e-9

CONTEXT_KEYS = (
    "personal_daily_debug",
    "personal_daily_beginner",
    "personal_daily_exploration_ct",
    "personal_daily_arena_ct",
)


@dataclass(frozen=True)
class PersonalBaseline:
    feature: str
    samples: int
    center: float
    mad: float
    scale: float
    first_day: int
    last_day: int
    mature: bool


@dataclass(frozen=True)
class PersonalDeviation:
    feature: str
    observed: float
    center: float
    signed_distance: float
    score: float
    samples: int
    mature: bool


def valid_number(value):

    return (
        type(value) in (int, float)
        and isfinite(value)
    )


def context_signature(daily):

    values = tuple(
        daily.context.get(key)
        for key in CONTEXT_KEYS
    )

    if not all(valid_number(v) for v in values):
        return None

    return values


def eligible_day(daily):

    return (
        daily.context.get(
            "personal_daily_sufficient"
        ) == 1
        and context_signature(daily) is not None
    )


def eligible_feature(name):

    # 日次観測では意味を持たない
    # 複数日統計を除外する。
    if "_daily_entropy_stddev" in name:
        return False

    if "_daily_dominance_stddev" in name:
        return False

    if "_boundary_" in name:
        return False

    return True


def build_personal_baselines(history, target):

    history = tuple(history)

    day_ids = [day.day for day in history]

    if len(set(day_ids)) != len(day_ids):
        raise ValueError("Duplicate history days")

    if any(
        day.day >= target.day
        for day in history
    ):
        raise ValueError(
            "Current or future day in history"
        )

    if not eligible_day(target):
        return {}

    signature = context_signature(target)

    selected = sorted(
        (
            day for day in history

            if target.day - MAX_HISTORY_DAYS
            <= day.day < target.day

            and eligible_day(day)

            and context_signature(day) == signature
        ),
        key=lambda day: day.day,
    )

    if len(selected) < MIN_HISTORY:
        return {}

    baselines = {}

    for name, current in target.behavior.items():

        if not eligible_feature(name):
            continue

        if not valid_number(current):
            continue

        samples = [
            (day.day, day.behavior.get(name))
            for day in selected
            if valid_number(day.behavior.get(name))
        ]

        if len(samples) < MIN_HISTORY:
            continue

        values = [
            value for _, value in samples
        ]

        center = float(median(values))

        mad = float(median(
            abs(value - center)
            for value in values
        ))

        scale = max(
            MAD_FACTOR * mad,
            abs(center) * RELATIVE_SCALE_FLOOR,
            ABSOLUTE_SCALE_FLOOR,
        )

        baselines[name] = PersonalBaseline(
            feature=name,
            samples=len(samples),
            center=center,
            mad=mad,
            scale=scale,
            first_day=samples[0][0],
            last_day=samples[-1][0],
            mature=(
                len(samples)
                >= RECOMMENDED_HISTORY
            ),
        )

    return baselines


def calculate_deviation(value, baseline):

    if not valid_number(value):
        return None

    if (
        not valid_number(baseline.scale)
        or baseline.scale <= 0
    ):
        raise ValueError("Invalid baseline scale")

    distance = (
        value - baseline.center
    ) / baseline.scale

    if not isfinite(distance):
        raise ValueError("Non-finite deviation")

    magnitude = abs(distance)

    score = 100.0 * (
        magnitude / (magnitude + 3.0)
    )

    return PersonalDeviation(
        feature=baseline.feature,
        observed=value,
        center=baseline.center,
        signed_distance=distance,
        score=score,
        samples=baseline.samples,
        mature=baseline.mature,
    )


def evaluate_personal_day(history, target):

    baselines = build_personal_baselines(
        history,
        target,
    )

    deviations = {}

    for name, baseline in baselines.items():

        result = calculate_deviation(
            target.behavior.get(name),
            baseline,
        )

        if result is not None:
            deviations[name] = result

    return deviations


def evaluate_personal_history(history):

    history = tuple(history)

    for previous, current in zip(
        history,
        history[1:],
    ):

        if current.day <= previous.day:
            raise ValueError(
                "History must be chronological"
            )

    return tuple(
        evaluate_personal_day(
            history[:index],
            target,
        )

        for index, target in enumerate(history)
    )
