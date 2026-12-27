from django.contrib.auth import get_user_model
from django.test import Client, RequestFactory, TestCase
from django.urls import reverse

from apps.accounts.models import (
    AdminModeAuthorizedUser,
    PlayerBan,
)

from .context_processors import bot_warning_notice
from .enforcement import change_level, get_enforcement_state
from .models import BotWarningReceipt
from .warnings import get_pending_warning


class WarningTests(TestCase):

    def setUp(self):
        User = get_user_model()

        self.admin = User.objects.create_user(
            user_id="warning_admin",
            email="warning-admin@example.com",
        )

        self.target = User.objects.create_user(
            user_id="warning_player",
            email="warning-player@example.com",
        )

        self.other = User.objects.create_user(
            user_id="warning_other",
            email="warning-other@example.com",
        )

        AdminModeAuthorizedUser.objects.create(
            user=self.admin,
        )

        self.event = self.change(3)

        self.url = reverse("anti_bot:warning")

    def change(self, level):
        state = get_enforcement_state(self.target.pk)

        return change_level(
            actor=self.admin,
            target=self.target,
            level=level,
            reason="Visible warning reason",
            evidence="PRIVATE investigation evidence",
            confirmed=True,
            expected_event_id=state["event_id"],
            expected_level=state["level"],
        )

    def test_warning_does_not_suspend_account(self):
        self.assertFalse(PlayerBan.objects.exists())
        self.assertEqual(
            get_enforcement_state(self.target.pk)["level"],
            3,
        )

    def test_warning_is_pending(self):
        self.assertEqual(
            get_pending_warning(self.target.pk).pk,
            self.event.pk,
        )

    def test_own_warning_display(self):
        self.client.force_login(self.target)

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Visible warning reason")
        self.assertNotContains(
            response,
            "PRIVATE investigation evidence",
        )

        self.assertFalse(BotWarningReceipt.objects.exists())

    def test_acknowledgement(self):
        self.client.force_login(self.target)

        response = self.client.post(
            self.url,
            {"event_id": self.event.pk},
        )

        self.assertEqual(response.status_code, 302)

        receipt = BotWarningReceipt.objects.get(
            event=self.event,
        )

        self.assertIsNotNone(receipt.acknowledged_at)
        self.assertIsNone(
            get_pending_warning(self.target.pk)
        )

        self.assertEqual(
            get_enforcement_state(self.target.pk)["level"],
            3,
        )

    def test_duplicate_acknowledgement(self):
        self.client.force_login(self.target)

        for _ in range(2):
            response = self.client.post(
                self.url,
                {"event_id": self.event.pk},
            )

            self.assertEqual(response.status_code, 302)

        self.assertEqual(
            BotWarningReceipt.objects.count(),
            1,
        )

    def test_other_user_cannot_acknowledge(self):
        self.client.force_login(self.other)

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)
        self.assertNotContains(
            response,
            "Visible warning reason",
        )

        response = self.client.post(
            self.url,
            {"event_id": self.event.pk},
        )

        self.assertEqual(response.status_code, 400)
        self.assertFalse(BotWarningReceipt.objects.exists())

    def test_outdated_warning(self):
        self.change(0)

        self.client.force_login(self.target)

        response = self.client.post(
            self.url,
            {"event_id": self.event.pk},
        )

        self.assertEqual(response.status_code, 400)

    def test_banner_context(self):
        request = RequestFactory().get("/")
        request.user = self.target

        self.assertTrue(
            bot_warning_notice(request)["bot_warning_pending"]
        )

        request.user = self.other

        self.assertFalse(
            bot_warning_notice(request)["bot_warning_pending"]
        )

    def test_csrf_protection(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.target)

        response = client.post(
            self.url,
            {"event_id": self.event.pk},
        )

        self.assertEqual(response.status_code, 403)

    def test_anonymous_access(self):
        self.assertEqual(
            self.client.get(self.url).status_code,
            302,
        )
