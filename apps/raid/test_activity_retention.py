from datetime import timedelta
from io import StringIO

from django.core.management import call_command
from django.test import TestCase
from django.utils import timezone

from .models import RaidActivitySnapshot
from .activity_services import prune_activity_snapshots
from .services import (
    summon_raid_boss,
    update_raid_auto_hp_settings,
)


class RaidActivityRetentionTests(TestCase):

    def setUp(self):
        self.now = timezone.now()

    def snapshot(self, age, count=10):
        return RaidActivitySnapshot.objects.create(
            recorded_at=self.now - age,
            active_player_count=count,
        )

    def test_old_snapshot_deleted(self):
        self.snapshot(timedelta(days=8))

        deleted = prune_activity_snapshots(now=self.now)

        self.assertEqual(deleted, 1)
        self.assertEqual(
            RaidActivitySnapshot.objects.count(), 0
        )

    def test_recent_snapshot_preserved(self):
        snapshot = self.snapshot(timedelta(days=6))

        deleted = prune_activity_snapshots(now=self.now)

        self.assertEqual(deleted, 0)
        self.assertTrue(
            RaidActivitySnapshot.objects.filter(
                pk=snapshot.pk
            ).exists()
        )

    def test_seven_day_boundary_preserved(self):
        self.snapshot(timedelta(days=7))

        self.assertEqual(
            prune_activity_snapshots(now=self.now), 0
        )

    def test_boundary_exceeded_deleted(self):
        self.snapshot(
            timedelta(days=7, microseconds=1)
        )

        self.assertEqual(
            prune_activity_snapshots(now=self.now), 1
        )

    def test_mixed_snapshots(self):
        self.snapshot(timedelta(days=10))
        self.snapshot(timedelta(days=8))
        recent = self.snapshot(timedelta(hours=2))

        self.assertEqual(
            prune_activity_snapshots(now=self.now), 2
        )

        self.assertEqual(
            RaidActivitySnapshot.objects.count(), 1
        )

        self.assertTrue(
            RaidActivitySnapshot.objects.filter(
                pk=recent.pk
            ).exists()
        )

    def test_repeated_cleanup_safe(self):
        self.snapshot(timedelta(days=8))

        self.assertEqual(
            prune_activity_snapshots(now=self.now), 1
        )

        self.assertEqual(
            prune_activity_snapshots(now=self.now), 0
        )

    def test_command_prunes_old_snapshots(self):
        old = self.snapshot(timedelta(days=8))
        output = StringIO()

        call_command(
            "record_raid_activity",
            stdout=output,
        )

        self.assertFalse(
            RaidActivitySnapshot.objects.filter(
                pk=old.pk
            ).exists()
        )

        self.assertIn(
            "1件削除",
            output.getvalue(),
        )

    def test_raid_calculation_history_preserved(self):
        update_raid_auto_hp_settings(
            enabled=True,
            per_player=250_000_000,
            minimum=1_000_000_000,
            maximum=1_000_000_000_000,
        )

        peak = self.snapshot(
            timedelta(minutes=5),
            count=40,
        )

        raid = summon_raid_boss(user=None)

        original = (
            raid.max_hp,
            raid.peak_active_player_count,
            raid.peak_activity_at,
            raid.applied_hp_per_player,
            raid.hp_calculation_source,
        )

        prune_activity_snapshots(
            now=self.now + timedelta(days=8)
        )

        self.assertFalse(
            RaidActivitySnapshot.objects.filter(
                pk=peak.pk
            ).exists()
        )

        raid.refresh_from_db()

        self.assertEqual(
            (
                raid.max_hp,
                raid.peak_active_player_count,
                raid.peak_activity_at,
                raid.applied_hp_per_player,
                raid.hp_calculation_source,
            ),
            original,
        )
