import json

from datetime import timedelta
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import AdminModeAuthorizedUser

from .live_observation import JST, window_bounds
from .models import RequestObservation, ShadowAssessment
from .shadow_service import (
    assess_user,
    load_verified_model,
    shadow_enabled,
)


@override_settings(
    BOT_MONITOR_ENABLED=True,
    BOT_SHADOW_ENABLED=True,
)
class ShadowTests(TestCase):
    def setUp(self):
        self.end_date = (
            timezone.now().astimezone(JST).date()
            - timedelta(days=1)
        )

        self.start, self.end = window_bounds(self.end_date)

        self.user = get_user_model().objects.create_user(
            user_id="shadow_test",
            email="shadow@example.com",
            date_joined=self.start - timedelta(days=1),
        )

        self.counts = {}

        for day in range(14):
            timestamp = self.start + timedelta(days=day)
            self.counts[timestamp.date()] = 2

            for seconds in (0, 40):
                RequestObservation.objects.create(
                    user=self.user,
                    received_at=timestamp + timedelta(seconds=seconds),
                    action="exploration",
                    outcome="accepted",
                    http_status=200,
                    duration_ms=5,
                )

    @override_settings(BOT_SHADOW_ENABLED=False)
    def test_disabled(self):
        self.assertFalse(shadow_enabled())

        with self.assertRaises(ValueError):
            assess_user(
                self.user,
                self.end_date,
                self.counts,
                "test evidence",
                None,
            )

        self.assertFalse(ShadowAssessment.objects.exists())

    @override_settings(BOT_MONITOR_ENABLED=False)
    def test_monitor_disabled(self):
        self.assertFalse(shadow_enabled())

    def test_missing_coverage(self):
        counts = dict(self.counts)
        counts.pop(self.start.date())

        result = assess_user(
            self.user,
            self.end_date,
            counts,
            "test evidence",
            None,
        )

        self.assertEqual(
            result.status,
            "UNVERIFIED_COVERAGE",
        )
        self.assertIsNone(result.score)

    def test_model_integrity(self):
        with patch(
            "apps.anti_bot.shadow_service.MODEL_SHA256",
            "invalid",
        ):
            with self.assertRaises(ValueError):
                load_verified_model()

    def test_actual_model_inference(self):
        model = load_verified_model()

        result = assess_user(
            self.user,
            self.end_date,
            self.counts,
            "test evidence",
            model,
        )

        self.assertIn(
            result.status,
            {"SHADOW_REVIEW", "SHADOW_MONITOR"},
        )
        self.assertIsNotNone(result.score)
        self.assertEqual(result.requests, 28)
        self.assertEqual(result.accepted_battles, 28)

        counts = dict(self.counts)
        counts[self.start.date()] += 1

        result = assess_user(
            self.user,
            self.end_date,
            counts,
            "test evidence",
            model,
        )

        self.assertEqual(result.status, "COVERAGE_MISMATCH")
        self.assertIsNone(result.score)
        self.assertEqual(ShadowAssessment.objects.count(), 1)

    def test_management_command(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "manifest.json"

            path.write_text(json.dumps({
                "window_end": self.end_date.isoformat(),
                "evidence": "test-only fixture",
                "accounts": {
                    str(self.user.pk): {
                        day.isoformat(): count
                        for day, count in self.counts.items()
                    }
                },
            }))

            with self.assertRaises(CommandError):
                call_command(
                    "evaluate_bot_shadow",
                    manifest=str(path),
                    stdout=StringIO(),
                )

            self.assertFalse(ShadowAssessment.objects.exists())

            call_command(
                "evaluate_bot_shadow",
                manifest=str(path),
                confirm_coverage=True,
                stdout=StringIO(),
            )

        self.assertEqual(ShadowAssessment.objects.count(), 1)

    def test_dashboard_permissions_and_display(self):
        result = assess_user(
            self.user,
            self.end_date,
            self.counts,
            "test evidence",
            load_verified_model(),
        )

        url = reverse("anti_bot:dashboard")

        self.assertEqual(self.client.get(url).status_code, 302)

        self.client.force_login(self.user)
        self.assertEqual(self.client.get(url).status_code, 403)

        session = self.client.session
        session["admin_mode"] = True
        session.save()

        auth = AdminModeAuthorizedUser.objects.create(
            user=self.user,
        )

        response = self.client.get(url)

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "BOT試験判定")
        self.assertContains(response, "SHADOW MODE")
        self.assertEqual(
            response.context["shadow_rows"][0].pk,
            result.pk,
        )

        auth.delete()

        self.assertEqual(self.client.get(url).status_code, 403)

    def test_assessment_retention(self):
        old = ShadowAssessment.objects.create(
            user=self.user,
            window_end=self.end_date,
            status="SHADOW_MONITOR",
            score=0.5,
            model_sha256="0" * 64,
            coverage_reference="test fixture",
        )

        ShadowAssessment.objects.filter(pk=old.pk).update(
            assessed_at=timezone.now() - timedelta(days=22)
        )

        recent_user = get_user_model().objects.create_user(
            user_id="shadow_recent",
            email="shadow-recent@example.com",
        )

        recent = ShadowAssessment.objects.create(
            user=recent_user,
            window_end=self.end_date,
            status="SHADOW_MONITOR",
            score=0.5,
            model_sha256="0" * 64,
            coverage_reference="test fixture",
        )

        call_command(
            "prune_bot_observations",
            dry_run=True,
            stdout=StringIO(),
        )

        self.assertTrue(
            ShadowAssessment.objects.filter(pk=old.pk).exists()
        )

        call_command(
            "prune_bot_observations",
            stdout=StringIO(),
        )

        self.assertFalse(
            ShadowAssessment.objects.filter(pk=old.pk).exists()
        )

        self.assertTrue(
            ShadowAssessment.objects.filter(pk=recent.pk).exists()
        )
