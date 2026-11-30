from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.db import transaction
from django.test import TestCase

from apps.accounts.models import Character

from .models import Achievement, CharacterAchievement
from .services import unlock_achievements
from .notifications import (
    unlock_with_pending_notification,
    achievement_group_name,
)


class AchievementNotificationTests(TestCase):

    @classmethod
    def setUpTestData(cls):

        cls.user = get_user_model().objects.create_user(
            user_id="notification_test",
            email="notification@example.com",
            password="testpass123",
        )

        cls.character = Character.objects.create(
            user=cls.user,
            name="通知テスト",
        )

        cls.other_user = get_user_model().objects.create_user(
            user_id="notification_other",
            email="notification-other@example.com",
            password="testpass123",
        )

        cls.other_character = Character.objects.create(
            user=cls.other_user,
            name="別ユーザー通知テスト",
        )

    def prepare_level_100(self):

        self.character.level = 100
        self.character.save(update_fields=["level"])

    def get_record(self):

        return CharacterAchievement.objects.get(
            character=self.character,
            achievement__code="level_100",
        )

    # 01: 新規実績の未通知保存
    def test_notification_pending(self):

        self.prepare_level_100()

        unlock_with_pending_notification(
            self.character
        )

        self.assertTrue(
            self.get_record().notification_pending
        )

    # 02: 従来の実績への影響防止
    def test_normal_unlock_is_not_pending(self):

        self.prepare_level_100()

        unlock_achievements(self.character)

        self.assertFalse(
            self.get_record().notification_pending
        )

    # 03: 同じ実績の重複登録防止
    def test_duplicate_notification(self):

        self.prepare_level_100()

        unlock_with_pending_notification(
            self.character
        )

        record = self.get_record()

        record.notification_pending = False
        record.save(
            update_fields=["notification_pending"]
        )

        result = unlock_with_pending_notification(
            self.character
        )

        self.assertEqual(result, [])

        self.assertFalse(
            self.get_record().notification_pending
        )

    # 04: 条件未達成時の通知防止
    def test_no_notification_before_target(self):

        self.character.level = 99
        self.character.save(update_fields=["level"])

        unlock_with_pending_notification(
            self.character
        )

        self.assertFalse(
            CharacterAchievement.objects.filter(
                character=self.character,
                achievement__code="level_100",
            ).exists()
        )

    # 05: トランザクション確定後の通知
    @patch(
        "apps.achievements.notifications."
        "send_achievement_notification"
    )
    def test_send_after_commit(self, mock_send):

        self.prepare_level_100()

        with self.captureOnCommitCallbacks(
            execute=True
        ):
            unlock_with_pending_notification(
                self.character
            )

            mock_send.assert_not_called()

        mock_send.assert_called_once_with(
            self.user.pk
        )

    # 06: ロールバック時の通知防止
    @patch(
        "apps.achievements.notifications."
        "send_achievement_notification"
    )
    def test_rollback(self, mock_send):

        self.prepare_level_100()

        with self.captureOnCommitCallbacks(
            execute=True
        ):
            with self.assertRaises(RuntimeError):

                with transaction.atomic():

                    unlock_with_pending_notification(
                        self.character
                    )

                    raise RuntimeError("rollback")

        mock_send.assert_not_called()

        self.assertFalse(
            CharacterAchievement.objects.filter(
                character=self.character,
                achievement__code="level_100",
            ).exists()
        )

    # 07: ユーザーごとの通知グループ
    def test_group_isolation(self):

        self.assertNotEqual(
            achievement_group_name(self.user.pk),
            achievement_group_name(self.other_user.pk),
        )

    # 08: 通知済みの実績は再通知しない
    def test_acknowledged_record_stays_read(self):

        self.prepare_level_100()

        unlock_with_pending_notification(
            self.character
        )

        CharacterAchievement.objects.filter(
            pk=self.get_record().pk,
        ).update(notification_pending=False)

        unlock_with_pending_notification(
            self.character
        )

        self.assertFalse(
            self.get_record().notification_pending
        )

    # 09: 通知送信失敗時も実績を保持
    @patch(
        "apps.achievements.notifications."
        "send_achievement_notification",
        side_effect=RuntimeError("connection error"),
    )
    def test_notification_failure_keeps_record(
        self,
        mock_send,
    ):

        self.prepare_level_100()

        with self.captureOnCommitCallbacks(
            execute=True
        ):
            unlock_with_pending_notification(
                self.character
            )

        mock_send.assert_called_once_with(
            self.user.pk
        )

        self.assertTrue(
            self.get_record().notification_pending
        )

    # 10: 複数実績の未通知保存
    def test_multiple_notifications(self):

        self.character.level = 100
        self.character.reincarnation_count = 10

        self.character.save(
            update_fields=[
                "level",
                "reincarnation_count",
            ]
        )

        result = unlock_with_pending_notification(
            self.character
        )

        self.assertGreaterEqual(len(result), 3)

        self.assertEqual(
            CharacterAchievement.objects.filter(
                character=self.character,
                notification_pending=True,
            ).count(),
            len(result),
        )
