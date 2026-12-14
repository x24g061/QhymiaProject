from types import SimpleNamespace
from unittest.mock import Mock

from django.test import SimpleTestCase

from apps.battle.engine.gambler import GamblerCombatMixin
from apps.battle.engine.gambler_balance import get_gambler_ratios


class GamblerD2Tests(SimpleTestCase):

    def setUp(self):
        self.actor = GamblerCombatMixin()

        self.actor.character = SimpleNamespace(
            name="ギャンブラー",
            job="gambler",
        )

        self.actor.enemy = SimpleNamespace(name="テスト敵")

        self.actor.gambler_ratios = get_gambler_ratios(1000)

        self.actor.get_player_stat = Mock(return_value=1000)
        self.actor.get_enemy_stat = Mock(return_value=200)

        self.actor.player_hp = 10000
        self.actor.enemy_hp = 10000
        self.actor.enemy_sleep_turns = 0
        self.actor.logs = []

        self.actor.apply_player_damage_race_bonus = (
            lambda damage: damage
        )

        self.actor.get_attack_equipment_multiplier = (
            lambda code: 1.0
        )

        self.actor.deal_target_damage = (
            lambda damage: damage
        )

        self.actor.apply_equipment_status_effects = Mock()

    def test_d2_attack(self):
        self.assertEqual(
            self.actor.gambler_damage(1, "通常攻撃"),
            1250,
        )

    def test_d2_jackpot_attack(self):
        self.assertEqual(
            self.actor.gambler_damage(18, "オールイン"),
            22500,
        )

    def test_d2_initiative(self):
        self.assertAlmostEqual(
            self.actor.get_effective_initiative_stat(),
            1000,
        )

    def test_d2_physical_defense(self):
        self.assertAlmostEqual(
            self.actor.get_effective_defense_stat("vitality"),
            800,
        )

    def test_d2_magic_defense(self):
        self.assertAlmostEqual(
            self.actor.get_effective_defense_stat("intelligence"),
            800,
        )

    def test_fatigue_does_not_change_ratios(self):
        before = self.actor.get_active_gambler_ratios()

        self.actor.get_player_stat.return_value = 500

        self.assertAlmostEqual(
            self.actor.get_effective_initiative_stat(),
            500,
        )

        self.assertAlmostEqual(
            self.actor.get_effective_defense_stat("vitality"),
            400,
        )

        self.assertEqual(
            self.actor.gambler_damage(1, "通常攻撃"),
            575,
        )

        self.assertEqual(
            self.actor.get_active_gambler_ratios(),
            before,
        )

    def test_buff_does_not_change_ratios(self):
        before = self.actor.get_active_gambler_ratios()

        self.actor.get_player_stat.return_value = 2000

        self.assertAlmostEqual(
            self.actor.get_effective_initiative_stat(),
            2000,
        )

        self.assertAlmostEqual(
            self.actor.get_effective_defense_stat("vitality"),
            1600,
        )

        self.assertEqual(
            self.actor.get_active_gambler_ratios(),
            before,
        )

    def test_zero_multiplier_unchanged(self):
        self.assertEqual(
            self.actor.gambler_damage(0, "通常攻撃"),
            0,
        )
