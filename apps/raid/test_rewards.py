from django.test import SimpleTestCase

from .rewards import (
    calculate_shard_count,
    calculate_title_codes,
    RAID_TITLE_DEFINITIONS,
)


class RaidRewardCalculationTests(SimpleTestCase):

    def test_zero_damage(self):
        self.assertEqual(
            calculate_shard_count(0), 0
        )

    def test_minimum_damage(self):
        self.assertEqual(
            calculate_shard_count(1), 1
        )

    def test_damage_reward_boundaries(self):

        cases = (
            (0, 0),
            (1, 1),
            (99_999, 1),
            (100_000, 5),
            (999_999, 5),
            (1_000_000, 10),
            (9_999_999, 10),
            (10_000_000, 25),
            (49_999_999, 25),
            (50_000_000, 50),
            (99_999_999, 50),
            (100_000_000, 100),
            (299_999_999, 100),
            (300_000_000, 125),
            (499_999_999, 125),
            (500_000_000, 150),
            (999_999_999, 150),
            (1_000_000_000, 200),
            (2_999_999_999, 200),
            (3_000_000_000, 300),
            (4_999_999_999, 300),
            (5_000_000_000, 400),
            (9_999_999_999, 400),
            (10_000_000_000, 500),
            (30_000_000_000, 500),
            (10**15, 500),
        )

        for damage, expected in cases:

            with self.subTest(damage=damage):

                self.assertEqual(
                    calculate_shard_count(damage),
                    expected,
                )

    def test_negative_damage(self):

        with self.assertRaises(ValueError):
            calculate_shard_count(-1)

    def test_invalid_damage_type(self):

        for value in (True, 1.5, "100"):

            with self.subTest(value=value):

                with self.assertRaises(ValueError):
                    calculate_shard_count(value)

    def test_participant_title(self):

        self.assertEqual(
            calculate_title_codes(1),
            ["raid_participant"],
        )

    def test_zero_damage_has_no_title(self):

        self.assertEqual(
            calculate_title_codes(
                0,
                ranking=1,
                is_beta=True,
            ),
            [],
        )

    def test_ranking_titles(self):

        for rank in (1, 2, 3):

            with self.subTest(rank=rank):

                codes = calculate_title_codes(
                    100,
                    ranking=rank,
                )

                self.assertIn(
                    f"raid_rank_{rank}",
                    codes,
                )

    def test_no_rank_title_for_fourth(self):

        self.assertEqual(
            calculate_title_codes(
                100,
                ranking=4,
            ),
            ["raid_participant"],
        )

    def test_last_attack_title(self):

        self.assertIn(
            "raid_last_attack",
            calculate_title_codes(
                100,
                is_last_attack=True,
            ),
        )

    def test_beta_title(self):

        self.assertIn(
            "raid_beta_participant",
            calculate_title_codes(
                100,
                is_beta=True,
            ),
        )

    def test_full_part_title(self):

        self.assertIn(
            "raid_full_part_contributor",
            calculate_title_codes(
                100,
                is_full_part_contributor=True,
            ),
        )

    def test_multiple_titles(self):

        codes = calculate_title_codes(
            100_000_000,
            ranking=1,
            is_last_attack=True,
            is_beta=True,
            is_full_part_contributor=True,
        )

        self.assertEqual(len(codes), 5)

        self.assertEqual(
            len(codes),
            len(set(codes)),
        )

        for code in codes:
            self.assertIn(
                code,
                RAID_TITLE_DEFINITIONS,
            )
