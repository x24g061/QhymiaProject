from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from apps.accounts.models import AdminModeAuthorizedUser

from .models import RaidBoss
from .services import (
    RAID_EDITABLE_STATS,
    summon_raid_boss,
)


class RaidStatRealAuthorizationTests(TestCase):

    def setUp(self):
        self.user = get_user_model().objects.create_user(
            user_id="raid_real_admin",
            email="raid-real-admin@example.com",
            password="test-password",
        )

        self.boss = RaidBoss.objects.get(
            code="acherodia",
        )

        self.raid = summon_raid_boss(
            user=None,
            is_test=True,
        )

        self.url = reverse("raid:admin_action")
        self.client.force_login(self.user)

    def enable_admin_mode(self):
        session = self.client.session
        session["admin_mode"] = True
        session.save()

    def authorize(self):
        AdminModeAuthorizedUser.objects.create(
            user=self.user,
        )

    def make_payload(self, master=False):
        source = self.boss if master else self.raid

        data = {
            field: getattr(source, field)
            for field in RAID_EDITABLE_STATS
        }

        data.update({
            "action": (
                "update_master_stats"
                if master else "update_stats"
            ),
            "session_id": self.raid.pk,
            "strength": source.strength + 100000,
        })

        return data

    def assert_edit_result(self, allowed):
        for master in (False, True):
            with self.subTest(master=master):
                source = self.boss if master else self.raid
                source.refresh_from_db()

                original = source.strength
                payload = self.make_payload(master)

                self.client.post(self.url, payload)

                source.refresh_from_db()

                self.assertEqual(
                    source.strength,
                    payload["strength"] if allowed else original,
                )

    def test_normal_user_rejected(self):
        self.assert_edit_result(False)

    def test_fake_admin_mode_rejected(self):
        self.enable_admin_mode()
        self.assert_edit_result(False)

    def test_authorized_without_mode_rejected(self):
        self.authorize()
        self.assert_edit_result(False)

    def test_authorized_admin_allowed(self):
        self.authorize()
        self.enable_admin_mode()
        self.assert_edit_result(True)

    def test_revoked_admin_rejected(self):
        self.authorize()
        self.enable_admin_mode()

        AdminModeAuthorizedUser.objects.filter(
            user=self.user,
        ).delete()

        self.assert_edit_result(False)
