from dataclasses import dataclass
from random import Random
from statistics import mean, pstdev
from math import sqrt

from .player_models import (
    COOLDOWNS,
    sample_parameters,
)


OBSERVATION_DAYS = 7
SECONDS_PER_DAY = 86400


@dataclass(frozen=True)
class DayObservation:
    day: int
    active_seconds: int
    longest_session_seconds: int
    session_count: int

    cooldown_seconds: int

    exploration_runs: int
    arena_runs: int
    fishing_runs: int
    market_actions: int

    total_requests: int
    retry_requests: int
    parallel_requests: int
    cooldown_rejections: int

    timing_sample_count: int
    timing_mean: float
    timing_stddev: float


def sample_count(rng, count, probability):
    """二項分布の近似によって発生件数を生成する。"""

    if count <= 0 or probability <= 0:
        return 0

    if probability >= 1:
        return count

    if count <= 40:
        return sum(
            rng.random() < probability
            for _ in range(count)
        )

    expected = count * probability

    deviation = sqrt(
        count * probability * (1 - probability)
    )

    return max(
        0,
        min(
            count,
            round(rng.gauss(expected, deviation)),
        ),
    )


def sample_retries(rng, count, probability):
    """再送が繰り返される場合の追加通信数を推定する。"""

    if count <= 0 or probability <= 0:
        return 0

    probability = min(probability, 0.99)

    expected = (
        count * probability / (1 - probability)
    )

    deviation = (
        sqrt(count * probability)
        / (1 - probability)
    )

    return max(
        0,
        round(rng.gauss(expected, deviation)),
    )


def sample_delay(parameters, rng):
    return max(
        0.0,
        parameters.reaction_delay
        + rng.uniform(
            -parameters.timing_jitter,
            parameters.timing_jitter,
        ),
    )


def effective_cooldown(mode, day):
    # 登録直後から観測する想定
    if day >= 3:
        if mode == "beginner":
            mode = "normal"
        elif mode == "both":
            mode = "boost"

    return COOLDOWNS[mode]


def allocate_actions(count, weights):
    """総行動数を各ゲーム機能に配分する。"""

    weight_sum = sum(weights)

    divided = [
        divmod(count * weight, weight_sum)
        for weight in weights
    ]

    result = [value for value, _ in divided]

    remaining = count - sum(result)

    order = sorted(
        range(len(weights)),
        key=lambda i: divided[i][1],
        reverse=True,
    )

    for i in order[:remaining]:
        result[i] += 1

    return result


def sample_sessions(active_seconds, rng):
    if active_seconds <= 0:
        return 0, 0

    # セッション間に最低5分の休憩を想定
    max_sessions = min(
        5,
        1 + (SECONDS_PER_DAY - active_seconds) // 300,
        active_seconds,
    )

    session_count = rng.randint(1, max_sessions)

    if session_count == 1:
        return 1, active_seconds

    cuts = sorted(
        rng.sample(
            range(1, active_seconds),
            session_count - 1,
        )
    )

    boundaries = [0, *cuts, active_seconds]

    durations = [
        b - a
        for a, b in zip(
            boundaries,
            boundaries[1:],
        )
    ]

    return session_count, max(durations)


def simulate_day(parameters, day, rng):
    cooldown = effective_cooldown(
        parameters.cooldown_mode,
        day,
    )

    active_seconds = min(
        SECONDS_PER_DAY,
        max(
            0,
            round(
                parameters.active_hours
                * 3600
                * rng.uniform(0.65, 1.35)
            ),
        ),
    )

    # 休止日
    if rng.random() < 0.04:
        active_seconds = 0

    session_count, longest_session = (
        sample_sessions(active_seconds, rng)
    )

    delay = mean(
        sample_delay(parameters, rng)
        for _ in range(16)
    )

    # 各操作の所要時間（シミュレーション用の仮定）
    durations = (
        max(0.25, cooldown) + delay,
        max(0.25, cooldown) + delay,
        8 + delay,
        2 + delay,
    )

    weights = parameters.action_weights

    average_duration = sum(
        duration * weight
        for duration, weight in zip(durations, weights)
    ) / sum(weights)

    total_actions = int(
        active_seconds / average_duration
    )

    (
        exploration,
        arena,
        fishing,
        market,
    ) = allocate_actions(total_actions, weights)

    battle_runs = exploration + arena

    # 釣りは開始・終了の2リクエスト
    base_requests = (
        battle_runs
        + fishing * 2
        + market
    )

    retries = sample_retries(
        rng,
        base_requests,
        parameters.retry_rate,
    )

    parallel = sample_count(
        rng,
        base_requests,
        parameters.parallel_rate,
    )

    extra_requests = retries + parallel

    cooldown_rejections = 0

    if base_requests > 0 and cooldown > 0:
        battle_extras = sample_count(
            rng,
            extra_requests,
            battle_runs / base_requests,
        )

        cooldown_rejections = sample_count(
            rng,
            battle_extras,
            0.8,
        )

    # CTを除いた反応時間の代表サンプル
    sample_size = min(32, battle_runs)

    timing_samples = [
        sample_delay(parameters, rng)
        for _ in range(sample_size)
    ]

    timing_mean = (
        mean(timing_samples)
        if timing_samples else 0.0
    )

    timing_stddev = (
        pstdev(timing_samples)
        if len(timing_samples) >= 2 else 0.0
    )

    return DayObservation(
        day=day,
        active_seconds=active_seconds,
        longest_session_seconds=longest_session,
        session_count=session_count,
        cooldown_seconds=cooldown,
        exploration_runs=exploration,
        arena_runs=arena,
        fishing_runs=fishing,
        market_actions=market,
        total_requests=base_requests + extra_requests,
        retry_requests=retries,
        parallel_requests=parallel,
        cooldown_rejections=cooldown_rejections,
        timing_sample_count=sample_size,
        timing_mean=timing_mean,
        timing_stddev=timing_stddev,
    )


def simulate_player(profile, rng, days=OBSERVATION_DAYS):
    parameters = sample_parameters(profile, rng)

    return tuple(
        simulate_day(parameters, day, rng)
        for day in range(days)
    )
