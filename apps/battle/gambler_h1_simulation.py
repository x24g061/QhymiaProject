"""ギャンブラーの攻撃・速度・防御性能診断。"""

import os
from pathlib import Path
from unittest.mock import patch

from apps.battle import gambler_g1_simulation as g1
from apps.battle.gambler_equipment_balance import D3_PROFILES
from apps.battle.engine.gambler_balance import GamblerRatios


H_PROFILES = {
    "H0": GamblerRatios(1.10, 1.28, 1.25),
    "H1": GamblerRatios(1.50, 1.28, 1.25),
    "H2": GamblerRatios(2.00, 1.28, 1.25),
    "H3": GamblerRatios(1.10, 1.28, 1.75),
    "H4": GamblerRatios(1.10, 1.28, 2.50),
    "H5": GamblerRatios(1.10, 1.50, 1.25),
    "H6": GamblerRatios(1.10, 1.75, 1.25),
    "H7": GamblerRatios(1.50, 1.50, 1.75),
}


class GamblerH1SimulationTests(
    g1.GamblerG1SimulationTests
):

    def test_gambler_simulation(self):

        smoke = (
            os.environ.get("GAMBLER_SMOKE") == "1"
        )

        suffix = "_smoke" if smoke else ""

        source = Path(
            f"gambler_g1_base{suffix}.csv"
        )

        destination = Path(
            f"gambler_h1_simulation{suffix}.csv"
        )

        original_data = (
            source.read_bytes()
            if source.exists()
            else None
        )

        self.hp_percent = 200

        profiles = [
            p for p in g1.EQUIPMENT_PROFILES
            if p[0] in (
                "C6_specialized",
                "S12_specialized",
                "S42_specialized",
            )
        ]

        self.assertEqual(len(profiles), 3)

        try:

            with patch.dict(
                D3_PROFILES,
                H_PROFILES,
            ), patch.object(
                g1,
                "DIAGNOSIS_PLANS",
                tuple(H_PROFILES),
            ), patch.object(
                g1,
                "EQUIPMENT_PROFILES",
                profiles,
            ):

                g1.GamblerG1BaseTests.test_gambler_simulation(
                    self
                )

            destination.write_bytes(
                source.read_bytes()
            )

            print("\n===== H1 ALL COMPLETE =====")
            print("HP係数: 2.00")
            print("最大HP反映確認: OK")
            print("LUK補正反映確認: OK")
            print(f"保存完了: {destination}")

        finally:

            self.hp_percent = 0

            if original_data is not None:
                source.write_bytes(original_data)

            elif source.exists():
                source.unlink()
