from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone

from apps.accounts.models import (
    AdminModeAuthorizedUser,
    PlayerBan,
)

from .enforcement import (
    EnforcementError,
    change_level,
    get_enforcement_state,
)
from .models import BotEnforcementEvent


class EnforcementTests(TestCase):

    def setUp(self):
        User = get_user_model()

        self.actor = User.objects.create_user(
            user_id="enforcement_admin",
            email="enforcement-admin@example.com",
        )

        self.target = User.objects.create_user(
            user_id="enforcement_target",
            email="enforcement-target@example.com",
        )

        AdminModeAuthorizedUser.objects.create(
            user=self.actor,
        )

    def change(self, level, **overrides):
        state = get_enforcement_state(self.target.pk)

        options = {
            "actor": self.actor,
            "target": self.target,
            "level": level,
            "reason": "Test reason",
            "evidence": "Test verified evidence",
            "confirmed": True,
            "expected_event_id": state["event_id"],
            "expected_level": state["level"],
        }

        options.update(overrides)

        return change_level(**options)

    def test_default_level(self):
        state = get_enforcement_state(self.target.pk)

        self.assertEqual(state["level"], 0)
        self.assertFalse(PlayerBan.objects.exists())

    def test_monitoring_and_warning(self):
        for level in (1, 2, 3):
            self.change(level)

            self.assertEqual(
                get_enforcement_state(self.target.pk)["level"],
                level,
            )

            self.assertFalse(PlayerBan.objects.exists())

        self.assertEqual(
            BotEnforcementEvent.objects.count(),
            3,
        )

    def test_suspension_durations(self):
        for level, duration in (
            (4, timedelta(hours=24)),
            (5, timedelta(days=7)),
            (6, timedelta(days=30)),
        ):
            event = self.change(level)

            ban = PlayerBan.objects.get(user=self.target)

            self.assertEqual(ban.source, "anti_bot")
            self.assertTrue(ban.is_currently_banned())
            self.assertEqual(
                ban.expires_at - ban.banned_at,
                duration,
            )
            self.assertEqual(event.level, level)

    def test_permanent_ban_and_release(self):
        self.change(7)

        ban = PlayerBan.objects.get(user=self.target)

        self.assertTrue(ban.is_currently_banned())
        self.assertIsNone(ban.expires_at)

        self.change(0)

        ban.refresh_from_db()

        self.assertFalse(ban.is_currently_banned())
        self.assertIsNotNone(ban.lifted_at)
        self.assertEqual(BotEnforcementEvent.objects.count(), 2)

    def test_expiry_preserves_history(self):
        self.change(4)

        PlayerBan.objects.filter(user=self.target).update(
            expires_at=timezone.now() - timedelta(seconds=1)
        )

        state = get_enforcement_state(self.target.pk)

        self.assertEqual(state["level"], 0)
        self.assertEqual(state["historical_level"], 4)

        self.assertEqual(
            BotEnforcementEvent.objects.count(),
            1,
        )

    def test_invalid_levels(self):
        for level in (-1, 8, True, "7"):
            with self.subTest(level=level):
                with self.assertRaises(EnforcementError):
                    self.change(level)

        self.assertFalse(PlayerBan.objects.exists())

    def test_unauthorized_actor(self):
        AdminModeAuthorizedUser.objects.filter(
            user=self.actor
        ).delete()

        with self.assertRaises(EnforcementError):
            self.change(7)

    def test_no_self_ban(self):
        with self.assertRaises(EnforcementError):
            self.change(7, target=self.actor)

    def test_protected_administrator(self):
        AdminModeAuthorizedUser.objects.create(
            user=self.target
        )

        with self.assertRaises(EnforcementError):
            self.change(7)

    def test_evidence_required(self):
        with self.assertRaises(EnforcementError):
            self.change(4, evidence="")

    def test_confirmation_required(self):
        with self.assertRaises(EnforcementError):
            self.change(4, confirmed=False)

    def test_reason_required(self):
        with self.assertRaises(EnforcementError):
            self.change(1, reason=" ")

    def test_release_requires_confirmation(self):
        self.change(4)

        with self.assertRaises(EnforcementError):
            self.change(0, confirmed=False)

        self.assertTrue(
            PlayerBan.objects.get(
                user=self.target
            ).is_currently_banned()
        )

    def test_stale_state_rejected(self):
        self.change(4)

        with self.assertRaises(EnforcementError):
            self.change(
                7,
                expected_event_id=0,
                expected_level=0,
            )

        self.assertEqual(
            BotEnforcementEvent.objects.count(),
            1,
        )

    def test_duplicate_level_rejected(self):
        self.change(4)

        with self.assertRaises(EnforcementError):
            self.change(4)

        self.assertEqual(
            BotEnforcementEvent.objects.count(),
            1,
        )

    def test_manual_ban_protection(self):
        ban = PlayerBan.objects.create(
            user=self.target,
            reason="Existing manual suspension",
            expires_at=timezone.now() + timedelta(days=7),
            source="manual",
        )

        with self.assertRaises(EnforcementError):
            self.change(7)

        self.change(1)
        self.change(0)

        ban.refresh_from_db()

        self.assertEqual(ban.source, "manual")
        self.assertTrue(ban.is_currently_banned())
        self.assertEqual(
            ban.reason,
            "Existing manual suspension",
        )
