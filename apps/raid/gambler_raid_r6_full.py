"""R6攻撃補正候補の全職業比較。隔離テストDB専用。"""

import csv
import os
import time
from collections import defaultdict
from contextlib import contextmanager
from pathlib import Path
from statistics import mean, median, pstdev
from unittest.mock import patch

from django.db import connection

from apps.battle import gambler_pve_simulation as pve
from apps.battle.engine.gambler_balance import get_luck_components
from apps.battle.engine.character_stats import (
    GAMBLER_EQUIPMENT_LUCK_CONVERSION_PERCENT,
)

from .engine import RaidBattleEngine
from .gambler_raid_r5 import GamblerRaidR5Tests, choose_buffs
from .gambler_raid_r4 import select_buffs
from .gambler_raid_r6_smoke import CANDIDATES, attack_bonus
from .services import summon_raid_boss
from .simulation import PART_PATTERNS, valid_condition


@contextmanager
def attack_candidate(bonus):
    if bonus == 0:
        yield
        return

    original_damage = RaidBattleEngine.gambler_damage
    original_get_stat = RaidBattleEngine.get_player_stat

    def adjusted_damage(engine, *args, **kwargs):
        ratio = engine.get_active_gambler_ratios().attack

        if ratio <= 0:
            raise AssertionError("Invalid gambler attack ratio")

        def attack_only_stat(stat, *a, **kw):
            value = original_get_stat(engine, stat, *a, **kw)

            if stat == "luck":
                return value + bonus / ratio

            return value

        with patch.object(
            engine,
            "get_player_stat",
            side_effect=attack_only_stat,
        ):
            return original_damage(engine, *args, **kwargs)

    with patch.object(
        RaidBattleEngine,
        "gambler_damage",
        adjusted_damage,
    ):
        yield


