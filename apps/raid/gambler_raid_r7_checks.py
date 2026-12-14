"""神々への賭博・個別検証。"""

from types import SimpleNamespace
from unittest.mock import Mock, patch

from django.test import SimpleTestCase

from .buffs import get_raid_buff_effects, RaidBuffError
from .engine import RaidBattleEngine
from .protection import RaidProtection

from .gambler_raid_r7_special import (
    SPECIAL_BUFF,
    CANDIDATES,
    LOSE_THRESHOLD,
    WIN_THRESHOLD,
    special_buff_candidate,
)


class GamblerRaidR7Checks(SimpleTestCase):

    def test_probability_boundaries(self):

        cases = (
            (0.0, "LOSE"),
            (LOSE_THRESHOLD - 1e-10, "LOSE"),
            (LOSE_THRESHOLD, "WIN"),
            (WIN_THRESHOLD - 1e-10, "WIN"),
            (WIN_THRESHOLD, "JACKPOT"),
            (0.9999999999, "JACKPOT"),
        )

        count = 0

        for name, (win, jackpot) in CANDIDATES.items():

            with special_buff_candidate(win, jackpot):

                for roll, expected in cases:

                    actor = SimpleNamespace(
                        buff_codes=(SPECIAL_BUFF,),
                        player_hp=10000,
                        resurrection_active=True,
                        gambler_all_in_used=False,
                        gambler_all_in_fatal=False,
                        player_combatant=SimpleNamespace(
                            resurrection_active=True,
                        ),
                        gambler_damage=Mock(
                            return_value=12345
                        ),
                        logs=[],
                    )

                    with patch(
                        "apps.raid.gambler_raid_r7_special.random.random",
                        return_value=roll,
                    ) as rng:

                        result = RaidBattleEngine.skill_all_in(actor)

                        self.assertTrue(
                            actor.gambler_all_in_used
                        )

                        if expected == "LOSE":

                            self.assertEqual(result, 0)
                            self.assertEqual(actor.player_hp, 0)
                            self.assertTrue(actor.gambler_all_in_fatal)
                            self.assertFalse(actor.resurrection_active)
                            self.assertFalse(
                                actor.player_combatant.resurrection_active
                            )
                            actor.gambler_damage.assert_not_called()

                        else:

                            self.assertEqual(result, 12345)
                            self.assertEqual(actor.player_hp, 10000)
                            self.assertFalse(actor.gambler_all_in_fatal)

                            actor.gambler_damage.assert_called_once_with(
                                win if expected == "WIN" else jackpot,
                                "オールイン",
                            )

                        self.assertEqual(
                            RaidBattleEngine.skill_all_in(actor),
                            0,
                        )

                        self.assertEqual(rng.call_count, 1)

                    count += 1

                    print(
                        f"{name} roll={roll:.10f} "
                        f"{expected}: PASS"
                    )

        self.assertEqual(count, 54)
        print("PROBABILITY CASES:", count)

    def test_special_buff_effects(self):

        original_skill = RaidBattleEngine.skill_all_in

        with special_buff_candidate(3, 100):

            effects = get_raid_buff_effects(
                [SPECIAL_BUFF]
            )

            for key, value in effects.items():

                expected = (
                    100 if key in (
                        "strength_percent",
                        "intelligence_percent",
                        "agility_percent",
                        "vitality_percent",
                        "max_hp_percent",
                        "critical_damage_percent",
                        "damage_percent",
                    ) else 0
                )

                self.assertEqual(value, expected, key)
                print(f"{key}: {value} PASS")

            protection = RaidProtection.from_buffs(
                [SPECIAL_BUFF]
            )

            self.assertEqual(protection.revive_remaining, 0)
            self.assertEqual(
                protection.heal_per_action_percent, 0
            )

            self.assertTrue(protection.is_protected)

            self.assertEqual(
                protection.resolve_lethal_damage(0, 100),
                (1, "divine_protection"),
            )

            protection.player_actions = 2

            self.assertEqual(
                protection.resolve_lethal_damage(0, 100),
                (0, None),
            )

            protection.player_actions = 30
            self.assertTrue(
                protection.action_limit_reached
            )

            with self.assertRaises(RaidBuffError):
                get_raid_buff_effects([
                    SPECIAL_BUFF,
                    "limit_break",
                    "soul_echo",
                ])

            normal = get_raid_buff_effects([
                "immortal_body",
                "limit_break",
                "soul_echo",
            ])

            self.assertEqual(normal["max_hp_percent"], 200)
            self.assertEqual(normal["damage_percent"], 120)
            self.assertEqual(normal["revive_count"], 1)

        self.assertIs(
            RaidBattleEngine.skill_all_in,
            original_skill,
        )

        with self.assertRaises(RaidBuffError):
            get_raid_buff_effects([SPECIAL_BUFF])

        print("SPECIAL BUFF EFFECTS: PASS")
        print("NORMAL BUFF COMPATIBILITY: PASS")
        print("MINIMUM ACTION PROTECTION: PASS")
        print("MAXIMUM ACTION LIMIT: PASS")
        print("PATCH RESTORATION: PASS")
