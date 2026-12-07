from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest import skipUnless
from unittest.mock import patch

from django.db import connection, connections
from django.test import TransactionTestCase
from django.utils import timezone

from .models import (
    RaidActivitySnapshot,
    RaidBoss,
    RaidBossPart,
    RaidSession,
)

from .activity_services import record_activity_snapshot

from .services import (
    RaidError,
    summon_raid_boss,
    update_raid_auto_hp_settings,
)


@skipUnless(
    connection.vendor == "postgresql",
    "PostgreSQL専用の並行処理テスト",
)
class RaidActivityConcurrencyTests(TransactionTestCase):

    def parallel(self, first, second):
        barrier = Barrier(2)

        def worker(action):
            try:
                barrier.wait(timeout=10)
                return action()
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            a = pool.submit(worker, first)
            b = pool.submit(worker, second)

            return [
                a.result(timeout=30),
                b.result(timeout=30),
            ]

    def prepare_boss(self):
        boss, _ = RaidBoss.objects.get_or_create(
            code="acherodia",
            defaults={"name": "アケロディア"},
        )

        parts = [
            ("abyss_eye", "深淵の眼", 10, False),
            ("left_arm", "左腕", 5, False),
            ("right_arm", "右腕", 5, False),
            ("outer_shell", "背部外殻", 10, False),
            ("origin_core", "原初の心核", 20, True),
        ]

        for index, (code, name, ratio, locked) in enumerate(parts):
            RaidBossPart.objects.get_or_create(
                boss=boss,
                code=code,
                defaults={
                    "name": name,
                    "hp_ratio": ratio,
                    "requires_other_parts": locked,
                    "display_order": index,
                },
            )

        update_raid_auto_hp_settings(
            enabled=True,
            per_player=250_000_000,
            minimum=1_000_000_000,
            maximum=1_000_000_000_000,
        )

        RaidActivitySnapshot.objects.create(
            recorded_at=timezone.now(),
            active_player_count=40,
        )

    def test_concurrent_snapshot(self):
        now = timezone.now()

        def record():
            snapshot, created = record_activity_snapshot()
            return snapshot.pk, created

        with patch(
            "apps.raid.activity_services.timezone.now",
            return_value=now,
        ):
            results = self.parallel(record, record)

        self.assertEqual(RaidActivitySnapshot.objects.count(), 1)
        self.assertEqual(results[0][0], results[1][0])
        self.assertEqual(
            sorted(result[1] for result in results),
            [False, True],
        )

    def test_concurrent_summon(self):
        self.prepare_boss()

        def summon():
            try:
                summon_raid_boss(user=None)
                return "ok"
            except RaidError:
                return "rejected"

        results = self.parallel(summon, summon)

        self.assertEqual(sorted(results), ["ok", "rejected"])
        self.assertEqual(
            RaidSession.objects.filter(
                status=RaidSession.Status.ACTIVE,
            ).count(),
            1,
        )

    def test_settings_update_during_summon(self):
        self.prepare_boss()

        def summon():
            return summon_raid_boss(user=None).pk

        def update():
            update_raid_auto_hp_settings(
                enabled=True,
                per_player=500_000_000,
                minimum=2_000_000_000,
                maximum=500_000_000_000,
            )

        results = self.parallel(summon, update)
        raid = RaidSession.objects.get(pk=results[0])

        applied = (
            raid.applied_hp_per_player,
            raid.applied_hp_min,
            raid.applied_hp_max,
            raid.max_hp,
        )

        self.assertIn(applied, [
            (
                250_000_000,
                1_000_000_000,
                1_000_000_000_000,
                10_000_000_000,
            ),
            (
                500_000_000,
                2_000_000_000,
                500_000_000_000,
                20_000_000_000,
            ),
        ])

        self.assertEqual(raid.current_hp, raid.max_hp)
        self.assertEqual(raid.peak_active_player_count, 40)
