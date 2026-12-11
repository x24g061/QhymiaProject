"""R6独立シード・全職業比較検証。隔離テストDB専用。"""

import csv
import os
import time

from collections import defaultdict
from contextlib import nullcontext
from itertools import product
from pathlib import Path
from statistics import mean, median, pstdev

from django.db import connection

from apps.battle import gambler_pve_simulation as pve
from apps.battle.engine.gambler_balance import get_luck_components
from apps.battle.engine.character_stats import (
    GAMBLER_EQUIPMENT_LUCK_CONVERSION_PERCENT,
)

from .gambler_raid_r5 import GamblerRaidR5Tests, choose_buffs
from .gambler_raid_r4 import select_buffs
from .gambler_raid_r6_full import attack_candidate
from .gambler_raid_r6_candidate_g import attack_bonus, character_bonus
from .gambler_raid_r6_all_in_high import (
    ALL_IN_CANDIDATES,
    all_in_candidate,
)
from .services import summon_raid_boss
from .simulation import PART_PATTERNS, valid_condition


CANDIDATES = {
    name: ALL_IN_CANDIDATES[name]
    for name in ("E", "F", "G")
}

GROWTH_OFFSET = 10_000_000_000
BATTLE_OFFSET = 20_000_000_000


class GamblerRaidR6IndependentTests(GamblerRaidR5Tests):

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
            "GAMBLER_RAID_INDEPENDENT_MODE", "smoke"
        )
        self.assertIn(mode, ("smoke", "full"))

        output = Path(
            "local_simulation/gambler/2026-12-10/"
            f"csv/gambler_raid_r6_independent_{mode}.csv"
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
            for candidate in ("no_all_in", "E", "F", "G")
        }

        self.assertEqual(len(variants_expected), 11)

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
            396 if mode == "smoke" else 66000,
        )

        rows = []
        keys = set()
        paired = defaultdict(list)
        summaries = defaultdict(list)

        start = time.perf_counter()

        print("\n========== RAID R6 INDEPENDENT ==========")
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
                                        ),
                                        *[
                                            (
                                                name,
                                                full_tactics,
                                                bonus,
                                                multipliers,
                                            )
                                            for name, multipliers
                                            in CANDIDATES.items()
                                        ],
                                    ]

                                else:

                                    buffs = choose_buffs(job)

                                    variants = [
                                        ("native", None, 0, None)
                                    ]

                                for candidate, preset, extra, multipliers in variants:

                                    if preset is not None:
                                        self.set_tactics(
                                            character, preset
                                        )

                                    with attack_candidate(extra):
                                        with (
                                            all_in_candidate(*multipliers)
                                            if multipliers is not None
                                            else nullcontext()
                                        ):
                                            measured = self.measure_raid(
                                                character,
                                                session,
                                                buffs,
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
                                        "buffs": "|".join(buffs),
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
        self.assertEqual(len(paired), expected // 11)
        self.assertEqual(len(summaries), 11)

        for runs in paired.values():

            self.assertEqual(len(runs), 11)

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

            self.assertEqual(len(gambler_runs), 4)

            for field in (
                "buffs",
                "character_luck",
                "equipment_luck",
                "attack_bonus",
                "player_max_hp",
            ):
                self.assertEqual(
                    len({row[field] for row in gambler_runs}), 1
                )

        for runs in summaries.values():
            self.assertEqual(len(runs), expected // 11)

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
