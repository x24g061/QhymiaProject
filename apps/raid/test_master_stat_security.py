from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase, Client
from django.urls import reverse

from .models import RaidBoss
from .services import RAID_EDITABLE_STATS


class RaidMasterStatSecurityTests(TestCase):

    def setUp(self):
        self.user = get_user_model().objects.create_user(
            user_id="raid_master_security",
            email="raid_master_security@example.com",
            password="test-password",
        )

        self.boss = RaidBoss.objects.get(
            code="acherodia"
        )

        self.original = {
            field: getattr(self.boss, field)
            for field in RAID_EDITABLE_STATS
        }

        self.url = reverse("raid:admin_action")

    def make_payload(self, **changes):
        data = self.original.copy()

        data.update({
            "action": "update_master_stats",
            "strength": 500000,
        })

        data.update(changes)
        return data

    def assert_unchanged(self):
        self.boss.refresh_from_db()

        for field, value in self.original.items():
            self.assertEqual(
                getattr(self.boss, field),
                value,
            )

    def test_anonymous_rejected(self):
        response = self.client.post(
            self.url, self.make_payload()
        )

        self.assertEqual(response.status_code, 302)
        self.assert_unchanged()

    def test_normal_user_rejected(self):
        self.client.force_login(self.user)

        self.client.post(
            self.url, self.make_payload()
        )

        self.assert_unchanged()

    def test_fake_admin_session_rejected(self):
        self.client.force_login(self.user)

        session = self.client.session
        session["admin_mode"] = True
        session.save()

        self.client.post(
            self.url, self.make_payload()
        )

        self.assert_unchanged()

    @patch(
        "config.views.is_admin_authorized",
        return_value=True,
    )
    def test_inactive_admin_mode_rejected(self, mock_auth):
        self.client.force_login(self.user)

        self.client.post(
            self.url, self.make_payload()
        )

        self.assert_unchanged()

    @patch(
        "config.views.is_admin_mode_active",
        return_value=True,
    )
    def test_admin_update_allowed(self, mock_admin):
        self.client.force_login(self.user)

        response = self.client.post(
            self.url, self.make_payload()
        )

        self.assertEqual(response.status_code, 302)

        self.boss.refresh_from_db()
        self.assertEqual(self.boss.strength, 500000)

    @patch(
        "config.views.is_admin_mode_active",
        return_value=True,
    )
    def test_get_rejected(self, mock_admin):
        self.client.force_login(self.user)

        response = self.client.get(
            self.url, self.make_payload()
        )

        self.assertEqual(response.status_code, 405)
        self.assert_unchanged()

    @patch(
        "config.views.is_admin_mode_active",
        return_value=True,
    )
    def test_invalid_values_rejected(self, mock_admin):
        self.client.force_login(self.user)

        for value in (
            "",
            "abc",
            "1.5",
            "-1",
            str(10**15 + 1),
        ):
            with self.subTest(value=value):
                self.client.post(
                    self.url,
                    self.make_payload(strength=value),
                )

                self.assert_unchanged()

    @patch(
        "config.views.is_admin_mode_active",
        return_value=True,
    )
    def test_missing_csrf_rejected(self, mock_admin):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.user)

        response = client.post(
            self.url, self.make_payload()
        )

        self.assertEqual(response.status_code, 403)
        self.assert_unchanged()
