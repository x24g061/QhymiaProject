from django.test import SimpleTestCase, TestCase

from .phases import (
    get_raid_phase,
    get_available_raid_skills,
    get_effective_boss_stats,
)

from .services import summon_raid_boss


class RaidPhaseTests(SimpleTestCase):

    def test_phase_boundaries(self):

        cases = [
            (100, 1),
            (76, 1),
            (75, 2),
            (51, 2),
            (50, 3),
            (26, 3),
            (25, 4),
            (11, 4),
            (10, 5),
            (1, 5),
        ]

        for hp, expected in cases:

            with self.subTest(hp=hp):

                self.assertEqual(
                    get_raid_phase(hp, 100).number,
                    expected,
                )

    def test_phase_multipliers(self):

        cases = [
            (100, 100),
            (75, 125),
            (50, 150),
            (25, 200),
            (10, 300),
        ]

        for hp, expected in cases:

            self.assertEqual(
                get_raid_phase(
                    hp, 100
                ).stat_percent,
                expected,
            )

    def test_phase_one_skills(self):

        phase = get_raid_phase(100, 100)

        self.assertEqual(
            len(phase.skill_codes), 2
        )

    def test_final_phase_skills(self):

        phase = get_raid_phase(10, 100)

        self.assertEqual(
            len(phase.skill_codes), 6
        )

    def test_disabled_skills(self):

        phase = get_raid_phase(10, 100)

        skills = get_available_raid_skills(
            phase,
            {
                "disabled_skills": {
                    "abyss_claw",
                    "life_devour",
                }
            },
        )

        self.assertNotIn("abyss_claw", skills)
        self.assertNotIn("life_devour", skills)
        self.assertIn("world_eclipse", skills)

    def test_invalid_max_hp(self):

        with self.assertRaises(ValueError):
            get_raid_phase(0, 0)

    def test_invalid_current_hp(self):

        with self.assertRaises(ValueError):
            get_raid_phase(101, 100)


class RaidEffectiveStatsTests(TestCase):

    def setUp(self):
        self.raid = summon_raid_boss(user=None)

    def test_initial_stats(self):

        stats = get_effective_boss_stats(self.raid)

        self.assertEqual(
            stats["strength"], 100000
        )

    def test_final_phase_stats(self):

        self.raid.current_hp = (
            self.raid.max_hp // 10
        )

        self.raid.save(
            update_fields=["current_hp"]
        )

        stats = get_effective_boss_stats(self.raid)

        self.assertEqual(
            stats["strength"], 300000
        )

    def test_part_and_phase_combined(self):

        self.raid.current_hp = (
            self.raid.max_hp // 10
        )

        self.raid.save(
            update_fields=["current_hp"]
        )

        self.raid.parts.filter(
            part__code__in=[
                "left_arm",
                "right_arm",
            ]
        ).update(current_hp=0)

        stats = get_effective_boss_stats(self.raid)

        self.assertEqual(
            stats["strength"], 180000
        )

    def test_boss_master_unchanged(self):

        get_effective_boss_stats(self.raid)

        self.raid.boss.refresh_from_db()

        self.assertEqual(
            self.raid.boss.strength, 100000
        )
