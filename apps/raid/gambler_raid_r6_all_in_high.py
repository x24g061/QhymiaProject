"""ALL IN倍率候補のレイド検証。隔離テストDB専用。"""

import csv
import os
import time
from contextlib import contextmanager
from unittest.mock import patch

from .engine import RaidBattleEngine

from collections import defaultdict
from itertools import product
from pathlib import Path
from statistics import mean, median

from django.db import connection

from apps.battle import gambler_pve_simulation as pve

from apps.battle.engine.gambler_balance import (
    get_luck_components,
)

from apps.battle.engine.character_stats import (
    GAMBLER_EQUIPMENT_LUCK_CONVERSION_PERCENT,
)

from .gambler_raid_r5 import GamblerRaidR5Tests
from .gambler_raid_r4 import select_buffs
from .gambler_raid_r6_full import attack_candidate

from .gambler_raid_r6_candidate_g import (
    attack_bonus,
    character_bonus,
)

from .services import summon_raid_boss
from .simulation import PART_PATTERNS, valid_condition


ALL_IN_CANDIDATES = {
    "E": (15.0, 80.0),
    "F": (18.0, 100.0),
    "G": (20.0, 120.0),
    "H": (25.0, 150.0),
}


@contextmanager
def all_in_candidate(win, jackpot):
    original = RaidBattleEngine.gambler_damage

    def adjusted(engine, multiplier, attack_name):
        if attack_name == "オールイン":
            if multiplier == 3.0:
                multiplier = win
                engine.logs.append(
                    f"検証用ALL IN勝利倍率: {win:g}"
                )
            elif multiplier == 18.0:
                multiplier = jackpot
                engine.logs.append(
                    f"検証用ALL IN JACKPOT倍率: {jackpot:g}"
                )
            else:
                raise AssertionError(
                    f"Unexpected ALL IN multiplier: {multiplier}"
                )

        return original(
            engine, multiplier, attack_name
        )

    with patch.object(
        RaidBattleEngine,
        "gambler_damage",
        adjusted,
    ):
        yield


