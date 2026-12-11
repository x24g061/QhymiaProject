from datetime import timedelta
from unittest.mock import patch

from django.test import TestCase
from django.contrib.auth import get_user_model
from django.utils import timezone

from apps.accounts.models import Character

from .models import (
    RaidSession,
    RaidParticipant,
    RaidBattleHistory,
    RaidPartContribution,
)

from .services import (
    summon_raid_boss,
    cancel_raid_boss,
    RaidError,
)

from .battle_services import (
    challenge_raid_boss,
    get_raid_cooldown_remaining,
)


class RaidBattleServiceTests(TestCase):

    def setUp(self):

        User = get_user_model()

        self.user = User.objects.create_user(
            user_id="raid_service_test",
            email="raid-service@example.com",
            password="testpass123",
        )

        self.character = Character.objects.create(
            user=self.user,
            name="レイドサービス試験勇者",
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

    def attack(
        self,
        damage,
        target="body",
        character=None,
    ):

        with patch(
            "apps.raid.battle_services.RaidBattleEngine"
        ) as engine:

            engine.return_value.run.return_value = {
                "damage": damage,
                "result": "defeat",
                "player_hp": 0,
                "logs": [],
                "timeline": [],
            }

            return challenge_raid_boss(
                character or self.character,
                self.raid.pk,
                self.buffs,
                target_code=target,
            )

    def clear_cooldown(self):

        RaidParticipant.objects.filter(
            session=self.raid,
        ).update(
            last_attempt_at=(
                timezone.now()
                - timedelta(seconds=41)
            )
        )

    def test_divine_gamble_rechecks_stored_job(self):
        self.character.job = "gambler"
        with self.assertRaises(RaidError):
            challenge_raid_boss(self.character, self.raid.pk, ["divine_gamble"])
        self.assertFalse(RaidParticipant.objects.filter(session=self.raid).exists())

    def test_body_damage(self):

        result = self.attack(100000)

        self.raid.refresh_from_db()

        self.assertEqual(
            self.raid.current_hp,
            999900000,
        )

        self.assertEqual(
            result["damage"], 100000
        )

    def test_part_damage(self):

        result = self.attack(
            100000,
            "left_arm",
        )

        self.raid.refresh_from_db()

        part = self.raid.parts.get(
            part__code="left_arm",
        )

        self.assertEqual(
            part.current_hp,
            49900000,
        )

        self.assertEqual(
            self.raid.current_hp,
            999900000,
        )

        self.assertEqual(
            result["total_damage"],
            100000,
        )

    def test_part_contribution(self):

        self.attack(100000, "left_arm")

        contribution = (
            RaidPartContribution.objects.get()
        )

        self.assertEqual(
            contribution.total_damage,
            100000,
        )

        self.assertEqual(
            contribution.attack_count, 1
        )

    def test_part_break(self):

        result = self.attack(
            50000000,
            "left_arm",
        )

        part = self.raid.parts.get(
            part__code="left_arm",
        )

        self.assertEqual(part.current_hp, 0)
        self.assertIsNotNone(part.broken_at)
        self.assertTrue(result["part_broken"])

        self.assertEqual(
            result["result"],
            "part_broken",
        )

    def test_part_overkill_capped(self):

        result = self.attack(
            999999999,
            "left_arm",
        )

        self.assertEqual(
            result["damage"], 50000000
        )

        self.raid.refresh_from_db()

        self.assertEqual(
            self.raid.current_hp,
            950000000,
        )

    def test_broken_part_rejected(self):

        self.attack(50000000, "left_arm")
        self.clear_cooldown()

        with self.assertRaises(RaidError):

            self.attack(100, "left_arm")

    def test_locked_core_rejected(self):

        with self.assertRaises(RaidError):

            self.attack(100, "origin_core")

    def test_invalid_target(self):

        with self.assertRaises(RaidError):

            self.attack(100, "unknown_part")

    def test_defeat_damage_saved(self):

        result = self.attack(500000)

        self.assertEqual(
            result["result"], "defeat"
        )

        self.assertEqual(
            result["total_damage"], 500000
        )

    def test_battle_history(self):

        self.attack(123456)

        history = RaidBattleHistory.objects.get()

        self.assertEqual(
            history.damage, 123456
        )

        self.assertEqual(
            history.boss_hp_before,
            1000000000,
        )

        self.assertEqual(
            history.boss_hp_after,
            999876544,
        )

    def test_cooldown(self):

        self.attack(100)

        with self.assertRaises(RaidError):

            self.attack(100)

        self.assertEqual(
            RaidBattleHistory.objects.count(),
            1,
        )

    def test_cooldown_expires(self):

        self.attack(100)
        self.clear_cooldown()

        result = self.attack(200)

        self.assertEqual(
            result["total_damage"], 300
        )

        self.assertEqual(
            result["attempt_count"], 2
        )

    def test_zero_damage_counts_attempt(self):

        result = self.attack(0)

        self.assertEqual(
            result["total_damage"], 0
        )

        self.assertEqual(
            result["attempt_count"], 1
        )

    def test_boss_defeated(self):

        result = self.attack(1000000000)

        self.raid.refresh_from_db()

        self.assertEqual(
            self.raid.current_hp, 0
        )

        self.assertEqual(
            self.raid.status,
            RaidSession.Status.DEFEATED,
        )

        self.assertIsNotNone(
            self.raid.ended_at
        )

        self.assertTrue(
            result["boss_defeated"]
        )

        self.assertEqual(
            result["result"], "victory"
        )

    def test_body_overkill_capped(self):

        result = self.attack(10**15)

        self.assertEqual(
            result["damage"],
            1000000000,
        )

    def test_defeated_boss_rejected(self):

        self.attack(1000000000)

        with self.assertRaises(RaidError):

            self.attack(100)

    def test_cancelled_boss_rejected(self):

        cancel_raid_boss(self.raid.pk)

        with self.assertRaises(RaidError):

            self.attack(100)

    def test_invalid_buffs_rejected(self):

        with self.assertRaises(RaidError):

            challenge_raid_boss(
                self.character,
                self.raid.pk,
                ["war_god"],
            )

        self.assertFalse(
            RaidParticipant.objects.exists()
        )

    def test_multiple_players_share_hp(self):

        User = get_user_model()

        second_user = User.objects.create_user(
            user_id="raid_service_second",
            email="raid-second@example.com",
            password="testpass123",
        )

        second = Character.objects.create(
            user=second_user,
            name="レイド第二勇者",
            race="human",
            job="wanderer",
        )

        self.attack(100000)

        self.attack(
            200000,
            character=second,
        )

        self.raid.refresh_from_db()

        self.assertEqual(
            self.raid.current_hp,
            999700000,
        )

        self.assertEqual(
            RaidParticipant.objects.count(),
            2,
        )

    def test_engine_error_rolls_back(self):

        with patch(
            "apps.raid.battle_services.RaidBattleEngine"
        ) as engine:

            engine.return_value.run.side_effect = (
                RuntimeError("テスト用エラー")
            )

            with self.assertRaises(RuntimeError):

                challenge_raid_boss(
                    self.character,
                    self.raid.pk,
                    self.buffs,
                )

        self.raid.refresh_from_db()

        self.assertEqual(
            self.raid.current_hp,
            1000000000,
        )

        self.assertFalse(
            RaidParticipant.objects.exists()
        )

        self.assertFalse(
            RaidBattleHistory.objects.exists()
        )

    def test_character_resources_unchanged(self):

        before = (
            self.character.current_hp,
            self.character.current_mp,
            self.character.current_stamina,
            self.character.exp,
        )

        self.attack(10000)

        self.character.refresh_from_db()

        after = (
            self.character.current_hp,
            self.character.current_mp,
            self.character.current_stamina,
            self.character.exp,
        )

        self.assertEqual(before, after)
