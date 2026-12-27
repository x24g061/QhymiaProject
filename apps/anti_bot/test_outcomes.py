from types import SimpleNamespace

from django.conf import settings
from django.contrib.auth import get_user_model
from django.http import HttpResponse
from django.test import RequestFactory, TestCase, override_settings
from django.urls import resolve, reverse
from django.utils.module_loading import import_string

from .models import RequestObservation
from .outcomes import mark_outcome, outcome_for_response


@override_settings(BOT_MONITOR_ENABLED=True)
class OutcomeTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(
            user_id="bot_outcome_test",
            email="bot-monitor-outcome@example.com",
            password="test-password",
        )
        self.factory = RequestFactory()

    def execute_view(self, name, data=None):
        url = reverse(name)
        request = self.factory.post(url, data or {})
        request.user = self.user
        request.resolver_match = resolve(url)
        match = request.resolver_match

        middleware_path = next(
            item for item in settings.MIDDLEWARE
            if item.startswith("apps.anti_bot.")
        )
        middleware_class = import_string(middleware_path)

        def handler(req):
            result = middleware.process_view(
                req, match.func, match.args, match.kwargs
            )
            if result is not None:
                return result
            return match.func(req, *match.args, **match.kwargs)

        middleware = middleware_class(handler)
        response = middleware(request)

        observation = RequestObservation.objects.get(user=self.user)
        self.assertEqual(observation.http_status, response.status_code)
        return observation

    def test_fishing_rejection_recorded(self):
        observation = self.execute_view(
            "game:fishing_finish",
            {"session_id": "invalid"},
        )
        self.assertEqual(observation.outcome, "rejected")

    def test_missing_character_fishing(self):
        observation = self.execute_view("game:fishing_start")
        self.assertEqual(observation.outcome, "rejected")

    def test_missing_character_arena(self):
        observation = self.execute_view("battle:arena_battle")
        self.assertEqual(observation.outcome, "rejected")

    def test_unknown_not_assumed_success(self):
        request = SimpleNamespace()
        response = HttpResponse(status=302)
        self.assertEqual(
            outcome_for_response(request, response),
            "unknown",
        )

    def test_server_error_overrides_marker(self):
        request = SimpleNamespace(_bot_monitor_meta=True)
        mark_outcome(request, "accepted")
        self.assertEqual(
            outcome_for_response(request, HttpResponse(status=500)),
            "server_error",
        )

    def test_disabled_recording_has_no_marker(self):
        request = SimpleNamespace()
        mark_outcome(request, "accepted")
        self.assertFalse(hasattr(request, "_bot_monitor_outcome"))
