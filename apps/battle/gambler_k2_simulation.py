"""装備由来の未使用能力値をLUKに変換する比較検証。"""

import os
from pathlib import Path
from unittest.mock import patch

from django.db import transaction

from apps.battle import gambler_g1_simulation as g1
from apps.battle.engine import character_stats


CONVERSION_RATES = (0, 0.25, 0.5, 0.75, 1, 1.5, 2, 3)



class GamblerK2SimulationTests(
    g1.GamblerG1SimulationTests
):

    def test_gambler_simulation(self):

        smoke = os.environ.get("GAMBLER_SMOKE") == "1"
        suffix = "_smoke" if smoke else ""

        self.hp_percent = 0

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

                print(
                    f"\n===== K2-{percent} =====",
                    flush=True,
                )

                with transaction.atomic():

                    with patch.object(
                        character_stats,
                        "GAMBLER_EQUIPMENT_LUCK_CONVERSION_PERCENT",
                        percent,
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
                    f"local_simulation/gambler/2026-12-08/csv/gambler_k2_{percent}{suffix}.csv"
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

        print("\n===== K2 ALL COMPLETE =====")
        print("変換率: 0/0.25/0.5/0.75/1/1.5/2/3%")
        print("HP係数: 0.00")
        print("LUK補正: D5-E")
        print("攻撃計算: 現行方式")
        print("本番コード: 変更なし")
