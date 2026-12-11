from types import SimpleNamespace
from unittest.mock import Mock, patch

from django.test import SimpleTestCase

from apps.battle.combatants import Combatant
from apps.battle.engine.attacks import BattleAttacksMixin
from apps.battle.test_agi_integration import (
    ArenaAGIIntegrationTests,
)


class GamblerIntegrationTests(SimpleTestCase):

    def build_actor(self, job):
        actor = BattleAttacksMixin()

        actor.character = SimpleNamespace(
            name=job,
            job=job,
        )

        actor.logs = []
        actor.player_hp = 10000

        actor.player_combatant = Combatant(
            job, 10000, 100
        )

        actor.enemy_combatant = Combatant(
            "target", 10000, 100
        )

        actor.get_player_stat = Mock(
            side_effect={
                "luck": 10000,
                "vitality": 2000,
                "intelligence": 2000,
                "agility": 1000,
            }.__getitem__
        )

        actor.frost_armor_turns = 0
        actor.steel_body_turns = 0
        actor.solid_stance_turns = 0
        actor.shadow_step_turns = 0
        actor.counter_stance_turns = 0
        actor.counter_remaining = 0

        actor.apply_player_received_damage_race_bonus = (
            lambda damage: damage
        )

        actor.get_attack_equipment_multiplier = (
            lambda code: 1.0
        )

        return actor

    def build_pair(self, attacker_job, defender_job):
        attacker = self.build_actor(attacker_job)
        defender = self.build_actor(defender_job)

        attacker.enemy_combatant = (
            defender.player_combatant
        )

        attacker.enemy_combatant.skill_actor = defender

        attacker.get_enemy_stat = (
            defender.get_player_stat
        )

        return attacker, defender

    def test_gambler_target_physical_defense(self):
        attacker, defender = self.build_pair(
            "warrior", "gambler"
        )

        self.assertEqual(
            attacker.get_target_defense_stat("vitality"),
            3000,
        )

    def test_gambler_target_magic_defense(self):
        attacker, defender = self.build_pair(
            "wizard", "gambler"
        )

        self.assertEqual(
            attacker.get_target_defense_stat(
                "intelligence"
            ),
            3000,
        )

    def test_existing_job_defense_preserved(self):
        attacker, defender = self.build_pair(
            "gambler", "warrior"
        )

        self.assertEqual(
            attacker.get_target_defense_stat("vitality"),
            2000,
        )

    def test_complete_evasion_preserves_hp(self):
        attacker, defender = self.build_pair(
            "warrior", "gambler"
        )

        with patch(
            "apps.battle.engine.gambler."
            "roll_gambler_defense_multiplier",
            return_value=0,
        ) as roll:

            damage = attacker.deal_target_damage(5000)

        self.assertEqual(damage, 0)
        self.assertEqual(
            defender.player_combatant.hp, 10000
        )
        roll.assert_called_once()

    def test_complete_evasion_prevents_reflection(self):
        attacker, defender = self.build_pair(
            "warrior", "gambler"
        )

        defender.shadow_step_turns = 3

        with patch(
            "apps.battle.engine.gambler."
            "roll_gambler_defense_multiplier",
            return_value=0,
        ):
            attacker.deal_target_damage(5000)

        self.assertEqual(
            attacker.player_combatant.hp, 10000
        )

    def test_complete_evasion_prevents_counter(self):
        attacker, defender = self.build_pair(
            "warrior", "gambler"
        )

        defender.counter_stance_turns = 3
        defender.counter_remaining = 2
        defender.player_physical_skill_hit = Mock()

        with patch(
            "apps.battle.engine.gambler."
            "roll_gambler_defense_multiplier",
            return_value=0,
        ):
            attacker.deal_target_damage(5000)

        defender.player_physical_skill_hit.assert_not_called()
        self.assertEqual(defender.counter_remaining, 2)

    def test_defense_failure_increases_damage(self):
        attacker, defender = self.build_pair(
            "warrior", "gambler"
        )

        with patch(
            "apps.battle.engine.gambler."
            "roll_gambler_defense_multiplier",
            return_value=1.5,
        ):
            damage = attacker.deal_target_damage(5000)

        self.assertEqual(damage, 7500)
        self.assertEqual(
            defender.player_combatant.hp, 2500
        )

    def test_gambler_vs_gambler_single_defense_roll(self):
        attacker, defender = self.build_pair(
            "gambler", "gambler"
        )

        with patch(
            "apps.battle.engine.gambler."
            "roll_gambler_defense_multiplier",
            return_value=0.7,
        ) as roll:

            damage = attacker.deal_target_damage(5000)

        self.assertEqual(damage, 3500)
        self.assertEqual(
            defender.player_combatant.hp, 6500
        )
        roll.assert_called_once()

    def test_existing_job_has_no_defense_roll(self):
        attacker, defender = self.build_pair(
            "warrior", "wizard"
        )

        with patch(
            "apps.battle.engine.gambler."
            "roll_gambler_defense_multiplier"
        ) as roll:

            damage = attacker.deal_target_damage(5000)

        self.assertEqual(damage, 5000)
        roll.assert_not_called()

    def test_arena_gambler_challenger_initiative(self):
        helper = ArenaAGIIntegrationTests()

        engine, actions = helper.build_engine(
            100, 1000
        )

        engine.challenger.job = "gambler"
        engine.challenger.luck = 6000
        engine.defender.job = "warrior"

        engine.get_combat_stat = (
            lambda character, combatant, stat_name:
            getattr(character, stat_name)
        )

        helper.run_engine(engine, 20)

        self.assertEqual(
            actions.count("challenger"), 18
        )
        self.assertEqual(
            actions.count("defender"), 6
        )

    def test_arena_gambler_defender_initiative(self):
        helper = ArenaAGIIntegrationTests()

        engine, actions = helper.build_engine(
            1000, 100
        )

        engine.challenger.job = "warrior"
        engine.defender.job = "gambler"
        engine.defender.luck = 6000

        engine.get_combat_stat = (
            lambda character, combatant, stat_name:
            getattr(character, stat_name)
        )

        helper.run_engine(engine, 20)

        self.assertEqual(
            actions.count("challenger"), 6
        )
        self.assertEqual(
            actions.count("defender"), 18
        )
