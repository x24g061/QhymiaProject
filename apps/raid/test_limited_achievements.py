from django.contrib.auth import get_user_model
from django.test import TestCase

from apps.accounts.models import Character

from apps.achievements.models import (
    Achievement,
    CharacterAchievement,
)

from apps.achievements.services import (
    unlock_achievements,
    equip_title,
    get_public_title_data,
)

from apps.inventory.models import Item


class RaidLimitedAchievementTests(TestCase):

    def setUp(self):

        self.user = get_user_model().objects.create_user(
            user_id="raid_limited_test",
            email="raid-limited@example.com",
            password="testpass123",
        )

        self.character = Character.objects.create(
            user=self.user,
            name="限定称号テスト勇者",
            race="human",
            job="wanderer",
        )

        self.achievement = Achievement.objects.get(
            code="raid_rank_1",
        )

    def test_raid_titles_registered(self):

        self.assertEqual(
            Achievement.objects.filter(
                code__startswith="raid_",
                is_limited=True,
            ).count(),
            7,
        )

    def test_raid_items_registered(self):

        items = Item.objects.filter(
            name__in=[
                "アケロディアの欠片",
                "アケロディアの破片",
                "深淵の宝箱",
                "アケロディアの心核",
            ]
        )

        self.assertEqual(items.count(), 4)

        for item in items:

            self.assertEqual(
                item.is_usable,
                item.name == "深淵の宝箱",
            )
            self.assertFalse(item.npc_purchasable)
            self.assertFalse(item.npc_sellable)
            self.assertFalse(item.market_sellable)

    def test_limited_title_not_automatically_unlocked(self):

        unlock_achievements(self.character)

        self.assertFalse(
            CharacterAchievement.objects.filter(
                character=self.character,
                achievement__is_limited=True,
            ).exists()
        )

    def test_unowned_limited_title_cannot_be_equipped(self):

        with self.assertRaises(ValueError):

            equip_title(
                self.character,
                self.achievement.pk,
            )

    def test_owned_limited_title_can_be_equipped(self):

        CharacterAchievement.objects.create(
            character=self.character,
            achievement=self.achievement,
        )

        title = equip_title(
            self.character,
            self.achievement.pk,
        )

        self.assertEqual(
            title.achievement,
            self.achievement,
        )

    def test_public_limited_title(self):

        CharacterAchievement.objects.create(
            character=self.character,
            achievement=self.achievement,
        )

        equip_title(
            self.character,
            self.achievement.pk,
        )

        data = get_public_title_data(
            self.character
        )

        self.assertEqual(
            data["title_name"],
            "深淵を屠る者",
        )

        self.assertEqual(
            data["title_rank"],
            "S",
        )

    def test_limited_achievements_not_required_for_completion(self):

        required = Achievement.objects.filter(
            is_active=True,
            is_secret=False,
            is_limited=False,
        )

        CharacterAchievement.objects.bulk_create([
            CharacterAchievement(
                character=self.character,
                achievement=achievement,
            )
            for achievement in required
        ])

        unlock_achievements(self.character)

        secrets = Achievement.objects.filter(
            is_active=True,
            is_secret=True,
            is_limited=False,
            condition_type="all_achievements",
        )

        self.assertTrue(secrets.exists())

        for secret in secrets:

            self.assertTrue(
                CharacterAchievement.objects.filter(
                    character=self.character,
                    achievement=secret,
                ).exists()
            )

        self.assertFalse(
            CharacterAchievement.objects.filter(
                character=self.character,
                achievement__is_limited=True,
            ).exists()
        )

    def test_limited_title_excluded_from_completion_rate(self):

        from django.urls import reverse

        self.client.force_login(self.user)

        before = self.client.get(
            reverse("achievements:list")
        )

        self.assertEqual(before.status_code, 200)

        before_total = before.context["total"]
        before_count = before.context["unlocked_count"]
        before_completion = before.context["completion"]

        CharacterAchievement.objects.create(
            character=self.character,
            achievement=self.achievement,
        )

        after = self.client.get(
            reverse("achievements:list")
        )

        self.assertEqual(after.status_code, 200)

        self.assertEqual(before_total, 100)

        self.assertEqual(
            after.context["total"],
            before_total,
        )

        self.assertEqual(
            after.context["unlocked_count"],
            before_count,
        )

        self.assertEqual(
            after.context["completion"],
            before_completion,
        )

        limited_rows = [
            row
            for row in after.context["achievement_rows"]
            if row["achievement"].is_limited
        ]

        self.assertEqual(len(limited_rows), 1)

        self.assertTrue(
            limited_rows[0]["unlocked"]
        )
