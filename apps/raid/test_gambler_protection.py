from types import SimpleNamespace
from unittest.mock import Mock, patch

from django.test import SimpleTestCase

from apps.battle.services import BattleEngine
from apps.battle.engine.skills.gambler import (
    GamblerSkillsMixin,
)
from apps.raid.engine import RaidBattleEngine
from apps.raid.protection import RaidProtection


class GamblerRaidProtectionTests(SimpleTestCase):

    def setUp(self):
        self.actor = SimpleNamespace(
            player_hp=0,
            player_max_hp=10000,
            gambler_all_in_fatal=True,
            protection=RaidProtection(
                revive_remaining=1,
                heal_per_action_percent=30,
            ),
            logs=[],
            clear_boss_status=Mock(),
        )

    def test_divine_protection_ignored(self):
        self.assertTrue(
            self.actor.protection.is_protected
        )

        RaidBattleEngine.resolve_player_death(
            self.actor
        )

        self.assertEqual(self.actor.player_hp, 0)

    def test_soul_echo_ignored(self):
        self.actor.protection.player_actions = 2

        RaidBattleEngine.resolve_player_death(
            self.actor
        )

        self.assertEqual(self.actor.player_hp, 0)
        self.assertEqual(
            self.actor.protection.revive_remaining,
            1,
        )

    def test_fatal_action_counted_without_healing(self):
        protection = self.actor.protection

        hp, healed = protection.finish_action(
            0, 10000, acted=True
        )

        self.assertEqual(hp, 0)
        self.assertEqual(healed, 0)
        self.assertEqual(protection.player_actions, 1)
        self.assertEqual(protection.completed_actions, 1)

    def test_normal_death_protection_preserved(self):
        self.actor.gambler_all_in_fatal = False

        RaidBattleEngine.resolve_player_death(
            self.actor
        )

        self.assertEqual(self.actor.player_hp, 1)

    def test_all_in_clears_combatant_resurrection(self):
        actor = SimpleNamespace(
            player_hp=10000,
            resurrection_active=True,
            gambler_all_in_used=False,
            gambler_all_in_fatal=False,
            player_combatant=SimpleNamespace(
                resurrection_active=True,
            ),
            logs=[],
        )

        with patch(
            "apps.battle.engine.skills.gambler.random.random",
            return_value=0.1,
        ):
            GamblerSkillsMixin.skill_all_in(actor)

        self.assertEqual(actor.player_hp, 0)
        self.assertTrue(actor.gambler_all_in_fatal)
        self.assertFalse(actor.resurrection_active)
        self.assertFalse(
            actor.player_combatant.resurrection_active
        )
