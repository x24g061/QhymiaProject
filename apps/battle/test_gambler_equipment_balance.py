from django.test import SimpleTestCase

from apps.battle.engine.gambler_balance import (
    get_gambler_ratios,
)
from apps.battle.gambler_equipment_balance import (
    D3_PROFILES,
    calculate_equipment_ratios,
)


class GamblerEquipmentBalanceTests(SimpleTestCase):

    def test_without_equipment(self):
        for luck in (0, 150, 300, 1000, 10000):
            for plan in D3_PROFILES:
                with self.subTest(luck=luck, plan=plan):
                    self.assertEqual(
                        calculate_equipment_ratios(
                            luck, 0, plan
                        ),
                        get_gambler_ratios(luck),
                    )

    def test_d2_unchanged(self):
        self.assertEqual(
            calculate_equipment_ratios(
                1000, 9000, "D2"
            ),
            get_gambler_ratios(10000),
        )

    def test_d3_a(self):
        ratios = calculate_equipment_ratios(
            1000, 9000, "D3-A"
        )

        self.assertAlmostEqual(
            ratios.attack, 1.035
        )
        self.assertAlmostEqual(
            ratios.initiative, 1.0
        )
        self.assertAlmostEqual(
            ratios.defense, 0.98
        )

    def test_d3_b(self):
        ratios = calculate_equipment_ratios(
            1000, 9000, "D3-B"
        )

        self.assertAlmostEqual(
            ratios.attack, 1.125
        )
        self.assertAlmostEqual(
            ratios.initiative, 1.0
        )
        self.assertAlmostEqual(
            ratios.defense, 1.205
        )

    def test_d3_c(self):
        ratios = calculate_equipment_ratios(
            1000, 9000, "D3-C"
        )

        self.assertAlmostEqual(
            ratios.attack, 1.035
        )
        self.assertAlmostEqual(
            ratios.initiative, 1.18
        )
        self.assertAlmostEqual(
            ratios.defense, 1.43
        )

    def test_large_equipment_luck(self):
        for plan in ("D3-A", "D3-B", "D3-C"):
            ratios = calculate_equipment_ratios(
                1000, 100000000, plan
            )

            for actual, expected in zip(
                ratios, D3_PROFILES[plan]
            ):
                self.assertAlmostEqual(
                    actual, expected, places=4
                )
