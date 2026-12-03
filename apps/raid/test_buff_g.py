from django.test import SimpleTestCase

from apps.raid.buffs import get_raid_buff_effects
from apps.raid.engine import RaidBattleEngine


class RaidBuffGTests(SimpleTestCase):

    def make_engine(self, buffs):

        engine = object.__new__(RaidBattleEngine)
        engine.buff_codes = tuple(buffs)
        engine.buff_effects = get_raid_buff_effects(buffs)

        # レイドでは敵に通常のスキル実行者が存在しない
        engine.get_target_skill_actor = lambda: None

        return engine

    def test_godspeed_hit_bonus(self):

        engine = self.make_engine([
            "godspeed", "war_god", "magic_god",
        ])

        self.assertEqual(
            engine.adjust_target_hit_rate(60),
            85,
        )

    def test_godspeed_hit_rate_cap(self):

        engine = self.make_engine([
            "godspeed", "war_god", "magic_god",
        ])

        self.assertEqual(
            engine.adjust_target_hit_rate(90),
            99,
        )

    def test_no_godspeed_bonus(self):

        engine = self.make_engine([
            "war_god", "magic_god", "immortal_body",
        ])

        self.assertEqual(
            engine.adjust_target_hit_rate(60),
            60,
        )

    def test_fortune_critical_multiplier(self):

        engine = self.make_engine([
            "fortune", "war_god", "magic_god",
        ])

        self.assertAlmostEqual(
            engine.calculate_critical_multiplier(1000),
            3.375,
        )

    def test_no_fortune_multiplier(self):

        engine = self.make_engine([
            "war_god", "magic_god", "immortal_body",
        ])

        self.assertAlmostEqual(
            engine.calculate_critical_multiplier(1000),
            2.25,
        )

    def test_fortune_critical_rate_cap(self):

        engine = self.make_engine([
            "fortune", "war_god", "magic_god",
        ])

        self.assertEqual(
            engine.calculate_critical_rate(10000, 0),
            100,
        )

    def test_final_attack_buff_values(self):

        effects = get_raid_buff_effects([
            "abyss_eye", "fortune", "limit_break",
        ])

        self.assertEqual(
            effects["defense_ignore_percent"], 100
        )

        self.assertEqual(
            effects["critical_rate_bonus"], 60
        )

        self.assertEqual(
            effects["critical_damage_percent"], 150
        )

        self.assertEqual(
            effects["damage_percent"], 150
        )

    def test_boss_hit_rate_is_not_boosted(self):

        engine = self.make_engine([
            "godspeed", "war_god", "magic_god",
        ])

        engine.boss_stats = {"dexterity": 1000}
        engine.get_player_stat = lambda name: 1000
        engine.hide_turns = 0
        engine.stealth_active = False

        self.assertAlmostEqual(
            engine.get_boss_hit_rate(),
            79.5,
        )
