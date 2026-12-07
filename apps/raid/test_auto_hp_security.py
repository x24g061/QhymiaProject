from django.contrib.auth import get_user_model
from django.test import TestCase, Client
from django.urls import reverse

from apps.accounts.models import AdminModeAuthorizedUser

from .models import RaidBoss


class RaidAutoHPSecurityTests(TestCase):

    def setUp(self):
        self.user = get_user_model().objects.create_user(
            user_id="raid_hp_security",
            email="raid-hp-security@example.com",
            password="test-password",
        )

        self.boss = RaidBoss.objects.get(code="acherodia")
        self.original = self.boss.hp_per_active_player
        self.url = reverse("raid:admin_action")

        self.payload = {
            "action": "update_auto_hp",
            "auto_hp_enabled": "1",
            "hp_per_active_player": 500_000_000,
            "auto_hp_min": 1_000_000_000,
            "auto_hp_max": 1_000_000_000_000,
        }

    def enable_mode(self):
        session = self.client.session
        session["admin_mode"] = True
        session.save()

    def authorize(self):
        AdminModeAuthorizedUser.objects.create(user=self.user)

    def login_admin(self):
        self.client.force_login(self.user)
        self.authorize()
        self.enable_mode()

    def assert_unchanged(self):
        self.boss.refresh_from_db()
        self.assertEqual(
            self.boss.hp_per_active_player,
            self.original,
        )

    def test_anonymous_rejected(self):
        self.client.post(self.url, self.payload)
        self.assert_unchanged()

    def test_normal_user_rejected(self):
        self.client.force_login(self.user)
        self.client.post(self.url, self.payload)
        self.assert_unchanged()

    def test_fake_admin_mode_rejected(self):
        self.client.force_login(self.user)
        self.enable_mode()
        self.client.post(self.url, self.payload)
        self.assert_unchanged()

    def test_authorized_without_mode_rejected(self):
        self.client.force_login(self.user)
        self.authorize()
        self.client.post(self.url, self.payload)
        self.assert_unchanged()

    def test_authorized_admin_allowed(self):
        self.login_admin()
        self.client.post(self.url, self.payload)

        self.boss.refresh_from_db()
        self.assertEqual(
            self.boss.hp_per_active_player,
            500_000_000,
        )

    def test_revoked_admin_rejected(self):
        self.login_admin()

        AdminModeAuthorizedUser.objects.filter(
            user=self.user,
        ).delete()

        self.client.post(self.url, self.payload)
        self.assert_unchanged()

    def test_get_request_rejected(self):
        self.login_admin()

        response = self.client.get(self.url, self.payload)

        self.assertEqual(response.status_code, 405)
        self.assert_unchanged()

    def test_invalid_post_rejected(self):
        self.login_admin()

        for changes in (
            {"auto_hp_enabled": "invalid"},
            {"hp_per_active_player": "-1"},
            {"hp_per_active_player": "abc"},
            {"auto_hp_min": "999999999999999"},
        ):
            with self.subTest(changes=changes):
                self.client.post(
                    self.url,
                    {**self.payload, **changes},
                )
                self.assert_unchanged()

    def test_csrf_required(self):
        self.authorize()

        client = Client(enforce_csrf_checks=True)
        client.force_login(self.user)

        session = client.session
        session["admin_mode"] = True
        session.save()

        response = client.post(self.url, self.payload)

        self.assertEqual(response.status_code, 403)
        self.assert_unchanged()
