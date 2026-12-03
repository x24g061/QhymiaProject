"""隔離テストDB専用レイド戦闘シミュレーション。"""

from collections import Counter
from itertools import combinations
from statistics import mean, median
from unittest.mock import patch

from django.db import connection
from django.utils import timezone

from apps.battle import simulation_v2 as sim
from apps.battle.boss_simulation import seeded_random

from .buffs import RAID_BUFFS
from .engine import RaidBattleEngine
from .models import RaidSessionPart


POWER_TARGETS = (
    200,
    600,
    2000,
    5000,
    10000,
    25000,
    50000,
    85000,
)

PHASE_HP_PERCENT = {
    1: 100,
    2: 75,
    3: 50,
    4: 25,
    5: 10,
}

PART_PATTERNS = {
    "intact": set(),
    "partial": {
        "abyss_eye",
        "left_arm",
        "outer_shell",
    },
    "broken": {
        "abyss_eye",
        "left_arm",
        "right_arm",
        "outer_shell",
        "origin_core",
    },
}


def select_profiles(targets=POWER_TARGETS, jobs=None):

    rows = list(sim.load_profiles())
    jobs = jobs or list(sim.TACTICS)

    for target in targets:

        for job in jobs:

            candidates = [
                row for row in rows
                if row["job"] == job
            ]

            row = min(
                candidates,
                key=lambda r: (
                    abs(r["power"] - target),
                    r["profile_id"],
                ),
            )

            yield dict(row) | {
                "target_stage": target,
            }


def buff_combinations():

    return list(
        combinations(RAID_BUFFS.keys(), 3)
    )


def prepare_session(session, phase, pattern):

    sim.require_isolation()

    broken = PART_PATTERNS[pattern]

    parts = list(
        session.parts.select_related("part")
    )

    broken_hp = sum(
        part.max_hp for part in parts
        if part.part.code in broken
    )

    phase_hp = (
        session.max_hp
        * PHASE_HP_PERCENT[phase]
        // 100
    )

    # 部位へのダメージも本体HPに反映される。
    # 矛盾する部位破壊条件は実行しない。

    if phase_hp > session.max_hp - broken_hp:
        raise ValueError(
            "フェーズと部位破壊状態が矛盾しています"
        )

    session.current_hp = phase_hp
    session.save(update_fields=["current_hp"])

    now = timezone.now()

    for part in parts:

        is_broken = part.part.code in broken

        part.current_hp = (
            0 if is_broken else part.max_hp
        )

        part.broken_at = (
            now if is_broken else None
        )

    RaidSessionPart.objects.bulk_update(
        parts,
        ["current_hp", "broken_at"],
    )


def valid_condition(phase, pattern):

    # 現行部位マスターのHP比率を基準とする。
    # partial: 25%
    # broken: 50%

    required_damage = {
        "intact": 0,
        "partial": 25,
        "broken": 50,
    }[pattern]

    return (
        PHASE_HP_PERCENT[phase]
        <= 100 - required_damage
    )


def measure(character, session, buffs, seed):

    sim.require_isolation()

    skill_counts = Counter()

    with (
        seeded_random(seed),
        connection.execute_wrapper(sim.reject_writes),
    ):

        engine = RaidBattleEngine(
            character,
            session,
            buffs,
        )

        original_turn = engine.player_turn

        def observed_turn():

            code = original_turn()
            skill_counts[code] += 1

            return code

        with patch.object(
            engine,
            "player_turn",
            observed_turn,
        ):

            result = engine.run()

    assert 0 <= result["damage"] <= session.current_hp

    assert (
        result["player_actions"]
        == result["completed_actions"]
        + result["skipped_actions"]
    )

    assert result["player_actions"] <= 30

    assert (
        session.current_hp - result["damage"]
        == result["enemy_hp"]
    )

    return {
        "seed": seed,
        "damage": result["damage"],
        "result": result["result"],
        "phase": result["phase"],
        "player_hp": result["player_hp"],
        "player_max_hp": result["player_max_hp"],
        "player_mp": result["player_mp"],
        "player_actions": result["player_actions"],
        "completed_actions": result["completed_actions"],
        "skipped_actions": result["skipped_actions"],
        "enemy_actions": result["enemy_actions"],
        "skill_counts": dict(skill_counts),
    }


def summarize(runs):

    damages = [
        row["damage"] for row in runs
    ]

    count = len(runs)

    return {
        "trials": count,
        "mean_damage": mean(damages),
        "median_damage": median(damages),
        "min_damage": min(damages),
        "max_damage": max(damages),
        "mean_actions": mean(
            r["completed_actions"] for r in runs
        ),
        "mean_enemy_actions": mean(
            r["enemy_actions"] for r in runs
        ),
        "survival_rate": sum(
            r["player_hp"] > 0 for r in runs
        ) / count,
        "zero_damage_rate": sum(
            r["damage"] == 0 for r in runs
        ) / count,
        "action_limit_rate": sum(
            r["player_actions"] == 30 for r in runs
        ) / count,
        "victory_rate": sum(
            r["result"] == "victory" for r in runs
        ) / count,
    }
