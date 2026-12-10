"""ギャンブラーとレイド戦闘の統合テスト。"""

from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.db import connection
from django.test import TestCase

from apps.accounts.models import Character
from apps.battle import gambler_pve_simulation as pve
from apps.battle import simulation_v2 as sim
from apps.battle.boss_simulation import seeded_random
from apps.battle.engine.gambler_balance import (
    get_character_gambler_ratios,
)

from .engine import RaidBattleEngine
from .services import summon_raid_boss


SKILL_RANDOM = (
    "apps.battle.engine.skills.gambler.random.random"
)

DEFENSE_ROLL = (
    "apps.battle.engine.gambler."
    "roll_gambler_defense_multiplier"
)


class GamblerRaidIntegrationTests(TestCase):

    def setUp(self):
        self.assertTrue(
            str(connection.settings_dict["NAME"])
            .startswith("test_")
        )

        self.user = get_user_model().objects.create_user(
            user_id="gambler_raid_test",
            email="gambler-integration@example.com",
            password="testpass123",
        )

        self.character = Character.objects.create(
            user=self.user,
            name="レイド賭博試験",
            race="human",
            job="gambler",
        )

        self.raid = summon_raid_boss(
            user=self.user,
            max_hp=10**12,
            is_test=True,
        )

        self.buffs = (
            "abyss_eye",
            "life_cycle",
            "limit_break",
        )

    def make_engine(self, buffs=None, part=None):
        return RaidBattleEngine(
            self.character,
            self.raid,
            buffs or self.buffs,
            target_part=part,
        )

    # ========================================
    # オールイン
    # ========================================

    def test_all_in_first_action_fatal(self):
        pve.GamblerPvESimulationTests.set_tactics(
            self,
            self.character,
            [("all_in", 1)],
        )

        self.character.refresh_from_db()

        engine = self.make_engine()

        engine.player_mp = max(
            20, engine.player_mp
        )

        with patch(
            SKILL_RANDOM,
            return_value=0.10,
        ), patch.object(
            engine,
            "enemy_turn",
            return_value=None,
        ), connection.execute_wrapper(
            sim.reject_writes
        ):
            result = engine.run()

        self.assertTrue(engine.gambler_all_in_used)
        self.assertTrue(engine.gambler_all_in_fatal)
        self.assertEqual(result["player_hp"], 0)
        self.assertEqual(result["player_actions"], 1)
        self.assertEqual(result["completed_actions"], 1)
        self.assertEqual(result["result"], "defeat")
        self.assertEqual(result["damage"], 0)

    def test_all_in_ignores_soul_echo(self):
        engine = self.make_engine((
            "soul_echo",
            "abyss_eye",
            "limit_break",
        ))

        engine.finish_player_action("normal")
        engine.finish_player_action("normal")

        self.assertFalse(
            engine.protection.is_protected
        )

        with patch(SKILL_RANDOM, return_value=0.10):
            engine.skill_all_in()

        engine.finish_player_action("all_in")

        self.assertEqual(engine.player_hp, 0)
        self.assertTrue(engine.gambler_all_in_fatal)
        self.assertEqual(
            engine.protection.revive_remaining, 1
        )

    def test_all_in_ignores_life_cycle(self):
        engine = self.make_engine()

        with patch(SKILL_RANDOM, return_value=0.10):
            engine.skill_all_in()

        engine.finish_player_action("all_in")

        self.assertEqual(engine.player_hp, 0)
        self.assertTrue(engine.gambler_all_in_fatal)
        self.assertFalse(any(
            "生命の循環！" in log
            for log in engine.logs
        ))

    def test_all_in_jackpot_damage(self):
        engine = self.make_engine()
        reference = self.make_engine()

        expected = reference.gambler_damage(
            18.0,
            "オールイン",
        )

        before = engine.enemy_hp

        with patch(SKILL_RANDOM, return_value=0.99):
            damage = engine.skill_all_in()

        self.assertGreater(damage, 0)
        self.assertEqual(damage, expected)
        self.assertEqual(
            before - engine.enemy_hp, damage
        )
        self.assertTrue(engine.gambler_all_in_used)
        self.assertFalse(engine.gambler_all_in_fatal)

        self.assertTrue(any(
            "JACKPOT" in log
            for log in engine.logs
        ))

    def test_all_in_cannot_be_reused(self):
        engine = self.make_engine()

        with patch(SKILL_RANDOM, return_value=0.99):
            engine.skill_all_in()

        before = engine.enemy_hp

        with patch(SKILL_RANDOM, return_value=0.10):
            damage = engine.skill_all_in()

        self.assertEqual(damage, 0)
        self.assertEqual(engine.enemy_hp, before)
        self.assertFalse(engine.gambler_all_in_fatal)
        self.assertGreater(engine.player_hp, 0)

    # ========================================
    # 通常の自傷ダメージ
    # ========================================

    def test_roulette_self_damage_protected(self):
        engine = self.make_engine((
            "abyss_eye",
            "fortune",
            "limit_break",
        ))

        engine.player_hp = 1

        with patch(SKILL_RANDOM, return_value=0.10):
            engine.skill_russian_roulette()

        self.assertEqual(engine.player_hp, 0)

        engine.finish_player_action(
            "russian_roulette"
        )

        self.assertEqual(engine.player_hp, 1)
        self.assertFalse(engine.gambler_all_in_fatal)

    def test_coin_toss_self_damage_protected(self):
        engine = self.make_engine((
            "abyss_eye",
            "fortune",
            "limit_break",
        ))

        engine.player_hp = 1

        with patch(SKILL_RANDOM, return_value=0.90):
            engine.skill_coin_toss()

        self.assertEqual(engine.player_hp, 0)

        engine.finish_player_action("coin_toss")

        self.assertEqual(engine.player_hp, 1)
        self.assertFalse(engine.gambler_all_in_fatal)

    # ========================================
    # LUK防御・固定ダメージ
    # ========================================

    def test_luck_defense_stat(self):
        engine = self.make_engine()

        ratios = get_character_gambler_ratios(
            self.character
        )

        luck = engine.get_player_stat("luck")

        for stat in ("vitality", "intelligence"):
            with self.subTest(stat=stat):
                self.assertAlmostEqual(
                    engine.get_effective_defense_stat(
                        stat
                    ),
                    luck * ratios.defense,
                )

    def test_normal_damage_uses_gambler_defense(self):
        for magic in (False, True):
            with self.subTest(magic=magic):
                engine = self.make_engine()

                before = engine.player_hp

                with patch(
                    DEFENSE_ROLL,
                    return_value=0.0,
                ) as defense, patch.object(
                    engine,
                    "roll_percent",
                    return_value=False,
                ) as hit_roll:
                    engine.receive_boss_damage(
                        100000,
                        "防御抽選試験",
                        magic=magic,
                    )

                defense.assert_called_once()
                hit_roll.assert_not_called()

                self.assertEqual(
                    engine.player_hp, before
                )

    def test_fixed_damage_ignores_gambler_defense(self):
        engine = self.make_engine()

        before = engine.player_hp

        expected = (
            engine.player_max_hp * 30 // 100
        )

        with patch(
            DEFENSE_ROLL,
            return_value=0.0,
        ) as defense:
            engine.execute_raid_skill("life_devour")

        defense.assert_not_called()

        self.assertEqual(
            engine.player_hp,
            before - expected,
        )

    # ========================================
    # 部位攻撃
    # ========================================

    def test_gambler_part_damage(self):
        part = self.raid.parts.get(
            part__code="left_arm"
        )

        engine = self.make_engine(part=part)

        before = engine.enemy_hp

        damage = engine.gambler_damage(
            4.0,
            "部位攻撃試験",
        )

        self.assertGreater(damage, 0)
        self.assertEqual(
            before - engine.enemy_hp, damage
        )

        part.refresh_from_db()

        self.assertEqual(
            part.current_hp, before
        )

    def test_gambler_part_damage_cap(self):
        part = self.raid.parts.get(
            part__code="left_arm"
        )

        engine = self.make_engine(part=part)

        engine.enemy_hp = 1

        damage = engine.gambler_damage(
            18.0,
            "部位破壊試験",
        )

        self.assertEqual(damage, 1)
        self.assertEqual(engine.enemy_hp, 0)

        self.assertEqual(
            engine.gambler_damage(
                18.0,
                "破壊済み部位攻撃",
            ),
            0,
        )

    # ========================================
    # DB更新禁止
    # ========================================

    def test_gambler_battle_is_read_only(self):
        pve.GamblerPvESimulationTests.set_tactics(
            self,
            self.character,
            pve.GAMBLER_TACTICS,
        )

        self.character.refresh_from_db()

        before_character = (
            self.character.current_hp,
            self.character.current_mp,
            self.character.luck,
        )

        before_raid = self.raid.current_hp

        before_parts = list(
            self.raid.parts.order_by("pk")
            .values_list("pk", "current_hp")
        )

        with seeded_random(20261210):
            with connection.execute_wrapper(
                sim.reject_writes
            ):
                engine = self.make_engine()
                result = engine.run()

        self.character.refresh_from_db()
        self.raid.refresh_from_db()

        self.assertEqual(
            before_character,
            (
                self.character.current_hp,
                self.character.current_mp,
                self.character.luck,
            ),
        )

        self.assertEqual(
            self.raid.current_hp, before_raid
        )

        self.assertEqual(
            before_parts,
            list(
                self.raid.parts.order_by("pk")
                .values_list("pk", "current_hp")
            ),
        )

        self.assertLessEqual(
            result["player_actions"], 30
        )

        self.assertEqual(
            result["player_actions"],
            result["completed_actions"]
            + result["skipped_actions"],
        )

        self.assertEqual(
            before_raid - result["damage"],
            result["enemy_hp"],
        )
