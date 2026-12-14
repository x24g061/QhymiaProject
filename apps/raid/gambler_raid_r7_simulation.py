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


class GamblerRaidR7SimulationTests(GamblerRaidR5Tests):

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

        self.assertTrue(
            str(connection.settings_dict["NAME"]).startswith("test_")
        )
        self.assertEqual(connection.vendor, "postgresql")
        self.assertEqual(
            GAMBLER_EQUIPMENT_LUCK_CONVERSION_PERCENT, 0.25
        )
        self.assertEqual(character_bonus(286), 755)

        mode = os.environ.get(
            "GAMBLER_RAID_R7_MODE", "smoke"
        )
        self.assertIn(mode, ("smoke", "full"))

        output = Path(
            "local_simulation/gambler/2026-12-11/"
            f"csv/gambler_raid_r7_simulation_{mode}.csv"
        )

        self.assertFalse(
            output.exists(),
            "Existing CSV must not be overwritten",
        )
        output.parent.mkdir(parents=True, exist_ok=True)

        characters = {
            job: self.create_character(job)
            for job in pve.JOBS
        }
        self.assertEqual(len(characters), 8)

        full_tactics = list(pve.GAMBLER_TACTICS)
        no_all_in = [
            item for item in full_tactics
            if item[0] != "all_in"
        ]

        self.assertEqual(len(full_tactics), 5)
        self.assertEqual(len(no_all_in), 4)

        for job, character in characters.items():
            if job != "gambler":
                self.set_tactics(
                    character, pve.NATIVE[job]["B"]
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

        if mode == "smoke":
            reincarnations = (0, 100, 1000)
            gears = [
                gear for gear in pve.GEAR_PROFILES
                if gear[0] in ("none", "C6", "S42")
            ]
            conditions = [conditions[0], conditions[-1]]
            profiles = (1, 2)
            trials = 1
        else:
            reincarnations = (0, 10, 100, 500, 1000)
            gears = list(pve.GEAR_PROFILES)
            profiles = (1, 2, 3, 4)
            trials = 5

        variants_expected = {
            (job, "native")
            for job in characters
            if job != "gambler"
        } | {
            ("gambler", candidate)
            for candidate in ("no_all_in", "normal", *CANDIDATES)
        }

        self.assertEqual(len(variants_expected), 18)

        expected_keys = {
            (r, profile, gear[0], phase, pattern, trial, job, candidate)
            for r, profile, gear, (phase, pattern), trial, (job, candidate)
            in product(
                reincarnations,
                profiles,
                gears,
                conditions,
                range(trials),
                variants_expected,
            )
        }

        expected = len(expected_keys)

        self.assertEqual(
            expected,
            648 if mode == "smoke" else 108000,
        )

        rows = []
        keys = set()
        paired = defaultdict(list)
        summaries = defaultdict(list)

        start = time.perf_counter()

        print("\n========== RAID R7 DIVINE GAMBLE ==========")
        print("MODE:", mode)
        print("EXPECTED:", expected)
        print("CANDIDATES:", CANDIDATES)
        print("GROWTH PROFILES:", profiles)
        print("TRIALS PER PROFILE:", trials)
        print("GROWTH OFFSET:", GROWTH_OFFSET)
        print("BATTLE OFFSET:", BATTLE_OFFSET)
        print("CONDITIONS:", conditions)
        print("N2-F CONVERSION: 0.25%")
        print("EXTRA PLAYER HP: NONE")

        for r in reincarnations:
            for profile in profiles:

                growth_seed = (
                    pve.BASE_SEED
                    + GROWTH_OFFSET
                    + r * 10000
                    + profile
                )

                for character in characters.values():

                    self.equip_profile(
                        character, None, 0, "none"
                    )

                    self.create_profile(
                        character, r, growth_seed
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

                    bonus = attack_bonus(lc, le)
                    self.assertGreaterEqual(bonus, 0)

                    for phase, pattern in conditions:

                        self.prepare_phase(
                            session, phase, pattern
                        )

                        initial_hp = session.current_hp

                        initial_parts = list(
                            session.parts.order_by("pk")
                            .values_list(
                                "pk", "current_hp", "broken_at"
                            )
                        )

                        for trial in range(trials):

                            seed = (
                                pve.BASE_SEED
                                + BATTLE_OFFSET
                                + r * 1000000
                                + profile * 10000
                                + trial
                            )

                            for job, character in characters.items():

                                if job == "gambler":

                                    buffs = select_buffs(r, gear)

                                    variants = [
                                        (
                                            "no_all_in",
                                            no_all_in,
                                            bonus,
                                            None,
                                            buffs,
                                        ),
                                        (
                                            "normal",
                                            full_tactics,
                                            bonus,
                                            (3, 18),
                                            buffs,
                                        ),
                                        *[
                                            (
                                                name,
                                                full_tactics,
                                                bonus,
                                                multipliers,
                                                (SPECIAL_BUFF,),
                                            )
                                            for name, multipliers
                                            in CANDIDATES.items()
                                        ],
                                    ]

                                else:

                                    buffs = choose_buffs(job)

                                    variants = [
                                        ("native", None, 0, None, buffs)
                                    ]

                                for candidate, preset, extra, multipliers, active_buffs in variants:

                                    if preset is not None:
                                        self.set_tactics(
                                            character, preset
                                        )

                                    with attack_candidate(extra):
                                        with (
                                            special_buff_candidate(*multipliers)
                                            if candidate in CANDIDATES
                                            else nullcontext()
                                        ):
                                            measured = self.measure_raid(
                                                character,
                                                session,
                                                active_buffs,
                                                seed,
                                            )

                                    if candidate in ("native", "no_all_in"):
                                        for flag in (
                                            "all_in_used",
                                            "fatal",
                                            "jackpot",
                                        ):
                                            self.assertEqual(
                                                measured[flag], 0
                                            )

                                    key = (
                                        r, profile, gear,
                                        phase, pattern, trial,
                                        job, candidate,
                                    )

                                    self.assertNotIn(key, keys)
                                    keys.add(key)

                                    row = {
                                        "reincarnations": r,
                                        "growth_profile": profile,
                                        "growth_seed": growth_seed,
                                        "equipment_profile": gear,
                                        "part_pattern": pattern,
                                        "initial_boss_hp": initial_hp,
                                        "job": job,
                                        "candidate": candidate,
                                        "tactics": (
                                            "native"
                                            if job != "gambler"
                                            else "no_all_in"
                                            if candidate == "no_all_in"
                                            else "full"
                                        ),
                                        "all_in_win_multiplier": (
                                            multipliers[0]
                                            if multipliers else ""
                                        ),
                                        "all_in_jackpot_multiplier": (
                                            multipliers[1]
                                            if multipliers else ""
                                        ),
                                        "trial": trial,
                                        "seed": seed,
                                        "buffs": "|".join(active_buffs),
                                        "special_buff": int(
                                            candidate in CANDIDATES
                                        ),
                                        "buff_slots_used": 3,
                                        "character_luck": (
                                            lc if job == "gambler" else ""
                                        ),
                                        "equipment_luck": (
                                            le if job == "gambler" else ""
                                        ),
                                        "attack_bonus": extra,
                                        **measured,
                                    }

                                    rows.append(row)
                                    paired[key[:6]].append(row)
                                    summaries[job, candidate].append(row)

                                    if (
                                        len(rows) % 150 == 0
                                        or len(rows) == expected
                                    ):
                                        elapsed = time.perf_counter() - start
                                        eta = (
                                            elapsed / len(rows)
                                            * (expected - len(rows))
                                        )

                                        print(
                                            f"[{len(rows):,}/{expected:,}] "
                                            f"{len(rows)/expected*100:.2f}% "
                                            f"r={r} profile={profile} "
                                            f"gear={gear} phase={phase} "
                                            f"parts={pattern} "
                                            f"elapsed={elapsed:.1f}s "
                                            f"ETA={eta/60:.1f}min",
                                            flush=True,
                                        )

                        session.refresh_from_db()

                        self.assertEqual(
                            session.current_hp, initial_hp
                        )

                        self.assertEqual(
                            list(
                                session.parts.order_by("pk")
                                .values_list(
                                    "pk", "current_hp", "broken_at"
                                )
                            ),
                            initial_parts,
                        )

        self.assertEqual(len(rows), expected)
        self.assertEqual(keys, expected_keys)
        self.assertEqual(len(paired), expected // 18)
        self.assertEqual(len(summaries), 18)

        for runs in paired.values():

            self.assertEqual(len(runs), 18)

            self.assertEqual(
                {(row["job"], row["candidate"]) for row in runs},
                variants_expected,
            )

            for field in (
                "seed", "growth_seed", "initial_boss_hp"
            ):
                self.assertEqual(
                    len({row[field] for row in runs}), 1
                )

            gambler_runs = [
                row for row in runs
                if row["job"] == "gambler"
            ]

            self.assertEqual(len(gambler_runs), 11)

            for field in (
                "character_luck",
                "equipment_luck",
                "attack_bonus",
            ):
                self.assertEqual(
                    len({row[field] for row in gambler_runs}), 1
                )

            normal_runs = [
                row for row in gambler_runs
                if not row["special_buff"]
            ]

            special_runs = [
                row for row in gambler_runs
                if row["special_buff"]
            ]

            self.assertEqual(len(normal_runs), 2)
            self.assertEqual(len(special_runs), 9)

            for subset in (normal_runs, special_runs):
                for field in ("buffs", "player_max_hp"):
                    self.assertEqual(
                        len({row[field] for row in subset}), 1
                    )

            for row in special_runs:
                self.assertEqual(row["buffs"], SPECIAL_BUFF)
                self.assertEqual(row["buff_slots_used"], 3)
                self.assertEqual(
                    (
                        row["all_in_win_multiplier"],
                        row["all_in_jackpot_multiplier"],
                    ),
                    CANDIDATES[row["candidate"]],
                )

            self.assertLessEqual(
                special_runs[0]["player_max_hp"],
                normal_runs[0]["player_max_hp"],
            )

        for runs in summaries.values():
            self.assertEqual(len(runs), expected // 18)

        growth_seeds = {row["growth_seed"] for row in rows}
        battle_seeds = {row["seed"] for row in rows}

        self.assertEqual(
            len(growth_seeds),
            len(reincarnations) * len(profiles),
        )
        self.assertEqual(
            len(battle_seeds),
            len(reincarnations) * len(profiles) * trials,
        )
        self.assertFalse(growth_seeds & battle_seeds)

        with output.open(
            "x", encoding="utf-8-sig", newline=""
        ) as stream:

            writer = csv.DictWriter(
                stream,
                fieldnames=list(rows[0]),
                lineterminator="\n",
            )

            writer.writeheader()
            writer.writerows(rows)

        native = [
            row for row in rows
            if row["job"] != "gambler"
        ]

        native_mean = mean(
            row["damage"] for row in native
        )

        print("\n========== JOB SUMMARY ==========")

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
                f"all_in={sum(x['all_in_used'] for x in runs)} "
                f"fatal={sum(x['fatal'] for x in runs)} "
                f"jackpot={sum(x['jackpot'] for x in runs)}"
            )

        print("\n========== JACKPOT COMPARISON ==========")

        for candidate in CANDIDATES:

            count = 0
            single_first = 0
            total_first = 0
            ratios = []
            hits = []

            for runs in paired.values():

                native_runs = [
                    x for x in runs
                    if x["job"] != "gambler"
                ]

                for row in runs:

                    if row["candidate"] != candidate:
                        continue

                    if not row["jackpot"]:
                        continue

                    count += 1
                    hits.append(row["all_in_damage"])

                    best_single = max(
                        x["max_single_damage"] for x in native_runs
                    )

                    best_total = max(
                        x["damage"] for x in native_runs
                    )

                    single_first += (
                        row["all_in_damage"] > best_single
                    )

                    total_first += (
                        row["damage"] > best_total
                    )

                    ratios.append(
                        row["damage"] / max(1, best_total)
                    )

            print(
                f"{candidate}: "
                f"jackpots={count} "
                f"single_first={single_first}/{count} "
                f"total_first={total_first}/{count} "
                f"max_all_in={max(hits, default=0):,} "
                f"mean_top_ratio={mean(ratios)*100 if ratios else 0:.2f}%"
            )

        print("\n========== COMPLETE ==========")
        print("ROWS:", len(rows))
        print("UNIQUE KEYS:", len(keys))
        print("DUPLICATES: 0")
        print("MISSING CONDITIONS: 0")
        print("PAIRED CONDITIONS:", len(paired))
        print("MATCHED SEEDS: OK")
        print("UNIQUE GROWTH SEEDS:", len(growth_seeds))
        print("UNIQUE BATTLE SEEDS:", len(battle_seeds))
        print("NATIVE MEAN:", native_mean)
        print("NATIVE BATTLES:", len(native))
        print("GAMBLER BATTLES:", len(rows) - len(native))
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
