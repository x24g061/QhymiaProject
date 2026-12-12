from math import inf, nextafter
from unittest.mock import patch

from django.test import SimpleTestCase

from .services import (
    get_synthesis_rates,
    get_synthesis_failure_rate,
    determine_synthesis_result,
)


class SynthesisRateTests(SimpleTestCase):

    RANKS = "FEDCBAS"

    # 01: 全確率の合計が100%
    def test_probability_total(self):
        for rank in self.RANKS:
            for level in range(151):
                with self.subTest(rank=rank, level=level):
                    rates = get_synthesis_rates(rank, level)
                    self.assertAlmostEqual(
                        sum(rates.values()), 100
                    )

    # 02: 全確率が正常な範囲内
    def test_probability_range(self):
        for rank in self.RANKS:
            for level in range(151):
                rates = get_synthesis_rates(rank, level)

                for rate in rates.values():
                    self.assertGreaterEqual(rate, 0)
                    self.assertLessEqual(rate, 100)

    # 03: 超大成功率は常に1%
    def test_super_success_fixed(self):
        for rank in self.RANKS:
            for level in range(151):
                rates = get_synthesis_rates(rank, level)

                self.assertEqual(
                    rates["super_success"], 1.0
                )

    # 04: 大成功率の下限は1.1%
    def test_great_success_minimum(self):
        for rank in self.RANKS:
            for level in range(151):
                rates = get_synthesis_rates(rank, level)

                self.assertGreaterEqual(
                    rates["great_success"], 1.1
                )

    # 05: +10まで2.5ポイント、以後1ポイント上昇、上限90%
    def test_failure_rate_increases_and_caps(self):
        for rank, base in zip(self.RANKS, (5, 8, 11, 14, 17, 20, 25), strict=True):
            for level in (*range(151), 1000):
                with self.subTest(rank=rank, level=level):
                    self.assertEqual(
                        get_synthesis_failure_rate(rank, level),
                        min(
                            90.0,
                            base + min(level, 10) * 2.5
                            + max(0, level - 10),
                        ),
                    )

    # 06: 強化値が高いほど大成功率が低下
    def test_great_success_rate_decreases(self):
        for rank in self.RANKS:
            for level in range(15):
                self.assertLessEqual(
                    get_synthesis_rates(
                        rank, level + 1
                    )["great_success"],
                    get_synthesis_rates(
                        rank, level
                    )["great_success"],
                )

    # 07: 高ランクほど失敗率が上昇
    def test_rank_failure_bonus(self):
        for level in range(16):
            for low, high in zip(
                self.RANKS, self.RANKS[1:]
            ):
                self.assertGreater(
                    get_synthesis_failure_rate(
                        high, level
                    ),
                    get_synthesis_failure_rate(
                        low, level
                    ),
                )

    # 08: 高ランクほど大成功率が低下
    def test_rank_great_success_multiplier(self):
        for level in range(16):
            for low, high in zip(
                self.RANKS, self.RANKS[1:]
            ):
                self.assertLessEqual(
                    get_synthesis_rates(
                        high, level
                    )["great_success"],
                    get_synthesis_rates(
                        low, level
                    )["great_success"],
                )

    # 09: +15以降は大成功率と超大成功率のみ固定
    def test_great_and_super_rates_capped_at_plus_15(self):
        for rank in self.RANKS:
            expected = get_synthesis_rates(rank, 15)

            for level in (16, 20, 25, 50, 150, 1000):
                rates = get_synthesis_rates(rank, level)
                for key in ("great_success", "super_success"):
                    with self.subTest(rank=rank, level=level, key=key):
                        self.assertEqual(rates[key], expected[key])

    # 10: Fランク+0の確率
    def test_f_rank_plus_zero(self):
        self.assertEqual(
            get_synthesis_rates("F", 0),
            {
                "failure": 5,
                "success": 84,
                "great_success": 10,
                "super_success": 1,
            },
        )

    # 11: Sランク+15の確率
    def test_s_rank_plus_15(self):
        self.assertEqual(
            get_synthesis_rates("S", 15),
            {
                "failure": 55,
                "success": 42.9,
                "great_success": 1.1,
                "super_success": 1,
            },
        )

    # 12: 全ランク・全強化段階の抽選境界値
    def test_roll_boundaries(self):
        for rank in self.RANKS:
            for level in (*range(101), 1000):
                rates = get_synthesis_rates(rank, level)

                failure = rates["failure"]
                success_end = round(99 - rates["great_success"], 2)

                cases = [
                    (0, "failure"),
                    (nextafter(failure, -inf), "failure"),
                    (failure, "success"),
                    (nextafter(failure, inf), "success"),
                    (nextafter(success_end, -inf), "success"),
                    (success_end, "great_success"),
                    (nextafter(success_end, inf), "great_success"),
                    (nextafter(99, -inf), "great_success"),
                    (99, "super_success"),
                    (nextafter(99, inf), "super_success"),
                    (100, "super_success"),
                ]

                for roll, expected in cases:
                    with self.subTest(
                        rank=rank,
                        level=level,
                        roll=roll,
                    ):
                        with patch(
                            "apps.inventory.services.random.uniform",
                            return_value=roll,
                        ):
                            self.assertEqual(
                                determine_synthesis_result(
                                    rank, level
                                ),
                                expected,
                            )


    def test_e2_cap_boundaries(self):
        caps = {
            "F": 70,
            "E": 67,
            "D": 64,
            "C": 61,
            "B": 58,
            "A": 55,
            "S": 50,
        }

        for rank, level in caps.items():
            with self.subTest(rank=rank):
                self.assertEqual(
                    get_synthesis_failure_rate(rank, level - 1), 89
                )
                self.assertEqual(
                    get_synthesis_failure_rate(rank, level), 90
                )
                self.assertEqual(
                    get_synthesis_failure_rate(rank, level + 1), 90
                )
                self.assertEqual(
                    get_synthesis_failure_rate(rank, 1000), 90
                )

    def test_e2_s_rank_plus_42(self):
        self.assertEqual(
            get_synthesis_rates("S", 42),
            {
                "failure": 82.0,
                "success": 15.9,
                "great_success": 1.1,
                "super_success": 1.0,
            },
        )

    def test_e2_s_rank_plus_50(self):
        self.assertEqual(
            get_synthesis_rates("S", 50),
            {
                "failure": 90.0,
                "success": 7.9,
                "great_success": 1.1,
                "super_success": 1.0,
            },
        )

    def test_e2_failure_rate_monotonic(self):
        for rank in self.RANKS:
            for level in range(150):
                self.assertLessEqual(
                    get_synthesis_failure_rate(rank, level),
                    get_synthesis_failure_rate(rank, level + 1),
                )

    def test_negative_level_compatibility(self):
        for rank in self.RANKS:
            self.assertEqual(
                get_synthesis_rates(rank, -1),
                get_synthesis_rates(rank, 0),
            )

    def test_unknown_rank_compatibility(self):
        for level in (0, 10, 42, 1000):
            self.assertEqual(
                get_synthesis_rates("UNKNOWN", level),
                get_synthesis_rates("F", level),
            )
