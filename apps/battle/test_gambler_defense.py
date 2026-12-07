from types import SimpleNamespace
from unittest.mock import Mock

from django.test import SimpleTestCase

from apps.battle.engine.gambler import (
    GamblerCombatMixin,
    GAMBLER_DEFENSE_MULTIPLIERS,
)


class GamblerDefenseTests(SimpleTestCase):

    def setUp(self):
        self.actor = GamblerCombatMixin()

        self.actor.character = SimpleNamespace(
            job="gambler",
        )

        self.actor.get_player_stat = Mock(
            side_effect={
                "luck": 10000,
                "agility": 2000,
            }.__getitem__
        )

    def test_defense_probability_total(self):
        self.assertEqual(
            sum(
                weight for _, weight
                in GAMBLER_DEFENSE_MULTIPLIERS
            ),
            100,
        )

    def test_defense_expected_multiplier(self):
        expected = sum(
            multiplier * weight / 100
            for multiplier, weight
            in GAMBLER_DEFENSE_MULTIPLIERS
        )

        self.assertAlmostEqual(expected, 0.97)

    def test_gambler_initiative_uses_luck(self):
        self.assertEqual(
            self.actor.get_effective_initiative_stat(),
            5000,
        )

        self.actor.get_player_stat.assert_called_once_with(
            "luck"
        )

    def test_existing_jobs_use_agility(self):
        jobs = (
            "grappler",
            "warrior",
            "hunter",
            "wizard",
            "priest",
            "wanderer",
            "assassin",
        )

        for job in jobs:
            with self.subTest(job=job):
                self.actor.character.job = job

                self.actor.get_player_stat.reset_mock()

                self.assertEqual(
                    self.actor.get_effective_initiative_stat(),
                    2000,
                )

                self.actor.get_player_stat.assert_called_once_with(
                    "agility"
                )

    def test_enemy_without_job_uses_agility(self):
        self.actor.character = SimpleNamespace()

        self.assertEqual(
            self.actor.get_effective_initiative_stat(),
            2000,
        )


    def test_luck_based_physical_defense(self):
        self.assertEqual(
            self.actor.get_effective_defense_stat("vitality"),
            3000,
        )

    def test_luck_based_magic_defense(self):
        self.assertEqual(
            self.actor.get_effective_defense_stat("intelligence"),
            3000,
        )

    def test_all_received_damage_multipliers(self):
        from unittest.mock import patch

        self.actor.character.name = "ギャンブラー"
        self.actor.logs = []

        cases = (
            (0.0, 0),
            (0.7, 7000),
            (0.9, 9000),
            (1.0, 10000),
            (1.3, 13000),
            (1.5, 15000),
        )

        for multiplier, expected in cases:
            with self.subTest(multiplier=multiplier):
                with patch(
                    "apps.battle.engine.gambler."
                    "roll_gambler_defense_multiplier",
                    return_value=multiplier,
                ) as roll:
                    damage = (
                        self.actor.apply_gambler_received_damage(
                            10000
                        )
                    )

                    self.assertEqual(damage, expected)
                    roll.assert_called_once()

    def test_existing_jobs_damage_unchanged(self):
        from unittest.mock import patch

        self.actor.character.job = "warrior"

        with patch(
            "apps.battle.engine.gambler."
            "roll_gambler_defense_multiplier"
        ) as roll:
            self.assertEqual(
                self.actor.apply_gambler_received_damage(10000),
                10000,
            )

            roll.assert_not_called()

    def test_existing_jobs_defense_unchanged(self):
        self.actor.character.job = "warrior"
        self.actor.get_player_stat = Mock(return_value=8000)

        self.assertEqual(
            self.actor.get_effective_defense_stat("vitality"),
            8000,
        )

        self.actor.get_player_stat.assert_called_once_with(
            "vitality"
        )
