from django.contrib.auth import get_user_model
from django.test import Client, TestCase
from django.urls import reverse

from apps.accounts.models import (
    AdminModeAuthorizedUser,
    PlayerBan,
)

from .models import BotEnforcementEvent


class EnforcementViewTests(TestCase):

    def setUp(self):
        User = get_user_model()

        self.admin = User.objects.create_user(
            user_id="enforcement_view",
            email="enforcement-view@example.com",
        )

        self.target = User.objects.create_user(
            user_id="enforcement_player",
            email="enforcement-player@example.com",
        )

        self.authorization = AdminModeAuthorizedUser.objects.create(
            user=self.admin,
        )

        self.url = reverse(
            "anti_bot:enforcement",
            args=[self.target.pk],
        )

    def login_admin(self, client=None):
        client = client or self.client

        client.force_login(self.admin)
        session = client.session
        session["admin_mode"] = True
        session.save()

    def payload(self, **overrides):
        result = {
            "level": "4",
            "reason": "Verified test violation",
            "evidence": "Test evidence reference",
            "expected_event_id": "0",
            "expected_level": "0",
            "confirmed": "yes",
        }

        result.update(overrides)

        return result

    def test_anonymous_denied(self):
        self.assertEqual(
            self.client.get(self.url).status_code,
            302,
        )
        self.assertFalse(PlayerBan.objects.exists())

    def test_admin_mode_required(self):
        self.client.force_login(self.admin)

        self.assertEqual(
            self.client.get(self.url).status_code,
            403,
        )

        self.assertEqual(
            self.client.post(
                self.url,
                self.payload(),
            ).status_code,
            403,
        )

    def test_revoked_authorization_denied(self):
        self.login_admin()
        self.authorization.delete()

        self.assertEqual(
            self.client.post(
                self.url,
                self.payload(),
            ).status_code,
            403,
        )

        self.assertFalse(PlayerBan.objects.exists())

    def test_get_is_read_only(self):
        self.login_admin()

        response = self.client.get(
            self.url + "?level=7"
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Lv.0")
        self.assertFalse(PlayerBan.objects.exists())

    def test_apply_and_release(self):
        self.login_admin()

        response = self.client.post(
            self.url,
            self.payload(level="7"),
        )

        self.assertEqual(response.status_code, 302)

        ban = PlayerBan.objects.get(user=self.target)

        self.assertTrue(ban.is_currently_banned())
        self.assertIsNone(ban.expires_at)

        event = BotEnforcementEvent.objects.get(
            user=self.target,
        )

        response = self.client.get(self.url)

        self.assertContains(response, "Lv.7")
        self.assertContains(response, "Verified test violation")

        response = self.client.post(
            self.url,
            self.payload(
                level="0",
                reason="Manual review completed",
                expected_event_id=str(event.pk),
                expected_level="7",
            ),
        )

        self.assertEqual(response.status_code, 302)

        ban.refresh_from_db()
        self.assertFalse(ban.is_currently_banned())

    def test_stale_post_rejected(self):
        self.login_admin()

        self.client.post(self.url, self.payload())

        response = self.client.post(
            self.url,
            self.payload(level="7"),
        )

        self.assertEqual(response.status_code, 400)
        self.assertEqual(
            BotEnforcementEvent.objects.count(),
            1,
        )

    def test_missing_evidence_rejected(self):
        self.login_admin()

        response = self.client.post(
            self.url,
            self.payload(evidence=""),
        )

        self.assertEqual(response.status_code, 400)
        self.assertFalse(PlayerBan.objects.exists())

    def test_csrf_required(self):
        client = Client(enforce_csrf_checks=True)
        self.login_admin(client)

        response = client.post(
            self.url,
            self.payload(),
        )

        self.assertEqual(response.status_code, 403)
        self.assertFalse(PlayerBan.objects.exists())

    def test_dashboard_shows_enforcement(self):
        self.login_admin()
        self.client.post(self.url, self.payload())

        response = self.client.get(
            reverse("anti_bot:dashboard")
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, self.target.user_id)
        self.assertContains(response, "Lv.4")

    def test_normal_user_cannot_view_history(self):
        self.login_admin()
        self.client.post(
            self.url,
            self.payload(level="3"),
        )

        self.client.force_login(self.target)

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 403)
        self.assertNotContains(
            response,
            "Test evidence reference",
            status_code=403,
        )
