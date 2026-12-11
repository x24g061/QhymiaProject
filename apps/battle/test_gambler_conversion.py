from types import SimpleNamespace

from django.test import SimpleTestCase, TestCase

from apps.accounts.models import Character, User
from apps.battle.engine.character_stats import (
    GAMBLER_EQUIPMENT_LUCK_CONVERSION_PERCENT,
    get_equipment_stat_bonus,
    get_character_base_combat_stat,
    get_character_battle_max_resource,
)
from apps.inventory.models import Equipment, OwnedEquipment


OTHER_STATS = (
    "strength",
    "intelligence",
    "dexterity",
    "agility",
    "vitality",
)


class FakeEquipment:

    special_effect = ""

    def __init__(self, **bonuses):
        self.bonuses = bonuses

    def get_stat_bonus(self, stat_name):
        return self.bonuses.get(stat_name, 0)


class GamblerConversionTests(SimpleTestCase):

    def setUp(self):
        self.character = SimpleNamespace(
            job="gambler",
            race="human",
            luck=100,
            strength=1000,
            intelligence=1000,
            dexterity=1000,
            agility=1000,
            vitality=1000,
            max_hp=500,
            max_mp=100,
        )

    def bonus(self, items, stat="luck"):
        return get_equipment_stat_bonus(
            self.character,
            stat,
            equipped_items=items,
        )

    def test_conversion_percent(self):
        self.assertEqual(
            GAMBLER_EQUIPMENT_LUCK_CONVERSION_PERCENT,
            0.25,
        )

    def test_simulation_conversion_override(self):
        from unittest.mock import patch
        from apps.battle.engine import character_stats

        items = [
            FakeEquipment(luck=100, strength=1000)
        ]

        self.assertEqual(self.bonus(items), 102)

        for percent in (
            0, 10, 12, 14, 15, 16, 17, 18,
            20, 30, 40, 50,
        ):
            with self.subTest(percent=percent):
                with patch.object(
                    character_stats,
                    "GAMBLER_EQUIPMENT_LUCK_CONVERSION_PERCENT",
                    percent,
                ):
                    self.assertEqual(
                        self.bonus(items),
                        100 + 1000 * percent // 100,
                    )

                self.assertEqual(self.bonus(items), 102)

    def test_basic_conversion(self):
        items = [
            FakeEquipment(
                luck=100,
                strength=200,
                intelligence=200,
                dexterity=200,
                agility=200,
                vitality=200,
            )
        ]

        self.assertEqual(self.bonus(items), 102)

    def test_fraction_is_truncated(self):
        items = [
            FakeEquipment(luck=10, strength=99)
        ]

        self.assertEqual(self.bonus(items), 10)

    def test_conversion_boundaries(self):
        for value, expected in (
            (0, 0),
            (399, 0),
            (400, 1),
            (799, 1),
            (800, 2),
            (1000, 2),
            (1000000000000000400, 2500000000000001),
        ):
            with self.subTest(value=value):
                result = self.bonus([
                    FakeEquipment(strength=value)
                ])
                self.assertEqual(result, expected)
                self.assertIsInstance(result, int)

    def test_conversion_aggregates_before_truncation(self):
        items = [
            FakeEquipment(strength=199),
            FakeEquipment(vitality=201),
        ]
        self.assertEqual(self.bonus(items), 1)

    def test_no_equipment(self):
        self.assertEqual(self.bonus([]), 0)

    def test_multiple_equipment(self):
        items = [
            FakeEquipment(luck=10, strength=3),
            FakeEquipment(luck=20, vitality=3),
        ]

        self.assertEqual(self.bonus(items), 30)

    def test_existing_seven_jobs_unchanged(self):
        items = [
            FakeEquipment(luck=100, strength=1000)
        ]

        for job in (
            "grappler",
            "warrior",
            "hunter",
            "wizard",
            "priest",
            "wanderer",
            "assassin",
        ):
            with self.subTest(job=job):
                self.character.job = job
                self.assertEqual(self.bonus(items), 100)

    def test_other_stats_unchanged(self):
        items = [
            FakeEquipment(
                **{stat: 200 for stat in OTHER_STATS}
            )
        ]

        for stat in OTHER_STATS:
            with self.subTest(stat=stat):
                self.assertEqual(
                    self.bonus(items, stat),
                    200,
                )

    def test_character_stats_not_converted(self):
        self.assertEqual(self.bonus([]), 0)

        luck = get_character_base_combat_stat(
            self.character,
            "luck",
            equipped_items=[],
        )

        self.assertAlmostEqual(
            luck,
            100 * 1.10 * 1.15,
        )

    def test_job_and_race_modifiers(self):
        items = [
            FakeEquipment(luck=100, strength=1000)
        ]

        luck = get_character_base_combat_stat(
            self.character,
            "luck",
            equipped_items=items,
        )

        self.assertAlmostEqual(
            luck,
            (100 + 100 + 2) * 1.10 * 1.15,
        )

    def test_hp_mp_unchanged(self):
        items = [
            FakeEquipment(strength=10000)
        ]

        for resource in ("hp", "mp"):
            with self.subTest(resource=resource):
                before = get_character_battle_max_resource(
                    self.character,
                    resource,
                    equipped_items=[],
                )

                after = get_character_battle_max_resource(
                    self.character,
                    resource,
                    equipped_items=items,
                )

                self.assertEqual(before, after)


class GamblerConversionDatabaseTests(TestCase):

    def test_unequipped_equipment_excluded(self):
        user = User.objects.create_user(
            user_id="gambler-conversion",
            email="gambler-conversion@example.invalid",
        )

        character = Character.objects.create(
            user=user,
            name="LUK変換検証",
            race="human",
            job="gambler",
            luck=100,
        )

        equipment = Equipment.objects.get(
            item__name="欠けた鉄剣"
        )

        owned = OwnedEquipment.objects.create(
            character=character,
            equipment=equipment,
            enhancement_level=0,
            battle_power=10000,
            is_equipped=False,
            special_effect="",
        )

        self.assertEqual(
            get_equipment_stat_bonus(character, "luck"),
            0,
        )

        owned.is_equipped = True
        owned.save(update_fields=["is_equipped"])

        expected = (
            owned.get_stat_bonus("luck")
            + sum(
                owned.get_stat_bonus(stat)
                for stat in OTHER_STATS
            ) // 400
        )

        self.assertGreater(expected, 0)

        self.assertEqual(
            get_equipment_stat_bonus(character, "luck"),
            expected,
        )
