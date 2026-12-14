"""装備戦闘力に応じた最大HP補正の比較検証。"""

import os

from pathlib import Path
from unittest.mock import patch

from django.db import transaction

from apps.battle.arena_engine import ArenaBattleEngine

from apps.battle.gambler_d7_baseline import (
    GamblerD7BaselineTests,
)

from apps.battle.engine.character_stats import (
    get_character_battle_max_resource,
)

from apps.inventory.models import OwnedEquipment


HP_PROFILES = {
    "E1-E": 50,
    "E2-A": 75,
    "E2-B": 100,
    "E2-C": 125,
    "E2-D": 150,
    "E2-E": 200,
    "E2-F": 300,
}


class GamblerE2SimulationTests(
    GamblerD7BaselineTests
):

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

        if self.hp_percent > 0:

            for character in characters:

                power = equipment_power[character.pk]

                base_hp = get_character_battle_max_resource(
                    character, "hp"
                )

                bonus_hp = power * self.hp_percent // 100

                self.assertGreater(
                    power, 0,
                    "装備戦闘力が0になっています"
                )

                self.assertGreater(
                    bonus_hp, 0,
                    "追加HPが0になっています"
                )

                if not getattr(self, "_hp_debug_done", False):

                    print(
                        f"[HP DEBUG] "
                        f"job={character.job} "
                        f"coefficient={self.hp_percent}% "
                        f"equipment_power={power} "
                        f"base_hp={base_hp} "
                        f"bonus_hp={bonus_hp} "
                        f"expected_hp={expected_hp[character.pk]}",
                        flush=True,
                    )

            self._hp_debug_done = True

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
                    "戦闘開始時の最大HP不一致",
                )

                self.assertEqual(
                    combatant.hp,
                    expected,
                    "戦闘開始時の現在HP不一致",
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
                combatant.skill_actor.player_max_hp,
                expected,
            )

        return result, engine

    def test_gambler_simulation(self):

        smoke = (
            os.environ.get("GAMBLER_SMOKE") == "1"
        )

        source = Path(
            "gambler_d7_baseline_smoke.csv"
            if smoke else
            "gambler_d7_baseline.csv"
        )

        original_data = (
            source.read_bytes()
            if source.exists()
            else None
        )

        try:

            for plan, percent in HP_PROFILES.items():

                self.hp_percent = percent
                self._hp_debug_done = False

                print(
                    f"\n{'=' * 60}\n"
                    f"{plan}: HP変換係数 "
                    f"{percent / 100:.2f}\n"
                    f"{'=' * 60}",
                    flush=True,
                )

                with transaction.atomic():

                    super().test_gambler_simulation()

                    # 各検証案のテストデータを破棄する
                    transaction.set_rollback(True)

                suffix = "_smoke" if smoke else ""

                destination = Path(
                    f"gambler_e2_{plan}{suffix}.csv"
                )

                destination.write_bytes(
                    source.read_bytes()
                )

                print(
                    f"保存完了: {destination}",
                    flush=True,
                )

        finally:

            self.hp_percent = 0

            if original_data is not None:
                source.write_bytes(original_data)
            elif source.exists():
                source.unlink()

        print("\n===== E2 ALL COMPLETE =====")
        print("全HP補正案の検証完了")
        print("最大HP反映確認: OK")
        print("D7元データ復元: OK")
