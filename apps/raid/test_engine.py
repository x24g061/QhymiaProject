from unittest.mock import patch

from django.test import TestCase
from django.contrib.auth import get_user_model

from apps.accounts.models import Character

from .engine import RaidBattleEngine
from .services import summon_raid_boss


class RaidBattleEngineTests(TestCase):

    def setUp(self):

        User = get_user_model()

        self.user = User.objects.create_user(
            user_id="raid_test_user",
            email="raid-test@example.com",
            password="testpass123",
        )

        self.character = Character.objects.create(
            user=self.user,
            name="レイド試験勇者",
            race="human",
            job="wanderer",
        )

        self.raid = summon_raid_boss(
            user=self.user
        )

        self.buffs = [
            "war_god",
            "abyss_eye",
            "limit_break",
        ]

    def make_engine(self, buffs=None, part=None):

        return RaidBattleEngine(
            self.character,
            self.raid,
            buffs or self.buffs,
            target_part=part,
        )

    def test_engine_initialization(self):

        engine = self.make_engine()

        self.assertEqual(
            engine.enemy_hp,
            1000000000,
        )

        self.assertEqual(
            engine.player_hp,
            engine.player_max_hp,
        )

        self.assertEqual(
            engine.enemy.attribute,
            "neutral",
        )

    def test_guaranteed_two_actions(self):

        engine = self.make_engine()

        with patch.object(
            engine,
            "roll_percent",
            return_value=True,
        ), patch.object(
            engine,
            "enemy_turn",
            side_effect=lambda:
                engine.receive_boss_damage(
                    10**12,
                    "テスト攻撃",
                ),
        ):

            result = engine.run()

        self.assertEqual(
            result["player_actions"], 2
        )

        self.assertEqual(
            result["result"], "defeat"
        )

    def test_battle_does_not_change_database(self):

        before = (
            self.character.current_hp,
            self.character.current_mp,
            self.character.strength,
        )

        engine = self.make_engine()

        engine.run()

        self.character.refresh_from_db()
        self.raid.refresh_from_db()

        after = (
            self.character.current_hp,
            self.character.current_mp,
            self.character.strength,
        )

        self.assertEqual(before, after)

        self.assertEqual(
            self.raid.current_hp,
            1000000000,
        )

    def test_damage_multiplier(self):

        engine = self.make_engine()

        damage = engine.deal_target_damage(100)

        self.assertEqual(damage, 20000)

    def test_shield_reduces_damage(self):

        engine = self.make_engine()

        engine.execute_raid_skill(
            "anomaly_shield"
        )

        damage = engine.deal_target_damage(100)

        self.assertEqual(damage, 6000)

        self.assertEqual(
            engine.shield_hits, 2
        )

    def test_part_target(self):

        part = self.raid.parts.get(
            part__code="left_arm"
        )

        engine = self.make_engine(
            part=part
        )

        self.assertEqual(
            engine.enemy_hp,
            50000000,
        )

    def test_locked_core_rejected(self):

        core = self.raid.parts.get(
            part__code="origin_core"
        )

        with self.assertRaises(ValueError):

            self.make_engine(part=core)

    def test_status_immunity(self):

        engine = self.make_engine()

        engine.enemy_combatant.poison_turns = 3
        engine.enemy_combatant.sleep_turns = 3

        engine.clear_boss_status()

        self.assertEqual(
            engine.enemy_combatant.poison_turns,
            0,
        )

        self.assertEqual(
            engine.enemy_combatant.sleep_turns,
            0,
        )

    def test_world_eclipse_warning(self):

        engine = self.make_engine()

        hp = engine.player_hp

        engine.execute_raid_skill(
            "world_eclipse"
        )

        self.assertTrue(
            engine.eclipse_pending
        )

        self.assertEqual(
            engine.player_hp, hp
        )

    def test_action_limit(self):

        engine = self.make_engine()

        with patch.object(
            engine,
            "enemy_turn",
            return_value=None,
        ):

            result = engine.run()

        self.assertEqual(
            result["player_actions"], 30
        )


    def test_boss_attack_can_miss(self):

        engine = self.make_engine()
        before_hp = engine.player_hp

        with patch.object(
            engine, "roll_percent", return_value=False
        ):
            engine.receive_boss_damage(
                1000000, "テスト攻撃"
            )

        self.assertEqual(engine.player_hp, before_hp)

    def test_fixed_damage_cannot_miss(self):

        engine = self.make_engine()
        before_hp = engine.player_hp

        with patch.object(
            engine, "roll_percent", return_value=False
        ):
            engine.receive_boss_damage(
                10, "固定ダメージ", fixed=True
            )

        self.assertEqual(engine.player_hp, before_hp - 10)

    def test_hide_reduces_boss_hit_rate(self):

        engine = self.make_engine()

        with patch.object(
            engine, "get_player_stat", return_value=1000
        ):
            before = engine.get_boss_hit_rate()

            engine.hide_turns = 3

            after = engine.get_boss_hit_rate()

        self.assertAlmostEqual(after, before * 0.90)

    def test_stealth_reduces_boss_hit_rate(self):

        engine = self.make_engine()

        before = engine.get_boss_hit_rate()

        engine.stealth_active = True

        self.assertAlmostEqual(
            engine.get_boss_hit_rate(),
            max(50, before - 10),
        )

    def test_eye_destruction_reduces_hit_rate(self):

        engine = self.make_engine()

        with patch.object(
            engine, "get_player_stat", return_value=1000
        ):
            before = engine.get_boss_hit_rate()

            engine.boss_stats["dexterity"] //= 2

            after = engine.get_boss_hit_rate()

        self.assertLess(after, before)

    def test_recoil_skip_preserves_protection(self):

        engine = self.make_engine()

        engine.finish_player_action("normal")

        engine.skip_next_player_action = True

        action = engine.player_turn()

        self.assertEqual(action, "skip")

        engine.finish_player_action(action)

        self.assertTrue(engine.protection.is_protected)

        self.assertEqual(
            engine.protection.completed_actions, 1
        )

    def test_life_cycle_does_not_heal_on_skip(self):

        engine = self.make_engine([
            "life_cycle",
            "war_god",
            "limit_break",
        ])

        engine.player_hp = 1

        engine.finish_player_action("skip")

        self.assertEqual(engine.player_hp, 1)

    def test_reflection_before_soul_echo(self):

        engine = self.make_engine([
            "soul_echo",
            "immortal_body",
            "limit_break",
        ])

        engine.protection.player_actions = 2
        engine.shadow_step_turns = 3

        engine.player_hp = engine.player_max_hp

        before_enemy_hp = engine.enemy_hp

        engine.receive_boss_damage(
            10**12, "致死攻撃", fixed=True
        )

        self.assertEqual(
            engine.player_hp, engine.player_max_hp
        )

        self.assertEqual(
            engine.protection.revive_remaining, 0
        )

        self.assertLess(
            engine.enemy_hp, before_enemy_hp
        )
