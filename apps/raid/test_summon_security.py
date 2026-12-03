from django.test import TestCase

from .models import RaidBoss, RaidSession
from .services import RaidError, summon_raid_boss


class RaidSummonSecurityTests(TestCase):

    def test_official_custom_hp_rejected(self):
        for hp in (
            1,
            100,
            10_000_000_000,
            10**15,
        ):
            with self.subTest(hp=hp):
                with self.assertRaises(RaidError):
                    summon_raid_boss(
                        user=None,
                        max_hp=hp,
                        is_test=False,
                    )

        self.assertFalse(
            RaidSession.objects.exists()
        )

    def test_invalid_custom_hp_rejected(self):
        for hp in (
            True,
            False,
            0,
            -1,
            1.5,
            "100",
            10**15 + 1,
        ):
            with self.subTest(hp=hp):
                with self.assertRaises(RaidError):
                    summon_raid_boss(
                        user=None,
                        max_hp=hp,
                        is_test=True,
                    )

        self.assertFalse(
            RaidSession.objects.exists()
        )

    def test_official_uses_master_hp(self):
        boss = RaidBoss.objects.get(
            code="acherodia"
        )

        raid = summon_raid_boss(user=None)

        self.assertFalse(raid.is_test)
        self.assertEqual(
            raid.max_hp,
            boss.max_hp,
        )
        self.assertEqual(
            raid.max_hp,
            10_000_000_000,
        )

    def test_test_summon_accepts_custom_hp(self):
        raid = summon_raid_boss(
            user=None,
            max_hp=100,
            is_test=True,
        )

        self.assertTrue(raid.is_test)
        self.assertEqual(raid.max_hp, 100)
        self.assertEqual(raid.current_hp, 100)
        self.assertEqual(raid.parts.count(), 5)

    def test_test_summon_upper_limit(self):
        raid = summon_raid_boss(
            user=None,
            max_hp=10**15,
            is_test=True,
        )

        self.assertTrue(raid.is_test)
        self.assertEqual(
            raid.max_hp,
            10**15,
        )

    def test_test_summon_default_hp(self):
        raid = summon_raid_boss(
            user=None,
            is_test=True,
        )

        self.assertTrue(raid.is_test)
        self.assertEqual(
            raid.max_hp,
            10_000_000_000,
        )
