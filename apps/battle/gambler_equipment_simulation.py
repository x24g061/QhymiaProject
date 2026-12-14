import csv
import os
import time

from collections import Counter

from django.db import connection

from apps.battle.balance_stage5 import NATIVE
from apps.battle.engine.character_stats import (
    get_character_base_combat_stat,
)
from apps.battle.gambler_balance_dynamic import (
    GamblerBalanceDynamicTests,
)
from apps.battle.gambler_simulation_full import (
    REINCARNATIONS,
    BASE_SEED,
)
from apps.battle.test_gambler_simulation_smoke import (
    JOBS,
    GAMBLER_TACTICS,
)
from apps.inventory.models import Equipment, OwnedEquipment
from apps.inventory.enhancement import (
    calculate_equipment_battle_power,
)


EQUIPMENT_PROFILES = (
    ("none", None, 0, "none"),
    ("F0_standard", "F", 0, "standard"),
    ("F0_specialized", "F", 0, "specialized"),
    ("C6_standard", "C", 6, "standard"),
    ("C6_specialized", "C", 6, "specialized"),
    ("S12_standard", "S", 12, "standard"),
    ("S12_specialized", "S", 12, "specialized"),
    ("S42_standard", "S", 42, "standard"),
    ("S42_specialized", "S", 42, "specialized"),
)


JOB_MAIN_STAT = {
    "grappler": "strength",
    "warrior": "vitality",
    "hunter": "dexterity",
    "wizard": "intelligence",
    "priest": "intelligence",
    "wanderer": "luck",
    "assassin": "agility",
    "gambler": "luck",
}


JOB_STYLE = {
    "grappler": "physical",
    "warrior": "physical",
    "hunter": "physical",
    "wizard": "magic",
    "priest": "magic",
    "wanderer": "physical",
    "assassin": "physical",
    "gambler": "magic",
}


