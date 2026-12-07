from datetime import timedelta

from django.test import TestCase
from django.utils import timezone

from .models import RaidBoss, RaidActivitySnapshot
from .hp_services import calculate_raid_hp
from .services import (
    RaidError,
    summon_raid_boss,
    update_raid_auto_hp_settings,
)


class RaidAutoHPTests(TestCase):

    def setUp(self):
        self.boss = RaidBoss.objects.get(code="acherodia")
        self.now = timezone.now()

        self.settings = {
            "enabled": True,
            "per_player": 250_000_000,
            "minimum": 1_000_000_000,
            "maximum": 1_000_000_000_000,
        }

        update_raid_auto_hp_settings(**self.settings)
        self.boss.refresh_from_db()

    def snapshot(self, count, minutes=5):
        return RaidActivitySnapshot.objects.create(
            recorded_at=self.now - timedelta(minutes=minutes),
            active_player_count=count,
        )

    def calculate(self):
        return calculate_raid_hp(
            self.boss,
            now=self.now,
        )

    def test_normal_calculation(self):
        self.snapshot(40)
        self.assertEqual(self.calculate()["hp"], 10_000_000_000)

    def test_minimum_hp(self):
        self.snapshot(1)
        self.assertEqual(self.calculate()["hp"], 1_000_000_000)

    def test_maximum_hp(self):
        self.snapshot(5000)
        self.assertEqual(self.calculate()["hp"], 1_000_000_000_000)

    def test_zero_players(self):
        self.snapshot(0)
        result = self.calculate()
        self.assertEqual(result["hp"], 1_000_000_000)
        self.assertEqual(result["source"], "automatic")

    def test_peak_selection(self):
        self.snapshot(10, minutes=5)
        self.snapshot(40, minutes=60)
        self.snapshot(20, minutes=120)

        self.assertEqual(self.calculate()["player_count"], 40)

    def test_old_snapshot_excluded(self):
        self.snapshot(1000, minutes=361)
        self.snapshot(20)

        self.assertEqual(self.calculate()["player_count"], 20)

    def test_six_hour_boundary(self):
        self.snapshot(40, minutes=360)
        self.assertEqual(self.calculate()["player_count"], 40)

    def test_future_snapshot_excluded(self):
        self.snapshot(1000, minutes=-5)
        self.snapshot(20)

        self.assertEqual(self.calculate()["player_count"], 20)

    def test_latest_equal_peak_selected(self):
        self.snapshot(40, minutes=60)
        latest = self.snapshot(40, minutes=5)

        self.assertEqual(
            self.calculate()["peak_at"],
            latest.recorded_at,
        )

    def test_no_snapshot_fallback(self):
        result = self.calculate()

        self.assertEqual(result["hp"], self.boss.max_hp)
        self.assertEqual(result["source"], "fallback")

    def test_auto_hp_disabled(self):
        self.snapshot(40)
        self.boss.auto_hp_enabled = False

        result = self.calculate()

        self.assertEqual(result["hp"], self.boss.max_hp)
        self.assertEqual(result["source"], "manual")

    def test_official_summon(self):
        peak = self.snapshot(80)

        raid = summon_raid_boss(user=None)

        self.assertEqual(raid.max_hp, 20_000_000_000)
        self.assertEqual(raid.current_hp, raid.max_hp)
        self.assertEqual(raid.hp_calculation_source, "automatic")
        self.assertEqual(raid.peak_active_player_count, 80)
        self.assertEqual(raid.peak_activity_at, peak.recorded_at)
        self.assertEqual(raid.applied_hp_per_player, 250_000_000)
        self.assertEqual(raid.applied_hp_min, 1_000_000_000)
        self.assertEqual(raid.applied_hp_max, 1_000_000_000_000)

        for part in raid.parts.select_related("part"):
            expected = max(
                1,
                raid.max_hp * part.part.hp_ratio // 100,
            )
            self.assertEqual(part.max_hp, expected)
            self.assertEqual(part.current_hp, expected)

    def test_test_summon_ignores_auto_hp(self):
        self.snapshot(80)

        raid = summon_raid_boss(
            user=None,
            max_hp=123456,
            is_test=True,
        )

        self.assertEqual(raid.max_hp, 123456)
        self.assertEqual(raid.hp_calculation_source, "test")
        self.assertIsNone(raid.peak_active_player_count)

    def test_official_custom_hp_rejected(self):
        with self.assertRaises(RaidError):
            summon_raid_boss(user=None, max_hp=123456)

    def test_active_raid_hp_is_fixed(self):
        self.snapshot(40)
        raid = summon_raid_boss(user=None)

        original_hp = raid.max_hp

        self.snapshot(100, minutes=1)

        update_raid_auto_hp_settings(
            **{
                **self.settings,
                "per_player": 500_000_000,
            }
        )

        raid.refresh_from_db()

        self.assertEqual(raid.max_hp, original_hp)
        self.assertEqual(raid.current_hp, original_hp)
        self.assertEqual(raid.peak_active_player_count, 40)
        self.assertEqual(raid.applied_hp_per_player, 250_000_000)

    def test_invalid_settings_rejected(self):
        invalid_settings = (
            {"enabled": "true"},
            {"per_player": 0},
            {"per_player": -1},
            {"per_player": True},
            {"per_player": 1.5},
            {"per_player": "100"},
            {"minimum": 0},
            {"maximum": 10**15 + 1},
            {"minimum": 10**13},
        )

        for changes in invalid_settings:
            with self.subTest(changes=changes):
                with self.assertRaises(RaidError):
                    update_raid_auto_hp_settings(
                        **{**self.settings, **changes}
                    )

        self.boss.refresh_from_db()

        self.assertTrue(self.boss.auto_hp_enabled)
        self.assertEqual(self.boss.hp_per_active_player, 250_000_000)
        self.assertEqual(self.boss.auto_hp_min, 1_000_000_000)
        self.assertEqual(self.boss.auto_hp_max, 1_000_000_000_000)

    def test_invalid_calculation_limits(self):
        self.boss.auto_hp_min = self.boss.auto_hp_max + 1

        with self.assertRaises(ValueError):
            self.calculate()
