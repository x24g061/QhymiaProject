from datetime import timedelta

from django.contrib.auth import get_user_model
from django.http import HttpResponse
from django.test import RequestFactory, TestCase
from django.urls import reverse
from django.utils import timezone

from .middleware import PlayerBanMiddleware
from .models import PlayerBan


class BanLifecycleTests(TestCase):

    def setUp(self):
        self.user = get_user_model().objects.create_user(
            user_id="ban_lifecycle_test",
            email="ban-lifecycle@example.com",
        )
        self.now = timezone.now()
        self.middleware = PlayerBanMiddleware(
            lambda request: HttpResponse("OK")
        )

    def create_ban(self, expires_at, active=True):
        return PlayerBan.objects.create(
            user_id=self.user.pk,
            reason="Test suspension",
            expires_at=expires_at,
            is_active=active,
        )

    def request(self, path="/", user=None):
        request = RequestFactory().get(path)
        request.user = (
            get_user_model().objects.get(pk=self.user.pk)
            if user is None
            else user
        )
        return self.middleware(request)

    def test_normal_account(self):
        self.assertEqual(
            self.request().status_code,
            200,
        )

    def test_24_hour_suspension(self):
        ban = self.create_ban(
            self.now + timedelta(hours=24)
        )
        self.assertTrue(ban.is_currently_banned())
        self.assertFalse(ban.is_permanent)

        response = self.request()

        self.assertEqual(response.status_code, 302)
        self.assertEqual(
            response.url,
            reverse("accounts:banned"),
        )

    def test_seven_day_suspension(self):
        ban = self.create_ban(
            self.now + timedelta(days=7)
        )
        self.assertTrue(ban.is_currently_banned())
        self.assertEqual(
            self.request().status_code,
            302,
        )

    def test_thirty_day_suspension(self):
        ban = self.create_ban(
            self.now + timedelta(days=30)
        )
        self.assertTrue(ban.is_currently_banned())
        self.assertEqual(
            self.request().status_code,
            302,
        )

    def test_permanent_ban(self):
        ban = self.create_ban(None)

        self.assertTrue(ban.is_permanent)
        self.assertTrue(ban.is_currently_banned())
        self.assertEqual(
            self.request().status_code,
            302,
        )

        ban.refresh_from_db()

        self.assertTrue(ban.is_active)
        self.assertIsNone(ban.expires_at)

    def test_expired_suspension(self):
        ban = self.create_ban(
            self.now - timedelta(seconds=1)
        )

        self.assertFalse(ban.is_currently_banned())
        self.assertEqual(
            self.request().status_code,
            200,
        )

        ban.refresh_from_db()
        self.assertFalse(ban.is_active)

    def test_lifted_permanent_ban(self):
        ban = self.create_ban(
            None,
            active=False,
        )

        self.assertFalse(ban.is_currently_banned())
        self.assertEqual(
            self.request().status_code,
            200,
        )

    def test_support_access_during_ban(self):
        self.create_ban(None)

        for path in (
            "/banned/",
            "/chat/support/",
            "/logout/",
        ):
            with self.subTest(path=path):
                self.assertEqual(
                    self.request(path).status_code,
                    200,
                )

    def test_stale_expiration_cannot_lift_permanent_ban(self):
        ban = self.create_ban(
            self.now - timedelta(seconds=1)
        )

        stale_user = get_user_model().objects.get(
            pk=self.user.pk
        )

        # Populate the stale relationship cache.
        self.assertIsNotNone(
            stale_user.player_ban.expires_at
        )

        PlayerBan.objects.filter(pk=ban.pk).update(
            expires_at=None,
            is_active=True,
        )

        response = self.request(user=stale_user)

        self.assertEqual(response.status_code, 302)

        ban.refresh_from_db()

        self.assertTrue(ban.is_active)
        self.assertIsNone(ban.expires_at)
