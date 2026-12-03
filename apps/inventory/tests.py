from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.db.models.deletion import ProtectedError
from django.test import SimpleTestCase, TestCase
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import Character
from unittest.mock import patch

from .models import (
    InventoryItem,
    Item,
    Equipment,
    OwnedEquipment,
)

from .services import (
    equip_item,
    unequip_item,
    validate_synthesis_equipments,
    synthesize_equipments,
    calculate_equipment_battle_power,
)

User = get_user_model()


class ItemModelTests(TestCase):
    def test_item_can_be_created(self):
        item = Item.objects.create(
            name="回復薬",
            description="HPを回復する薬",
            category=Item.Category.CONSUMABLE,
            buy_price=100,
            sell_price=50,
            is_usable=True,
        )

        self.assertEqual(item.name, "回復薬")
        self.assertEqual(item.category, Item.Category.CONSUMABLE)
        self.assertEqual(item.buy_price, 100)
        self.assertEqual(item.sell_price, 50)
        self.assertTrue(item.is_usable)

    def test_item_string_is_name(self):
        item = Item.objects.create(
            name="鉄鉱石",
            category=Item.Category.MATERIAL,
        )

        self.assertEqual(str(item), "鉄鉱石")

    def test_item_name_must_be_unique(self):
        Item.objects.create(
            name="回復薬",
            category=Item.Category.CONSUMABLE,
        )

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Item.objects.create(
                    name="回復薬",
                    category=Item.Category.CONSUMABLE,
                )


class InventoryItemModelTests(TestCase):
    def setUp(self):
        self.user = User.objects.create(user_id="inventory_user")
        self.character = Character.objects.create(
            user=self.user,
            name="所持品テスト",
        )
        self.item = Item.objects.create(
            name="回復薬",
            category=Item.Category.CONSUMABLE,
            is_usable=True,
        )

    def test_inventory_item_can_be_created(self):
        inventory_item = InventoryItem.objects.create(
            character=self.character,
            item=self.item,
            quantity=3,
        )

        self.assertEqual(inventory_item.character, self.character)
        self.assertEqual(inventory_item.item, self.item)
        self.assertEqual(inventory_item.quantity, 3)

    def test_default_quantity_is_one(self):
        inventory_item = InventoryItem.objects.create(
            character=self.character,
            item=self.item,
        )

        self.assertEqual(inventory_item.quantity, 1)

    def test_inventory_item_string(self):
        inventory_item = InventoryItem.objects.create(
            character=self.character,
            item=self.item,
            quantity=3,
        )

        self.assertEqual(
            str(inventory_item),
            "所持品テスト - 回復薬 × 3",
        )

    def test_same_item_cannot_be_duplicated_for_character(self):
        InventoryItem.objects.create(
            character=self.character,
            item=self.item,
        )

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                InventoryItem.objects.create(
                    character=self.character,
                    item=self.item,
                )

    def test_quantity_must_be_at_least_one(self):
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                InventoryItem.objects.create(
                    character=self.character,
                    item=self.item,
                    quantity=0,
                )

    def test_inventory_is_deleted_with_character(self):
        inventory_item = InventoryItem.objects.create(
            character=self.character,
            item=self.item,
        )
        inventory_item_id = inventory_item.id

        self.character.delete()

        self.assertFalse(
            InventoryItem.objects.filter(id=inventory_item_id).exists()
        )

    def test_owned_item_cannot_be_deleted(self):
        InventoryItem.objects.create(
            character=self.character,
            item=self.item,
        )

        with self.assertRaises(ProtectedError):
            self.item.delete()


