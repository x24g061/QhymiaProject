"""装備由来の未使用能力値をLUKに変換する比較検証。"""

import os
from pathlib import Path
from unittest.mock import patch

from django.db import transaction

from apps.battle import gambler_g1_simulation as g1
from apps.battle.engine import character_stats


CONVERSION_RATES = (15, 16, 17, 18)

OTHER_STATS = (
    "strength",
    "intelligence",
    "dexterity",
    "agility",
    "vitality",
)


class GamblerJ4SimulationTests(
    g1.GamblerG1SimulationTests
):

    def test_gambler_simulation(self):

        smoke = os.environ.get("GAMBLER_SMOKE") == "1"
        suffix = "_smoke" if smoke else ""

        self.hp_percent = 200

        original_bonus = (
            character_stats.get_equipment_stat_bonus
        )

        profiles = [
            p for p in g1.EQUIPMENT_PROFILES
            if p[0] in (
                "none",
                "F0_specialized",
                "C6_specialized",
                "S12_specialized",
                "S42_specialized",
            )
        ]

        self.assertEqual(len(profiles), 5)

        source = Path(
            f"gambler_g1_base{suffix}.csv"
        )

        original_data = (
            source.read_bytes()
            if source.exists()
            else None
        )

        try:

            for percent in CONVERSION_RATES:

                def converted_bonus(
                    character,
                    stat_name,
                    *,
                    equipped_items=None,
                ):

                    if (
                        character.job != "gambler"
                        or stat_name != "luck"
                        or percent == 0
                    ):
                        return original_bonus(
                            character,
                            stat_name,
                            equipped_items=equipped_items,
                        )

                    items = list(
                        character_stats._get_equipped_items(
                            character
                        )
                        if equipped_items is None
                        else equipped_items
                    )

                    luck = original_bonus(
                        character,
                        "luck",
                        equipped_items=items,
                    )

                    unused = sum(
                        original_bonus(
                            character,
                            stat,
                            equipped_items=items,
                        )
                        for stat in OTHER_STATS
                    )

                    return luck + unused * percent // 100

                print(
                    f"\n===== J4-{percent} =====",
                    flush=True,
                )

                with transaction.atomic():

                    with patch.object(
                        character_stats,
                        "get_equipment_stat_bonus",
                        converted_bonus,
                    ), patch.object(
                        g1,
                        "DIAGNOSIS_PLANS",
                        ("D5-E",),
                    ), patch.object(
                        g1,
                        "EQUIPMENT_PROFILES",
                        profiles,
                    ):

                        g1.GamblerG1BaseTests.test_gambler_simulation(
                            self
                        )

                    transaction.set_rollback(True)

                destination = Path(
                    f"gambler_j4_{percent}{suffix}.csv"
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

        print("\n===== J4 ALL COMPLETE =====")
        print("変換率: 15/16/17/18%")
        print("HP係数: 2.00")
        print("LUK補正: D5-E")
        print("攻撃計算: 現行方式")
        print("本番コード: 変更なし")
