from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.auth.models import AnonymousUser
from django.http import HttpResponse
from django.test import TestCase, RequestFactory
from django.utils import timezone

from apps.accounts.models import Character, PlayerBan
from apps.accounts.activity_middleware import PlayerActivityMiddleware

from .models import RaidActivitySnapshot
from .activity_services import (
    get_active_player_count,
    record_activity_snapshot,
)


class RaidActivityTests(TestCase):

    def setUp(self):
        self.now = timezone.now()
        self.index = 0

    def make_user(self, minutes=0, character=True, active=True):
        self.index += 1
        user = get_user_model().objects.create_user(
            user_id=f"activity_{self.index}",
            email=f"activity_{self.index}@example.com",
            password="testpass123",
        )

        user.is_active = active
        user.last_activity_at = (
            None if minutes is None
            else self.now - timedelta(minutes=minutes)
        )
        user.save(update_fields=[
            "is_active", "last_activity_at",
        ])

        if character:
            Character.objects.create(
                user=user,
                name=f"活動試験{self.index}",
                race="human",
                job="wanderer",
            )

        return user

    def count(self):
        return get_active_player_count(now=self.now)

    def ban(self, user, minutes=60, active=True):
        return PlayerBan.objects.create(
            user=user,
            reason="テスト",
            banned_at=self.now - timedelta(hours=2),
            expires_at=self.now + timedelta(minutes=minutes),
            is_active=active,
        )

    def test_active_player(self):
        self.make_user()
        self.assertEqual(self.count(), 1)

    def test_multiple_players(self):
        for _ in range(3):
            self.make_user()
        self.assertEqual(self.count(), 3)

    def test_inactive_player_excluded(self):
        self.make_user(minutes=61)
        self.assertEqual(self.count(), 0)

    def test_sixty_minute_boundary(self):
        self.make_user(minutes=60)
        self.assertEqual(self.count(), 1)

    def test_future_activity_excluded(self):
        self.make_user(minutes=-1)
        self.assertEqual(self.count(), 0)

    def test_no_activity_excluded(self):
        self.make_user(minutes=None)
        self.assertEqual(self.count(), 0)

    def test_no_character_excluded(self):
        self.make_user(character=False)
        self.assertEqual(self.count(), 0)

    def test_disabled_account_excluded(self):
        self.make_user(active=False)
        self.assertEqual(self.count(), 0)

    def test_banned_player_excluded(self):
        self.ban(self.make_user())
        self.assertEqual(self.count(), 0)

    def test_expired_ban_included(self):
        self.ban(self.make_user(), minutes=-1)
        self.assertEqual(self.count(), 1)

    def test_lifted_ban_included(self):
        self.ban(self.make_user(), active=False)
        self.assertEqual(self.count(), 1)

    def test_mixed_players(self):
        self.make_user()
        self.make_user(minutes=20)
        self.make_user(minutes=61)
        self.make_user(character=False)
        self.make_user(active=False)
        self.ban(self.make_user())

        self.assertEqual(self.count(), 2)

    def test_snapshot_creation(self):
        self.make_user()

        with patch(
            "apps.raid.activity_services.timezone.now",
            return_value=self.now,
        ):
            snapshot, created = record_activity_snapshot()

        self.assertTrue(created)
        self.assertEqual(snapshot.active_player_count, 1)
        self.assertEqual(snapshot.recorded_at.minute % 5, 0)
        self.assertEqual(snapshot.recorded_at.second, 0)
        self.assertEqual(snapshot.recorded_at.microsecond, 0)

    def test_duplicate_snapshot_prevented(self):
        self.make_user()

        with patch(
            "apps.raid.activity_services.timezone.now",
            return_value=self.now,
        ):
            first, created1 = record_activity_snapshot()
            second, created2 = record_activity_snapshot()

        self.assertTrue(created1)
        self.assertFalse(created2)
        self.assertEqual(first.pk, second.pk)
        self.assertEqual(RaidActivitySnapshot.objects.count(), 1)


class PlayerActivityMiddlewareTests(TestCase):

    def setUp(self):
        self.now = timezone.now()
        self.factory = RequestFactory()

        self.user = get_user_model().objects.create_user(
            user_id="middleware_activity",
            email="middleware@example.com",
            password="testpass123",
        )

    def access(self, path="/", status=200, user=None):
        request = self.factory.get(path)
        request.user = self.user if user is None else user

        middleware = PlayerActivityMiddleware(
            lambda request: HttpResponse(status=status)
        )

        with patch(
            "apps.accounts.activity_middleware.timezone.now",
            return_value=self.now,
        ):
            middleware(request)

        self.user.refresh_from_db()

    def set_activity(self, seconds):
        self.user.last_activity_at = (
            self.now - timedelta(seconds=seconds)
        )
        self.user.save(update_fields=["last_activity_at"])

    def test_first_access_recorded(self):
        self.access()
        self.assertEqual(self.user.last_activity_at, self.now)

    def test_update_within_sixty_seconds_skipped(self):
        self.set_activity(30)
        original = self.user.last_activity_at

        self.access()

        self.assertEqual(self.user.last_activity_at, original)

    def test_update_at_sixty_seconds(self):
        self.set_activity(60)
        self.access()
        self.assertEqual(self.user.last_activity_at, self.now)

    def test_anonymous_excluded(self):
        self.access(user=AnonymousUser())
        self.assertIsNone(self.user.last_activity_at)

    def test_disabled_user_excluded(self):
        self.user.is_active = False
        self.user.save(update_fields=["is_active"])

        self.access()
        self.assertIsNone(self.user.last_activity_at)

    def test_error_response_excluded(self):
        for status in (400, 403, 404, 500):
            with self.subTest(status=status):
                self.access(status=status)
                self.assertIsNone(self.user.last_activity_at)

    def test_excluded_paths(self):
        for path in (
            "/admin/",
            "/static/test.css",
            "/media/test.png",
            "/banned/",
            "/chat/support/",
            "/logout/",
            "/accounts/logout/",
        ):
            with self.subTest(path=path):
                self.access(path=path)
                self.assertIsNone(self.user.last_activity_at)

    def test_multiple_requests_same_user(self):
        self.access()
        original = self.user.last_activity_at

        self.now += timedelta(seconds=10)
        self.access()

        self.assertEqual(self.user.last_activity_at, original)
