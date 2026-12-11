"""R7神々への賭博・全職業比較検証。隔離テストDB専用。"""

import csv
import os
import time

from collections import defaultdict
from contextlib import nullcontext
from itertools import product
from pathlib import Path
from statistics import mean, median, pstdev

from django.db import connection
from unittest.mock import patch
from .engine import RaidBattleEngine

from apps.battle import gambler_pve_simulation as pve
from apps.battle.engine.gambler_balance import get_luck_components
from apps.battle.engine.character_stats import (
    GAMBLER_EQUIPMENT_LUCK_CONVERSION_PERCENT,
)

from .gambler_raid_r5 import GamblerRaidR5Tests, choose_buffs
from .gambler_raid_r4 import select_buffs
from .gambler_raid_r6_full import attack_candidate
from .gambler_raid_r6_candidate_g import attack_bonus, character_bonus
from .gambler_raid_r7_special import (
    SPECIAL_BUFF,
    CANDIDATES,
    special_buff_candidate,
)
from .services import summon_raid_boss
from .simulation import PART_PATTERNS, valid_condition


GROWTH_OFFSET = 10_000_000_000
BATTLE_OFFSET = 20_000_000_000


class GamblerRaidR7DiagnosisTests(GamblerRaidR5Tests):

    def measure_raid(self, character, session, buffs, seed):

        metrics = {
            "max_single_damage": 0,
            "all_in_damage": 0,
            "damage_events": 0,
        }

        original_damage = RaidBattleEngine.deal_target_damage
        original_gambler = RaidBattleEngine.gambler_damage

        def damage(engine, *args, **kwargs):

            before = engine.enemy_hp
            result = original_damage(engine, *args, **kwargs)
            dealt = max(0, before - engine.enemy_hp)

            metrics["max_single_damage"] = max(
                metrics["max_single_damage"], dealt
            )

            if dealt > 0:
                metrics["damage_events"] += 1

            return result

        def gambler_damage(engine, multiplier, attack_name):

            before = engine.enemy_hp

            result = original_gambler(
                engine, multiplier, attack_name
            )

            if attack_name == "オールイン":
                metrics["all_in_damage"] += max(
                    0, before - engine.enemy_hp
                )

            return result

        with (
            patch.object(
                RaidBattleEngine,
                "deal_target_damage",
                damage,
            ),
            patch.object(
                RaidBattleEngine,
                "gambler_damage",
                gambler_damage,
            ),
        ):
            result = super().measure_raid(
                character, session, buffs, seed
            )

        self.assertLessEqual(
            metrics["max_single_damage"], result["damage"]
        )

        self.assertLessEqual(
            metrics["all_in_damage"], result["damage"]
        )

        if not result["all_in_used"] or result["fatal"]:
            self.assertEqual(metrics["all_in_damage"], 0)

        result.update(metrics)
        return result


    def test_gambler_simulation(self):
        from .balance import boost_raid_damage

        self.assertTrue(
            str(connection.settings_dict["NAME"]).startswith("test_")
        )
        self.assertEqual(connection.vendor, "postgresql")

        cases = [
            (10, 4, "C6", 2, 142065),
            (100, 1, "none", 4, 148244),
            (100, 1, "F0", 4, 148453),
            (100, 3, "none", 0, 147562),
            (100, 3, "F0", 0, 147771),
        ]

        characters = {
            job: self.create_character(job)
            for job in pve.JOBS
        }

        character = characters["gambler"]

        session = summon_raid_boss(
            user=character.user,
            max_hp=10**12,
            is_test=True,
        )

        original_damage = RaidBattleEngine.deal_target_damage

        for r, profile, gear, trial, expected in cases:

            growth_seed = (
                pve.BASE_SEED
                + GROWTH_OFFSET
                + r * 10000
                + profile
            )

            seed = (
                pve.BASE_SEED
                + BATTLE_OFFSET
                + r * 1000000
                + profile * 10000
                + trial
            )

            for c in characters.values():
                self.equip_profile(c, None, 0, "none")
                self.create_profile(c, r, growth_seed)

            _, rank, level, style = next(
                g for g in pve.GEAR_PROFILES
                if g[0] == gear
            )

            for c in characters.values():
                self.equip_profile(c, rank, level, style)
                c.refresh_from_db()

            lc, le = get_luck_components(character)
            bonus = attack_bonus(lc, le)

            self.prepare_phase(session, 2, "intact")
            self.set_tactics(character, list(pve.GAMBLER_TACTICS))

            print("\n========== CASE ==========")
            print("REINCARNATIONS:", r)
            print("PROFILE:", profile)
            print("GEAR:", gear)
            print("TRIAL:", trial)
            print("SEED:", seed)
            print("CHARACTER LUK:", lc)
            print("EQUIPMENT LUK:", le)
            print("G1 BONUS:", bonus)

            traces = []

            def trace_damage(engine, damage, *args, **kwargs):

                raw = damage
                shield = engine.shield_hits
                boosted = int(boost_raid_damage(raw))

                before_shield = max(
                    1,
                    boosted
                    * engine.buff_effects["damage_percent"]
                    * engine.part_effects["damage_taken_percent"]
                    // 10000,
                )

                before_hp = engine.enemy_hp

                result = original_damage(
                    engine, damage, *args, **kwargs
                )

                traces.append({
                    "raw": raw,
                    "boosted": boosted,
                    "shield_hits": shield,
                    "before_shield": before_shield,
                    "actual": before_hp - engine.enemy_hp,
                    "target_hp_before": before_hp,
                })

                return result

            with (
                patch.object(
                    RaidBattleEngine,
                    "deal_target_damage",
                    trace_damage,
                ),
                attack_candidate(bonus),
                special_buff_candidate(10, 150),
            ):
                result = self.measure_raid(
                    character,
                    session,
                    (SPECIAL_BUFF,),
                    seed,
                )

            print("JACKPOT:", result["jackpot"])
            print("EXPECTED DAMAGE:", expected)
            print("ACTUAL DAMAGE:", result["all_in_damage"])

            for hit in traces:
                print("HIT:", hit)

            matched = [
                hit for hit in traces
                if hit["actual"] == result["all_in_damage"]
            ]

            print("JACKPOT TRACE:", matched)
            print(
                "REPRODUCED:",
                result["jackpot"] == 1
                and result["all_in_damage"] == expected
            )

            self.assertEqual(result["jackpot"], 1)
            self.assertEqual(result["all_in_damage"], expected)
            self.assertTrue(matched)

        print("\nDIAGNOSIS: ALL 5 CASES REPRODUCED")
