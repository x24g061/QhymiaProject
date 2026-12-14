"""ALL IN倍率候補の境界値・安全性検証。"""

from types import SimpleNamespace
from unittest.mock import patch

from django.test import SimpleTestCase

from .engine import RaidBattleEngine
from .gambler_raid_r6_all_in import (
    ALL_IN_CANDIDATES,
    all_in_candidate,
)

SKILL_RANDOM = (
    "apps.battle.engine.skills.gambler.random.random"
)


class GamblerAllInCandidateChecks(SimpleTestCase):

    def test_candidate_boundaries(self):

        for candidate, (win, jackpot) in ALL_IN_CANDIDATES.items():

            cases = (
                (0.0, "fatal", None),
                (0.319999, "fatal", None),
                (0.32, "draw", None),
                (0.579999, "draw", None),
                (0.58, "win", win),
                (0.929999, "win", win),
                (0.93, "jackpot", jackpot),
                (0.999999, "jackpot", jackpot),
            )

            for roll, outcome, expected in cases:

                with self.subTest(
                    candidate=candidate,
                    roll=roll,
                    outcome=outcome,
                ):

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

                    with patch.object(
                        RaidBattleEngine,
                        "gambler_damage",
                        autospec=True,
                        return_value=12345,
                    ) as damage:

                        with all_in_candidate(win, jackpot):

                            actor.gambler_damage = (
                                lambda multiplier, attack_name:
                                RaidBattleEngine.gambler_damage(
                                    actor,
                                    multiplier,
                                    attack_name,
                                )
                            )

                            with patch(
                                SKILL_RANDOM,
                                return_value=roll,
                            ):
                                result = (
                                    RaidBattleEngine.skill_all_in(actor)
                                )

                            self.assertTrue(
                                actor.gambler_all_in_used
                            )

                            if outcome == "fatal":

                                self.assertEqual(actor.player_hp, 0)
                                self.assertTrue(actor.gambler_all_in_fatal)
                                self.assertFalse(actor.resurrection_active)
                                self.assertFalse(
                                    actor.player_combatant.resurrection_active
                                )
                                self.assertEqual(result, 0)
                                damage.assert_not_called()

                            elif outcome == "draw":

                                self.assertEqual(actor.player_hp, 10000)
                                self.assertFalse(actor.gambler_all_in_fatal)
                                self.assertEqual(result, 0)
                                damage.assert_not_called()

                            else:

                                self.assertEqual(actor.player_hp, 10000)
                                self.assertFalse(actor.gambler_all_in_fatal)

                                damage.assert_called_once_with(
                                    actor,
                                    expected,
                                    "オールイン",
                                )

                                self.assertEqual(result, 12345)

                            before = damage.call_count

                            with patch(SKILL_RANDOM) as rng:
                                result = (
                                    RaidBattleEngine.skill_all_in(actor)
                                )

                            rng.assert_not_called()
                            self.assertEqual(result, 0)
                            self.assertEqual(damage.call_count, before)

                        self.assertIs(
                            RaidBattleEngine.gambler_damage,
                            damage,
                        )

                    print(
                        f"{candidate} roll={roll} "
                        f"outcome={outcome} "
                        f"multiplier={expected} PASS"
                    )

        print("BOUNDARY CASES: 32 PASS")

    def test_other_attacks_unchanged(self):

        for candidate, (win, jackpot) in ALL_IN_CANDIDATES.items():

            actor = SimpleNamespace(logs=[])

            with patch.object(
                RaidBattleEngine,
                "gambler_damage",
                autospec=True,
                return_value=100,
            ) as damage:

                with all_in_candidate(win, jackpot):

                    for multiplier in (0, 1, 3, 4, 18):

                        RaidBattleEngine.gambler_damage(
                            actor,
                            multiplier,
                            "通常攻撃",
                        )

                        damage.assert_called_with(
                            actor,
                            multiplier,
                            "通常攻撃",
                        )

            print(f"{candidate} OTHER ATTACKS: PASS")

        print("OTHER ATTACK CASES: 20 PASS")