class EquipmentStatBonusTests(SimpleTestCase):
    def test_zero_and_full_allocation_have_no_minimum_bonus(self):
        master = Equipment(strength_rate=100)
        for power, strength in ((0, 0), (1, 0), (5, 4), (109, 87), (2_147_483_647, 1_717_986_917)):
            with self.subTest(power=power):
                owned = OwnedEquipment(equipment=master, battle_power=power)
                self.assertEqual(owned.get_stat_bonus("strength"), strength)
                self.assertEqual(owned.get_stat_bonus("luck"), 0)

    def test_exact_integer_boundary_with_non_binary_allocation_rate(self):
        master = Equipment(strength_rate=29, luck_rate=71)
        owned = OwnedEquipment(equipment=master, battle_power=125)
        self.assertEqual(owned.get_stat_bonus("strength"), 29)
        self.assertEqual(owned.get_stat_bonus("luck"), 71)


class EquipmentModelTests(TestCase):

    def setUp(self):

        self.user = (
            User.objects.create(
                user_id="equipment_user",
            )
        )

        self.character = (
            Character.objects.create(
                user=self.user,
                name="装備テスト",
            )
        )

        self.item = Item.objects.create(
            name="鉄の剣",
            category=Item.Category.EQUIPMENT,
        )

        self.equipment = (
            Equipment.objects.create(
                item=self.item,
                rank=Equipment.Rank.E,
                slot=Equipment.Slot.WEAPON,
                style=(
                    Equipment.Style.PHYSICAL
                ),
                base_battle_power=120,

                strength_rate=60,
                intelligence_rate=0,
                dexterity_rate=20,
                agility_rate=10,
                vitality_rate=0,
                luck_rate=10,
            )
        )


    def test_equipment_stat_bonus(self):
        """
        戦闘力120の鉄の剣が
        指定した割合でステータスを
        上昇させることを確認する。
        """

        owned = (
            OwnedEquipment.objects.create(
                character=self.character,
                equipment=self.equipment,
                battle_power=120,
            )
        )

        self.assertEqual(
            owned.get_stat_bonus(
                "strength"
            ),
            57,
        )

        self.assertEqual(
            owned.get_stat_bonus(
                "intelligence"
            ),
            0,
        )

        self.assertEqual(
            owned.get_stat_bonus(
                "dexterity"
            ),
            19,
        )

        self.assertEqual(
            owned.get_stat_bonus(
                "agility"
            ),
            9,
        )

        self.assertEqual(
            owned.get_stat_bonus(
                "vitality"
            ),
            0,
        )

        self.assertEqual(
            owned.get_stat_bonus(
                "luck"
            ),
            9,
        )

    def test_equipment_details_show_each_bonus_for_owned_and_equipped_items(self):
        self.client.force_login(self.user)
        owned = OwnedEquipment.objects.create(
            character=self.character, equipment=self.equipment, battle_power=120,
        )
        url = reverse("inventory:inventory")
        self.assert_details_bonuses(self.client.get(url), count=1)
        self.assertRedirects(self.client.post(reverse("inventory:equip_equipment", args=[owned.pk])), url)
        self.assert_details_bonuses(self.client.get(url), count=2)

    def assert_details_bonuses(self, response, count):
        self.assertContains(response, "<summary>能力値加算</summary>", html=True, count=count)
        for label, bonus in (("STR", 57), ("INT", 0), ("DEX", 19), ("AGI", 9), ("VIT", 0), ("LUK", 9)):
            self.assertContains(response, f"<span>{label} +{bonus}</span>", html=True, count=count)


    def test_equipment_has_unlimited_enhancement_level(
        self,
    ):
        """
        +値にゲーム上の上限を設けないことを確認。
        """

        owned = (
            OwnedEquipment.objects.create(
                character=self.character,
                equipment=self.equipment,
                enhancement_level=150,
                battle_power=500,
            )
        )

        self.assertEqual(
            owned.enhancement_level,
            150,
        )


    def test_only_one_equipment_per_slot(
        self,
    ):
        """
        同じ部位には
        1つしか装備できないことを確認。
        """

        sword1 = OwnedEquipment.objects.create(
            character=self.character,
            equipment=self.equipment,
            battle_power=120,
        )

        item2 = Item.objects.create(
            name="鋼の剣",
            category=Item.Category.EQUIPMENT,
        )

        equipment2 = Equipment.objects.create(
            item=item2,
            rank=Equipment.Rank.D,
            slot=Equipment.Slot.WEAPON,
            style=Equipment.Style.PHYSICAL,
            base_battle_power=150,

            strength_rate=60,
            intelligence_rate=0,
            dexterity_rate=20,
            agility_rate=10,
            vitality_rate=0,
            luck_rate=10,
        )

        sword2 = OwnedEquipment.objects.create(
            character=self.character,
            equipment=equipment2,
            battle_power=150,
        )

        equip_item(
            self.character,
            sword1,
        )

        equip_item(
            self.character,
            sword2,
        )

        sword1.refresh_from_db()
        sword2.refresh_from_db()

        self.assertFalse(
            sword1.is_equipped
        )

        self.assertTrue(
            sword2.is_equipped
        )

    def test_equip_view_equips_owned_equipment(
        self,
    ):
        """
        倉庫画面から装備できることを確認。
        """

        owned = OwnedEquipment.objects.create(
            character=self.character,
            equipment=self.equipment,
            battle_power=120,
        )

        self.client.force_login(
            self.user
        )

        response = self.client.post(
            reverse(
                "inventory:equip_equipment",
                args=[owned.id],
            )
        )

        self.assertEqual(
            response.status_code,
            302,
        )

        owned.refresh_from_db()

        self.assertTrue(
            owned.is_equipped
        )


    def test_unequip_view_removes_equipment(
        self,
    ):
        """
        倉庫画面から装備を外せることを確認。
        """

        owned = OwnedEquipment.objects.create(
            character=self.character,
            equipment=self.equipment,
            battle_power=120,
            is_equipped=True,
        )

        self.client.force_login(
            self.user
        )

        response = self.client.post(
            reverse(
                "inventory:unequip_equipment",
                args=[owned.id],
            )
        )

        self.assertEqual(
            response.status_code,
            302,
        )

        owned.refresh_from_db()

        self.assertFalse(
            owned.is_equipped
        )

    def test_synthesis_requires_three_same_equipments(
        self,
    ):
        """
        同じ装備・同じ+値を3つ選ぶと
        合成条件を満たすことを確認。
        """

        equipments = [
            OwnedEquipment.objects.create(
                character=self.character,
                equipment=self.equipment,
                enhancement_level=0,
                battle_power=120,
            )
            for _ in range(3)
        ]

        is_valid, message = (
            validate_synthesis_equipments(
                equipments
            )
        )

        self.assertTrue(
            is_valid
        )

        self.assertEqual(
            message,
            "",
        )

    def test_synthesis_rejects_different_equipments(
        self,
    ):
        """
        違う装備が混ざっている場合、
        合成できないことを確認。
        """

        item2 = Item.objects.create(
            name="別の剣",
            category=Item.Category.EQUIPMENT,
        )

        equipment2 = Equipment.objects.create(
            item=item2,
            rank=Equipment.Rank.D,
            slot=Equipment.Slot.WEAPON,
            style=Equipment.Style.PHYSICAL,
            base_battle_power=150,

            strength_rate=60,
            intelligence_rate=0,
            dexterity_rate=20,
            agility_rate=10,
            vitality_rate=0,
            luck_rate=10,
        )

        equipments = [
            OwnedEquipment.objects.create(
                character=self.character,
                equipment=self.equipment,
                enhancement_level=0,
                battle_power=120,
            ),
            OwnedEquipment.objects.create(
                character=self.character,
                equipment=self.equipment,
                enhancement_level=0,
                battle_power=120,
            ),
            OwnedEquipment.objects.create(
                character=self.character,
                equipment=equipment2,
                enhancement_level=0,
                battle_power=150,
            ),
        ]

        is_valid, message = (
            validate_synthesis_equipments(
                equipments
            )
        )

        self.assertFalse(
            is_valid
        )

        self.assertEqual(
            message,
            "同じ装備を3つ選んでください。",
        )
    def test_synthesis_rejects_different_enhancement_levels(
        self,
    ):
        """
        同じ装備でも+値が違う場合、
        合成できないことを確認。
        """

        equipments = [
            OwnedEquipment.objects.create(
                character=self.character,
                equipment=self.equipment,
                enhancement_level=0,
                battle_power=120,
            ),
            OwnedEquipment.objects.create(
                character=self.character,
                equipment=self.equipment,
                enhancement_level=0,
                battle_power=120,
            ),
            OwnedEquipment.objects.create(
                character=self.character,
                equipment=self.equipment,
                enhancement_level=1,
                battle_power=180,
            ),
        ]

        is_valid, message = (
            validate_synthesis_equipments(
                equipments
            )
        )

        self.assertFalse(
            is_valid
        )

        self.assertEqual(
            message,
            "同じ+値の装備を3つ選んでください。",
        )
    def test_synthesis_rejects_equipped_equipment(
        self,
    ):
        """
        装備中の装備が含まれている場合、
        合成できないことを確認。
        """

        equipments = [
            OwnedEquipment.objects.create(
                character=self.character,
                equipment=self.equipment,
                enhancement_level=0,
                battle_power=120,
            ),
            OwnedEquipment.objects.create(
                character=self.character,
                equipment=self.equipment,
                enhancement_level=0,
                battle_power=120,
            ),
            OwnedEquipment.objects.create(
                character=self.character,
                equipment=self.equipment,
                enhancement_level=0,
                battle_power=120,
                is_equipped=True,
            ),
        ]

        is_valid, message = (
            validate_synthesis_equipments(
                equipments
            )
        )

        self.assertFalse(
            is_valid
        )

        self.assertEqual(
            message,
            "装備中の装備は合成できません。",
        )

    @patch(
        "apps.inventory.services.determine_synthesis_result",
        return_value="success",
    )
    def test_synthesis_success_creates_plus_one_equipment(
        self,
        mock_result,
    ):
        """
        合成成功時、
        素材3つが消費され、
        +1された装備が1つ生成されることを確認。
        """

        equipments = [
            OwnedEquipment.objects.create(
                character=self.character,
                equipment=self.equipment,
                enhancement_level=0,
                battle_power=120,
            )
            for _ in range(3)
        ]

        result = synthesize_equipments(
            self.character,
            equipments,
        )

        self.assertEqual(
            result["result"],
            "success",
        )

        self.assertIsNotNone(
            result["equipment"]
        )

        new_equipment = result["equipment"]

        self.assertEqual(
            new_equipment.enhancement_level,
            1,
        )

        self.assertEqual(
            OwnedEquipment.objects.filter(
                character=self.character,
                equipment=self.equipment,
            ).count(),
            1,
        )
    @patch(
        "apps.inventory.services.determine_synthesis_result",
        return_value="failure",
    )
    def test_synthesis_failure_consumes_all_equipments(
        self,
        mock_result,
    ):
        """
        合成失敗時、
        素材3つがすべて消費され、
        装備が生成されないことを確認。
        """

        equipments = [
            OwnedEquipment.objects.create(
                character=self.character,
                equipment=self.equipment,
                enhancement_level=0,
                battle_power=120,
            )
            for _ in range(3)
        ]

        result = synthesize_equipments(
            self.character,
            equipments,
        )

        self.assertEqual(
            result["result"],
            "failure",
        )

        self.assertIsNone(
            result["equipment"]
        )

        self.assertEqual(
            OwnedEquipment.objects.filter(
                character=self.character,
                equipment=self.equipment,
            ).count(),
            0,
        )

    @patch(
        "apps.inventory.services.determine_synthesis_result",
        return_value="great_success",
    )
    def test_synthesis_great_success_creates_plus_two_equipment(
        self,
        mock_result,
    ):
        """
        大成功時、
        +2された装備が1つ生成されることを確認。
        """

        equipments = [
            OwnedEquipment.objects.create(
                character=self.character,
                equipment=self.equipment,
                enhancement_level=0,
                battle_power=120,
            )
            for _ in range(3)
        ]

        result = synthesize_equipments(
            self.character,
            equipments,
        )

        self.assertEqual(
            result["result"],
            "great_success",
        )

        self.assertEqual(
            result["equipment"].enhancement_level,
            2,
        )


    @patch(
        "apps.inventory.services.determine_synthesis_result",
        return_value="super_success",
    )
    def test_synthesis_super_success_creates_plus_three_equipment(
        self,
        mock_result,
    ):
        """
        超大成功時、
        +3された装備が1つ生成されることを確認。
        """

        equipments = [
            OwnedEquipment.objects.create(
                character=self.character,
                equipment=self.equipment,
                enhancement_level=0,
                battle_power=120,
            )
            for _ in range(3)
        ]

        result = synthesize_equipments(
            self.character,
            equipments,
        )

        self.assertEqual(
            result["result"],
            "super_success",
        )

        self.assertEqual(
            result["equipment"].enhancement_level,
            3,
        )

    @patch(
        "apps.inventory.services.determine_synthesis_result",
        return_value="success",
    )
    def test_synthesis_costs_10q_from_fourth_attempt(
        self,
        mock_result,
    ):
        """
        1日4回目以降の合成で
        10Q消費されることを確認。
        """

        self.character.daily_synthesis_count = 3
        self.character.last_synthesis_date = timezone.localdate()
        self.character.gold = 100

        self.character.save(
            update_fields=[
                "daily_synthesis_count",
                "last_synthesis_date",
                "gold",
            ]
        )

        equipments = [
            OwnedEquipment.objects.create(
                character=self.character,
                equipment=self.equipment,
                enhancement_level=0,
                battle_power=120,
            )
            for _ in range(3)
        ]

        synthesize_equipments(
            self.character,
            equipments,
        )

        self.character.refresh_from_db()

        self.assertEqual(
            self.character.gold,
            90,
        )

        self.assertEqual(
            self.character.daily_synthesis_count,
            4,
        )

    @patch(
        "apps.inventory.services.determine_synthesis_result",
        return_value="success",
    )
    def test_synthesis_rejects_when_q_is_insufficient(
        self,
        mock_result,
    ):
        """
        4回目以降の合成で、
        所持Qが10未満なら合成できないことを確認。
        """

        self.character.daily_synthesis_count = 3
        self.character.last_synthesis_date = timezone.localdate()
        self.character.gold = 9

        self.character.save(
            update_fields=[
                "daily_synthesis_count",
                "last_synthesis_date",
                "gold",
            ]
        )

        equipments = [
            OwnedEquipment.objects.create(
                character=self.character,
                equipment=self.equipment,
                enhancement_level=0,
                battle_power=120,
            )
            for _ in range(3)
        ]

        with self.assertRaisesMessage(
            ValueError,
            "合成に必要なQが不足しています。",
        ):
            synthesize_equipments(
                self.character,
                equipments,
            )

        self.character.refresh_from_db()

        self.assertEqual(
            self.character.gold,
            9,
        )

        self.assertEqual(
            self.character.daily_synthesis_count,
            3,
        )

        self.assertEqual(
            OwnedEquipment.objects.filter(
                character=self.character,
                equipment=self.equipment,
            ).count(),
            3,
        )
        @patch(
        "apps.inventory.services.determine_synthesis_result",
        return_value="success",
    )
        def test_synthesis_inherits_special_effect(self, mock_result):
            """合成成功時に特殊能力を引き継ぎ、DBに保存する"""

            equipments = [
                OwnedEquipment.objects.create(
                    character=self.character,
                    equipment=self.equipment,
                    enhancement_level=5,
                    battle_power=120,
                    special_effect="poison" if i == 0 else "",
                )
                for i in range(3)
            ]

            result = synthesize_equipments(
                self.character,
                equipments,
            )

            new_equipment = result["equipment"]
            new_equipment.refresh_from_db()

            self.assertEqual(result["result"], "success")
            self.assertEqual(new_equipment.enhancement_level, 6)
            self.assertEqual(new_equipment.special_effect, "poison")

            # 素材3個が完成品1個に置き換わる
            self.assertEqual(
                OwnedEquipment.objects.filter(
                    character=self.character
                ).count(),
                1,
            )

    @patch(
        "apps.inventory.services.determine_special_effect",
        return_value="paralysis",
    )
    @patch(
        "apps.inventory.services.determine_synthesis_result",
        return_value="success",
    )
    def test_synthesis_saves_new_special_effect(
        self, mock_result, mock_effect
    ):
        """抽選で付いた特殊能力をDBに保存する"""

        equipments = [
            OwnedEquipment.objects.create(
                character=self.character,
                equipment=self.equipment,
                enhancement_level=5,
                battle_power=120,
            )
            for _ in range(3)
        ]

        result = synthesize_equipments(
            self.character,
            equipments,
        )

        new_equipment = result["equipment"]
        new_equipment.refresh_from_db()

        self.assertEqual(new_equipment.special_effect, "paralysis")
        mock_effect.assert_called_once()

    @patch(
        "apps.inventory.services.determine_synthesis_result",
        return_value="failure",
    )
    def test_synthesis_failure_loses_special_effect(self, mock_result):
        """合成失敗時は特殊能力付き素材も消失する"""

        equipments = [
            OwnedEquipment.objects.create(
                character=self.character,
                equipment=self.equipment,
                enhancement_level=5,
                battle_power=120,
                special_effect="poison" if i == 0 else "",
            )
            for i in range(3)
        ]

        result = synthesize_equipments(
            self.character,
            equipments,
        )

        self.assertEqual(result["result"], "failure")
        self.assertIsNone(result["equipment"])

        self.assertEqual(
            OwnedEquipment.objects.filter(
                character=self.character
            ).count(),
            0,
        )

