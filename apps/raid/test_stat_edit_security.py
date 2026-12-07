from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from unittest.mock import patch

from .services import (
    RAID_EDITABLE_STATS,
    summon_raid_boss,
    cancel_raid_boss,
)


class RaidStatEditSecurityTests(TestCase):

    def setUp(self):
        self.user = get_user_model().objects.create_user(
            user_id="raid_stat_security",
            email="raid_stat_security@example.com",
            password="test-password",
        )

        self.raid = summon_raid_boss(
            user=None,
            is_test=True,
        )

        self.original_strength = self.raid.strength
        self.url = reverse("raid:admin_action")

    def make_payload(self, **changes):
        data = {
            field: getattr(self.raid, field)
            for field in RAID_EDITABLE_STATS
        }

        data.update({
            "action": "update_stats",
            "session_id": self.raid.pk,
            "strength": 500000,
        })

        data.update(changes)
        return data

    def assert_unchanged(self):
        self.raid.refresh_from_db()

        self.assertEqual(
            self.raid.strength,
            self.original_strength,
        )

    def test_anonymous_rejected(self):
        response = self.client.post(
            self.url,
            self.make_payload(),
        )

        self.assertEqual(response.status_code, 302)
        self.assert_unchanged()

    def test_normal_user_rejected(self):
        self.client.force_login(self.user)

        self.client.post(
            self.url,
            self.make_payload(),
        )

        self.assert_unchanged()

    @patch(
        "config.views.is_admin_authorized",
        return_value=True,
    )
    def test_admin_mode_inactive_rejected(self, mock_auth):
        self.client.force_login(self.user)

        self.client.post(
            self.url,
            self.make_payload(),
        )

        self.assert_unchanged()

    def test_fake_admin_session_rejected(self):
        self.client.force_login(self.user)

        session = self.client.session
        session["admin_mode"] = True
        session.save()

        self.client.post(
            self.url,
            self.make_payload(),
        )

        self.assert_unchanged()

    @patch(
        "config.views.is_admin_mode_active",
        return_value=True,
    )
    def test_admin_update_allowed(self, mock_admin):
        self.client.force_login(self.user)

        response = self.client.post(
            self.url,
            self.make_payload(),
        )

        self.assertEqual(response.status_code, 302)

        self.raid.refresh_from_db()

        self.assertEqual(
            self.raid.strength,
            500000,
        )

    @patch(
        "config.views.is_admin_mode_active",
        return_value=True,
    )
    def test_get_rejected(self, mock_admin):
        self.client.force_login(self.user)

        response = self.client.get(
            self.url,
            self.make_payload(),
        )

        self.assertEqual(response.status_code, 405)
        self.assert_unchanged()

    @patch(
        "config.views.is_admin_mode_active",
        return_value=True,
    )
    def test_official_update_rejected(self, mock_admin):
        self.client.force_login(self.user)

        cancel_raid_boss(self.raid.pk)

        self.raid = summon_raid_boss(
            user=None,
            is_test=False,
        )

        self.client.post(
            self.url,
            self.make_payload(),
        )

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
