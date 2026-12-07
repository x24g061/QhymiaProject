from django.test import TestCase

from .models import RaidBoss
from .phases import get_effective_boss_stats
from .services import (
    RaidError,
    RAID_EDITABLE_STATS,
    summon_raid_boss,
    cancel_raid_boss,
    update_raid_boss_stats,
)


class RaidStatEditTests(TestCase):

    def setUp(self):
        self.boss = RaidBoss.objects.get(
            code="acherodia"
        )

        self.raid = summon_raid_boss(
            user=None,
            is_test=True,
        )

    def make_stats(self, **changes):
        stats = {
            field: getattr(self.raid, field)
            for field in RAID_EDITABLE_STATS
        }

        stats.update(changes)
        return stats

    def test_summon_copies_master_stats(self):
        for field in RAID_EDITABLE_STATS:
            self.assertEqual(
                getattr(self.raid, field),
                getattr(self.boss, field),
            )

    def test_update_test_raid(self):
        stats = self.make_stats(
            strength=500000,
            intelligence=600000,
            agility=80000,
            max_mp=20000000,
        )

        update_raid_boss_stats(
            self.raid.pk, stats
        )

        self.raid.refresh_from_db()

        for field, value in stats.items():
            self.assertEqual(
                getattr(self.raid, field),
                value,
            )

    def test_official_raid_rejected(self):
        cancel_raid_boss(self.raid.pk)

        self.raid = summon_raid_boss(
            user=None,
            is_test=False,
        )

        with self.assertRaises(RaidError):
            update_raid_boss_stats(
                self.raid.pk,
                self.make_stats(strength=500000),
            )

        self.raid.refresh_from_db()
        self.assertEqual(
            self.raid.strength,
            self.boss.strength,
        )

    def test_body_hp_ratio_preserved(self):
        self.raid.current_hp = (
            self.raid.max_hp // 2
        )

        self.raid.save(
            update_fields=["current_hp"]
        )

        new_hp = self.raid.max_hp * 2

        update_raid_boss_stats(
            self.raid.pk,
            self.make_stats(max_hp=new_hp),
        )

        self.raid.refresh_from_db()

        self.assertEqual(
            self.raid.max_hp, new_hp
        )

        self.assertEqual(
            self.raid.current_hp, new_hp // 2
        )

    def test_part_hp_ratio_preserved(self):
        part = self.raid.parts.first()

        part.current_hp = part.max_hp // 2
        part.save(update_fields=["current_hp"])

        old_max = part.max_hp
        old_current = part.current_hp

        update_raid_boss_stats(
            self.raid.pk,
            self.make_stats(
                max_hp=self.raid.max_hp * 2
            ),
        )

        part.refresh_from_db()

        self.assertEqual(
            part.max_hp, old_max * 2
        )

        self.assertEqual(
            part.current_hp, old_current * 2
        )

    def test_broken_part_stays_broken(self):
        part = self.raid.parts.first()

        part.current_hp = 0
        part.save(update_fields=["current_hp"])

        update_raid_boss_stats(
            self.raid.pk,
            self.make_stats(
                max_hp=self.raid.max_hp * 2
            ),
        )

        part.refresh_from_db()

        self.assertEqual(part.current_hp, 0)
        self.assertTrue(part.is_broken)

    def test_master_unchanged(self):
        original = {
            field: getattr(self.boss, field)
            for field in RAID_EDITABLE_STATS
        }

        update_raid_boss_stats(
            self.raid.pk,
            self.make_stats(strength=500000),
        )

        self.boss.refresh_from_db()

        for field, value in original.items():
            self.assertEqual(
                getattr(self.boss, field),
                value,
            )

    def test_negative_stat_rejected(self):
        with self.assertRaises(RaidError):
            update_raid_boss_stats(
                self.raid.pk,
                self.make_stats(strength=-1),
            )

    def test_zero_max_hp_rejected(self):
        with self.assertRaises(RaidError):
            update_raid_boss_stats(
                self.raid.pk,
                self.make_stats(max_hp=0),
            )

    def test_overflow_stat_rejected(self):
        with self.assertRaises(RaidError):
            update_raid_boss_stats(
                self.raid.pk,
                self.make_stats(strength=10**15 + 1),
            )

    def test_missing_stat_rejected(self):
        stats = self.make_stats()
        del stats["strength"]

        with self.assertRaises(RaidError):
            update_raid_boss_stats(
                self.raid.pk, stats
            )

    def test_cancelled_raid_rejected(self):
        cancel_raid_boss(self.raid.pk)

        with self.assertRaises(RaidError):
            update_raid_boss_stats(
                self.raid.pk,
                self.make_stats(strength=500000),
            )

    def test_effective_stats_updated(self):
        update_raid_boss_stats(
            self.raid.pk,
            self.make_stats(strength=500000),
        )

        self.raid.refresh_from_db()

        stats = get_effective_boss_stats(
            self.raid
        )

        self.assertEqual(
            stats["strength"], 500000
        )

    def test_master_change_does_not_affect_session(self):
        original = self.raid.strength

        self.boss.strength = original * 10

        self.boss.save(
            update_fields=["strength"]
        )

        self.raid.refresh_from_db()

        stats = get_effective_boss_stats(
            self.raid
        )

        self.assertEqual(
            stats["strength"], original
        )