class GamblerRaidR6AllInHighTests(GamblerRaidR5Tests):

    def test_gambler_simulation(self):

        self.assertTrue(
            str(connection.settings_dict["NAME"])
            .startswith("test_")
        )

        self.assertEqual(connection.vendor, "postgresql")

        self.assertEqual(
            GAMBLER_EQUIPMENT_LUCK_CONVERSION_PERCENT,
            0.25,
        )

        self.assertEqual(character_bonus(286), 755)

        mode = os.environ.get(
            "GAMBLER_RAID_ALL_IN_HIGH_MODE", "smoke"
        )

        self.assertIn(mode, ("smoke", "full"))

        output = Path(
            "local_simulation/gambler/2026-12-10/"
            f"csv/gambler_raid_r6_all_in_high_{mode}.csv"
        )

        self.assertFalse(
            output.exists(),
            "Existing CSV must not be overwritten",
        )

        output.parent.mkdir(parents=True, exist_ok=True)

        character = self.create_character("gambler")

        tactics = {
            candidate: list(pve.GAMBLER_TACTICS)
            for candidate in ALL_IN_CANDIDATES
        }

        self.assertEqual(len(tactics), 4)

        session = summon_raid_boss(
            user=character.user,
            max_hp=10**12,
            is_test=True,
        )

        self.assertTrue(session.is_test)
        self.assertEqual(session.max_hp, 10**12)

        conditions = [
            (phase, pattern)
            for phase in range(1, 6)
            for pattern in PART_PATTERNS
            if valid_condition(phase, pattern)
        ]

        self.assertEqual(len(conditions), 12)

        if mode == "smoke":
            reincarnations = (0, 100, 1000)

            gears = [
                gear for gear in pve.GEAR_PROFILES
                if gear[0] in ("none", "C6", "S42")
            ]

            conditions = [
                conditions[0],
                conditions[-1],
            ]

            trials = 1

        else:
            reincarnations = (0, 10, 100, 500, 1000)
            gears = list(pve.GEAR_PROFILES)
            trials = 10

        expected_keys = {
            (r, gear[0], phase, pattern, tactic, trial)
            for r, gear, (phase, pattern), tactic, trial
            in product(
                reincarnations,
                gears,
                conditions,
                tactics,
                range(trials),
            )
        }

        expected = len(expected_keys)

        self.assertEqual(
            expected,
            72 if mode == "smoke" else 12000,
        )

        rows = []
        keys = set()
        paired = defaultdict(list)
        start = time.perf_counter()

        print("\n========== RAID ALL IN ==========")
        print("CANDIDATES:", ALL_IN_CANDIDATES)
        print("MODE:", mode)
        print("EXPECTED:", expected)
        print("CONDITIONS:", conditions)
        print("N2-F CONVERSION: 0.25%")
        print("EXTRA PLAYER HP: NONE")

        for r in reincarnations:

            self.equip_profile(
                character, None, 0, "none"
            )

            self.create_profile(
                character,
                r,
                pve.BASE_SEED + r * 100,
            )

            for gear, rank, level, style in gears:

                self.equip_profile(
                    character, rank, level, style
                )

                character.refresh_from_db()

                lc, le = get_luck_components(character)
                bonus = attack_bonus(lc, le)

                self.assertGreaterEqual(bonus, 0)

                buffs = select_buffs(r, gear)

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
                            + 40000
                            + trial
                        )

                        for tactic, preset in tactics.items():

                            self.set_tactics(
                                character, preset
                            )

                            with attack_candidate(bonus), all_in_candidate(
                                *ALL_IN_CANDIDATES[tactic]
                            ):

                                measured = self.measure_raid(
                                    character,
                                    session,
                                    buffs,
                                    seed,
                                )

                            key = (
                                r, gear, phase,
                                pattern, tactic, trial,
                            )

                            self.assertNotIn(key, keys)
                            keys.add(key)

                            row = {
                                "reincarnations": r,
                                "growth_profile": 0,
                                "equipment_profile": gear,
                                "part_pattern": pattern,
                                "initial_boss_hp": initial_hp,
                                "job": "gambler",
                                "candidate": tactic,
                                "all_in_win_multiplier": ALL_IN_CANDIDATES[tactic][0],
                                "all_in_jackpot_multiplier": ALL_IN_CANDIDATES[tactic][1],
                                "tactics": "full",
                                "trial": trial,
                                "seed": seed,
                                "buffs": "|".join(buffs),
                                "character_luck": lc,
                                "equipment_luck": le,
                                "attack_bonus": bonus,
                                **measured,
                            }

                            rows.append(row)

                            paired[
                                r, gear, phase,
                                pattern, trial,
                            ].append(row)

                            if (
                                mode == "smoke"
                                or len(rows) % 100 == 0
                                or len(rows) == expected
                            ):
                                elapsed = (
                                    time.perf_counter() - start
                                )

                                print(
                                    f"[{len(rows):,}/{expected:,}] "
                                    f"r={r} gear={gear} "
                                    f"phase={phase} parts={pattern} "
                                    f"tactic={tactic} "
                                    f"bonus={bonus:,.2f} "
                                    f"damage={measured['damage']:,} "
                                    f"result={measured['result']} "
                                    f"actions={measured['player_actions']} "
                                    f"elapsed={elapsed:.2f}s",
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
        self.assertEqual(keys, expected_keys)
        self.assertEqual(len(paired), expected // 4)

        for runs in paired.values():

            self.assertEqual(len(runs), 4)

            self.assertEqual(
                {row["candidate"] for row in runs},
                set(ALL_IN_CANDIDATES),
            )

            for field in (
                "seed",
                "buffs",
                "character_luck",
                "equipment_luck",
                "attack_bonus",
                "initial_boss_hp",
            ):
                self.assertEqual(
                    len({row[field] for row in runs}),
                    1,
                )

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

        print("\n========== TACTICS SUMMARY ==========")

        for tactic in tactics:

            runs = [
                row for row in rows
                if row["candidate"] == tactic
            ]

            damages = [row["damage"] for row in runs]

            print(
                f"{tactic}: "
                f"n={len(runs)} "
                f"mean={mean(damages):,.2f} "
                f"median={median(damages):,.2f} "
                f"min={min(damages):,} "
                f"max={max(damages):,} "
                f"survival={mean(x['survived'] for x in runs)*100:.2f}% "
                f"actions={mean(x['player_actions'] for x in runs):.2f} "
                f"all_in={sum(x['all_in_used'] for x in runs)} "
                f"fatal={sum(x['fatal'] for x in runs)} "
                f"jackpot={sum(x['jackpot'] for x in runs)}"
            )

        print("\n========== COMPLETE ==========")
        print("ROWS:", len(rows))
        print("UNIQUE KEYS:", len(keys))
        print("DUPLICATES: 0")
        print("MISSING CONDITIONS: 0")
        print("PAIRED CONDITIONS:", len(paired))
        print("MATCHED SEEDS: OK")
        print("ALL IN CANDIDATE COVERAGE: OK")
        print("RAID HP UNCHANGED: OK")
        print("PART STATE UNCHANGED: OK")
        print("N2-F CONVERSION: OK")
        print("EXTRA PLAYER HP: NONE")
        print("ELAPSED:", round(time.perf_counter() - start, 2))
        print("CSV:", output.resolve())
