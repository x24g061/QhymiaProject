from django.test import SimpleTestCase

from apps.battle.engine.gambler_balance import (
    GamblerRatios,
    GAMBLER_EQUIPMENT_RATIOS,
    get_gambler_ratios,
    blend_gambler_ratios,
)


class GamblerN2BalanceTests(SimpleTestCase):

    def calculate(self, character_luck, equipment_luck):
        return blend_gambler_ratios(
            character_luck,
            equipment_luck,
            GAMBLER_EQUIPMENT_RATIOS,
        )

    def assert_ratios(self, actual, expected):
        for value, target in zip(actual, expected):
            self.assertAlmostEqual(
                value,
                target,
                places=10,
            )

    def test_equipment_ratios(self):
        self.assertEqual(
            GAMBLER_EQUIPMENT_RATIOS,
            GamblerRatios(1.00, 1.25, 1.25),
        )

    def test_no_equipment_preserves_d2(self):
        for luck in (
            0, 100, 150, 225, 300,
            1000, 3000, 10000, 1000000,
        ):
            with self.subTest(luck=luck):
                self.assertEqual(
                    self.calculate(luck, 0),
                    get_gambler_ratios(luck),
                )

    def test_equipment_only(self):
        self.assert_ratios(
            self.calculate(0, 1000),
            (1.00, 1.25, 1.25),
        )

    def test_equal_luck_weights(self):
        self.assert_ratios(
            self.calculate(1000, 1000),
            (1.175, 1.125, 1.025),
        )

    def test_equipment_dominant(self):
        self.assert_ratios(
            self.calculate(1000, 9000),
            (1.035, 1.225, 1.205),
        )

    def test_character_dominant(self):
        self.assert_ratios(
            self.calculate(9000, 1000),
            (
                0.9 * (1.15 - 0.10 * 6 / 7) + 0.10,
                0.9 * (0.85 - 0.05 * 6 / 7) + 0.125,
                0.9 * (0.65 - 0.15 * 6 / 7) + 0.125,
            ),
        )

    def test_zero_luck(self):
        self.assert_ratios(
            self.calculate(0, 0),
            (0.65, 0.50, 0.30),
        )

    def test_large_equipment_luck(self):
        ratios = self.calculate(1000, 10**18)

        self.assert_ratios(
            ratios,
            (1.00, 1.25, 1.25),
        )

    def test_interpolated_character_luck(self):
        self.assert_ratios(
            self.calculate(225, 225),
            (0.9375, 0.95, 0.8375),
        )