class EquipmentBalanceTests(TestCase):

    def test_base_power_unchanged(self):
        self.assertEqual(
            calculate_equipment_battle_power(10, "F", 0),
            10,
        )

    def test_f_rank_plus_three(self):
        self.assertEqual(
            calculate_equipment_battle_power(11, "F", 3),
            76,
        )

    def test_s_rank_plus_three(self):
        self.assertEqual(
            calculate_equipment_battle_power(78, "S", 3),
            262,
        )

    def test_f_rank_plus_ten(self):
        self.assertEqual(
            calculate_equipment_battle_power(10, "F", 10),
            4763,
        )

    def test_enhancement_above_eleven(self):
        self.assertEqual(
            calculate_equipment_battle_power(11, "F", 12),
            11505,
        )

        self.assertEqual(
            calculate_equipment_battle_power(11, "F", 13),
            13806,
        )

        self.assertEqual(
            calculate_equipment_battle_power(78, "S", 12),
            32679,
        )

    def test_invalid_rank(self):
        with self.assertRaises(ValueError):
            calculate_equipment_battle_power(10, "X", 3)
from unittest.mock import patch
from apps.inventory.services import determine_special_effect


class SpecialEffectTests(TestCase):

    def test_no_effect_below_plus_six(self):
        """+5以下では特殊能力が付かない"""
        self.assertEqual(
            determine_special_effect([], 5),
            "",
        )

    @patch("apps.inventory.services.random.random", return_value=0.0)
    @patch("apps.inventory.services.random.choice", return_value="poison")
    def test_special_effect_is_added(self, mock_choice, mock_random):
        """+6以上で抽選に当選すると特殊能力が付く"""
        self.assertEqual(
            determine_special_effect([], 6),
            "poison",
        )

    @patch("apps.inventory.services.random.random", return_value=0.5)
    def test_special_effect_is_not_added(self, mock_random):
        """抽選に外れると特殊能力が付かない"""
        self.assertEqual(
            determine_special_effect([], 6),
            "",
        )
