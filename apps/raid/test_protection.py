from django.test import SimpleTestCase

from .protection import RaidProtection


class RaidProtectionTests(SimpleTestCase):

    def setUp(self):

        self.protection = RaidProtection.from_buffs([
            "immortal_body",
            "life_cycle",
            "soul_echo",
        ])

    def test_initial_protection(self):

        self.assertTrue(
            self.protection.is_protected
        )

    def test_lethal_damage_before_first_action(self):

        result = self.protection.resolve_lethal_damage(
            0, 10000
        )

        self.assertEqual(
            result, (1, "divine_protection")
        )

    def test_protection_after_first_action(self):

        self.protection.finish_action(
            1, 10000
        )

        self.assertTrue(
            self.protection.is_protected
        )

    def test_protection_ends_after_second_action(self):

        for _ in range(2):
            self.protection.finish_action(
                1, 10000
            )

        self.assertFalse(
            self.protection.is_protected
        )

    def test_protection_does_not_consume_revive(self):

        for _ in range(10):
            self.protection.resolve_lethal_damage(
                0, 10000
            )

        self.assertEqual(
            self.protection.revive_remaining, 1
        )

    def test_revive_after_protection(self):

        self.protection.player_actions = 2

        result = self.protection.resolve_lethal_damage(
            0, 10000
        )

        self.assertEqual(
            result, (10000, "soul_echo")
        )

        self.assertEqual(
            self.protection.revive_remaining, 0
        )

    def test_revive_only_once(self):

        self.protection.player_actions = 2

        self.protection.resolve_lethal_damage(
            0, 10000
        )

        result = self.protection.resolve_lethal_damage(
            0, 10000
        )

        self.assertEqual(result, (0, None))

    def test_no_revive_buff(self):

        protection = RaidProtection.from_buffs([
            "war_god",
            "abyss_eye",
            "limit_break",
        ])

        protection.player_actions = 2

        self.assertEqual(
            protection.resolve_lethal_damage(
                0, 10000
            ),
            (0, None),
        )

    def test_life_cycle_heal(self):

        hp, healed = self.protection.finish_action(
            1000, 10000
        )

        self.assertEqual(hp, 3000)
        self.assertEqual(healed, 2000)

    def test_heal_not_above_max_hp(self):

        hp, healed = self.protection.finish_action(
            9500, 10000
        )

        self.assertEqual(hp, 10000)
        self.assertEqual(healed, 500)

    def test_dead_player_cannot_heal(self):

        hp, healed = self.protection.finish_action(
            0, 10000
        )

        self.assertEqual(hp, 0)
        self.assertEqual(healed, 0)

    def test_action_limit(self):

        for _ in range(30):

            self.protection.finish_action(
                10000, 10000
            )

        self.assertTrue(
            self.protection.action_limit_reached
        )

    def test_action_limit_cannot_be_exceeded(self):

        self.protection.player_actions = 30

        with self.assertRaises(ValueError):

            self.protection.finish_action(
                10000, 10000
            )


    def test_skip_does_not_end_protection(self):

        self.protection.finish_action(
            1, 10000, acted=False
        )

        self.assertTrue(self.protection.is_protected)
        self.assertEqual(self.protection.player_actions, 1)
        self.assertEqual(self.protection.completed_actions, 0)

    def test_skip_does_not_heal(self):

        hp, healed = self.protection.finish_action(
            1000, 10000, acted=False
        )

        self.assertEqual(hp, 1000)
        self.assertEqual(healed, 0)

    def test_protection_counts_completed_actions(self):

        self.protection.finish_action(1, 10000)

        self.protection.finish_action(
            1, 10000, acted=False
        )

        self.assertTrue(self.protection.is_protected)

        self.protection.finish_action(1, 10000)

        self.assertFalse(self.protection.is_protected)
        self.assertEqual(self.protection.player_actions, 3)
        self.assertEqual(self.protection.completed_actions, 2)

    def test_skips_count_toward_action_limit(self):

        for _ in range(30):
            self.protection.finish_action(
                1, 10000, acted=False
            )

        self.assertTrue(
            self.protection.action_limit_reached
        )

        self.assertEqual(
            self.protection.completed_actions, 0
        )
