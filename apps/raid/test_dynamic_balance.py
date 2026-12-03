from django.test import SimpleTestCase

from apps.raid.simulation_dynamic import (
    diminishing_boost,
    MODES,
)


class DynamicBalanceTests(SimpleTestCase):

    def test_zero_value(self):
        self.assertEqual(
            diminishing_boost(0, 10, 150),
            0,
        )

    def test_invalid_conditions(self):
        for multiplier, k in (
            (0, 150),
            (10, 0),
            (10, -1),
        ):
            with self.assertRaises(ValueError):
                diminishing_boost(
                    100, multiplier, k
                )

    def test_growth_is_monotonic(self):

        for stat_k, hp_k, damage_k in MODES.values():

            for multiplier, k in (
                (10, stat_k),
                (5, stat_k),
                (10, hp_k),
                (100, damage_k),
            ):

                previous = 0

                for value in range(1, 100001):

                    current = diminishing_boost(
                        value,
                        multiplier,
                        k,
                    )

                    self.assertGreater(
                        current,
                        previous,
                    )

                    previous = current

    def test_boost_multiplier_decreases(self):

        for multiplier, k in (
            (10, 150),
            (5, 150),
            (10, 1200),
            (100, 3000),
        ):

            previous = multiplier

            for value in (
                1, 10, 100, 1000,
                10000, 100000,
                1000000, 100000000,
            ):

                ratio = diminishing_boost(
                    value,
                    multiplier,
                    k,
                ) / value

                self.assertLessEqual(
                    ratio,
                    previous,
                )

                self.assertGreaterEqual(
                    ratio,
                    1,
                )

                previous = ratio

    def test_luck_remains_unchanged(self):

        for value in (
            1, 100, 10000, 100000000,
        ):

            self.assertEqual(
                diminishing_boost(value, 1, 150),
                value,
            )

    def test_bonus_is_bounded(self):

        for multiplier, k in (
            (10, 150),
            (5, 150),
            (10, 1200),
            (100, 3000),
        ):

            for value in (
                1000,
                1000000,
                100000000,
                2147483647,
            ):

                boosted = diminishing_boost(
                    value,
                    multiplier,
                    k,
                )

                self.assertLessEqual(
                    boosted - value,
                    (multiplier - 1) * k,
                )


class ProductionDynamicBalanceTests(SimpleTestCase):

    def test_production_stat_matches_e2(self):

        from apps.raid.balance import (
            boost_raid_stat,
        )

        for value in (0, 5, 100, 1000, 10000, 100000):

            for stat, multiplier in (
                ("strength", 10),
                ("intelligence", 10),
                ("agility", 10),
                ("vitality", 10),
                ("dexterity", 5),
                ("luck", 1),
            ):

                self.assertAlmostEqual(
                    boost_raid_stat(value, stat),
                    diminishing_boost(
                        value, multiplier, 150
                    ),
                )

    def test_production_hp_matches_e2(self):

        from apps.raid.balance import boost_raid_hp

        for value in (1, 30, 100, 1000, 10000, 100000):

            self.assertAlmostEqual(
                boost_raid_hp(value),
                diminishing_boost(value, 10, 1200),
            )

    def test_production_damage_matches_e2(self):

        from apps.raid.balance import boost_raid_damage

        for value in (
            -100, 0, 1, 100, 1000, 10000, 100000
        ):

            self.assertAlmostEqual(
                boost_raid_damage(value),
                diminishing_boost(
                    max(0, value), 100, 3000
                ),
            )

    def test_production_growth_is_monotonic(self):

        from apps.raid.balance import (
            boost_raid_stat,
            boost_raid_hp,
            boost_raid_damage,
        )

        for value in (
            5, 10, 100, 1000, 10000, 100000
        ):

            self.assertGreater(
                boost_raid_stat(value + 1, "strength"),
                boost_raid_stat(value, "strength"),
            )

            self.assertGreater(
                boost_raid_hp(value + 1),
                boost_raid_hp(value),
            )

            self.assertGreater(
                boost_raid_damage(value + 1),
                boost_raid_damage(value),
            )