class GamblerRaidR6FullTests(GamblerRaidR5Tests):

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

        mode = os.environ.get(
            "GAMBLER_RAID_R6_MODE", "check"
        )

        self.assertIn(mode, ("check", "full"))

        output = Path(
            "local_simulation/gambler/2026-12-10/"
            f"csv/gambler_raid_r6_{mode}.csv"
        )

        self.assertFalse(
            output.exists(),
            "Existing CSV must not be overwritten",
        )

        output.parent.mkdir(parents=True, exist_ok=True)

        start = time.perf_counter()

        characters = {
            job: self.create_character(job)
            for job in pve.JOBS
        }

        self.assertEqual(len(characters), 8)

        tactics = {
            "full": list(pve.GAMBLER_TACTICS),
            "no_all_in": [
                item for item in pve.GAMBLER_TACTICS
                if item[0] != "all_in"
            ],
        }

        self.assertEqual(len(tactics["full"]), 5)
        self.assertEqual(len(tactics["no_all_in"]), 4)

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

        self.assertTrue(session.is_test)
        self.assertEqual(session.max_hp, 10**12)

        conditions = [
            (phase, pattern)
            for phase in range(1, 6)
            for pattern in PART_PATTERNS
            if valid_condition(phase, pattern)
        ]

        self.assertEqual(len(conditions), 12)

        if mode == "check":
            reincarnations = (1000,)
            gears = [
                gear for gear in pve.GEAR_PROFILES
                if gear[0] == "S42"
            ]
            trials = 1
        else:
            reincarnations = (0, 10, 100, 500, 1000)
            gears = list(pve.GEAR_PROFILES)
            trials = 10

        self.assertEqual(
            len(gears),
            1 if mode == "check" else 5,
        )

        expected = (
            len(reincarnations)
            * len(gears)
            * len(conditions)
            * trials
            * 15
        )

        self.assertEqual(
            expected,
            180 if mode == "check" else 45000,
        )

        rows = []
        keys = set()
        groups = defaultdict(list)
        summaries = defaultdict(list)

        print("\n========== RAID R6 ==========")
        print("MODE:", mode)
        print("EXPECTED:", expected)
        print("CANDIDATES:", CANDIDATES)
        print("CONDITIONS:", conditions)
        print("N2-F / LUK CONVERSION: 0.25%")
        print("EXTRA PLAYER HP: NONE")
        print("ATTACK BONUS: GAMBLER RAID ONLY")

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

            for gear, rank, level, style in gears:

                for character in characters.values():
                    self.equip_profile(
                        character, rank, level, style
                    )
                    character.refresh_from_db()

                lc, le = get_luck_components(
                    characters["gambler"]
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
                            + 40000
                            + trial
                        )

                        for job, character in characters.items():

                            if job == "gambler":
                                buffs = select_buffs(r, gear)

                                variants = [
                                    (
                                        candidate,
                                        tactic,
                                        preset,
                                        attack_bonus(lc, le, m, k),
                                    )
                                    for candidate, (m, k)
                                    in CANDIDATES.items()
                                    for tactic, preset
                                    in tactics.items()
                                ]
                            else:
                                buffs = choose_buffs(job)

                                variants = [
                                    ("native", "native", None, 0)
                                ]

                            for candidate, tactic, preset, bonus in variants:

                                if preset is not None:
                                    self.set_tactics(
                                        character, preset
                                    )

                                with attack_candidate(bonus):
                                    measured = self.measure_raid(
                                        character,
                                        session,
                                        buffs,
                                        seed,
                                    )

                                if tactic == "no_all_in":
                                    for flag in (
                                        "all_in_used",
                                        "fatal",
                                        "jackpot",
                                    ):
                                        self.assertEqual(
                                            measured[flag], 0
                                        )

                                key = (
                                    r, gear, phase, pattern,
                                    job, candidate, tactic, trial,
                                )

                                self.assertNotIn(key, keys)
                                keys.add(key)

                                row = {
                                    "reincarnations": r,
                                    "growth_profile": 0,
                                    "equipment_profile": gear,
                                    "part_pattern": pattern,
                                    "initial_boss_hp": initial_hp,
                                    "job": job,
                                    "candidate": candidate,
                                    "tactics": tactic,
                                    "trial": trial,
                                    "seed": seed,
                                    "buffs": "|".join(buffs),
                                    "character_luck": (
                                        lc if job == "gambler" else ""
                                    ),
                                    "equipment_luck": (
                                        le if job == "gambler" else ""
                                    ),
                                    "attack_bonus": bonus,
                                    **measured,
                                }

                                rows.append(row)
                                groups[key[:-1]].append(row)

                                summaries[
                                    job, candidate, tactic
                                ].append(row)

                                if (
                                    len(rows) % 150 == 0
                                    or len(rows) == expected
                                ):
                                    elapsed = (
                                        time.perf_counter() - start
                                    )

                                    eta = (
                                        elapsed / len(rows)
                                        * (expected - len(rows))
                                    )

                                    print(
                                        f"[{len(rows):,}/{expected:,}] "
                                        f"{len(rows)/expected*100:.2f}% "
                                        f"r={r} gear={gear} "
                                        f"phase={phase} parts={pattern} "
                                        f"elapsed={elapsed:.1f}s "
                                        f"ETA={eta/60:.1f}min",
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
        self.assertEqual(len(keys), expected)
        self.assertEqual(len(groups), expected // trials)
        self.assertEqual(len(summaries), 15)

        for runs in groups.values():
            self.assertEqual(len(runs), trials)

        paired = defaultdict(list)

        for row in rows:
            paired[
                row["reincarnations"],
                row["equipment_profile"],
                row["phase"],
                row["part_pattern"],
                row["trial"],
            ].append(row)

        for runs in paired.values():
            self.assertEqual(len(runs), 15)
            self.assertEqual(
                len({row["seed"] for row in runs}),
                1,
            )

        self.assertEqual(
            len(paired),
            expected // 15,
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

        print("\n========== JOB SUMMARY ==========")

        native = [
            row for row in rows
            if row["job"] != "gambler"
        ]

        native_mean = mean(
            row["damage"] for row in native
        )

        for key, runs in summaries.items():

            damages = [row["damage"] for row in runs]
            avg = mean(damages)

            print(
                f"{'/'.join(key)}: "
                f"n={len(runs):,} "
                f"mean={avg:,.2f} "
                f"median={median(damages):,.2f} "
                f"min={min(damages):,} "
                f"max={max(damages):,} "
                f"SD={pstdev(damages):,.2f} "
                f"native_ratio={avg/max(1,native_mean)*100:.4f}% "
                f"survival={mean(x['survived'] for x in runs)*100:.2f}% "
                f"actions={mean(x['player_actions'] for x in runs):.2f} "
                f"completed={mean(x['completed_actions'] for x in runs):.2f} "
                f"30actions={mean(x['reached_30'] for x in runs)*100:.2f}% "
                f"all_in={sum(x['all_in_used'] for x in runs)} "
                f"fatal={sum(x['fatal'] for x in runs)} "
                f"jackpot={sum(x['jackpot'] for x in runs)}"
            )

        print("\n========== COMPLETE ==========")
        print("ROWS:", len(rows))
        print("UNIQUE KEYS:", len(keys))
        print("DUPLICATES: 0")
        print("GROUPS:", len(groups))
        print("PAIRED CONDITIONS:", len(paired))
        print("MATCHED SEEDS: OK")
        print("NATIVE MEAN:", native_mean)
        print("GAMBLER BATTLES:", len(rows) - len(native))
        print("NATIVE BATTLES:", len(native))
        print(
            "DAMAGE CAP:",
            sum(
                row["damage"] == row["initial_boss_hp"]
                for row in rows
            ),
        )
        print("NO ALL_IN TACTICS: OK")
        print("BATTLE DB WRITES: BLOCKED")
        print("RAID HP UNCHANGED: OK")
        print("PART STATE UNCHANGED: OK")
        print("N2-F CONVERSION: OK")
        print("EXTRA PLAYER HP: NONE")
        print("ELAPSED:", round(time.perf_counter() - start, 2))
        print("CSV:", output.resolve())
