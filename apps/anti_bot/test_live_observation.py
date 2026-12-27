from datetime import timedelta
from unittest.mock import patch

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.messages.storage.fallback import FallbackStorage
from django.test import TestCase, RequestFactory, override_settings
from django.urls import resolve, reverse
from django.utils import timezone
from django.utils.module_loading import import_string

from apps.accounts.models import Character
from apps.game.models import FishingSession
from apps.inventory.models import InventoryItem

from .models import RequestObservation
from .outcomes import get_account_outcome_counts, model_readiness


@override_settings(BOT_MONITOR_ENABLED=True)
class LiveObservationTests(TestCase):

    def setUp(self):
        self.user = get_user_model().objects.create_user(
            user_id="monitor_live",
            email="monitor-live@example.com",
            password="test-password",
        )

        self.character = Character.objects.create(
            user=self.user,
            name="MonitorLive",
        )

        self.factory = RequestFactory()

    def execute(self, name, expected, data=None):
        url = reverse(name)

        request = self.factory.post(url, data or {})
        request.user = self.user
        request.session = {}
        request._messages = FallbackStorage(request)
        match = resolve(url)
        request.resolver_match = match

        middleware_class = import_string(next(
            entry for entry in settings.MIDDLEWARE
            if entry.startswith("apps.anti_bot.")
        ))

        before = RequestObservation.objects.filter(
            user=self.user
        ).count()

        def handler(req):
            response = middleware.process_view(
                req, match.func, match.args, match.kwargs
            )
            if response is not None:
                return response
            return match.func(req, *match.args, **match.kwargs)

        middleware = middleware_class(handler)
        response = middleware(request)

        observations = RequestObservation.objects.filter(
            user=self.user
        )

        self.assertEqual(observations.count(), before + 1)

        observation = observations.order_by("-pk").first()

        self.assertEqual(observation.outcome, expected)
        self.assertEqual(observation.http_status, response.status_code)

        return response

    def new_fishing_session(self, elapsed):
        session = FishingSession.objects.create(
            user=self.user,
            rarity="コモン",
        )

        FishingSession.objects.filter(pk=session.pk).update(
            started_at=timezone.now() - timedelta(seconds=elapsed)
        )

        return session

    def test_actual_fishing_start(self):
        response = self.execute(
            "game:fishing_start", "accepted"
        )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(
            FishingSession.objects.filter(user=self.user).exists()
        )

    def test_early_fishing_rejection(self):
        session = self.new_fishing_session(1)

        response = self.execute(
            "game:fishing_finish",
            "too_early",
            {"session_id": session.pk, "success": "true"},
        )

        self.assertEqual(response.status_code, 400)

        session.refresh_from_db()
        self.assertFalse(session.reward_claimed)

    def test_success_and_duplicate_reward_protection(self):
        session = self.new_fishing_session(20)

        data = {
            "session_id": session.pk,
            "success": "true",
        }

        with patch(
            "apps.achievements.services.record_fishing",
            return_value=[],
        ):
            response = self.execute(
                "game:fishing_finish", "fishing_success", data
            )

        self.assertEqual(response.status_code, 200)

        session.refresh_from_db()
        self.assertTrue(session.reward_claimed)

        before = InventoryItem.objects.get(
            character=self.character,
            item__name="コモンの魚",
        ).quantity

        response = self.execute(
            "game:fishing_finish", "already_finished", data
        )

        self.assertEqual(response.status_code, 400)

        after = InventoryItem.objects.get(
            character=self.character,
            item__name="コモンの魚",
        ).quantity

        self.assertEqual(before, after)

        row = get_account_outcome_counts()[0]

        self.assertEqual(row["total"], 2)
        self.assertEqual(row["accepted"], 1)
        self.assertEqual(row["rejected"], 1)
        self.assertEqual(row["duplicate"], 1)

    def test_actual_fishing_failure(self):
        session = self.new_fishing_session(20)

        with patch(
            "apps.achievements.services.record_fishing",
            return_value=[],
        ):
            response = self.execute(
                "game:fishing_finish",
                "fishing_failed",
                {"session_id": session.pk, "success": "false"},
            )

        self.assertEqual(response.status_code, 200)

        session.refresh_from_db()
        self.assertEqual(session.status, FishingSession.Status.FAILED)

        row = get_account_outcome_counts()[0]
        self.assertEqual(row["accepted"], 1)
        self.assertEqual(row["rejected"], 0)

    def test_expired_fishing_session(self):
        session = self.new_fishing_session(130)

        response = self.execute(
            "game:fishing_finish",
            "expired",
            {"session_id": session.pk, "success": "true"},
        )

        self.assertEqual(response.status_code, 400)

        session.refresh_from_db()
        self.assertFalse(session.reward_claimed)

    def test_exploration_cooldown(self):
        Character.objects.filter(pk=self.character.pk).update(
            exploration_cooldown_until=timezone.now()
            + timedelta(minutes=5)
        )

        response = self.execute(
            "battle:battle",
            "cooldown_rejected",
            {"floor": 1},
        )

        self.assertEqual(response.status_code, 302)

        row = get_account_outcome_counts()[0]
        self.assertEqual(row["cooldown"], 1)
        self.assertEqual(row["rejected"], 1)

    def test_incompatible_model_cannot_run(self):
        readiness = model_readiness()

        self.assertEqual(
            readiness["status"], "INCOMPATIBLE_SCHEMA"
        )
        self.assertFalse(readiness["inference_allowed"])
        self.assertFalse(readiness["automatic_ban"])
