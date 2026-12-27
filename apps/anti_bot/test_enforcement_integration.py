from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from apps.accounts.models import (
    AdminModeAuthorizedUser,
    Character,
    PlayerBan,
)

from .enforcement import change_level
from .models import BotEnforcementEvent


class EnforcementIntegrationTests(TestCase):

    def setUp(self):
        User = get_user_model()

        self.admin = User.objects.create_user(
            user_id="ban_final_admin",
            email="ban-final-admin@example.com",
        )

        self.target = User.objects.create_user(
            user_id="ban_final_player",
            email="ban-final-player@example.com",
        )

        self.character = Character.objects.create(
            user=self.target,
            name="BANテストキャラ",
        )

        AdminModeAuthorizedUser.objects.create(
            user=self.admin,
        )

        self.client.force_login(self.admin)

        session = self.client.session
        session["admin_mode"] = True
        session.save()

    def permanent_ban(self):
        return change_level(
            actor=self.admin,
            target=self.target,
            level=7,
            reason="Test permanent suspension",
            evidence="Verified test evidence",
            confirmed=True,
            expected_event_id=0,
            expected_level=0,
        )

    def test_legacy_ban_cannot_replace_bot_ban(self):
        event = self.permanent_ban()

        response = self.client.post(
            reverse(
                "admin_ban_player",
                args=[self.character.pk],
            ),
            {
                "reason": "Replacement attempt",
                "ban_days": "1",
            },
        )

        self.assertEqual(response.status_code, 302)

        ban = PlayerBan.objects.get(user=self.target)

        self.assertTrue(ban.is_currently_banned())
        self.assertEqual(ban.source, "anti_bot")
        self.assertIsNone(ban.expires_at)
        self.assertEqual(ban.banned_at, event.ban_started_at)

    def test_legacy_unban_cannot_release_bot_ban(self):
        self.permanent_ban()

        response = self.client.post(
            reverse(
                "admin_unban_player",
                args=[self.character.pk],
            ),
        )

        self.assertEqual(response.status_code, 302)

        ban = PlayerBan.objects.get(user=self.target)

        self.assertTrue(ban.is_currently_banned())
        self.assertIsNone(ban.lifted_at)

    def test_legacy_ban_and_release_still_work(self):
        response = self.client.post(
            reverse(
                "admin_ban_player",
                args=[self.character.pk],
            ),
            {
                "reason": "Normal manual BAN",
                "ban_days": "7",
            },
        )

        self.assertEqual(response.status_code, 302)

        ban = PlayerBan.objects.get(user=self.target)

        self.assertEqual(ban.source, "manual")
        self.assertTrue(ban.is_currently_banned())

        response = self.client.post(
            reverse(
                "admin_unban_player",
                args=[self.character.pk],
            ),
        )

        self.assertEqual(response.status_code, 302)

        ban.refresh_from_db()

        self.assertFalse(ban.is_currently_banned())
        self.assertIsNotNone(ban.lifted_at)

        self.assertFalse(
            BotEnforcementEvent.objects.exists()
        )

    def test_history_failure_rolls_back_suspension(self):
        with patch(
            "apps.anti_bot.enforcement."
            "BotEnforcementEvent.objects.create",
            side_effect=ValueError("Test storage failure"),
        ):
            with self.assertRaises(ValueError):
                self.permanent_ban()

        self.assertFalse(
            PlayerBan.objects.filter(
                user=self.target
            ).exists()
        )

        self.assertFalse(
            BotEnforcementEvent.objects.exists()
        )
