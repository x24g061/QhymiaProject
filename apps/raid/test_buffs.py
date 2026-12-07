from django.test import SimpleTestCase

from .buffs import (
    RAID_BUFFS,
    RaidBuffError,
    validate_raid_buffs,
    get_raid_buff_effects,
    apply_raid_stat_buffs,
    get_raid_buff_choices,
    MIN_GUARANTEED_ACTIONS,
    MAX_PLAYER_ACTIONS,
)


class RaidBuffTests(SimpleTestCase):

    def test_nine_buffs(self):
        self.assertEqual(len(RAID_BUFFS), 9)

    def test_valid_selection(self):
        selected = [
            "war_god",
            "abyss_eye",
            "limit_break",
        ]
        self.assertEqual(
            validate_raid_buffs(selected),
            tuple(selected),
        )

    def test_too_few_buffs(self):
        with self.assertRaises(RaidBuffError):
            validate_raid_buffs(["war_god"])

    def test_too_many_buffs(self):
        with self.assertRaises(RaidBuffError):
            validate_raid_buffs([
                "war_god",
                "magic_god",
                "godspeed",
                "fortune",
            ])

    def test_duplicate_buffs(self):
        with self.assertRaises(RaidBuffError):
            validate_raid_buffs([
                "war_god",
                "war_god",
                "limit_break",
            ])

    def test_unknown_buff(self):
        with self.assertRaises(RaidBuffError):
            validate_raid_buffs([
                "war_god",
                "invalid_buff",
                "limit_break",
            ])

    def test_invalid_type(self):
        with self.assertRaises(RaidBuffError):
            validate_raid_buffs("war_god")

    def test_invalid_item_type(self):
        with self.assertRaises(RaidBuffError):
            validate_raid_buffs([
                "war_god",
                {},
                "limit_break",
            ])

    def test_attack_build(self):

        effects = get_raid_buff_effects([
            "war_god",
            "abyss_eye",
            "limit_break",
        ])

        self.assertEqual(
            effects["strength_percent"], 200
        )

        self.assertEqual(
            effects["defense_ignore_percent"], 25
        )

        self.assertEqual(
            effects["damage_percent"], 120
        )

        self.assertEqual(
            effects["intelligence_percent"], 100
        )

    def test_magic_speed_build(self):

        effects = get_raid_buff_effects([
            "magic_god",
            "godspeed",
            "fortune",
        ])

        self.assertEqual(
            effects["intelligence_percent"], 200
        )

        self.assertEqual(
            effects["agility_percent"], 150
        )

        self.assertEqual(
            effects["critical_rate_bonus"], 30
        )

    def test_accuracy_and_critical_damage(self):

        effects = get_raid_buff_effects([
            "godspeed",
            "fortune",
            "soul_echo",
        ])

        self.assertEqual(effects["hit_rate_bonus"], 15)
        self.assertEqual(effects["critical_damage_percent"], 120)

    def test_survival_build(self):

        effects = get_raid_buff_effects([
            "immortal_body",
            "life_cycle",
            "soul_echo",
        ])

        self.assertEqual(
            effects["max_hp_percent"], 200
        )

        self.assertEqual(
            effects["vitality_percent"], 200
        )

        self.assertEqual(
            effects["heal_per_action_percent"], 5
        )

        self.assertEqual(
            effects["revive_count"], 1
        )

    def test_stat_buffs(self):

        stats = {
            "strength": 1000,
            "intelligence": 500,
            "agility": 300,
            "vitality": 200,
            "max_hp": 10000,
        }

        result = apply_raid_stat_buffs(
            stats,
            [
                "war_god",
                "godspeed",
                "immortal_body",
            ],
        )

        self.assertEqual(result["strength"], 2000)
        self.assertEqual(result["intelligence"], 500)
        self.assertEqual(result["agility"], 450)
        self.assertEqual(result["vitality"], 400)
        self.assertEqual(result["max_hp"], 20000)

    def test_original_stats_unchanged(self):

        stats = {
            "strength": 1000,
            "max_hp": 10000,
        }

        original = stats.copy()

        result = apply_raid_stat_buffs(
            stats,
            [
                "war_god",
                "immortal_body",
                "limit_break",
            ],
        )

        self.assertEqual(stats, original)
        self.assertIsNot(stats, result)

    def test_action_limits(self):

        self.assertEqual(
            MIN_GUARANTEED_ACTIONS, 2
        )

        self.assertEqual(
            MAX_PLAYER_ACTIONS, 30
        )

    def test_buff_choices(self):

        choices = get_raid_buff_choices()

        self.assertEqual(len(choices), 9)

        self.assertEqual(
            len({buff.code for buff in choices}),
            9,
        )
