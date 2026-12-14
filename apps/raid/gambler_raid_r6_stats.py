import csv
from pathlib import Path
from django.db import connection

from apps.battle import gambler_pve_simulation as pve
from apps.battle import simulation_v2 as sim
from apps.battle.engine.character_stats import (
    get_character_base_combat_stat,
    GAMBLER_EQUIPMENT_LUCK_CONVERSION_PERCENT,
)
from apps.battle.engine.gambler_balance import (
    get_luck_components,
    get_character_gambler_ratios,
)

from .gambler_raid_r5 import GamblerRaidR5Tests
from .gambler_raid_r2 import choose_buffs
from .gambler_raid_r4 import select_buffs
from .engine import RaidBattleEngine
from .services import summon_raid_boss
from .balance import boost_raid_damage
from .simulation import (
    PART_PATTERNS,
    valid_condition,
)


class GamblerRaidR6StatsTests(GamblerRaidR5Tests):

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

        output = Path(
            "local_simulation/gambler/2026-12-10/"
            "csv/gambler_raid_r6_stats.csv"
        )

        self.assertFalse(output.exists())
        output.parent.mkdir(parents=True, exist_ok=True)

        characters = {
            job: self.create_character(job)
            for job in pve.JOBS
        }

        self.assertEqual(len(characters), 8)

        for job, character in characters.items():
            self.set_tactics(
                character,
                pve.GAMBLER_TACTICS
                if job == "gambler"
                else pve.NATIVE[job]["B"],
            )

        session = summon_raid_boss(
            user=characters["gambler"].user,
            max_hp=10**12,
            is_test=True,
        )

        stats = (
            "strength",
            "intelligence",
            "dexterity",
            "agility",
            "vitality",
            "luck",
        )

        rows = []

        for r in (0, 10, 100, 500, 1000):

            growth_seed = pve.BASE_SEED + r * 100

            for character in characters.values():
                self.equip_profile(
                    character, None, 0, "none"
                )
                self.create_profile(
                    character, r, growth_seed
                )

            for gear, rank, level, mode in pve.GEAR_PROFILES:

                for character in characters.values():
                    self.equip_profile(
                        character, rank, level, mode
                    )
                    character.refresh_from_db()

                for phase in range(1, 6):

                    for pattern in PART_PATTERNS:

                        if not valid_condition(phase, pattern):
                            continue

                        self.prepare_phase(
                            session, phase, pattern
                        )

                        for job, character in characters.items():

                            buffs = (
                                select_buffs(r, gear)
                                if job == "gambler"
                                else choose_buffs(job)
                            )

                            with connection.execute_wrapper(
                                sim.reject_writes
                            ):
                                engine = RaidBattleEngine(
                                    character,
                                    session,
                                    buffs,
                                )

                                row = {
                                    "reincarnations": r,
                                    "gear": gear,
                                    "phase": phase,
                                    "parts": pattern,
                                    "job": job,
                                    "buffs": "|".join(buffs),
                                }

                                for stat in stats:
                                    row[f"raw_{stat}"] = getattr(
                                        character, stat
                                    )

                                    row[f"base_{stat}"] = (
                                        get_character_base_combat_stat(
                                            character, stat
                                        )
                                    )

                                    row[f"raid_{stat}"] = (
                                        engine.get_player_stat(stat)
                                    )

                                row["enemy_vit"] = (
                                    engine.get_target_defense_stat(
                                        "vitality"
                                    )
                                )

                                row["enemy_int"] = (
                                    engine.get_target_defense_stat(
                                        "intelligence"
                                    )
                                )

                                row["max_hp"] = engine.player_max_hp
                                row["max_mp"] = engine.player_max_mp

                                row["effective_initiative"] = (
                                    engine.get_effective_initiative_stat()
                                )

                                row["character_luck"] = ""
                                row["equipment_luck"] = ""
                                row["attack_ratio"] = ""
                                row["initiative_ratio"] = ""
                                row["defense_ratio"] = ""

                                if job == "gambler":
                                    base_luck, gear_luck = (
                                        get_luck_components(character)
                                    )

                                    ratios = (
                                        get_character_gambler_ratios(
                                            character
                                        )
                                    )

                                    row["character_luck"] = base_luck
                                    row["equipment_luck"] = gear_luck
                                    row["attack_ratio"] = ratios.attack
                                    row["initiative_ratio"] = ratios.initiative
                                    row["defense_ratio"] = ratios.defense

                                    attack = (
                                        row["raid_luck"]
                                        * ratios.attack
                                    )

                                    defense = row["enemy_vit"] * 0.5

                                elif job in ("wizard", "priest"):
                                    attack = row["raid_intelligence"]
                                    defense = row["enemy_int"] * 0.3

                                else:
                                    attack = row["raid_strength"]
                                    defense = row["enemy_vit"] * 0.5

                                row["reference_attack"] = attack
                                row["defense_subtraction"] = defense
                                row["before_floor"] = attack - defense

                                row["reference_damage"] = max(
                                    1, attack - defense
                                )

                                row["boosted_reference_damage"] = (
                                    boost_raid_damage(
                                        int(row["reference_damage"])
                                    )
                                )

                                rows.append(row)

                print(
                    f"r={r:4} gear={gear:4} "
                    f"rows={len(rows):4}/2400",
                    flush=True,
                )

        self.assertEqual(len(rows), 2400)

        keys = {
            (
                x["reincarnations"],
                x["gear"],
                x["phase"],
                x["parts"],
                x["job"],
            )
            for x in rows
        }

        self.assertEqual(len(keys), 2400)

        with output.open(
            "x", encoding="utf-8-sig", newline=""
        ) as f:
            writer = csv.DictWriter(
                f, fieldnames=list(rows[0])
            )
            writer.writeheader()
            writer.writerows(rows)

        print("\n========== PHASE 1 / INTACT ==========")

        for x in rows:
            if (
                x["phase"] == 1
                and x["parts"] == "intact"
                and x["job"] in (
                    "gambler", "grappler", "wizard", "wanderer"
                )
            ):
                print(
                    f"r={x['reincarnations']:4} "
                    f"gear={x['gear']:4} "
                    f"job={x['job']:9} "
                    f"STR={x['raid_strength']:,.2f} "
                    f"INT={x['raid_intelligence']:,.2f} "
                    f"LUK={x['raid_luck']:,.2f} "
                    f"BASE_LUK={x['character_luck']} "
                    f"GEAR_LUK={x['equipment_luck']} "
                    f"ATK={x['reference_attack']:,.2f} "
                    f"DEF={x['defense_subtraction']:,.2f} "
                    f"RAW={x['before_floor']:,.2f} "
                    f"BOOSTED={x['boosted_reference_damage']:,.2f}"
                )

        print("\n========== COMPLETE ==========")
        print("ROWS:", len(rows))
        print("DUPLICATES: 0")
        print("BATTLE EXECUTION: NONE")
        print("MEASUREMENT DB WRITES: BLOCKED")
        print("N2-F: UNCHANGED")
        print("CSV:", output)
