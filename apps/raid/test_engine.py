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

        from .models import RaidBoss

        # 戦闘・報酬処理の固定テスト条件
        RaidBoss.objects.filter(
            code="acherodia",
        ).update(max_hp=1_000_000_000)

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

        self.assertEqual(damage, 11616)

    def test_shield_reduces_damage(self):

        engine = self.make_engine()

        engine.execute_raid_skill(
            "anomaly_shield"
        )

        damage = engine.deal_target_damage(100)

        self.assertEqual(damage, 3484)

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


    def test_scaled_physical_boss_damage(self):

        engine = self.make_engine()
        engine.player_hp = 10000

        with patch.object(
            engine,
            "roll_percent",
            return_value=True,
        ), patch.object(
            engine,
            "apply_player_received_damage_race_bonus",
            side_effect=lambda damage: damage,
        ), patch.object(
            engine,
            "get_attack_equipment_multiplier",
            return_value=1.0,
        ):

            engine.receive_boss_damage(
                100000,
                "物理攻撃",
            )

        self.assertEqual(engine.player_hp, 9700)

    def test_scaled_magic_boss_damage(self):

        engine = self.make_engine()
        engine.player_hp = 10000

        with patch.object(
            engine,
            "roll_percent",
            return_value=True,
        ), patch.object(
            engine,
            "apply_player_received_damage_race_bonus",
            side_effect=lambda damage: damage,
        ), patch.object(
            engine,
            "get_attack_equipment_multiplier",
            return_value=1.0,
        ):

            engine.receive_boss_damage(
                100000,
                "魔法攻撃",
                magic=True,
            )

        self.assertEqual(engine.player_hp, 9700)

    def test_fixed_damage_ignores_raid_multiplier(self):

        engine = self.make_engine()

        before_hp = engine.player_hp

        engine.receive_boss_damage(
            100,
            "固定ダメージ",
            fixed=True,
        )

        self.assertEqual(
            engine.player_hp,
            before_hp - 100,
        )

    def test_steel_body_after_damage_scaling(self):

        engine = self.make_engine()
        engine.player_hp = 10000
        engine.steel_body_turns = 3

        with patch.object(
            engine,
            "roll_percent",
            return_value=True,
        ), patch.object(
            engine,
            "apply_player_received_damage_race_bonus",
            side_effect=lambda damage: damage,
        ), patch.object(
            engine,
            "get_attack_equipment_multiplier",
            return_value=1.0,
        ):

            engine.receive_boss_damage(
                100000,
                "物理攻撃",
            )

        self.assertEqual(engine.player_hp, 9820)

    def test_run_uses_raid_player_gauge_formula(self):

        engine = self.make_engine()

        with patch(
            "apps.raid.engine.calculate_raid_player_gauge_gain",
            return_value=60.0,
        ) as player_gain, patch.object(
            engine,
            "enemy_turn",
            return_value=None,
        ):

            engine.run()

        self.assertTrue(player_gain.called)


    def test_sleep_arrow_raid_immunity(self):

        engine = self.make_engine()

        with patch.object(
            engine, "roll_percent", return_value=True
        ):

            before_hp = engine.enemy_hp
            engine.skill_sleep_arrow()

        self.assertLess(engine.enemy_hp, before_hp)
        self.assertEqual(engine.enemy_sleep_turns, 0)
        self.assertTrue(
            any("睡眠を無効化" in log
                for log in engine.logs)
        )

    def test_poison_arrow_raid_immunity(self):

        engine = self.make_engine()

        with patch.object(
            engine, "roll_percent", return_value=True
        ):

            before_hp = engine.enemy_hp
            engine.skill_poison_arrow()

        self.assertLess(engine.enemy_hp, before_hp)
        self.assertEqual(engine.enemy_poison_turns, 0)
        self.assertTrue(
            any("毒を無効化" in log
                for log in engine.logs)
        )

    def test_poison_dagger_raid_immunity(self):

        engine = self.make_engine()

        with patch.object(
            engine, "roll_percent", return_value=True
        ):

            before_hp = engine.enemy_hp
            engine.skill_poison_dagger()

        self.assertLess(engine.enemy_hp, before_hp)
        self.assertEqual(engine.enemy_poison_turns, 0)
        self.assertEqual(engine.enemy_dex_debuff_rate, 0)
        self.assertTrue(
            any("DEX低下を無効化" in log
                for log in engine.logs)
        )
        self.assertTrue(
            any("毒を無効化" in log
                for log in engine.logs)
        )

    def test_judgement_raid_immunity(self):

        engine = self.make_engine()

        with patch.object(
            engine, "roll_percent", return_value=True
        ):

            before_hp = engine.enemy_hp
            engine.skill_judgement()

        self.assertLess(engine.enemy_hp, before_hp)
        self.assertEqual(engine.enemy_paralysis_turns, 0)
        self.assertTrue(
            any("麻痺を無効化" in log
                for log in engine.logs)
        )

    def test_flashbang_raid_immunity(self):

        engine = self.make_engine()

        with patch.object(
            engine, "roll_percent", return_value=True
        ):

            engine.skill_flashbang()

        self.assertEqual(engine.enemy_paralysis_turns, 0)
        self.assertTrue(
            any("麻痺を無効化" in log
                for log in engine.logs)
        )

    def test_missed_attack_has_no_status_immunity_log(self):

        engine = self.make_engine()

        with patch.object(
            engine,
            "player_physical_skill_hit",
            return_value=False,
        ):

            engine.skill_sleep_arrow()
            engine.skill_poison_arrow()
            engine.skill_poison_dagger()

        self.assertFalse(
            any("完全耐性" in log
                for log in engine.logs)
        )

    def test_purification_clears_chrono_ticks(self):

        engine = self.make_engine()
        engine.chrono_ticks = 3

        engine.skill_purification()

        self.assertEqual(engine.chrono_ticks, 0)
        self.assertTrue(engine.purification_guard)

    def test_purification_does_not_restore_lost_gauge(self):

        engine = self.make_engine()
        engine.chrono_ticks = 3
        engine.player_initiative = 40

        engine.skill_purification()

        self.assertEqual(engine.player_initiative, 40)

    def test_purification_blocks_next_chrono(self):

        engine = self.make_engine()
        engine.protection.player_actions = 2
        engine.player_initiative = 80

        engine.skill_purification()
        engine.execute_raid_skill("chrono_erosion")

        self.assertEqual(engine.player_initiative, 80)
        self.assertEqual(engine.chrono_ticks, 0)
        self.assertFalse(engine.purification_guard)

    def test_purification_guard_is_consumed_once(self):

        engine = self.make_engine()
        engine.protection.player_actions = 2
        engine.player_initiative = 80

        engine.skill_purification()

        engine.execute_raid_skill("chrono_erosion")
        engine.execute_raid_skill("chrono_erosion")

        self.assertEqual(engine.player_initiative, 40)
        self.assertEqual(engine.chrono_ticks, 3)

    def test_divine_protection_preserves_purification(self):

        engine = self.make_engine()
        engine.player_initiative = 80

        engine.skill_purification()
        engine.execute_raid_skill("chrono_erosion")

        self.assertTrue(engine.purification_guard)
        self.assertEqual(engine.chrono_ticks, 0)
        self.assertEqual(engine.player_initiative, 80)

    def test_purification_does_not_block_fixed_damage(self):

        engine = self.make_engine()
        engine.skill_purification()

        before_hp = engine.player_hp

        engine.execute_raid_skill("life_devour")

        self.assertLess(engine.player_hp, before_hp)
        self.assertTrue(engine.purification_guard)