from types import SimpleNamespace


class SpecialEffectInheritanceTests(TestCase):

    @patch("apps.inventory.services.random.random", return_value=0.0)
    def test_special_effect_is_inherited(self, mock_random):
        """特殊能力付きの素材から能力を引き継ぐ"""

        equipments = [
            SimpleNamespace(special_effect="poison"),
            SimpleNamespace(special_effect=""),
            SimpleNamespace(special_effect=""),
        ]

        result = determine_special_effect(
            equipments,
            7,
        )

        self.assertEqual(result, "poison")

    @patch("apps.inventory.services.random.random", return_value=0.0)
    def test_effect_is_inherited_below_plus_six(self, mock_random):
        """継承に当選すると強化値に関係なく能力を引き継ぐ"""

        equipments = [
            SimpleNamespace(special_effect="agility_up"),
            SimpleNamespace(special_effect=""),
            SimpleNamespace(special_effect=""),
        ]

        result = determine_special_effect(
            equipments,
            5,
        )

        self.assertEqual(result, "agility_up")
from apps.inventory.services import get_equipment_special_multiplier


class EquipmentSpecialMultiplierTests(TestCase):

    def setUp(self):
        self.user = User.objects.create(
            user_id="special_test",
        )
        self.character = Character.objects.create(
            user=self.user,
            name="特殊能力倍率テスト",
        )
        self.item = Item.objects.create(
            name="特殊能力テスト剣",
            category=Item.Category.EQUIPMENT,
        )
        self.equipment = Equipment.objects.create(
            item=self.item,
            rank=Equipment.Rank.F,
            slot=Equipment.Slot.WEAPON,
            style=Equipment.Style.PHYSICAL,
            base_battle_power=10,
        )

    def test_effect_without_equipment(self):
        """装備なしなら倍率1.0"""
        self.assertEqual(
            get_equipment_special_multiplier(
                self.character, "physical_damage"
            ),
            1.0,
        )

    def test_effect_only_when_equipped(self):
        """所持しているだけでは発動しない"""

        owned = OwnedEquipment.objects.create(
            character=self.character,
            equipment=self.equipment,
            battle_power=10,
            special_effect="physical_damage",
            is_equipped=False,
        )

        self.assertEqual(
            get_equipment_special_multiplier(
                self.character, "physical_damage"
            ),
            1.0,
        )

        owned.is_equipped = True
        owned.save(update_fields=["is_equipped"])

        self.assertAlmostEqual(
            get_equipment_special_multiplier(
                self.character, "physical_damage"
            ),
            1.005,
        )

    def test_different_effect_does_not_apply(self):
        """魔導は物理ダメージを強化しない"""

        OwnedEquipment.objects.create(
            character=self.character,
            equipment=self.equipment,
            battle_power=10,
            special_effect="magic_damage",
            is_equipped=True,
        )

        self.assertEqual(
            get_equipment_special_multiplier(
                self.character, "physical_damage"
            ),
            1.0,
        )


    # ========================================================
    # 装備特殊能力：複数装備による重複テスト
    # ========================================================

    def test_same_special_effect_stacks(self):
        """猛攻を2つ装備すると1.005の2乗が適用される"""

        # 1つ目の猛攻装備
        OwnedEquipment.objects.create(
            character=self.character,
            equipment=self.equipment,
            battle_power=10,
            special_effect="physical_damage",
            is_equipped=True,
        )

        # 2つ目の猛攻装備
        OwnedEquipment.objects.create(
            character=self.character,
            equipment=self.equipment,
            battle_power=10,
            special_effect="physical_damage",
            is_equipped=True,
        )

        multiplier = get_equipment_special_multiplier(
            self.character,
            "physical_damage",
        )

        # 1.005 × 1.005 = 1.010025
        self.assertAlmostEqual(
            multiplier,
            1.010025,
        )
