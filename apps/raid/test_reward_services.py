from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase

from apps.accounts.models import Character
from apps.inventory.models import InventoryItem

from .models import (
    RaidSession,
    RaidParticipant,
    RaidReward,
    RaidPartContribution,
    RaidBattleHistory,
)

from .services import (
    summon_raid_boss,
    cancel_raid_boss,
    RaidError,
)

from .battle_services import challenge_raid_boss

from .reward_services import finalize_raid_rewards


class RaidRewardServiceTests(TestCase):

    def setUp(self):

        self.user = get_user_model().objects.create_user(
            user_id="raid_reward_user",
            email="raid-reward@example.com",
            password="testpass123",
        )

        self.character = Character.objects.create(
            user=self.user,
            name="レイド報酬試験勇者",
            race="human",
            job="wanderer",
        )

        from .models import RaidBoss

        # 戦闘・報酬処理の固定テスト条件
        RaidBoss.objects.filter(
            code="acherodia",
        ).update(max_hp=1_000_000_000)

        self.raid = summon_raid_boss(
            user=self.user,
        )

        self.buffs = [
            "war_god",
            "abyss_eye",
            "limit_break",
        ]

    def attack(self, damage):

        with patch(
            "apps.raid.battle_services.RaidBattleEngine"
        ) as engine:

            engine.return_value.run.return_value = {
                "damage": damage,
                "result": "victory",
                "player_hp": 100,
                "logs": [],
                "timeline": [],
            }

            return challenge_raid_boss(
                self.character,
                self.raid.pk,
                self.buffs,
            )

    def test_active_raid_cannot_finalize(self):

        with self.assertRaises(RaidError):

            finalize_raid_rewards(self.raid.pk)

        self.assertFalse(
            RaidReward.objects.exists()
        )

    def test_cancelled_raid_cannot_finalize(self):

        cancel_raid_boss(self.raid.pk)

        with self.assertRaises(RaidError):

            finalize_raid_rewards(self.raid.pk)

        self.assertFalse(
            RaidReward.objects.exists()
        )

    def test_rewards_not_created_before_defeat(self):

        self.attack(100000)

        self.assertFalse(
            RaidReward.objects.exists()
        )

    def test_rewards_created_on_defeat(self):

        result = self.attack(1000000000)

        self.assertTrue(
            result["rewards_finalized"]
        )

        reward = RaidReward.objects.get()

        self.assertEqual(reward.ranking, 1)
        self.assertEqual(reward.shard_count, 200)
        self.assertEqual(reward.treasure_count, 3)
        self.assertEqual(reward.core_count, 1)

        self.assertTrue(
            reward.is_last_attack
        )

        self.assertIsNone(
            reward.claimed_at
        )

    def test_reward_titles(self):

        self.attack(1000000000)

        reward = RaidReward.objects.get()

        self.assertIn(
            "raid_rank_1",
            reward.title_codes,
        )

        self.assertIn(
            "raid_last_attack",
            reward.title_codes,
        )

        self.assertIn(
            "raid_participant",
            reward.title_codes,
        )

        self.assertIn(
            "raid_beta_participant",
            reward.title_codes,
        )

    def test_non_beta_raid(self):

        self.raid.is_beta = False

        self.raid.save(
            update_fields=["is_beta"]
        )

        self.attack(1000000000)

        reward = RaidReward.objects.get()

        self.assertNotIn(
            "raid_beta_participant",
            reward.title_codes,
        )

    def test_finalize_twice(self):

        self.attack(1000000000)

        first = RaidReward.objects.get()

        finalize_raid_rewards(self.raid.pk)

        self.assertEqual(
            RaidReward.objects.count(), 1
        )

        self.assertEqual(
            RaidReward.objects.get().pk,
            first.pk,
        )

    def test_no_inventory_grant_before_claim(self):

        before = list(
            InventoryItem.objects.filter(
                character=self.character
            ).values_list(
                "item_id", "quantity"
            ).order_by("item_id")
        )

        self.attack(1000000000)

        after = list(
            InventoryItem.objects.filter(
                character=self.character
            ).values_list(
                "item_id", "quantity"
            ).order_by("item_id")
        )

        self.assertEqual(before, after)

    def test_ranking_and_last_attack_independent(self):

        user = get_user_model().objects.create_user(
            user_id="raid_reward_second",
            email="raid-reward-second@example.com",
            password="testpass123",
        )

        second = Character.objects.create(
            user=user,
            name="レイド報酬第二勇者",
            race="human",
            job="wanderer",
        )

        first_participant = (
            RaidParticipant.objects.create(
                session=self.raid,
                character=second,
                total_damage=900000000,
                attempt_count=1,
            )
        )

        self.raid.current_hp = 100000000

        self.raid.save(
            update_fields=["current_hp"]
        )

        self.attack(100000000)

        first_reward = RaidReward.objects.get(
            participant=first_participant,
        )

        second_reward = RaidReward.objects.get(
            participant__character=self.character,
        )

        self.assertEqual(first_reward.ranking, 1)
        self.assertEqual(first_reward.treasure_count, 3)
        self.assertEqual(first_reward.core_count, 0)

        self.assertEqual(second_reward.ranking, 2)
        self.assertEqual(second_reward.treasure_count, 2)
        self.assertEqual(second_reward.core_count, 1)

    def test_full_part_contribution_reward(self):

        participant = RaidParticipant.objects.create(
            session=self.raid,
            character=self.character,
            total_damage=500000000,
            attempt_count=5,
        )

        for part in self.raid.parts.all():

            part.current_hp = 0

            part.save(
                update_fields=["current_hp"]
            )

            RaidPartContribution.objects.create(
                participant=participant,
                session_part=part,
                total_damage=part.max_hp,
                attack_count=1,
            )

        self.raid.current_hp = 500000000

        self.raid.save(
            update_fields=["current_hp"]
        )

        self.attack(500000000)

        reward = RaidReward.objects.get()

        self.assertEqual(
            reward.fragment_count, 5
        )

        self.assertTrue(
            reward.is_full_part_contributor
        )

        self.assertIn(
            "raid_full_part_contributor",
            reward.title_codes,
        )

    def test_unbroken_part_has_no_fragment_reward(self):

        participant = RaidParticipant.objects.create(
            session=self.raid,
            character=self.character,
            total_damage=100,
            attempt_count=1,
        )

        part = self.raid.parts.first()

        RaidPartContribution.objects.create(
            participant=participant,
            session_part=part,
            total_damage=100,
            attack_count=1,
        )

        part.current_hp -= 100
        part.save(update_fields=["current_hp"])

        self.raid.current_hp -= 100
        self.raid.save(update_fields=["current_hp"])

        self.attack(1000000000)

        reward = RaidReward.objects.get()

        self.assertEqual(
            reward.fragment_count, 0
        )

    def test_reward_error_rolls_back_battle(self):

        with patch(
            "apps.raid.reward_services.finalize_raid_rewards",
            side_effect=RuntimeError("報酬確定エラー"),
        ):

            with self.assertRaises(RuntimeError):

                self.attack(1000000000)

        self.raid.refresh_from_db()

        self.assertEqual(
            self.raid.current_hp,
            1000000000,
        )

        self.assertEqual(
            self.raid.status,
            RaidSession.Status.ACTIVE,
        )

        self.assertFalse(
            RaidReward.objects.exists()
        )

        self.assertFalse(
            RaidBattleHistory.objects.exists()
        )

        self.assertFalse(
            RaidParticipant.objects.exists()
        )
