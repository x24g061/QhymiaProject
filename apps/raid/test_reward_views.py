from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase, Client
from django.urls import reverse

from apps.accounts.models import Character
from apps.inventory.models import InventoryItem

from .models import RaidReward
from .services import summon_raid_boss
from .battle_services import challenge_raid_boss


class RaidRewardViewTests(TestCase):

    def setUp(self):

        User = get_user_model()

        self.user = User.objects.create_user(
            user_id="raid_view_test",
            email="raid-view@example.com",
            password="testpass123",
        )

        self.character = Character.objects.create(
            user=self.user,
            name="報酬画面試験勇者",
            race="human",
            job="wanderer",
        )

        self.other_user = User.objects.create_user(
            user_id="raid_view_other",
            email="raid-view-other@example.com",
            password="testpass123",
        )

        self.other_character = Character.objects.create(
            user=self.other_user,
            name="報酬画面第二勇者",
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

        self.client.force_login(self.user)

    def get_shard_quantity(self):

        entry = InventoryItem.objects.filter(
            character=self.character,
            item__name="アケロディアの欠片",
        ).first()

        return entry.quantity if entry else 0

    # 01: 報酬画面の表示

    def test_reward_page(self):

        response = self.client.get(
            reverse("raid:rewards")
        )

        self.assertEqual(response.status_code, 200)

        self.assertEqual(
            response.context["unclaimed_count"], 1
        )

        self.assertContains(
            response, "アケロディアの欠片"
        )

    # 02: 未ログイン時のアクセス禁止

    def test_anonymous_reward_page(self):

        self.client.logout()

        response = self.client.get(
            reverse("raid:rewards")
        )

        self.assertEqual(response.status_code, 302)

    # 03: 正常な報酬受取

    def test_claim_reward(self):

        response = self.client.post(
            reverse("raid:claim_reward"),
            {"reward_id": self.reward.pk},
        )

        self.assertRedirects(
            response,
            reverse("raid:rewards"),
        )

        self.reward.refresh_from_db()

        self.assertTrue(self.reward.is_claimed)

        self.assertEqual(
            self.get_shard_quantity(), 100
        )

    # 04: GETによる報酬受取禁止

    def test_claim_requires_post(self):

        response = self.client.get(
            reverse("raid:claim_reward")
        )

        self.assertEqual(response.status_code, 405)

        self.reward.refresh_from_db()

        self.assertFalse(self.reward.is_claimed)

    # 05: CSRFなしの受取禁止

    def test_claim_requires_csrf(self):

        client = Client(enforce_csrf_checks=True)

        client.force_login(self.user)

        response = client.post(
            reverse("raid:claim_reward"),
            {"reward_id": self.reward.pk},
        )

        self.assertEqual(response.status_code, 403)

        self.reward.refresh_from_db()

        self.assertFalse(self.reward.is_claimed)

    # 06: 他人の報酬が表示されない

    def test_other_player_cannot_view_reward(self):

        self.client.force_login(self.other_user)

        response = self.client.get(
            reverse("raid:rewards")
        )

        self.assertEqual(response.status_code, 200)

        self.assertEqual(
            response.context["unclaimed_count"], 0
        )

        self.assertEqual(
            len(response.context["reward_rows"]), 0
        )

    # 07: 他人の報酬取得禁止

    def test_other_player_cannot_claim_reward(self):

        self.client.force_login(self.other_user)

        response = self.client.post(
            reverse("raid:claim_reward"),
            {"reward_id": self.reward.pk},
        )

        self.assertEqual(response.status_code, 302)

        self.reward.refresh_from_db()

        self.assertFalse(self.reward.is_claimed)

        self.assertEqual(
            self.get_shard_quantity(), 0
        )

    # 08: 二重受取禁止

    def test_duplicate_post_does_not_duplicate_reward(self):

        for _ in range(2):

            self.client.post(
                reverse("raid:claim_reward"),
                {"reward_id": self.reward.pk},
            )

        self.assertEqual(
            self.get_shard_quantity(), 100
        )

    # 09: 受取後の未受取件数

    def test_unclaimed_count_after_claim(self):

        self.client.post(
            reverse("raid:claim_reward"),
            {"reward_id": self.reward.pk},
        )

        response = self.client.get(
            reverse("raid:rewards")
        )

        self.assertEqual(
            response.context["unclaimed_count"], 0
        )

        self.assertContains(response, "受取済み")

    # 10: 不正な報酬ID

    def test_invalid_reward_id(self):

        for value in (
            "",
            "abc",
            "-1",
            "0",
            str(2**63),
        ):

            with self.subTest(value=value):

                response = self.client.post(
                    reverse("raid:claim_reward"),
                    {"reward_id": value},
                )

                self.assertEqual(
                    response.status_code, 302
                )

        self.reward.refresh_from_db()

        self.assertFalse(self.reward.is_claimed)
