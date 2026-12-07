from django.test import TestCase

from .models import RaidBoss
from .services import (
    RaidError,
    RAID_EDITABLE_STATS,
    summon_raid_boss,
    cancel_raid_boss,
    update_raid_master_stats,
)


class RaidMasterStatEditTests(TestCase):

    def setUp(self):
        self.boss = RaidBoss.objects.get(
            code="acherodia"
        )

    def make_stats(self, **changes):
        stats = {
            field: getattr(self.boss, field)
            for field in RAID_EDITABLE_STATS
        }
        stats.update(changes)
        return stats

    def test_master_update(self):
        stats = self.make_stats(
            max_hp=20_000_000_000,
            max_mp=20_000_000,
            strength=500000,
            intelligence=600000,
            dexterity=100000,
            agility=80000,
            vitality=500000,
            luck=20000,
        )

        update_raid_master_stats(stats)

        self.boss.refresh_from_db()

        for field, value in stats.items():
            self.assertEqual(
                getattr(self.boss, field),
                value,
            )

    def test_next_official_summon_uses_new_stats(self):
        stats = self.make_stats(
            max_hp=20_000_000_000,
            strength=500000,
        )

        update_raid_master_stats(stats)

        raid = summon_raid_boss(user=None)

        for field, value in stats.items():
            self.assertEqual(
                getattr(raid, field),
                value,
            )

        self.assertEqual(
            raid.current_hp,
            stats["max_hp"],
        )

    def test_next_test_summon_uses_new_stats(self):
        stats = self.make_stats(
            strength=500000,
            agility=80000,
        )

        update_raid_master_stats(stats)

        raid = summon_raid_boss(
            user=None,
            is_test=True,
        )

        for field, value in stats.items():
            self.assertEqual(
                getattr(raid, field),
                value,
            )

    def test_active_official_raid_unchanged(self):
        raid = summon_raid_boss(user=None)

        original = {
            field: getattr(raid, field)
            for field in RAID_EDITABLE_STATS
        }

        update_raid_master_stats(
            self.make_stats(
                max_hp=20_000_000_000,
                strength=500000,
            )
        )

        raid.refresh_from_db()

        for field, value in original.items():
            self.assertEqual(
                getattr(raid, field),
                value,
            )

        self.assertEqual(
            raid.current_hp,
            original["max_hp"],
        )

    def test_active_test_raid_unchanged(self):
        raid = summon_raid_boss(
            user=None,
            is_test=True,
        )

        original = {
            field: getattr(raid, field)
            for field in RAID_EDITABLE_STATS
        }

        update_raid_master_stats(
            self.make_stats(
                max_hp=20_000_000_000,
                strength=500000,
            )
        )

        raid.refresh_from_db()

        for field, value in original.items():
            self.assertEqual(
                getattr(raid, field),
                value,
            )

    def test_resummon_uses_new_master(self):
        raid = summon_raid_boss(
            user=None,
            is_test=True,
        )

        update_raid_master_stats(
            self.make_stats(strength=500000)
        )

        cancel_raid_boss(raid.pk)

        new_raid = summon_raid_boss(
            user=None,
            is_test=True,
        )

        self.assertEqual(
            new_raid.strength,
            500000,
        )

        raid.refresh_from_db()

        self.assertEqual(
            raid.strength,
            self.boss.strength,
        )

    def test_invalid_values_rejected(self):
        original = self.make_stats()

        for changes in (
            {"max_hp": 0},
            {"strength": -1},
            {"strength": 10**15 + 1},
            {"strength": True},
            {"strength": 1.5},
            {"strength": "500000"},
        ):
            with self.subTest(changes=changes):
                with self.assertRaises(RaidError):
                    update_raid_master_stats(
                        self.make_stats(**changes)
                    )

        self.boss.refresh_from_db()

        for field, value in original.items():
            self.assertEqual(
                getattr(self.boss, field),
                value,
            )

    def test_missing_field_rejected(self):
        stats = self.make_stats()
        del stats["strength"]

        with self.assertRaises(RaidError):
            update_raid_master_stats(stats)

    def test_unknown_field_rejected(self):
        stats = self.make_stats()
        stats["is_enabled"] = False

        with self.assertRaises(RaidError):
            update_raid_master_stats(stats)
