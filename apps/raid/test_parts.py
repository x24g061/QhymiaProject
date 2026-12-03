from django.test import TestCase
from django.utils import timezone

from .services import (
    summon_raid_boss,
    cancel_raid_boss,
    RaidError,
)

from .part_effects import (
    get_part_effects,
    is_core_unlocked,
    is_part_attackable,
)


class RaidPartTests(TestCase):

    def setUp(self):
        self.raid = summon_raid_boss(user=None)

    def break_part(self, code):

        self.raid.parts.filter(
            part__code=code,
        ).update(
            current_hp=0,
            broken_at=timezone.now(),
        )

    def test_summon_creates_five_parts(self):

        self.assertEqual(
            self.raid.parts.count(), 5
        )

    def test_part_hp_ratio(self):

        expected = {
            "abyss_eye": 1_000_000_000,
            "left_arm": 500_000_000,
            "right_arm": 500_000_000,
            "outer_shell": 1_000_000_000,
            "origin_core": 2_000_000_000,
        }

        for part in self.raid.parts.all():

            self.assertEqual(
                part.max_hp,
                expected[part.part.code],
            )

            self.assertEqual(
                part.current_hp,
                part.max_hp,
            )

    def test_custom_hp_scales_parts(self):

        cancel_raid_boss(self.raid.pk)

        raid = summon_raid_boss(
            user=None,
            max_hp=2000000000,
            is_test=True,
        )

        part = raid.parts.get(
            part__code="origin_core"
        )

        self.assertEqual(
            part.max_hp, 400000000
        )

    def test_core_initially_locked(self):

        core = self.raid.parts.get(
            part__code="origin_core"
        )

        self.assertFalse(
            is_part_attackable(core)
        )

    def test_core_unlock(self):

        for code in [
            "abyss_eye",
            "left_arm",
            "right_arm",
            "outer_shell",
        ]:
            self.break_part(code)

        self.assertTrue(
            is_core_unlocked(self.raid)
        )

    def test_eye_break(self):

        self.break_part("abyss_eye")

        effects = get_part_effects(self.raid)

        self.assertEqual(
            effects["intelligence_percent"], 70
        )

        self.assertEqual(
            effects["dexterity_percent"], 50
        )

        self.assertIn(
            "chrono_erosion",
            effects["disabled_skills"],
        )

    def test_both_arms_broken(self):

        self.break_part("left_arm")
        self.break_part("right_arm")

        effects = get_part_effects(self.raid)

        self.assertEqual(
            effects["strength_percent"], 60
        )

        self.assertIn(
            "abyss_claw",
            effects["disabled_skills"],
        )

    def test_shell_break(self):

        self.break_part("outer_shell")

        effects = get_part_effects(self.raid)

        self.assertEqual(
            effects["vitality_percent"], 70
        )

        self.assertIn(
            "anomaly_shield",
            effects["disabled_skills"],
        )

    def test_all_parts_broken(self):

        for code in [
            "abyss_eye",
            "left_arm",
            "right_arm",
            "outer_shell",
            "origin_core",
        ]:
            self.break_part(code)

        effects = get_part_effects(self.raid)

        self.assertEqual(
            effects["damage_taken_percent"], 150
        )

        self.assertEqual(
            effects["ultimate_power_percent"], 50
        )

    def test_duplicate_summon_rejected(self):

        with self.assertRaises(RaidError):
            summon_raid_boss(user=None)

    def test_broken_part_not_attackable(self):

        self.break_part("left_arm")

        part = self.raid.parts.get(
            part__code="left_arm"
        )

        self.assertFalse(
            is_part_attackable(part)
        )

    def test_cancelled_part_not_attackable(self):

        cancel_raid_boss(self.raid.pk)

        part = self.raid.parts.get(
            part__code="left_arm"
        )

        self.assertFalse(
            is_part_attackable(part)
        )
