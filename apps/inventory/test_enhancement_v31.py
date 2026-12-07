from unittest.mock import patch

from django.db import DataError, IntegrityError, connection, transaction
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import Character, User
from apps.achievements.models import AchievementStats, CharacterAchievement
from apps.battle.arena_engine import ArenaBattleEngine
from apps.battle.engine.character_stats import get_character_battle_status
from apps.battle.models import ArenaState, Enemy
from apps.battle.services import BattleEngine
from apps.raid.balance import boost_raid_stat
from apps.raid.engine import RaidBattleEngine
from apps.raid.services import summon_raid_boss

from .enhancement import calculate_equipment_battle_power
from .models import Equipment, InventoryItem, Item, OwnedEquipment
from .services import synthesize_equipments
from .test_synthesis_material_selection import selection


class EnhancementV31Tests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user(user_id="enhancement-v31", email="enhancement@example.invalid")
        cls.player = Character.objects.create(
            user=cls.user, name="強化検証", race="dwarf", job="priest",
            strength=101, gold=100, daily_synthesis_count=3,
            last_synthesis_date=timezone.localdate(),
        )
        cls.rival = Character.objects.create(
            user=User.objects.create_user(user_id="enhancement-opponent", email="opponent@example.invalid"),
            name="強化検証の相手",
        )
        cls.sword = Equipment.objects.get(item__name="欠けた鉄剣")
        cls.guarantee_item = Item.objects.get(name="合成成功保証書")

    def materials(self, level, *, count=3, first_effect=""):
        power = calculate_equipment_battle_power(self.sword.rank, level)
        return OwnedEquipment.objects.bulk_create([
            OwnedEquipment(
                character=self.player, equipment=self.sword, enhancement_level=level,
                battle_power=power, special_effect=first_effect if index == 0 else "",
            )
            for index in range(count)
        ])

    def test_real_synthesis_draws_across_plus_twelve_boundary(self):
        cases = (
            (12, 31, "success", 13, 20050),
            (11, 98.5, "great_success", 13, 20050),
            (10, 99, "super_success", 13, 20050),
            (10, 29.99, "failure", None, None),
        )
        for level, roll, outcome, expected_level, expected_power in cases:
            with self.subTest(outcome=outcome):
                materials = self.materials(level, first_effect="poison")
                with (
                    patch("apps.inventory.services.random.uniform", return_value=roll),
                    patch("apps.inventory.services.random.random", return_value=0.01),
                ):
                    result = synthesize_equipments(self.player, materials)
                self.assertEqual(result["result"], outcome)
                self.assertFalse(OwnedEquipment.objects.filter(pk__in=[item.pk for item in materials]).exists())
                if expected_level is None:
                    self.assertIsNone(result["equipment"])
                else:
                    owned = OwnedEquipment.objects.get(pk=result["equipment"].pk)
                    self.assertEqual((owned.enhancement_level, owned.battle_power, owned.special_effect),
                                     (expected_level, expected_power, "poison"))
        self.player.refresh_from_db()
        self.assertEqual((self.player.gold, self.player.daily_synthesis_count), (60, 7))
        self.assertTrue(CharacterAchievement.objects.filter(
            character=self.player, achievement__code="equipment_12",
        ).exists())

    def test_storable_limit_and_guaranteed_overflow(self):
        _, limit = connection.ops.integer_field_range("PositiveBigIntegerField")
        max_level = 12 + (limit - 13881) // 6169
        guarantees = InventoryItem.objects.create(character=self.player, item=self.guarantee_item, quantity=2)
        result = synthesize_equipments(self.player, self.materials(max_level - 1), use_guarantee=True)
        owned = OwnedEquipment.objects.get(pk=result["equipment"].pk)
        self.assertEqual(owned.enhancement_level, max_level)
        self.assertEqual(owned.battle_power, 13881 + (max_level - 12) * 6169)
        self.assertEqual(AchievementStats.objects.get(character=self.player).max_enhancement_level, max_level)
        self.assertEqual(owned.get_stat_bonus("strength"), owned.battle_power * 44 // 100)

        materials = self.materials(max_level)
        with self.assertRaisesMessage(ValueError, "データベースの保存可能範囲を超えます"):
            synthesize_equipments(self.player, materials, use_guarantee=True)
        self.player.refresh_from_db()
        guarantees.refresh_from_db()
        self.assertEqual((self.player.gold, self.player.daily_synthesis_count, guarantees.quantity), (90, 4, 1))
        self.assertEqual(OwnedEquipment.objects.filter(pk__in=[item.pk for item in materials]).count(), 3)
        self.assertEqual(AchievementStats.objects.get(character=self.player).synthesis_count, 1)

    def test_postgresql_accepts_bigint_limit_and_rejects_invalid_values(self):
        owned = self.materials(0, count=1)[0]
        OwnedEquipment.objects.filter(pk=owned.pk).update(battle_power=2**63 - 1)
        owned.refresh_from_db()
        self.assertEqual(owned.battle_power, 2**63 - 1)
        for invalid, error in ((2**63, DataError), (-1, IntegrityError)):
            with self.subTest(invalid=invalid), self.assertRaises(error), transaction.atomic():
                OwnedEquipment.objects.filter(pk=owned.pk).update(battle_power=invalid)
        owned.refresh_from_db()
        self.assertEqual(owned.battle_power, 2**63 - 1)

    def test_bulk_individual_overflow_rolls_back_prior_success(self):
        max_level = 12 + (2**63 - 1 - 13881) // 6169
        materials = self.materials(max_level - 1, count=6, first_effect="poison")
        before = list(self.player.owned_equipments.order_by("pk").values())
        self.client.force_login(self.user)
        with patch("apps.inventory.services.random.uniform", side_effect=(70, 98.5)):
            response = self.client.post(reverse("inventory:synthesis"), selection(materials, 2), follow=True)
        self.assertContains(response, "データベースの保存可能範囲を超えます")
        self.assertEqual(list(self.player.owned_equipments.order_by("pk").values()), before)
        self.player.refresh_from_db()
        self.assertEqual((self.player.gold, self.player.daily_synthesis_count), (100, 3))
        self.assertFalse(AchievementStats.objects.filter(character=self.player, synthesis_count__gt=0).exists())
        self.assertFalse(CharacterAchievement.objects.filter(character=self.player).exists())

    def test_synthesized_power_reaches_battle_engines_and_pages(self):
        bare_power = get_character_battle_status(self.player)["battle_power"]
        materials = self.materials(12)
        self.client.force_login(self.user)
        with patch("apps.inventory.services.random.uniform", return_value=31):
            response = self.client.post(reverse("inventory:synthesis"), {
                "equipment_ids": [item.pk for item in materials],
            })
        self.assertEqual(response.status_code, 302)
        owned = self.player.owned_equipments.get()
        self.assertEqual((owned.enhancement_level, owned.battle_power), (13, 20050))
        inventory = self.client.get(reverse("inventory:inventory"))
        self.assertContains(inventory, 'data-power="20050"')
        self.assertContains(inventory, "8822")
        self.assertEqual(get_character_battle_status(self.player)["battle_power"], bare_power)
        self.client.post(reverse("inventory:equip_equipment", args=[owned.pk]))

        expected_strength = 101 + 8822  # 20050 × 80% × 55%
        for is_boss in (False, True):
            battle = BattleEngine(self.player, Enemy(name="装備強化の敵", is_boss=is_boss))
            self.assertEqual(battle.get_player_stat("strength"), expected_strength)

        states = [ArenaState(current_hp=5, current_mp=5) for _ in range(2)]
        challenger = ArenaBattleEngine(self.player, self.rival, *states).challenger_actor
        defender = ArenaBattleEngine(self.rival, self.player, *states).defender_actor
        self.assertEqual(challenger.get_player_stat("strength"), expected_strength)
        self.assertEqual(defender.get_player_stat("strength"), expected_strength)

        raid = RaidBattleEngine(self.player, summon_raid_boss(user=self.user), ["war_god", "abyss_eye", "limit_break"])
        self.assertEqual(raid.get_player_stat("strength"), boost_raid_stat(expected_strength, "strength") * 4)
        pages = [self.client.get(reverse("home")), self.client.get(reverse("accounts:profile"))]
        self.client.force_login(self.rival.user)
        pages.append(self.client.get(reverse("player_detail", args=[self.player.pk])))
        for page in pages:
            status = page.context["battle_status"]
            strength = next(row["value"] for row in status["stats"] if row["label"] == "STR")
            self.assertEqual(strength, expected_strength)
            self.assertEqual(status["battle_power"], bare_power + 16040)

        self.client.force_login(self.user)
        self.client.post(reverse("inventory:unequip_equipment", args=[owned.pk]))
        self.assertEqual(get_character_battle_status(self.player)["battle_power"], bare_power)
