from types import SimpleNamespace
from unittest.mock import Mock, patch

from django.test import SimpleTestCase

from apps.battle.engine.skills.gambler import (
    GamblerSkillsMixin,
)


RANDOM_PATH = (
    "apps.battle.engine.skills.gambler.random"
)


class GamblerSkillTests(SimpleTestCase):

    def setUp(self):
        self.actor = GamblerSkillsMixin()

        self.actor.character = SimpleNamespace(
            name="ギャンブラー"
        )

        self.actor.player_hp = 10000
        self.actor.player_max_hp = 10000
        self.actor.enemy_hp = 100000
        self.actor.logs = []

        self.actor.gambler_all_in_used = False
        self.actor.gambler_all_in_fatal = False
        self.actor.resurrection_active = True

        self.actor.gambler_damage = Mock(
            side_effect=lambda multiplier, name:
                int(1000 * multiplier)
        )

    # ダイスロール

    def test_dice_roll_all_multipliers(self):
        for multiplier in (0, 0.5, 1, 1.5, 2.5, 4):
            with self.subTest(multiplier=multiplier):
                self.actor.gambler_damage.reset_mock()

                with patch(
                    RANDOM_PATH + ".choice",
                    return_value=multiplier,
                ):
                    self.actor.skill_dice_roll()

                self.actor.gambler_damage.assert_called_once_with(
                    multiplier,
                    "ダイスロール",
                )

    # コイントス

    def test_coin_toss_heal(self):
        self.actor.player_hp = 5000

        with patch(
            RANDOM_PATH + ".random",
            return_value=0.1,
        ):
            self.actor.skill_coin_toss()

        self.assertEqual(self.actor.player_hp, 8000)

    def test_coin_toss_heal_limit(self):
        self.actor.player_hp = 9000

        with patch(
            RANDOM_PATH + ".random",
            return_value=0.1,
        ):
            self.actor.skill_coin_toss()

        self.assertEqual(self.actor.player_hp, 10000)

    def test_coin_toss_self_damage(self):
        with patch(
            RANDOM_PATH + ".random",
            return_value=0.9,
        ):
            self.actor.skill_coin_toss()

        self.assertEqual(self.actor.player_hp, 9000)

    def test_coin_toss_lethal_damage(self):
        self.actor.player_hp = 500

        with patch(
            RANDOM_PATH + ".random",
            return_value=0.9,
        ):
            self.actor.skill_coin_toss()

        self.assertEqual(self.actor.player_hp, 0)

    # ロシアンルーレット

    def test_russian_roulette_self_damage(self):
        with patch(
            RANDOM_PATH + ".random",
            return_value=0.1,
        ):
            self.actor.skill_russian_roulette()

        self.assertEqual(self.actor.player_hp, 8000)
        self.actor.gambler_damage.assert_not_called()

    def test_russian_roulette_failure(self):
        with patch(
            RANDOM_PATH + ".random",
            return_value=0.3,
        ):
            self.actor.skill_russian_roulette()

        self.assertEqual(self.actor.player_hp, 10000)
        self.actor.gambler_damage.assert_not_called()

    def test_russian_roulette_success(self):
        with patch(
            RANDOM_PATH + ".random",
            return_value=0.5,
        ):
            self.actor.skill_russian_roulette()

        self.actor.gambler_damage.assert_called_once_with(
            2.0,
            "ロシアンルーレット",
        )

    def test_russian_roulette_jackpot(self):
        with patch(
            RANDOM_PATH + ".random",
            return_value=0.95,
        ):
            self.actor.skill_russian_roulette()

        self.actor.gambler_damage.assert_called_once_with(
            6.0,
            "ロシアンルーレット",
        )

    # ダブルアップ

    def test_double_up_all_patterns(self):
        cases = (
            ([0.9], 0),
            ([0.1, 0.9], 1),
            ([0.1, 0.1, 0.9], 2),
            ([0.1, 0.1, 0.1, 0.9], 4),
            ([0.1, 0.1, 0.1, 0.1], 8),
        )

        for rolls, multiplier in cases:
            with self.subTest(multiplier=multiplier):
                self.actor.gambler_damage.reset_mock()

                with patch(
                    RANDOM_PATH + ".random",
                    side_effect=rolls,
                ) as mock_roll:
                    self.actor.skill_double_up()

                self.assertEqual(
                    mock_roll.call_count,
                    len(rolls),
                )

                self.actor.gambler_damage.assert_called_once_with(
                    multiplier,
                    "ダブルアップ",
                )

    # オールイン

    def test_all_in_defeat(self):
        with patch(
            RANDOM_PATH + ".random",
            return_value=0.1,
        ):
            self.actor.skill_all_in()

        self.assertEqual(self.actor.player_hp, 0)
        self.assertTrue(self.actor.gambler_all_in_used)
        self.assertTrue(self.actor.gambler_all_in_fatal)
        self.assertFalse(self.actor.resurrection_active)
        self.actor.gambler_damage.assert_not_called()

    def test_all_in_draw(self):
        with patch(
            RANDOM_PATH + ".random",
            return_value=0.4,
        ):
            self.actor.skill_all_in()

        self.assertEqual(self.actor.player_hp, 10000)
        self.assertTrue(self.actor.gambler_all_in_used)
        self.actor.gambler_damage.assert_not_called()

    def test_all_in_victory(self):
        with patch(
            RANDOM_PATH + ".random",
            return_value=0.7,
        ):
            self.actor.skill_all_in()

        self.actor.gambler_damage.assert_called_once_with(
            3.0,
            "オールイン",
        )

    def test_all_in_jackpot(self):
        with patch(
            RANDOM_PATH + ".random",
            return_value=0.95,
        ):
            self.actor.skill_all_in()

        self.actor.gambler_damage.assert_called_once_with(
            18.0,
            "オールイン",
        )

    def test_all_in_only_once(self):
        with patch(
            RANDOM_PATH + ".random",
            return_value=0.95,
        ) as mock_roll:
            self.actor.skill_all_in()
            self.actor.skill_all_in()

        mock_roll.assert_called_once()

        self.actor.gambler_damage.assert_called_once_with(
            18.0,
            "オールイン",
        )

    def test_all_in_probability_boundaries(self):
        cases = (
            (0.0, "death", 0),
            (0.319999, "death", 0),
            (0.32, "draw", 0),
            (0.579999, "draw", 0),
            (0.58, "attack", 3),
            (0.929999, "attack", 3),
            (0.93, "attack", 18),
            (0.999999, "attack", 18),
        )

        for roll, outcome, multiplier in cases:
            with self.subTest(roll=roll):
                self.setUp()

                with patch(
                    RANDOM_PATH + ".random",
                    return_value=roll,
                ):
                    self.actor.skill_all_in()

                if outcome == "death":
                    self.assertEqual(self.actor.player_hp, 0)
                    self.assertTrue(
                        self.actor.gambler_all_in_fatal
                    )
                    self.actor.gambler_damage.assert_not_called()

                elif outcome == "draw":
                    self.assertEqual(
                        self.actor.player_hp, 10000
                    )
                    self.actor.gambler_damage.assert_not_called()

                else:
                    self.actor.gambler_damage.assert_called_once_with(
                        multiplier,
                        "オールイン",
                    )
