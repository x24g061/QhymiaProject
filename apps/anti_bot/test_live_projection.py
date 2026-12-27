from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone

from .live_observation import JST, project_user, window_bounds
from .models import RequestObservation


class LiveProjectionTests(TestCase):
    def setUp(self):
        self.end_date = (
            timezone.now().astimezone(JST).date()
            - timedelta(days=1)
        )

        self.start, self.end = window_bounds(self.end_date)

        self.user = get_user_model().objects.create_user(
            user_id="projection_test",
            email="projection@example.com",
            date_joined=self.start - timedelta(days=1),
        )

        self.counts = {
            self.start.date() + timedelta(days=i): 0
            for i in range(14)
        }

    def add(self, timestamp, action="exploration",
            outcome="accepted", status=200, count=True):
        RequestObservation.objects.create(
            user=self.user,
            received_at=timestamp,
            action=action,
            outcome=outcome,
            http_status=status,
            duration_ms=10,
        )

        day = timestamp.astimezone(JST).date()

        if count and day in self.counts:
            self.counts[day] += 1

    def test_unverified_coverage(self):
        result = project_user(self.user, self.end_date)
        self.assertEqual(result.status, "UNVERIFIED_COVERAGE")
        self.assertIsNone(result.features)

    def test_missing_day(self):
        self.counts.pop(self.start.date())
        result = project_user(
            self.user, self.end_date, self.counts
        )
        self.assertEqual(result.status, "UNVERIFIED_COVERAGE")

    def test_empty_window(self):
        result = project_user(
            self.user, self.end_date, self.counts
        )
        self.assertEqual(result.status, "NO_ACTIVITY")
        self.assertIsNone(result.features)

    def test_new_user(self):
        self.user.date_joined = self.start + timedelta(hours=1)

        result = project_user(
            self.user, self.end_date, self.counts
        )

        self.assertEqual(result.status, "NEW_ACCOUNT")

    def test_coverage_mismatch(self):
        self.add(self.start, count=False)

        result = project_user(
            self.user, self.end_date, self.counts
        )

        self.assertEqual(result.status, "COVERAGE_MISMATCH")
        self.assertIsNone(result.features)

    def test_unknown_outcome(self):
        self.add(self.start, outcome="unknown")

        result = project_user(
            self.user, self.end_date, self.counts
        )

        self.assertEqual(result.status, "INVALID_OBSERVATION")

    def test_request_limit(self):
        self.add(self.start)
        self.add(self.start + timedelta(seconds=40))

        result = project_user(
            self.user,
            self.end_date,
            self.counts,
            max_requests=1,
        )

        self.assertEqual(result.status, "REQUEST_LIMIT")

    def test_window_boundaries_and_outcomes(self):
        self.add(self.start - timedelta(seconds=1))
        self.add(self.start)
        self.add(
            self.start + timedelta(seconds=1),
            outcome="cooldown_rejected",
        )
        self.add(
            self.start + timedelta(seconds=40),
            action="arena",
        )
        self.add(
            self.start + timedelta(seconds=41),
            action="fishing_start",
        )
        self.add(self.end - timedelta(microseconds=1))
        self.add(self.end)

        result = project_user(
            self.user, self.end_date, self.counts
        )

        self.assertEqual(result.status, "READY")
        self.assertEqual(result.requests, 5)
        self.assertEqual(result.accepted_battles, 3)
        self.assertEqual(len(result.features), 318)
        self.assertAlmostEqual(
            result.features["request_mean"],
            5 / 14,
        )

    def test_bad_accepted_status(self):
        self.add(self.start, status=403)

        result = project_user(
            self.user, self.end_date, self.counts
        )

        self.assertEqual(result.status, "INVALID_OBSERVATION")

    def test_future_window(self):
        result = project_user(
            self.user,
            self.end_date + timedelta(days=3),
            self.counts,
        )

        self.assertEqual(result.status, "WINDOW_NOT_CLOSED")
