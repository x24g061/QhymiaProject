"""装備由来の行動速度補正比較。"""

import os
from pathlib import Path
from unittest.mock import patch

from django.db import transaction

from apps.battle import gambler_g1_simulation as g1
from apps.battle.engine import character_stats
from apps.battle.engine.gambler_balance import GamblerRatios
from apps.battle.gambler_equipment_balance import D3_PROFILES


SPEED_RATES = (
    0.80, 0.90, 1.00, 1.10,
    1.15, 1.20, 1.25, 1.28,
)

CONVERSION_RATE = 0.25


class GamblerL1SimulationTests(
    g1.GamblerG1SimulationTests
):

    def test_gambler_simulation(self):

        smoke = os.environ.get("GAMBLER_SMOKE") == "1"
        suffix = "_smoke" if smoke else ""

        self.hp_percent = 0

        source = Path(
            f"gambler_g1_base{suffix}.csv"
        )

        output_dir = Path(
            "local_simulation/gambler/2026-12-08/csv"
        )

        output_dir.mkdir(
            parents=True,
            exist_ok=True,
        )

        original_data = (
            source.read_bytes()
            if source.exists()
            else None
        )

        try:

            for speed in SPEED_RATES:

                plan = f"L1-{speed:.2f}"

                print(
                    f"\\n===== {plan} =====",
                    flush=True,
                )

                ratios = GamblerRatios(
                    1.10,
                    speed,
                    1.25,
                )

                with transaction.atomic():

                    with patch.object(
                        character_stats,
                        "GAMBLER_EQUIPMENT_LUCK_CONVERSION_PERCENT",
                        CONVERSION_RATE,
                    ), patch.dict(
                        D3_PROFILES,
                        {plan: ratios},
                    ), patch.object(
                        g1,
                        "DIAGNOSIS_PLANS",
                        (plan,),
                    ):

                        g1.GamblerG1BaseTests.test_gambler_simulation(
                            self
                        )

                    transaction.set_rollback(True)

                destination = output_dir / (
                    f"gambler_l1_{speed:.2f}{suffix}.csv"
                )

                destination.write_bytes(
                    source.read_bytes()
                )

                print(
                    f"保存完了: {destination}",
                    flush=True,
                )

        finally:

            if original_data is not None:
                source.write_bytes(original_data)

            elif source.exists():
                source.unlink()

        print("\\n===== L1 ALL COMPLETE =====")
        print("LUK変換率: 0.25%")
        print("攻撃補正: 1.10")
        print("防御補正: 1.25")
        print("HP加算: なし")
        print("本番コード: 変更なし")
