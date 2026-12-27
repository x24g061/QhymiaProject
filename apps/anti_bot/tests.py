from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.auth.models import AnonymousUser
from django.core.management import call_command
from django.db import DatabaseError
from django.http import HttpResponse
from django.test import (
    TestCase,
    RequestFactory,
    override_settings,
)
from django.urls import resolve, reverse
from django.utils import timezone

from apps.accounts.models import AdminModeAuthorizedUser

from .middleware import AntiBotObservationMiddleware
from .models import RequestObservation


@override_settings(BOT_MONITOR_ENABLED=True)
class ObservationTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(
            user_id="bot_monitor_test",
            email="bot-monitor-test@example.com",
        )

        self.factory = RequestFactory()

    def invoke(self, path, method="POST", user=None, status=200):
        request = self.factory.generic(method, path)

        request.user = (
            self.user if user is None else user
        )

        request.resolver_match = resolve(path)

        response = HttpResponse(
            "unchanged response",
            status=status,
        )

        def downstream(req):
            middleware.process_view(req, None, (), {})
            return response

        middleware = AntiBotObservationMiddleware(
            downstream
        )

        result = middleware(request)

        self.assertIs(result, response)

        return result

    def test_all_target_routes(self):
        targets = {
            "/battle/": "exploration",
            "/battle/arena/": "arena",
            "/game/fishing/start/": "fishing_start",
            "/game/fishing/finish/": "fishing_finish",
            "/shop/market/list/1/": "market_list",
            "/shop/market/equipment/list/1/": "market_equipment_list",
            "/shop/market/buy/1/": "market_buy",
            "/shop/market/cancel/1/": "market_cancel",
        }

        for path, action in targets.items():
            with self.subTest(action=action):
                self.invoke(path)

                observation = RequestObservation.objects.get(
                    action=action,
                )

                self.assertEqual(observation.user, self.user)
                self.assertEqual(observation.http_status, 200)

        self.assertEqual(
            RequestObservation.objects.count(),
            len(targets),
        )

    def test_get_not_recorded(self):
        self.invoke("/battle/", method="GET")

        self.assertFalse(
            RequestObservation.objects.exists()
        )

    def test_anonymous_not_recorded(self):
        self.invoke(
            "/battle/",
            user=AnonymousUser(),
        )

        self.assertFalse(
            RequestObservation.objects.exists()
        )

    def test_unrelated_post_not_recorded(self):
        self.invoke("/login/")

        self.assertFalse(
            RequestObservation.objects.exists()
        )

    @override_settings(BOT_MONITOR_ENABLED=False)
    def test_disabled_monitor(self):
        self.invoke("/battle/")

        self.assertFalse(
            RequestObservation.objects.exists()
        )

    def test_http_status_preserved(self):
        self.invoke("/battle/", status=302)

        observation = RequestObservation.objects.get()

        self.assertEqual(observation.http_status, 302)

    def test_database_failure_preserves_response(self):
        with patch(
            "apps.anti_bot.middleware."
            "RequestObservation.objects.create",
            side_effect=DatabaseError("test failure"),
        ):
            with self.assertLogs(
                "apps.anti_bot.middleware",
                level="WARNING",
            ):
                response = self.invoke("/battle/")

        self.assertEqual(response.status_code, 200)

        self.assertEqual(
            response.content,
            b"unchanged response",
        )

    def test_retention_command(self):
        old = RequestObservation.objects.create(
            user=self.user,
            action="exploration",
            received_at=timezone.now() - timedelta(days=22),
            duration_ms=100,
            http_status=200,
        )

        recent = RequestObservation.objects.create(
            user=self.user,
            action="exploration",
            received_at=timezone.now(),
            duration_ms=100,
            http_status=200,
        )

        call_command(
            "prune_bot_observations",
            dry_run=True,
        )

        self.assertTrue(
            RequestObservation.objects.filter(pk=old.pk).exists()
        )

        call_command("prune_bot_observations")

        self.assertFalse(
            RequestObservation.objects.filter(pk=old.pk).exists()
        )

        self.assertTrue(
            RequestObservation.objects.filter(pk=recent.pk).exists()
        )

    def test_dashboard_permissions(self):
        url = reverse("anti_bot:dashboard")

        self.assertEqual(
            self.client.get(url).status_code,
            302,
        )

        self.client.force_login(self.user)

        self.assertEqual(
            self.client.get(url).status_code,
            403,
        )

        session = self.client.session
        session["admin_mode"] = True
        session.save()

        # Session flag without authorization is insufficient.
        self.assertEqual(
            self.client.get(url).status_code,
            403,
        )

        auth = AdminModeAuthorizedUser.objects.create(
            user=self.user,
        )

        RequestObservation.objects.create(
            user=self.user,
            action="exploration",
            received_at=timezone.now(),
            duration_ms=100,
            http_status=200,
        )

        response = self.client.get(url)

        self.assertEqual(response.status_code, 200)

        self.assertContains(
            response,
            self.user.user_id,
        )

        self.assertEqual(
            self.client.post(url).status_code,
            405,
        )

        auth.delete()

        self.assertEqual(
            self.client.get(url).status_code,
            403,
        )
