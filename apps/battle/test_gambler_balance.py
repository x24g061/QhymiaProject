from django.test import SimpleTestCase

from apps.battle.engine.gambler_balance import (
    GAMBLER_BALANCE_POINTS,
    get_gambler_ratios,
)


class GamblerBalanceTests(SimpleTestCase):

    def assert_ratios(self, luck, expected):
        actual = get_gambler_ratios(luck)

        for a, b in zip(actual, expected):
            self.assertAlmostEqual(a, b, places=9)

    def test_all_balance_points(self):
        for luck, *expected in GAMBLER_BALANCE_POINTS:
            with self.subTest(luck=luck):
                self.assert_ratios(luck, expected)

    def test_negative_luck(self):
        self.assert_ratios(-100, (0.65, 0.50, 0.30))

    def test_low_luck(self):
        self.assert_ratios(75, (0.65, 0.50, 0.30))

    def test_interpolation_225(self):
        self.assert_ratios(225, (0.875, 0.65, 0.425))

    def test_interpolation_650(self):
        self.assert_ratios(650, (1.225, 0.90, 0.675))

    def test_interpolation_2000(self):
        self.assert_ratios(2000, (1.25, 0.925, 0.725))

    def test_interpolation_6500(self):
        self.assert_ratios(6500, (1.10, 0.825, 0.575))

    def test_high_luck(self):
        self.assert_ratios(20000, (1.05, 0.80, 0.50))

    def test_extremely_high_luck(self):
        self.assert_ratios(100000000, (1.05, 0.80, 0.50))

    def test_named_ratios(self):
        ratios = get_gambler_ratios(1000)

        self.assertAlmostEqual(ratios.attack, 1.35)
        self.assertAlmostEqual(ratios.initiative, 1.00)
        self.assertAlmostEqual(ratios.defense, 0.80)
