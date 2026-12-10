"""ギャンブラーのレイド性能検証。隔離テストDB専用。"""

import csv
import time
from collections import defaultdict
from pathlib import Path
from statistics import mean, median, pstdev

from django.db import connection

from apps.battle import gambler_pve_simulation as pve
from apps.battle import simulation_v2 as sim
from apps.battle.boss_simulation import seeded_random
from apps.battle.engine.character_stats import (
    GAMBLER_EQUIPMENT_LUCK_CONVERSION_PERCENT,
)
from apps.battle.engine.gambler_balance import (
    get_character_gambler_ratios,
)

from .engine import RaidBattleEngine
from .services import summon_raid_boss



import os

from django.utils import timezone

from .gambler_raid_r4 import select_buffs
from .simulation import (
    PHASE_HP_PERCENT,
    PART_PATTERNS,
    valid_condition,
)
from .phases import get_raid_phase
from .part_effects import get_broken_part_codes
from .models import RaidSessionPart


def choose_buffs(job):
    if job == "gambler":
        return (
            "abyss_eye",
            "life_cycle",
            "limit_break",
        )

    attack = (
        "magic_god"
        if job in ("wizard", "priest")
        else "war_god"
    )

    return (
        attack,
        "godspeed",
        "limit_break",
    )


class GamblerRaidR5Tests(
    pve.GamblerPvESimulationTests
):

    def measure_raid(
        self, character, session, buffs, seed
    ):
        character.refresh_from_db()

        with seeded_random(seed):
            with connection.execute_wrapper(
                sim.reject_writes
            ):
                engine = RaidBattleEngine(
                    character,
                    session,
                    buffs,
                )

                self.assertEqual(
                    engine.player_hp,
                    engine.player_max_hp,
                )

                self.assertEqual(
                    engine.player_mp,
                    engine.player_max_mp,
                )

                if character.job == "gambler":
                    self.assertEqual(
                        engine.gambler_ratios,
                        get_character_gambler_ratios(
                            character
                        ),
                    )

                result = engine.run()

        self.assertEqual(
            result["phase"],
            get_raid_phase(
                session.current_hp,
                session.max_hp,
            ).number,
        )

        self.assertGreaterEqual(
            result["damage"], 0
        )

        self.assertLessEqual(
            result["damage"],
            session.current_hp,
        )

        self.assertEqual(
            session.current_hp - result["damage"],
            result["enemy_hp"],
        )

        self.assertLessEqual(
            result["player_actions"], 30
        )

        self.assertEqual(
            result["player_actions"],
            result["completed_actions"]
            + result["skipped_actions"],
        )

        used = int(bool(getattr(
            engine,
            "gambler_all_in_used",
            False,
        )))

        fatal = int(bool(getattr(
            engine,
            "gambler_all_in_fatal",
            False,
        )))

        jackpot = int(any(
            "JACKPOT" in str(log)
            for log in result["logs"]
        ))

        if fatal:
            self.assertEqual(used, 1)
            self.assertEqual(result["player_hp"], 0)

        if character.job != "gambler":
            self.assertEqual(used, 0)
            self.assertEqual(fatal, 0)

        return {
            "damage": result["damage"],
            "result": result["result"],
            "phase": result["phase"],
            "player_hp": result["player_hp"],
            "player_max_hp": result["player_max_hp"],
            "player_hp_percent": (
                result["player_hp"]
                / result["player_max_hp"] * 100
            ),
            "player_mp": result["player_mp"],
            "player_actions": result["player_actions"],
            "completed_actions": result["completed_actions"],
            "skipped_actions": result["skipped_actions"],
            "enemy_actions": result["enemy_actions"],
            "survived": int(result["player_hp"] > 0),
            "reached_30": int(
                result["player_actions"] == 30
            ),
            "all_in_used": used,
            "fatal": fatal,
            "jackpot": jackpot,
        }


    def prepare_phase(self, session, phase, pattern):
        self.assertTrue(
            str(connection.settings_dict["NAME"])
            .startswith("test_")
        )

        self.assertTrue(session.is_test)

        broken = PART_PATTERNS[pattern]

        parts = list(
            session.parts.select_related("part")
        )

        broken_hp = sum(
            part.max_hp
            for part in parts
            if part.part.code in broken
        )

        hp = (
            session.max_hp
            * PHASE_HP_PERCENT[phase]
            // 100
        )

        self.assertLessEqual(
            hp + broken_hp,
            session.max_hp,
        )

        session.current_hp = hp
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

        session.refresh_from_db()

        self.assertEqual(
            get_broken_part_codes(session),
            broken,
        )

        self.assertEqual(
            get_raid_phase(
                session.current_hp,
                session.max_hp,
            ).number,
            phase,
        )

    def test_gambler_simulation(self):
        self.assertTrue(
            str(connection.settings_dict["NAME"])
            .startswith("test_")
        )

        self.assertEqual(
            connection.vendor,
            "postgresql",
        )

        self.assertEqual(
            GAMBLER_EQUIPMENT_LUCK_CONVERSION_PERCENT,
            0.25,
        )

        mode = os.environ.get(
            "GAMBLER_RAID_R5_MODE", "smoke"
        )

        self.assertIn(mode, ("smoke", "full"))

        output = Path(
            "local_simulation/gambler/2026-12-10/"
            f"csv/gambler_raid_r5_{mode}.csv"
        )

        output.parent.mkdir(
            parents=True,
            exist_ok=True,
        )

        self.assertFalse(output.exists())

        start = time.perf_counter()

        characters = {
            job: self.create_character(job)
            for job in pve.JOBS
        }

        self.assertEqual(len(characters), 8)

        tactics_a = list(pve.GAMBLER_TACTICS)

        tactics_b = [
            item for item in tactics_a
            if item[0] != "all_in"
        ]

        self.assertEqual(len(tactics_a), 5)
        self.assertEqual(len(tactics_b), 4)

        for job, character in characters.items():
            if job != "gambler":
                self.set_tactics(
                    character,
                    pve.NATIVE[job]["B"],
                )

        session = summon_raid_boss(
            user=characters["gambler"].user,
            max_hp=10**12,
            is_test=True,
        )

        conditions = [
            (phase, pattern)
            for phase in range(1, 6)
            for pattern in PART_PATTERNS
            if valid_condition(phase, pattern)
        ]

        self.assertEqual(len(conditions), 12)

        if mode == "smoke":
            reincarnations = (1000,)
            gear_names = {"S42"}
            trials = 1
        else:
            reincarnations = (0, 100, 1000)
            gear_names = {"none", "C6", "S42"}
            trials = 10

        gears = [
            gear for gear in pve.GEAR_PROFILES
            if gear[0] in gear_names
        ]

        self.assertEqual(
            len(gears), len(gear_names)
        )

        expected = (
            len(reincarnations)
            * len(gears)
            * len(conditions)
            * 9
            * trials
        )

        self.assertEqual(
            expected,
            108 if mode == "smoke" else 9720,
        )

        rows = []
        groups = defaultdict(list)

        print("\n========== RAID R5 ==========")
        print("MODE:", mode)
        print("予定戦闘数:", expected)
        print("フェーズ・部位条件:", conditions)
        print("N2-F / LUK変換率0.25%")
        print("追加HP補正なし")

        for r in reincarnations:

            for character in characters.values():
                self.equip_profile(
                    character, None, 0, "none"
                )

                self.create_profile(
                    character,
                    r,
                    pve.BASE_SEED + r * 100,
                )

            for gear_name, rank, level, style in gears:

                for character in characters.values():
                    self.equip_profile(
                        character, rank, level, style
                    )

                for phase, pattern in conditions:

                    self.prepare_phase(
                        session, phase, pattern
                    )

                    initial_hp = session.current_hp

                    initial_parts = list(
                        session.parts.order_by("pk")
                        .values_list(
                            "pk",
                            "current_hp",
                            "broken_at",
                        )
                    )

                    for trial in range(trials):

                        seed = (
                            pve.BASE_SEED
                            + r * 1000000
                            + 30000
                            + trial
                        )

                        for job, character in characters.items():

                            if job == "gambler":
                                variants = (
                                    ("A", tactics_a),
                                    ("B", tactics_b),
                                )

                                buffs = select_buffs(
                                    r, gear_name
                                )
                            else:
                                variants = (
                                    ("native", None),
                                )

                                buffs = choose_buffs(job)

                            for code, tactics in variants:

                                if tactics is not None:
                                    self.set_tactics(
                                        character, tactics
                                    )

                                measured = self.measure_raid(
                                    character,
                                    session,
                                    buffs,
                                    seed,
                                )

                                if code == "B":
                                    for key in (
                                        "all_in_used",
                                        "fatal",
                                        "jackpot",
                                    ):
                                        self.assertEqual(
                                            measured[key], 0
                                        )

                                row = {
                                    "reincarnations": r,
                                    "growth_profile": 0,
                                    "equipment_profile": gear_name,
                                    "part_pattern": pattern,
                                    "initial_boss_hp": initial_hp,
                                    "job": job,
                                    "tactics": code,
                                    "trial": trial,
                                    "seed": seed,
                                    "buffs": "|".join(buffs),
                                    **measured,
                                }

                                rows.append(row)

                                groups[
                                    r, gear_name,
                                    phase, pattern,
                                    job, code
                                ].append(row)

                                if (
                                    len(rows) % 90 == 0
                                    or mode == "smoke"
                                ):
                                    print(
                                        f"[{len(rows)}/{expected}] "
                                        f"r={r} gear={gear_name} "
                                        f"phase={phase} "
                                        f"parts={pattern} "
                                        f"job={job} tactics={code} "
                                        f"damage={row['damage']:,}",
                                        flush=True,
                                    )

                    session.refresh_from_db()

                    self.assertEqual(
                        session.current_hp,
                        initial_hp,
                    )

                    self.assertEqual(
                        list(
                            session.parts.order_by("pk")
                            .values_list(
                                "pk",
                                "current_hp",
                                "broken_at",
                            )
                        ),
                        initial_parts,
                    )

        self.assertEqual(len(rows), expected)

        self.assertEqual(
            len(groups), expected // trials
        )

        for runs in groups.values():
            self.assertEqual(len(runs), trials)

        with output.open(
            "x",
            encoding="utf-8-sig",
            newline="",
        ) as stream:

            writer = csv.DictWriter(
                stream,
                fieldnames=list(rows[0]),
                lineterminator="\n",
            )

            writer.writeheader()
            writer.writerows(rows)

        print("\n========== PHASE SUMMARY ==========")

        for phase, pattern in conditions:

            print(
                f"\n--- phase={phase} "
                f"parts={pattern} ---"
            )

            for job in pve.JOBS:

                codes = (
                    ("A", "B")
                    if job == "gambler"
                    else ("native",)
                )

                for code in codes:

                    runs = [
                        row for row in rows
                        if row["phase"] == phase
                        and row["part_pattern"] == pattern
                        and row["job"] == job
                        and row["tactics"] == code
                    ]

                    damages = [
                        row["damage"] for row in runs
                    ]

                    print(
                        f"{job}/{code}: "
                        f"n={len(runs)} "
                        f"mean={mean(damages):,.2f} "
                        f"median={median(damages):,.2f} "
                        f"max={max(damages):,} "
                        f"SD={pstdev(damages):,.2f} "
                        f"survival={mean(x['survived'] for x in runs)*100:.2f}% "
                        f"actions={mean(x['player_actions'] for x in runs):.2f} "
                        f"30actions={mean(x['reached_30'] for x in runs)*100:.2f}% "
                        f"fatal={sum(x['fatal'] for x in runs)} "
                        f"jackpot={sum(x['jackpot'] for x in runs)}"
                    )

        print("\n========== COMPLETE ==========")
        print("戦闘数:", len(rows))
        print("条件別グループ数:", len(groups))
        print("フェーズ・部位パターン数:", len(conditions))

        print(
            "ダメージ上限到達:",
            sum(
                x["damage"] == x["initial_boss_hp"]
                for x in rows
            ),
        )

        print("戦術BのALL_IN発動なし: OK")
        print("戦闘中のDB更新なし: OK")
        print("レイドHPのDB保持: OK")
        print("部位状態のDB保持: OK")
        print("N2-F補正確認: OK")
        print(
            "実行時間:",
            round(time.perf_counter() - start, 2),
            "秒",
        )
        print("CSV:", output.resolve())
