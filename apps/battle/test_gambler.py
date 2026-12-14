from types import SimpleNamespace
from unittest.mock import Mock, patch

from django.test import SimpleTestCase

from apps.battle.engine.gambler import (
    GamblerCombatMixin,
    GAMBLER_ATTACK_MULTIPLIERS,
)


class GamblerCombatTests(SimpleTestCase):

    def setUp(self):
        self.actor = GamblerCombatMixin()

        self.actor.character = SimpleNamespace(
            name="ギャンブラー",
            job="gambler",
        )

        self.actor.enemy = SimpleNamespace(
            name="テスト敵",
        )

        self.actor.player_hp = 100000
        self.actor.enemy_hp = 100000
        self.actor.enemy_sleep_turns = 0
        self.actor.logs = []

        self.actor.get_player_stat = Mock(
            return_value=10000
        )

        self.actor.get_enemy_stat = Mock(
            return_value=2000
        )

        self.actor.apply_player_damage_race_bonus = Mock(
            side_effect=lambda damage: damage
        )

        self.actor.get_attack_equipment_multiplier = Mock(
            return_value=1.0
        )

        self.actor.deal_target_damage = Mock(
            side_effect=lambda damage: damage
        )

        self.actor.apply_equipment_status_effects = Mock()

    def test_probability_total(self):
        self.assertEqual(
            sum(
                weight
                for _, weight in GAMBLER_ATTACK_MULTIPLIERS
            ),
            100,
        )

    def test_expected_multiplier(self):
        expected = sum(
            multiplier * weight / 100
            for multiplier, weight
            in GAMBLER_ATTACK_MULTIPLIERS
        )

        self.assertAlmostEqual(expected, 1.15)

    def test_all_damage_multipliers(self):
        cases = (
            (0, 0),
            (0.5, 4500),
            (1, 9000),
            (1.5, 13500),
            (2.5, 22500),
            (4, 36000),
        )

        for multiplier, expected in cases:
            with self.subTest(multiplier=multiplier):
                self.actor.deal_target_damage.reset_mock()

                damage = self.actor.gambler_damage(
                    multiplier,
                    "通常攻撃",
                )

                self.assertEqual(damage, expected)

                if multiplier == 0:
                    self.actor.deal_target_damage.assert_not_called()
                else:
                    self.actor.deal_target_damage.assert_called_once_with(
                        expected
                    )

    def test_zero_damage_has_no_status_effect(self):
        self.actor.gambler_damage(0, "通常攻撃")

        self.actor.deal_target_damage.assert_not_called()
        self.actor.apply_equipment_status_effects.assert_not_called()

    def test_luck_based_attack(self):
        self.actor.gambler_damage(1, "通常攻撃")

        self.actor.get_player_stat.assert_called_once_with(
            "luck"
        )

    def test_sleeping_enemy(self):
        self.actor.enemy_sleep_turns = 2

        damage = self.actor.gambler_damage(
            1,
            "通常攻撃",
        )

        self.assertEqual(damage, 10800)
        self.assertEqual(self.actor.enemy_sleep_turns, 0)

    def test_zero_damage_does_not_wake_enemy(self):
        self.actor.enemy_sleep_turns = 2

        self.actor.gambler_damage(0, "通常攻撃")

        self.assertEqual(self.actor.enemy_sleep_turns, 2)

    @patch(
        "apps.battle.engine.gambler.roll_gambler_attack_multiplier",
        return_value=4.0,
    )
    def test_normal_attack_jackpot(self, mock_roll):
        self.actor.gambler_normal_attack()

        mock_roll.assert_called_once()

        self.actor.deal_target_damage.assert_called_once_with(
            36000
        )

    def test_dead_player_cannot_attack(self):
        self.actor.player_hp = 0

        damage = self.actor.gambler_damage(
            4,
            "通常攻撃",
        )

        self.assertEqual(damage, 0)
        self.actor.deal_target_damage.assert_not_called()

    def test_dead_enemy_cannot_be_attacked(self):
        self.actor.enemy_hp = 0

        damage = self.actor.gambler_damage(
            4,
            "通常攻撃",
        )

        self.assertEqual(damage, 0)
        self.actor.deal_target_damage.assert_not_called()
