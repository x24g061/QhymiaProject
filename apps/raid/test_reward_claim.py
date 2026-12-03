from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase

from apps.accounts.models import Character

from apps.inventory.models import (
    Item,
    InventoryItem,
)

from apps.achievements.models import (
    Achievement,
    CharacterAchievement,
)

from apps.achievements.services import equip_title

from .models import RaidReward

from .services import (
    summon_raid_boss,
    RaidError,
)

from .battle_services import challenge_raid_boss

from .reward_services import claim_raid_reward


class RaidRewardClaimTests(TestCase):

    def setUp(self):

        User = get_user_model()

        self.user = User.objects.create_user(
            user_id="raid_claim_test",
            email="raid-claim@example.com",
            password="testpass123",
        )

        self.character = Character.objects.create(
            user=self.user,
            name="報酬受取試験勇者",
            race="human",
            job="wanderer",
        )

        self.raid = summon_raid_boss(
            user=self.user,
        )

        with patch(
            "apps.raid.battle_services.RaidBattleEngine"
        ) as engine:

            engine.return_value.run.return_value = {
                "damage": self.raid.max_hp,
                "result": "victory",
                "player_hp": 100,
                "logs": [],
                "timeline": [],
            }

            challenge_raid_boss(
                self.character,
                self.raid.pk,
                [
                    "war_god",
                    "abyss_eye",
                    "limit_break",
                ],
            )

        self.reward = RaidReward.objects.get(
            participant__character=self.character,
        )

    def get_quantity(self, name):

        entry = InventoryItem.objects.filter(
            character=self.character,
            item__name=name,
        ).first()

        return entry.quantity if entry else 0

    def claim(self):

        return claim_raid_reward(
            self.character,
            self.reward.pk,
        )

    # 01: 欠片の付与

    def test_shard_granted(self):

        self.claim()

        self.assertEqual(
            self.get_quantity(
                "アケロディアの欠片"
            ),
            500,
        )

    # 02: 宝箱の付与

    def test_treasure_granted(self):

        self.claim()

        self.assertEqual(
            self.get_quantity("深淵の宝箱"),
            3,
        )

    # 03: 心核の付与

    def test_core_granted(self):

        self.claim()

        self.assertEqual(
            self.get_quantity(
                "アケロディアの心核"
            ),
            1,
        )

    # 04: 部位破壊報酬の付与

    def test_fragment_granted(self):

        self.reward.fragment_count = 5

        self.reward.save(
            update_fields=["fragment_count"],
        )

        self.claim()

        self.assertEqual(
            self.get_quantity(
                "アケロディアの破片"
            ),
            5,
        )

    # 05: 既存アイテムへの加算

    def test_existing_inventory_incremented(self):

        item = Item.objects.get(
            name="アケロディアの欠片",
        )

        InventoryItem.objects.create(
            character=self.character,
            item=item,
            quantity=20,
        )

        self.claim()

        self.assertEqual(
            self.get_quantity(
                "アケロディアの欠片"
            ),
            520,
        )

    # 06: 称号付与

    def test_titles_granted(self):

        self.claim()

        for code in self.reward.title_codes:

            self.assertTrue(
                CharacterAchievement.objects.filter(
                    character=self.character,
                    achievement__code=code,
                ).exists()
            )

    # 07: 受取日時

    def test_claimed_at_recorded(self):

        self.claim()

        self.reward.refresh_from_db()

        self.assertIsNotNone(
            self.reward.claimed_at
        )

        self.assertTrue(
            self.reward.is_claimed
        )

    # 08: 二重受取禁止

    def test_double_claim_rejected(self):

        self.claim()

        with self.assertRaises(RaidError):
            self.claim()

        self.assertEqual(
            self.get_quantity(
                "アケロディアの欠片"
            ),
            500,
        )

    # 09: 他人の報酬取得禁止

    def test_other_player_cannot_claim(self):

        user = get_user_model().objects.create_user(
            user_id="raid_claim_other",
            email="raid-claim-other@example.com",
            password="testpass123",
        )

        other = Character.objects.create(
            user=user,
            name="報酬受取第二勇者",
            race="human",
            job="wanderer",
        )

        with self.assertRaises(RaidError):

            claim_raid_reward(
                other,
                self.reward.pk,
            )

        self.reward.refresh_from_db()

        self.assertIsNone(
            self.reward.claimed_at
        )

        self.assertEqual(
            self.get_quantity(
                "アケロディアの欠片"
            ),
            0,
        )

    # 10: 存在しない報酬

    def test_invalid_reward_id(self):

        with self.assertRaises(RaidError):

            claim_raid_reward(
                self.character,
                999999999,
            )

    # 11: 獲得済み称号の重複防止

    def test_existing_title_not_duplicated(self):

        achievement = Achievement.objects.get(
            code="raid_rank_1",
        )

        CharacterAchievement.objects.create(
            character=self.character,
            achievement=achievement,
        )

        result = self.claim()

        self.assertEqual(
            CharacterAchievement.objects.filter(
                character=self.character,
                achievement=achievement,
            ).count(),
            1,
        )

        self.assertNotIn(
            "raid_rank_1",
            [
                title["code"]
                for title in result["titles"]
            ],
        )

    # 12: 獲得した称号の装着

    def test_granted_title_can_be_equipped(self):

        self.claim()

        achievement = Achievement.objects.get(
            code="raid_rank_1",
        )

        title = equip_title(
            self.character,
            achievement.pk,
        )

        self.assertEqual(
            title.achievement,
            achievement,
        )

    # 13: エラー時のロールバック

    def test_claim_error_rolls_back_items(self):

        self.reward.title_codes = [
            "raid_rank_1",
            "invalid_raid_title",
        ]

        self.reward.save(
            update_fields=["title_codes"],
        )

        with self.assertRaises(RaidError):

            self.claim()

        self.reward.refresh_from_db()

        self.assertIsNone(
            self.reward.claimed_at
        )

        self.assertEqual(
            self.get_quantity(
                "アケロディアの欠片"
            ),
            0,
        )

        self.assertFalse(
            CharacterAchievement.objects.filter(
                character=self.character,
                achievement__is_limited=True,
            ).exists()
        )

    # 14: 再召喚後も過去の報酬を受取可能

    def test_old_reward_claimable_after_new_summon(self):

        summon_raid_boss(
            user=self.user,
        )

        self.claim()

        self.reward.refresh_from_db()

        self.assertTrue(
            self.reward.is_claimed
        )

    # 15: 個数0の報酬は付与しない

    def test_zero_quantity_not_granted(self):

        self.claim()

        self.assertFalse(
            InventoryItem.objects.filter(
                character=self.character,
                item__name="アケロディアの破片",
            ).exists()
        )
