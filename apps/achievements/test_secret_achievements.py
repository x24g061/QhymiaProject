from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from apps.accounts.models import Character

from .models import Achievement, CharacterAchievement
from .services import (
    unlock_achievements,
    equip_title,
    get_public_title,
)


class SecretAchievementTests(TestCase):

    @classmethod
    def setUpTestData(cls):

        cls.user = get_user_model().objects.create_user(
            user_id="secret_test",
            email="secret@example.com",
            password="testpass123",
        )

        cls.character = Character.objects.create(
            user=cls.user,
            name="完全隠し実績テスト",
        )

        cls.secret = Achievement.objects.get(
            code="secret_all_achievements",
        )

    def grant_all_except(self, excluded_code=None):

        achievements = Achievement.objects.filter(is_limited=False,
            is_active=True,
            is_secret=False,
        )

        if excluded_code:
            achievements = achievements.exclude(
                code=excluded_code,
            )

        CharacterAchievement.objects.bulk_create(
            [
                CharacterAchievement(
                    character=self.character,
                    achievement=achievement,
                )
                for achievement in achievements
            ],
            ignore_conflicts=True,
        )

    def has_secret(self):

        return CharacterAchievement.objects.filter(
            character=self.character,
            achievement=self.secret,
        ).exists()

    # 01: 実績マスターの構成
    def test_master_counts(self):

        active = Achievement.objects.filter(
            is_active=True,
            is_limited=False,
        )

        self.assertEqual(active.count(), 101)

        self.assertEqual(
            active.filter(
                is_hidden=False,
                is_secret=False,
            ).count(),
            95,
        )

        self.assertEqual(
            active.filter(
                is_hidden=True,
                is_secret=False,
            ).count(),
            5,
        )

        self.assertEqual(
            active.filter(is_secret=True).count(),
            1,
        )

    # 02: 99種類では獲得できない
    def test_cannot_unlock_at_99(self):

        self.grant_all_except("level_100")

        unlock_achievements(self.character)

        self.assertFalse(self.has_secret())

    # 03: 隠し実績も獲得条件に含む
    def test_hidden_achievement_required(self):

        self.grant_all_except(
            "hidden_fishing_7777"
        )

        unlock_achievements(self.character)

        self.assertFalse(self.has_secret())

    # 04: 全100種類で獲得
    def test_unlock_after_all_achievements(self):

        self.grant_all_except()

        result = unlock_achievements(
            self.character
        )

        self.assertTrue(self.has_secret())
        self.assertIn(self.secret, result)

    # 05: 最後の実績と同時に獲得
    def test_unlock_with_final_achievement(self):

        self.grant_all_except("level_100")

        self.character.level = 100
        self.character.save(
            update_fields=["level"]
        )

        result = unlock_achievements(
            self.character
        )

        codes = {a.code for a in result}

        self.assertIn("level_100", codes)

        self.assertIn(
            "secret_all_achievements",
            codes,
        )

    # 06: 二重獲得防止
    def test_no_duplicate_secret(self):

        self.grant_all_except()

        unlock_achievements(self.character)

        result = unlock_achievements(
            self.character
        )

        self.assertNotIn(self.secret, result)

        self.assertEqual(
            CharacterAchievement.objects.filter(
                character=self.character,
                achievement=self.secret,
            ).count(),
            1,
        )

    # 07: 獲得後も集計対象は100種類
    def test_secret_excluded_from_count(self):

        self.grant_all_except()

        unlock_achievements(self.character)

        records = CharacterAchievement.objects.filter(
            character=self.character,
        )

        self.assertEqual(records.count(), 101)

        self.assertEqual(
            records.filter(
                achievement__is_secret=False,
            ).count(),
            100,
        )

    # 08: 未獲得時は画面に表示しない
    def test_secret_hidden_before_unlock(self):

        self.client.force_login(self.user)

        response = self.client.get(
            reverse("achievements:list")
        )

        self.assertEqual(response.status_code, 200)

        self.assertNotContains(
            response,
            self.secret.title_name,
        )

        self.assertEqual(
            response.context["total"],
            100,
        )

    # 09: 獲得後は表示するが達成率に含めない
    def test_secret_visible_after_unlock(self):

        self.grant_all_except()

        self.client.force_login(self.user)

        response = self.client.get(
            reverse("achievements:list")
        )

        self.assertContains(
            response,
            self.secret.title_name,
        )

        self.assertEqual(
            response.context["total"],
            100,
        )

        self.assertEqual(
            response.context["unlocked_count"],
            100,
        )

        self.assertEqual(
            response.context["completion"],
            100.0,
        )

    # 10: 完全隠し称号の装着
    def test_equip_secret_title(self):

        self.grant_all_except()

        unlock_achievements(self.character)

        equip_title(
            self.character,
            self.secret.pk,
        )

        public_title = get_public_title(self.character)

        self.assertIsNotNone(public_title)

        self.assertEqual(
            public_title.achievement_id,
            self.secret.pk,
        )

    # 11: 新規実績追加後も獲得済み称号を保持
    def test_secret_retained_after_expansion(self):

        self.grant_all_except()

        unlock_achievements(self.character)

        Achievement.objects.create(
            code="future_achievement_test",
            name="未来の実績",
            title_name="未来の実績",
            description="追加実績テスト",
            category="growth",
            rank="S",
            condition_type="reincarnation",
            target_value=999999,
        )

        unlock_achievements(self.character)

        self.assertTrue(self.has_secret())
