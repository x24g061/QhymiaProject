"""ギャンブラーの攻撃倍率適用順序の比較検証。"""

import inspect
import os
import textwrap

from pathlib import Path
from unittest.mock import patch

from django.db import transaction

from apps.battle import gambler_g1_simulation as g1
from apps.battle.engine.gambler import GamblerCombatMixin


class GamblerH2SimulationTests(
    g1.GamblerG1SimulationTests
):

    def test_gambler_simulation(self):

        smoke = os.environ.get("GAMBLER_SMOKE") == "1"
        suffix = "_smoke" if smoke else ""

        self.hp_percent = 200

        original_method = GamblerCombatMixin.gambler_damage

        original_source = textwrap.dedent(
            inspect.getsource(original_method)
        )

        old = """    base_damage = max(
        1,
        luck * self.get_active_gambler_ratios().attack
        - enemy_vit * 0.5,
    )

    damage = base_damage * multiplier"""

        new = """    damage = max(
        1,
        luck * self.get_active_gambler_ratios().attack
        * multiplier
        - enemy_vit * 0.5,
    )"""

        self.assertEqual(
            original_source.count(old),
            1,
            "攻撃計算式が想定と異なります",
        )

        modified_source = original_source.replace(
            old, new, 1
        )

        namespace = dict(original_method.__globals__)

        exec(
            compile(
                modified_source,
                "<gambler_h2_test>",
                "exec",
            ),
            namespace,
        )

        modified_method = namespace["gambler_damage"]

        plans = {
            "I0": original_method,
            "I1": modified_method,
        }

        profiles = [
            p for p in g1.EQUIPMENT_PROFILES
            if p[0] in (
                "C6_specialized",
                "S12_specialized",
                "S42_specialized",
            )
        ]

        source = Path(
            f"gambler_g1_base{suffix}.csv"
        )

        original_data = (
            source.read_bytes()
            if source.exists()
            else None
        )

        try:

            for plan, method in plans.items():

                print(
                    f"\n===== H2 {plan} =====",
                    flush=True,
                )

                with transaction.atomic():

                    with patch.object(
                        g1,
                        "DIAGNOSIS_PLANS",
                        ("D5-E",),
                    ), patch.object(
                        g1,
                        "EQUIPMENT_PROFILES",
                        profiles,
                    ), patch.object(
                        GamblerCombatMixin,
                        "gambler_damage",
                        method,
                    ):

                        g1.GamblerG1BaseTests.test_gambler_simulation(
                            self
                        )

                    transaction.set_rollback(True)

                destination = Path(
                    f"gambler_h2_{plan}{suffix}.csv"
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

        print("\n===== H2 ALL COMPLETE =====")
        print("HP係数: 2.00")
        print("LUK補正: D5-E")
        print("攻撃倍率適用順序の比較完了")
        print("本番攻撃処理: 変更なし")
