from django.test import SimpleTestCase

from .balance import (
    calculate_raid_player_gauge_gain,
    scale_raid_boss_damage,
)


class RaidBalanceTests(SimpleTestCase):

    def test_minimum_gauge_gain(self):

        self.assertEqual(
            calculate_raid_player_gauge_gain(
                0, 30000
            ),
            30.0,
        )

    def test_low_agi_growth(self):

        self.assertGreater(
            calculate_raid_player_gauge_gain(
                100, 30000
            ),
            calculate_raid_player_gauge_gain(
                50, 30000
            ),
        )

    def test_godspeed_improves_gauge_gain(self):

        self.assertGreater(
            calculate_raid_player_gauge_gain(
                1500, 30000
            ),
            calculate_raid_player_gauge_gain(
                500, 30000
            ),
        )

    def test_equal_agi(self):

        self.assertAlmostEqual(
            calculate_raid_player_gauge_gain(
                30000, 30000
            ),
            90.0,
        )

    def test_maximum_gauge_gain(self):

        self.assertEqual(
            calculate_raid_player_gauge_gain(
                1000000, 30000
            ),
            95.0,
        )

    def test_invalid_reference_is_safe(self):

        self.assertEqual(
            calculate_raid_player_gauge_gain(
                0, 0
            ),
            30.0,
        )

    def test_boss_damage_multiplier(self):

        self.assertEqual(
            scale_raid_boss_damage(100000),
            300,
        )

    def test_minimum_boss_damage(self):

        for damage in (-100, 0, 1, 100):

            with self.subTest(damage=damage):

                self.assertEqual(
                    scale_raid_boss_damage(damage),
                    1,
                )
