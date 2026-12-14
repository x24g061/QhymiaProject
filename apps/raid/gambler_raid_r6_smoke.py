import csv
from pathlib import Path
from unittest.mock import patch

from django.db import connection

from apps.battle import gambler_pve_simulation as pve
from apps.battle.engine.gambler_balance import (
    get_luck_components,
)
from apps.battle.engine.character_stats import (
    GAMBLER_EQUIPMENT_LUCK_CONVERSION_PERCENT,
)

from .engine import RaidBattleEngine
from .gambler_raid_r5 import GamblerRaidR5Tests
from .gambler_raid_r4 import select_buffs
from .services import summon_raid_boss


CANDIDATES = {
    "A": (1, 1),
    "D": (8, 4),
    "E": (10, 6),
    "F": (15, 10),
}


def attack_bonus(character_luck, equipment_luck, m, k):
    lc = character_luck
    le = equipment_luck

    bc = (m - 1) * 150 * lc / (150 + lc)
    be = (k - 1) * le * le / (100000 + le)

    return bc + be


class GamblerRaidR6SmokeTests(GamblerRaidR5Tests):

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
            "csv/gambler_raid_r6_smoke.csv"
        )

        self.assertFalse(output.exists())
        output.parent.mkdir(parents=True, exist_ok=True)

        character = self.create_character("gambler")

        session = summon_raid_boss(
            user=character.user,
            max_hp=10**12,
            is_test=True,
        )

        tactics = {
            "full": pve.GAMBLER_TACTICS,
            "no_all_in": [
                x for x in pve.GAMBLER_TACTICS
                if x[0] != "all_in"
            ],
        }

        self.assertEqual(len(tactics["full"]), 5)
        self.assertEqual(len(tactics["no_all_in"]), 4)

        original_damage = RaidBattleEngine.gambler_damage
        original_get_stat = RaidBattleEngine.get_player_stat

        rows = []

        for r in (0, 100, 1000):

            self.equip_profile(character, None, 0, "none")
            self.create_profile(
                character, r, pve.BASE_SEED + r * 100
            )

            for gear, rank, level, mode in pve.GEAR_PROFILES:

                if gear not in ("none", "C6", "S42"):
                    continue

                self.equip_profile(
                    character, rank, level, mode
                )
                character.refresh_from_db()

                lc, le = get_luck_components(character)
                buffs = select_buffs(r, gear)

                for phase, pattern in (
                    (1, "intact"),
                    (5, "broken"),
                ):

                    self.prepare_phase(
                        session, phase, pattern
                    )

                    for candidate, (m, k) in CANDIDATES.items():

                        bonus = attack_bonus(lc, le, m, k)

                        def adjusted_damage(engine, *args, **kwargs):

                            if bonus == 0:
                                return original_damage(
                                    engine, *args, **kwargs
                                )

                            ratio = (
                                engine.get_active_gambler_ratios().attack
                            )

                            def attack_only_stat(stat, *a, **kw):
                                value = original_get_stat(
                                    engine, stat, *a, **kw
                                )

                                if stat == "luck":
                                    return value + bonus / ratio

                                return value

                            with patch.object(
                                engine,
                                "get_player_stat",
                                side_effect=attack_only_stat,
                            ):
                                return original_damage(
                                    engine, *args, **kwargs
                                )

                        for tactic, preset in tactics.items():

                            self.set_tactics(character, preset)

                            seed = (
                                pve.BASE_SEED
                                + r * 1000000
                                + 40000
                            )

                            with patch.object(
                                RaidBattleEngine,
                                "gambler_damage",
                                adjusted_damage,
                            ):
                                result = self.measure_raid(
                                    character,
                                    session,
                                    buffs,
                                    seed,
                                )

                            if tactic == "no_all_in":
                                self.assertFalse(
                                    result["all_in_used"]
                                )
                                self.assertFalse(result["fatal"])

                            row = {
                                "reincarnations": r,
                                "gear": gear,
                                "phase": phase,
                                "parts": pattern,
                                "candidate": candidate,
                                "tactics": tactic,
                                "seed": seed,
                                "character_luck": lc,
                                "equipment_luck": le,
                                "attack_bonus": bonus,
                                **result,
                            }

                            rows.append(row)

                            print(
                                f"{len(rows):3}/144 "
                                f"r={r} gear={gear} "
                                f"phase={phase} "
                                f"candidate={candidate} "
                                f"tactics={tactic} "
                                f"damage={result['damage']}",
                                flush=True,
                            )

        self.assertEqual(len(rows), 144)

        with output.open(
            "x", encoding="utf-8-sig", newline=""
        ) as f:
            writer = csv.DictWriter(
                f, fieldnames=list(rows[0])
            )
            writer.writeheader()
            writer.writerows(rows)

        print("COMPLETE:", len(rows))
        print("CSV:", output)
