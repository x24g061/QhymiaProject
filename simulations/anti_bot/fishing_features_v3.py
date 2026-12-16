from math import sqrt


def ratio(numerator, denominator):
    return numerator / denominator if denominator else None


def merge_statistics(statistics):
    count = 0
    mean = 0.0
    m2 = 0.0

    for stats in statistics:
        if stats.count == 0:
            continue

        total = count + stats.count
        delta = stats.mean - mean

        m2 += (
            stats.m2
            + delta ** 2 * count * stats.count / total
        )

        mean += delta * stats.count / total
        count = total

    if count == 0:
        return 0, None, None

    stddev = sqrt(max(0.0, m2 / count))

    cv = (
        stddev / mean
        if count >= 2 and mean > 0
        else None
    )

    return count, mean, cv


def collect_fishing_features(observations):
    observations = tuple(observations)

    daily = []
    total_requests = 0
    fishing_requests = 0
    rejected_requests = 0
    previous = None

    for observation in observations:
        stats = observation.fishing_statistics

        if stats is None:
            raise ValueError("Fishing observation is not enabled")

        if not stats.conservation_valid:
            raise ValueError("Invalid fishing statistics")

        if previous is not None:
            previous_day, previous_stats = previous

            if observation.day != previous_day + 1:
                raise ValueError("Non-contiguous observation days")

            if previous_stats.pending_sessions != stats.opened_at_start:
                raise ValueError("Fishing session continuity mismatch")

        daily.append(stats)
        previous = observation.day, stats

        rejected = observation.network.fishing_rejections
        protected_starts = rejected - stats.rejected_finishes

        if protected_starts < 0:
            raise ValueError("Invalid fishing rejection count")

        current_requests = (
            stats.start_requests
            + stats.finish_requests
            + protected_starts
        )

        if current_requests > observation.total_requests:
            raise ValueError("Invalid fishing request count")

        fishing_requests += current_requests
        rejected_requests += rejected
        total_requests += observation.total_requests

    def total(name):
        return sum(getattr(stats, name) for stats in daily)

    starts = total("start_requests")
    finishes = total("finish_requests")
    completed = total("completed_sessions")
    successes = total("succeeded")

    duration_count, duration_mean, duration_cv = merge_statistics(
        stats.durations for stats in daily
    )

    interval_count, interval_mean, interval_cv = merge_statistics(
        stats.start_intervals for stats in daily
    )

    return {
        "days": len(daily),
        "fishing_requests": fishing_requests,
        "start_requests": starts,
        "finish_requests": finishes,
        "completed_sessions": completed,
        "duration_samples": duration_count,
        "interval_samples": interval_count,

        "J01": ratio(fishing_requests, total_requests),
        "J02": ratio(starts, len(daily)),
        "J03": ratio(successes, completed),
        "J04": ratio(total("near_minimum_finishes"), completed),
        "J05": ratio(total("early_requests"), finishes),
        "J06": ratio(total("superseded_sessions"), starts),
        "J07": ratio(total("expired_sessions"), finishes),
        "J08": duration_mean,
        "J09": duration_cv,
        "J10": interval_cv,
        "J11": ratio(total("closed_session_requests"), finishes),
        "J12": ratio(rejected_requests, fishing_requests),
    }
