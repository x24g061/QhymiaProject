from math import isfinite
from types import SimpleNamespace

from simulations.anti_bot.observation_v3 import (
    ActionEvent,
    ActionResult,
    EventType,
)

from simulations.anti_bot.temporal.streaming_temporal_v3 import (
    TemporalStatistics,
)

from simulations.anti_bot.temporal.autocorrelation_v3 import (
    AutocorrelationStatistics,
)

from simulations.anti_bot.temporal.repetition_v3 import (
    RepetitionStatistics,
)

from simulations.anti_bot.temporal.distribution_v3 import (
    extract_distribution_features,
)

from simulations.anti_bot.temporal.periodicity_v3 import (
    extract_periodicity_features,
)

from .live_volume import (
    OBSERVATION_DAYS,
    VOLUME_KEYS,
    volume_vector,
)


BATTLE_ACTIONS = frozenset({"exploration", "arena"})

BATTLE_PREFIXES = (
    "distribution_exploration_",
    "distribution_arena_",
    "periodicity_exploration_",
    "periodicity_arena_",
)


class LiveDay:
    def __init__(self):
        self.requests = 0
        self.battle_operations = 0
        self.hourly_requests = [0] * 24

        self.temporal = TemporalStatistics()
        self.autocorrelation = AutocorrelationStatistics()
        self.repetition = RepetitionStatistics()

    def add_request(self, timestamp, *, accepted_battle=None):
        if not isfinite(timestamp) or not 0 <= timestamp < 86400:
            raise ValueError("Timestamp outside observation day")

        if (
            accepted_battle is not None
            and accepted_battle not in BATTLE_ACTIONS
        ):
            raise ValueError("Unknown battle action")

        self.requests += 1
        self.hourly_requests[int(timestamp // 3600)] += 1

        # 全通信は件数として記録する。
        # 時間分析は実際に受付された戦闘操作だけを使用。
        if accepted_battle is None:
            return

        event = ActionEvent(
            timestamp=timestamp,
            action=accepted_battle,
            operation_id=self.battle_operations,
            event_type=EventType.REQUEST,
            result=ActionResult.UNKNOWN,
        )

        self.temporal.consume(event)

        self.autocorrelation.consume(
            timestamp, accepted_battle
        )

        self.repetition.consume(
            timestamp, accepted_battle
        )

        self.battle_operations += 1

    @property
    def occupied_hours(self):
        return sum(n > 0 for n in self.hourly_requests)

    @property
    def conservation_valid(self):
        return (
            sum(self.hourly_requests) == self.requests
            and self.temporal.normal_count
            == self.battle_operations
            and self.temporal.conservation_valid
            and self.autocorrelation.conservation_valid
            and self.repetition.conservation_valid
        )


def extract_window(days, *, observation_complete=False):
    days = tuple(days)

    if (
        observation_complete is not True
        or len(days) != OBSERVATION_DAYS
    ):
        raise ValueError("Incomplete observation window")

    if not all(day.conservation_valid for day in days):
        raise ValueError("Invalid day statistics")

    volume = volume_vector(
        [day.requests for day in days],
        sum(day.occupied_hours for day in days),
        max(day.occupied_hours for day in days),
    )

    features = dict(zip(VOLUME_KEYS, volume))

    # 元の計算処理をそのまま再利用する。
    # 実環境で再現不能な項目は出力しない。
    projected = tuple(
        SimpleNamespace(
            day=index,
            events_complete=True,
            collector=day,
        )
        for index, day in enumerate(days)
    )

    distribution, _ = extract_distribution_features(projected)
    periodicity, _ = extract_periodicity_features(projected)

    battle = {
        name: value
        for name, value in {
            **distribution,
            **periodicity,
        }.items()
        if name.startswith(BATTLE_PREFIXES)
    }

    if len(battle) != 308:
        raise ValueError("Battle feature schema mismatch")

    features.update(
        (name, battle[name])
        for name in sorted(battle)
    )

    if len(features) != 318:
        raise ValueError("Live feature schema mismatch")

    if any(
        value is not None and not isfinite(value)
        for value in features.values()
    ):
        raise ValueError("Nonfinite live feature")

    return features
