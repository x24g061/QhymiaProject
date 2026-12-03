from django.test import TestCase

from .models import RaidSession
from .services import (
    RaidError,
    summon_raid_boss,
    heal_raid_boss,
)


class RaidHealSecurityTests(TestCase):

    def test_official_heal_rejected(self):

        raid = summon_raid_boss(user=None)

        raid.current_hp = 5_000_000_000
        raid.save(update_fields=["current_hp"])

        with self.assertRaises(RaidError):
            heal_raid_boss(raid.pk)

        raid.refresh_from_db()

        self.assertEqual(
            raid.current_hp,
            5_000_000_000,
        )

        self.assertEqual(
            raid.status,
            RaidSession.Status.ACTIVE,
        )

    def test_test_summon_heal_allowed(self):

        raid = summon_raid_boss(
            user=None,
            max_hp=1000,
            is_test=True,
        )

        raid.current_hp = 500
        raid.save(update_fields=["current_hp"])

        heal_raid_boss(raid.pk)

        raid.refresh_from_db()

        self.assertEqual(raid.current_hp, 1000)

    def test_heal_preserves_broken_parts(self):

        raid = summon_raid_boss(
            user=None,
            max_hp=1000,
            is_test=True,
        )

        part = raid.parts.get(
            part__code="abyss_eye"
        )

        from django.utils import timezone

        part.current_hp = 0
        part.broken_at = timezone.now()
        part.save(
            update_fields=["current_hp", "broken_at"]
        )

        raid.current_hp = 500
        raid.save(update_fields=["current_hp"])

        heal_raid_boss(raid.pk)

        raid.refresh_from_db()
        part.refresh_from_db()

        self.assertEqual(raid.current_hp, 1000)
        self.assertEqual(part.current_hp, 0)
        self.assertIsNotNone(part.broken_at)
