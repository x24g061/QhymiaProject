from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from apps.accounts.models import Character
from apps.inventory.models import InventoryItem
from apps.achievements.models import CharacterAchievement

from .models import RaidBoss, RaidSession, RaidReward

from .services import summon_raid_boss, RaidError

from .battle_services import challenge_raid_boss

from .reward_services import (
    claim_raid_reward,
    finalize_raid_rewards,
)


class RaidSummonModeTests(TestCase):

    def setUp(self):

        self.user = get_user_model().objects.create_user(
            user_id="raid_mode_test",
            email="raid-mode@example.com",
            password="testpass123",
        )

        self.character = Character.objects.create(
            user=self.user,
            name="召喚モード試験勇者",
            race="human",
            job="wanderer",
        )

        self.client.force_login(self.user)

        self.buffs = [
            "war_god",
            "abyss_eye",
            "limit_break",
        ]

    def defeat(self, raid):

        with patch(
            "apps.raid.battle_services.RaidBattleEngine"
        ) as engine:

            engine.return_value.run.return_value = {
                "damage": raid.max_hp,
                "result": "victory",
                "player_hp": 100,
                "logs": [],
                "timeline": [],
            }

            challenge_raid_boss(
                self.character,
                raid.pk,
                self.buffs,
            )

        raid.refresh_from_db()

        return RaidReward.objects.get(
            participant__session=raid,
            participant__character=self.character,
        )

    def test_official_summon(self):

        raid = summon_raid_boss(
            self.user,
        )

        self.assertFalse(raid.is_test)

        self.assertEqual(
            raid.max_hp,
            10_000_000_000,
        )

        self.assertEqual(
            raid.current_hp,
            raid.max_hp,
        )

        self.assertEqual(
            raid.max_hp,
            RaidBoss.objects.get(
                code="acherodia",
            ).max_hp,
        )

    def test_custom_hp_test_summon(self):

        raid = summon_raid_boss(
            self.user,
            max_hp=100,
            is_test=True,
        )

        self.assertTrue(raid.is_test)
        self.assertEqual(raid.max_hp, 100)
        self.assertEqual(raid.parts.count(), 5)

    def test_invalid_mode_rejected(self):

        with self.assertRaises(RaidError):

            summon_raid_boss(
                self.user,
                is_test="false",
            )

    def test_official_rewards_preserved(self):

        raid = summon_raid_boss(
            self.user,
        )

        reward = self.defeat(raid)

        self.assertGreater(
            reward.shard_count, 0
        )

        self.assertEqual(
            reward.treasure_count, 3
        )

        self.assertEqual(
            reward.core_count, 1
        )

        self.assertTrue(
            reward.title_codes
        )

    def test_test_raid_no_reward_items(self):

        raid = summon_raid_boss(
            self.user,
            max_hp=100,
            is_test=True,
        )

        reward = self.defeat(raid)

        self.assertEqual(
            (
                reward.shard_count,
                reward.fragment_count,
                reward.treasure_count,
                reward.core_count,
            ),
            (0, 0, 0, 0),
        )

    def test_test_raid_no_titles(self):

        raid = summon_raid_boss(
            self.user,
            max_hp=100,
            is_test=True,
        )

        reward = self.defeat(raid)

        self.assertEqual(
            reward.title_codes,
            [],
        )

    def test_test_raid_ranking_preserved(self):

        raid = summon_raid_boss(
            self.user,
            max_hp=100,
            is_test=True,
        )

        reward = self.defeat(raid)

        self.assertEqual(reward.ranking, 1)

        self.assertEqual(
            reward.damage_at_defeat, 100
        )

        self.assertTrue(
            reward.is_last_attack
        )

        self.assertEqual(
            raid.status,
            RaidSession.Status.DEFEATED,
        )

    def test_test_reward_claim_rejected(self):

        raid = summon_raid_boss(
            self.user,
            max_hp=100,
            is_test=True,
        )

        reward = self.defeat(raid)

        with self.assertRaises(RaidError):

            claim_raid_reward(
                self.character,
                reward.pk,
            )

        reward.refresh_from_db()

        self.assertIsNone(
            reward.claimed_at
        )

        self.assertFalse(
            InventoryItem.objects.filter(
                character=self.character,
                item__name="アケロディアの欠片",
            ).exists()
        )

        self.assertFalse(
            CharacterAchievement.objects.filter(
                character=self.character,
                achievement__is_limited=True,
            ).exists()
        )

    def test_test_reward_not_listed(self):

        raid = summon_raid_boss(
            self.user,
            max_hp=100,
            is_test=True,
        )

        self.defeat(raid)

        response = self.client.get(
            reverse("raid:rewards")
        )

        self.assertEqual(
            response.status_code, 200
        )

        self.assertEqual(
            response.context["unclaimed_count"],
            0,
        )

        self.assertEqual(
            response.context["reward_rows"],
            [],
        )

    def test_test_history_displayed(self):

        raid = summon_raid_boss(
            self.user,
            max_hp=100,
            is_test=True,
        )

        self.defeat(raid)

        response = self.client.get(
            reverse(
                "raid:history_detail",
                args=[raid.pk],
            )
        )

        self.assertEqual(
            response.status_code, 200
        )

        self.assertEqual(
            response.context["participant_count"],
            1,
        )

        self.assertContains(
            response,
            "テストイベント",
        )

        self.assertNotContains(
            response,
            "未受取報酬を確認する",
        )

    def test_test_reward_finalize_idempotent(self):

        raid = summon_raid_boss(
            self.user,
            max_hp=100,
            is_test=True,
        )

        reward = self.defeat(raid)

        finalize_raid_rewards(raid.pk)

        self.assertEqual(
            RaidReward.objects.filter(
                participant__session=raid,
            ).count(),
            1,
        )

        reward.refresh_from_db()

        self.assertEqual(
            reward.title_codes, []
        )

    def test_official_ignores_posted_custom_hp(self):

        with patch(
            "config.views.is_admin_mode_active",
            return_value=True,
        ):

            response = self.client.post(
                reverse("raid:admin_action"),
                {
                    "action": "summon",
                    "summon_mode": "official",
                    "max_hp": "100",
                },
            )

        self.assertEqual(
            response.status_code, 302
        )

        raid = RaidSession.objects.get()

        self.assertFalse(raid.is_test)

        self.assertEqual(
            raid.max_hp,
            raid.boss.max_hp,
        )

    def test_admin_test_mode(self):

        with patch(
            "config.views.is_admin_mode_active",
            return_value=True,
        ):

            response = self.client.post(
                reverse("raid:admin_action"),
                {
                    "action": "summon",
                    "summon_mode": "test",
                    "max_hp": "100",
                },
            )

        self.assertEqual(
            response.status_code, 302
        )

        raid = RaidSession.objects.get()

        self.assertTrue(raid.is_test)
        self.assertEqual(raid.max_hp, 100)

    def test_missing_summon_mode_rejected(self):

        with patch(
            "config.views.is_admin_mode_active",
            return_value=True,
        ):

            self.client.post(
                reverse("raid:admin_action"),
                {
                    "action": "summon",
                    "max_hp": "100",
                },
            )

        self.assertFalse(
            RaidSession.objects.exists()
        )
