from math import isfinite
from statistics import mean, median, pstdev


OBSERVATION_DAYS = 14

VOLUME_KEYS = (
    "request_mean",
    "request_stddev",
    "request_cv",
    "request_median",
    "request_max",
    "request_min",
    "active_day_fraction",
    "peak_request_fraction",
    "occupied_hour_fraction",
    "peak_daily_occupied_hours",
)


def volume_vector(counts, occupied_hours, peak_hours):
    counts = tuple(counts)

    if len(counts) != OBSERVATION_DAYS:
        raise ValueError("Expected 14 complete observation days")

    if any(type(n) is not int or n < 0 for n in counts):
        raise ValueError("Invalid request counts")

    active = sum(n > 0 for n in counts)
    total = sum(counts)

    if not (
        type(occupied_hours) is int
        and active <= occupied_hours <= min(total, 24 * active)
    ):
        raise ValueError("Invalid occupied hours")

    if not (
        type(peak_hours) is int
        and 0 <= peak_hours <= min(24, max(counts))
        and peak_hours <= occupied_hours
        and occupied_hours <= peak_hours * active
    ):
        raise ValueError("Invalid peak hours")

    average = mean(counts)
    stddev = pstdev(counts)

    values = (
        average,
        stddev,
        stddev / average if average else 0.0,
        median(counts),
        max(counts),
        min(counts),
        active / OBSERVATION_DAYS,
        max(counts) / total if total else 0.0,
        occupied_hours / (24 * OBSERVATION_DAYS),
        peak_hours,
    )

    if not all(isfinite(v) for v in values):
        raise ValueError("Nonfinite features")

    return values