class GamblerEquipmentSimulationTests(
    GamblerBalanceDynamicTests
):

    def equip_profile(
        self, character, rank, level, mode
    ):
        OwnedEquipment.objects.filter(
            character=character
        ).delete()

        if rank is None:
            return []

        power = calculate_equipment_battle_power(
            rank, level
        )

        selected = []

        for slot, label in Equipment.Slot.choices:

            candidates = Equipment.objects.filter(
                rank=rank,
                slot=slot,
            ).select_related("item")

            if mode == "standard":
                equipment = candidates.filter(
                    style=JOB_STYLE[character.job]
                ).order_by("id").first()

            else:
                stat = JOB_MAIN_STAT[character.job]

                equipment = candidates.order_by(
                    f"-{stat}_rate", "id"
                ).first()

            self.assertIsNotNone(
                equipment,
                f"装備なし: {rank}/{slot}",
            )

            OwnedEquipment.objects.create(
                character=character,
                equipment=equipment,
                enhancement_level=level,
                battle_power=power,
                is_equipped=True,
                special_effect="",
            )

            selected.append(equipment.item.name)

        self.assertEqual(len(selected), 5)

        return selected

    def test_gambler_simulation(self):

        self.assertTrue(
            str(connection.settings_dict["NAME"])
            .startswith("test_"),
            "テスト専用DB以外での実行は禁止",
        )

        smoke = os.environ.get(
            "GAMBLER_SMOKE"
        ) == "1"

        growth_profiles = 1 if smoke else 5
        trials = 2 if smoke else 20

        reincarnations_list = (
            (0, 1000) if smoke
            else REINCARNATIONS
        )

        output = (
            "gambler_equipment_smoke.csv"
            if smoke else
            "gambler_equipment_balance.csv"
        )

        characters = {
            job: self.create_character(job)
            for job in JOBS
        }

        gambler = characters["gambler"]

        self.set_tactics(
            gambler, GAMBLER_TACTICS
        )

        for job, character in characters.items():
            if job != "gambler":
                self.set_tactics(
                    character, NATIVE[job]["B"]
                )

        fields = [
            "reincarnations",
            "growth_profile",
            "equipment_profile",
            "opponent",
            "trials",
            "wins",
            "losses",
            "draws",
            "win_rate",
            "average_actions",
            "average_ticks",
            "gambler_raw_luck",
            "gambler_base_luck",
            "attack_ratio",
            "initiative_ratio",
            "defense_ratio",
            "gambler_equipment",
            "opponent_equipment",
            "all_in_used",
            "fatal",
            "jackpot",
        ]

        total = 0
        start = time.perf_counter()

        with open(
            output,
            "w",
            encoding="utf-8-sig",
            newline="",
        ) as stream:

            writer = csv.DictWriter(
                stream, fieldnames=fields
            )

            writer.writeheader()

            for r in reincarnations_list:

                summaries = {
                    p[0]: Counter()
                    for p in EQUIPMENT_PROFILES
                }

                print(
                    f"\n===== 回帰{r}回 =====",
                    flush=True,
                )

                for profile in range(growth_profiles):

                    growth_seed = (
                        BASE_SEED + r * 100 + profile
                    )

                    for character in characters.values():

                        OwnedEquipment.objects.filter(
                            character=character
                        ).delete()

                        self.create_profile(
                            character, r, growth_seed
                        )

                    for name, rank, level, mode in (
                        EQUIPMENT_PROFILES
                    ):

                        loadouts = {}

                        for job, character in (
                            characters.items()
                        ):
                            loadouts[job] = (
                                self.equip_profile(
                                    character,
                                    rank,
                                    level,
                                    mode,
                                )
                            )

                        luck = get_character_base_combat_stat(
                            gambler, "luck"
                        )

                        for job_index, (job, opponent) in (
                            enumerate(characters.items())
                        ):

                            if job == "gambler":
                                continue

                            counts = Counter()
                            actions = ticks = 0
                            all_in = fatal = jackpot = 0

                            for trial in range(trials):

                                reverse = trial % 2 == 1

                                seed = (
                                    BASE_SEED
                                    + r * 1000000
                                    + profile * 10000
                                    + job_index * 100
                                    + trial
                                )

                                result, engine = self.run_battle(
                                    gambler,
                                    opponent,
                                    seed=seed,
                                    reverse=reverse,
                                )

                                side = (
                                    "defender" if reverse
                                    else "challenger"
                                )

                                actor = getattr(
                                    engine,
                                    side + "_actor",
                                )

                                ratios = actor.gambler_ratios

                                self.assertIsNotNone(ratios)

                                winner = result["winner"]

                                if winner == "draw":
                                    counts["draw"] += 1
                                elif winner == side:
                                    counts["win"] += 1
                                else:
                                    counts["loss"] += 1

                                all_in += int(
                                    actor.gambler_all_in_used
                                )

                                fatal += int(
                                    actor.gambler_all_in_fatal
                                )

                                jackpot += int(any(
                                    "JACKPOT" in log
                                    for log in result["logs"]
                                ))

                                actions += len(
                                    result["timeline"]
                                )

                                ticks += result["tick_count"]
                                total += 1

                            summaries[name].update(counts)

                            writer.writerow({
                                "reincarnations": r,
                                "growth_profile": profile,
                                "equipment_profile": name,
                                "opponent": job,
                                "trials": trials,
                                "wins": counts["win"],
                                "losses": counts["loss"],
                                "draws": counts["draw"],
                                "win_rate": round(
                                    counts["win"]
                                    / trials * 100, 2
                                ),
                                "average_actions": actions / trials,
                                "average_ticks": ticks / trials,
                                "gambler_raw_luck": gambler.luck,
                                "gambler_base_luck": luck,
                                "attack_ratio": ratios.attack,
                                "initiative_ratio": ratios.initiative,
                                "defense_ratio": ratios.defense,
                                "gambler_equipment": "|".join(
                                    loadouts["gambler"]
                                ),
                                "opponent_equipment": "|".join(
                                    loadouts[job]
                                ),
                                "all_in_used": all_in,
                                "fatal": fatal,
                                "jackpot": jackpot,
                            })

                        stream.flush()

                    print(
                        f"育成 {profile + 1}/{growth_profiles}"
                        f" | 累計 {total}戦"
                        f" | 経過 "
                        f"{time.perf_counter()-start:.1f}秒",
                        flush=True,
                    )

                for name, counts in summaries.items():

                    n = sum(counts.values())

                    print(
                        f"{name}: "
                        f"勝={counts['win']} "
                        f"敗={counts['loss']} "
                        f"分={counts['draw']} "
                        f"勝率={counts['win']/n*100:.2f}%",
                        flush=True,
                    )

        expected = (
            len(reincarnations_list)
            * growth_profiles
            * len(EQUIPMENT_PROFILES)
            * 7
            * trials
        )

        self.assertEqual(total, expected)

        print("\n===== COMPLETE =====")
        print(f"戦闘数: {total}")
        print(
            f"実行時間: "
            f"{time.perf_counter()-start:.2f}秒"
        )
        print(f"CSV: {output}")
        print("本番D2補正を使用: OK")
