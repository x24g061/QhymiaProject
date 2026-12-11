"""D4行動速度補正の比較シミュレーション。"""

import csv
import os
import time

from collections import Counter
from contextlib import nullcontext
from unittest.mock import patch

from django.db import connection

from apps.battle.balance_stage5 import NATIVE
from apps.battle.gambler_equipment_simulation import (
    GamblerEquipmentSimulationTests,
    EQUIPMENT_PROFILES,
)
from apps.battle.gambler_equipment_balance import (
    get_luck_components,
    calculate_equipment_ratios,
)
from apps.battle.gambler_simulation_full import (
    REINCARNATIONS,
    BASE_SEED,
)
from apps.battle.test_gambler_simulation_smoke import (
    JOBS,
    GAMBLER_TACTICS,
)
from apps.inventory.models import OwnedEquipment


DIAGNOSIS_PLANS = ("D2", "D5-E")


class GamblerG1BaseTests(
    GamblerEquipmentSimulationTests
):

    def test_gambler_simulation(self):

        self.assertTrue(
            str(connection.settings_dict["NAME"])
            .startswith("test_"),
            "テスト専用DB以外での実行は禁止",
        )

        smoke = os.environ.get("GAMBLER_SMOKE") == "1"

        trials = 2 if smoke else 20

        reincarnations_list = (
            (0, 1000) if smoke else REINCARNATIONS
        )

        equipment_profiles = [
            p for p in EQUIPMENT_PROFILES
            if p[0] in (
                "none",
                "F0_specialized",
                "C6_specialized",
                "S12_specialized",
                "S42_specialized",
            )
        ]

        output = (
            "gambler_g1_base_smoke.csv"
            if smoke else
            "gambler_g1_base.csv"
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
            "equipment_profile",
            "plan",
            "opponent",
            "trials",
            "wins",
            "losses",
            "draws",
            "win_rate",
            "character_luck",
            "equipment_luck",
            "attack_ratio",
            "initiative_ratio",
            "defense_ratio",
            "first_action_decisions",
            "average_actions",
            "average_ticks",
            "all_in_used",
            "fatal",
            "jackpot",
        ]

        total = 0
        start = time.perf_counter()

        overall = {
            plan: Counter()
            for plan in DIAGNOSIS_PLANS
        }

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

                print(
                    f"\n===== 回帰{r}回 =====",
                    flush=True,
                )

                growth_seed = BASE_SEED + r * 100

                for character in characters.values():

                    OwnedEquipment.objects.filter(
                        character=character
                    ).delete()

                    self.create_profile(
                        character, r, growth_seed
                    )

                for name, rank, level, mode in (
                    equipment_profiles
                ):

                    for character in characters.values():
                        self.equip_profile(
                            character,
                            rank,
                            level,
                            mode,
                        )

                    character_luck, equipment_luck = (
                        get_luck_components(gambler)
                    )

                    print(
                        f"\n--- {name} ---",
                        flush=True,
                    )

                    for plan in DIAGNOSIS_PLANS:

                        ratios = calculate_equipment_ratios(
                            character_luck,
                            equipment_luck,
                            plan,
                        )

                        summary = Counter()

                        production_mode = getattr(
                            self, "production_mode", False
                        )

                        ratio_context = (
                            nullcontext()
                            if production_mode
                            else patch(
                                "apps.battle.engine.gambler_balance."
                                "get_character_gambler_ratios",
                                return_value=ratios,
                            )
                        )

                        with ratio_context:

                            for job_index, (job, opponent) in (
                                enumerate(characters.items())
                            ):

                                if job == "gambler":
                                    continue

                                counts = Counter()

                                actions = ticks = 0
                                first_decisions = 0
                                all_in = fatal = jackpot = 0

                                for trial in range(trials):

                                    reverse = trial % 2 == 1

                                    seed = (
                                        BASE_SEED
                                        + r * 1000000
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

                                    self.assertEqual(
                                        actor.gambler_ratios,
                                        ratios,
                                        "比較補正が反映されていません",
                                    )

                                    winner = result["winner"]

                                    if winner == "draw":
                                        counts["draw"] += 1
                                    elif winner == side:
                                        counts["win"] += 1
                                    else:
                                        counts["loss"] += 1

                                    actions += len(
                                        result["timeline"]
                                    )

                                    ticks += result["tick_count"]
                                    first_decisions += int(
                                        len(result["timeline"]) == 1
                                        and winner != "draw"
                                    )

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

                                    total += 1

                                summary.update(counts)
                                overall[plan].update(counts)

                                writer.writerow({
                                    "reincarnations": r,
                                    "equipment_profile": name,
                                    "plan": plan,
                                    "opponent": job,
                                    "trials": trials,
                                    "wins": counts["win"],
                                    "losses": counts["loss"],
                                    "draws": counts["draw"],
                                    "win_rate": round(
                                        counts["win"]
                                        / trials * 100, 2
                                    ),
                                    "character_luck": character_luck,
                                    "equipment_luck": equipment_luck,
                                    "attack_ratio": ratios.attack,
                                    "initiative_ratio": ratios.initiative,
                                    "defense_ratio": ratios.defense,
                                    "first_action_decisions": first_decisions,
                                    "average_actions": actions / trials,
                                    "average_ticks": ticks / trials,
                                    "all_in_used": all_in,
                                    "fatal": fatal,
                                    "jackpot": jackpot,
                                })

                        stream.flush()

                        n = sum(summary.values())

                        print(
                            f"{plan}: "
                            f"勝={summary['win']} "
                            f"敗={summary['loss']} "
                            f"分={summary['draw']} "
                            f"勝率={summary['win']/n*100:.2f}%"
                            f" | 累計 {total}戦",
                            flush=True,
                        )

        expected = (
            len(reincarnations_list)
            * len(equipment_profiles)
            * len(DIAGNOSIS_PLANS)
            * 7
            * trials
        )

        self.assertEqual(total, expected)

        print("\n===== OVERALL =====")

        for plan, counts in overall.items():

            n = sum(counts.values())

            print(
                f"{plan}: "
                f"勝={counts['win']} "
                f"敗={counts['loss']} "
                f"分={counts['draw']} "
                f"勝率={counts['win']/n*100:.2f}%"
            )

        print("\n===== COMPLETE =====")
        print(f"戦闘数: {total}")
        print(
            f"実行時間: "
            f"{time.perf_counter()-start:.2f}秒"
        )
        print(f"CSV: {output}")


# ============================================================
# HP補正とギャンブラー性能の統合検証
# ============================================================

from pathlib import Path
from django.db import transaction

from apps.battle.arena_engine import ArenaBattleEngine

from apps.battle.engine.character_stats import (
    get_character_battle_max_resource,
)


HP_PROFILES = {
    0: {"D2": "G0", "D5-E": "G3"},
    150: {"D2": "G1", "D5-E": "G4"},
    200: {"D2": "G2", "D5-E": "G5"},
}


class GamblerG1SimulationTests(GamblerG1BaseTests):

    hp_percent = 0

    def run_battle(self, a, b, seed, reverse=False):

        characters = (a, b)

        equipment_power = {
            character.pk: sum(
                OwnedEquipment.objects.filter(
                    character=character,
                    is_equipped=True,
                ).values_list(
                    "battle_power",
                    flat=True,
                )
            )
            for character in characters
        }

        expected_hp = {
            character.pk: (
                get_character_battle_max_resource(
                    character, "hp"
                )
                + equipment_power[character.pk]
                * self.hp_percent // 100
            )
            for character in characters
        }

        def adjusted_resource(
            character,
            resource_name,
            *,
            equipped_items=None,
        ):

            value = get_character_battle_max_resource(
                character,
                resource_name,
                equipped_items=equipped_items,
            )

            if resource_name != "hp":
                return value

            return (
                value
                + equipment_power[character.pk]
                * self.hp_percent // 100
            )

        original_run = ArenaBattleEngine.run

        def checked_run(engine, *args, **kwargs):

            for combatant in (
                engine.challenger_combatant,
                engine.defender_combatant,
            ):

                expected = expected_hp[
                    combatant.character.pk
                ]

                self.assertEqual(
                    combatant.max_hp,
                    expected,
                )

                self.assertEqual(
                    combatant.hp,
                    expected,
                )

                self.assertEqual(
                    combatant.skill_actor.player_max_hp,
                    expected,
                )

            return original_run(
                engine, *args, **kwargs
            )

        with patch.object(
            ArenaBattleEngine,
            "run",
            checked_run,
        ), patch(
            "apps.battle.combatants."
            "get_character_battle_max_resource",
            side_effect=adjusted_resource,
        ), patch(
            "apps.battle.gambler_balance_dynamic."
            "get_character_battle_max_resource",
            side_effect=adjusted_resource,
        ):

            result, engine = super().run_battle(
                a,
                b,
                seed=seed,
                reverse=reverse,
            )

        return result, engine

    def test_gambler_simulation(self):

        smoke = (
            os.environ.get("GAMBLER_SMOKE") == "1"
        )

        suffix = "_smoke" if smoke else ""

        source = Path(
            f"gambler_g1_base{suffix}.csv"
        )

        original_data = (
            source.read_bytes()
            if source.exists()
            else None
        )

        all_rows = []

        try:

            for percent, mapping in HP_PROFILES.items():

                self.hp_percent = percent

                print(
                    f"\n{'=' * 60}\n"
                    f"HP係数: {percent / 100:.2f}\n"
                    f"{'=' * 60}",
                    flush=True,
                )

                with transaction.atomic():

                    super().test_gambler_simulation()

                    transaction.set_rollback(True)

                with source.open(
                    encoding="utf-8-sig"
                ) as stream:

                    for row in csv.DictReader(stream):

                        row["luk_plan"] = row["plan"]
                        row["plan"] = mapping[row["plan"]]
                        row["hp_percent"] = percent

                        all_rows.append(row)

            destination = Path(
                f"gambler_g1_combined{suffix}.csv"
            )

            with destination.open(
                "w",
                encoding="utf-8-sig",
                newline="",
            ) as stream:

                writer = csv.DictWriter(
                    stream,
                    fieldnames=list(all_rows[0]),
                    lineterminator="\n",
                )

                writer.writeheader()
                writer.writerows(all_rows)

            total = sum(
                int(row["trials"])
                for row in all_rows
            )

            expected = (
                840 if smoke else 21000
            )

            self.assertEqual(total, expected)

            print("\n===== G1 ALL COMPLETE =====")
            print(f"総戦闘数: {total}")
            print("最大HP反映確認: OK")
            print("LUK補正反映確認: OK")
            print(f"保存完了: {destination}")

        finally:

            self.hp_percent = 0

            if original_data is not None:
                source.write_bytes(original_data)

            elif source.exists():
                source.unlink()
