from django.test import TestCase
from django.urls import reverse

from apps.accounts.models import User, Character, AdminChangeLog, AdminModeAuthorizedUser
from apps.inventory.models import (
    Item,
    Equipment,
    OwnedEquipment,
)


class AdminEquipmentGrantTests(TestCase):

    def setUp(self):
        self.user = User.objects.create_user(
            user_id="ADMINTEST001",
            email="admintest@example.com",
            password="testpass123",
        )
        AdminModeAuthorizedUser.objects.create(user=self.user)

        self.character = Character.objects.create(
            user=self.user,
            name="管理テスト",
        )

        self.item = Item.objects.create(
            name="管理テスト剣",
            category=Item.Category.EQUIPMENT,
        )

        self.equipment = Equipment.objects.create(
            item=self.item,
            rank=Equipment.Rank.E,
            slot=Equipment.Slot.WEAPON,
            style=Equipment.Style.PHYSICAL,
            base_battle_power=100,
            strength_rate=100,
            intelligence_rate=0,
            dexterity_rate=0,
            agility_rate=0,
            vitality_rate=0,
            luck_rate=0,
        )

        self.client.force_login(
            self.user
        )

        session = self.client.session
        session["admin_mode"] = True
        session.save()


    def test_edit_requires_authorization_and_active_admin_mode(self):
        """許可レコードと有効な管理者モードの両方が必要。"""
        url = reverse("admin_player_edit", args=[self.character.pk])
        for authorized, active in [(False, True), (True, False)]:
            if authorized:
                AdminModeAuthorizedUser.objects.get_or_create(user=self.user)
            else:
                AdminModeAuthorizedUser.objects.filter(user=self.user).delete()
            session = self.client.session
            session["admin_mode"] = active
            session.save()

            for method in ["get", "post"]:
                with self.subTest(authorized=authorized, active=active, method=method):
                    response = getattr(self.client, method)(
                        url,
                        {
                            "level": 10,
                            "exp": 50,
                            "gold": 999,
                            "grant_equipment_id": self.equipment.pk,
                            "grant_quantity": 3,
                            "grant_enhancement_level": 2,
                        },
                    )
                    self.assertRedirects(response, reverse("home"), fetch_redirect_response=False)
                    self.character.refresh_from_db()
                    self.assertEqual(self.character.level, 1)
                    self.assertEqual(self.character.exp, 0)
                    self.assertFalse(OwnedEquipment.objects.filter(character=self.character).exists())
                    self.assertFalse(AdminChangeLog.objects.exists())

    def test_admin_can_grant_equipment(
        self,
    ):
        """
        管理者画面から、
        指定した装備を指定個数・指定+値で
        付与できることを確認。
        """

        response = self.client.post(
            reverse(
                "admin_player_edit",
                args=[self.character.id],
            ),
            {
                "level": self.character.level,
                "exp": self.character.exp,
                "gold": self.character.gold,
                "max_hp": self.character.max_hp,
                "max_mp": self.character.max_mp,
                "strength": self.character.strength,
                "intelligence": self.character.intelligence,
                "dexterity": self.character.dexterity,
                "agility": self.character.agility,
                "vitality": self.character.vitality,
                "luck": self.character.luck,

                "grant_equipment_id":
                    self.equipment.id,

                "grant_quantity":
                    3,

                "grant_enhancement_level":
                    2,
            },
        )

        self.assertEqual(
            response.status_code,
            302,
        )

        equipments = (
            OwnedEquipment.objects
            .filter(
                character=self.character,
                equipment=self.equipment,
            )
        )

        self.assertEqual(
            equipments.count(),
            3,
        )

        for owned in equipments:
            self.assertEqual(
                owned.enhancement_level,
                2,
            )

            self.assertEqual(
                owned.battle_power,
                51,
            )

    def test_admin_grant_overflow_leaves_player_and_history_untouched(self):
        url = reverse("admin_player_edit", args=[self.character.pk])
        response = self.client.post(url, {
            "gold": self.character.gold + 500,
            "grant_equipment_id": self.equipment.pk,
            "grant_quantity": 1,
            "grant_enhancement_level": 2**63,
        }, follow=True)
        self.assertContains(response, "データベースの保存可能範囲を超えます")
        old_gold = self.character.gold
        self.character.refresh_from_db()
        self.assertEqual(self.character.gold, old_gold)
        self.assertFalse(self.character.owned_equipments.exists())
        self.assertFalse(AdminChangeLog.objects.exists())

    def create_second_grant_equipment(self):
        item = Item.objects.create(
            name="管理テストSランク剣",
            category=Item.Category.EQUIPMENT,
        )
        return Equipment.objects.create(
            item=item,
            rank=Equipment.Rank.S,
            slot=Equipment.Slot.WEAPON,
            style=Equipment.Style.PHYSICAL,
            base_battle_power=86,
            strength_rate=100,
            intelligence_rate=0,
            dexterity_rate=0,
            agility_rate=0,
            vitality_rate=0,
            luck_rate=0,
        )

    def test_admin_multiple_equipment_grant_v31(self):
        second = self.create_second_grant_equipment()

        response = self.client.post(
            reverse("admin_player_edit", args=[self.character.pk]),
            {
                "grant_equipment_ids": [
                    self.equipment.pk,
                    second.pk,
                    self.equipment.pk,
                ],
                "grant_quantity": 2,
                "grant_enhancement_level": 2,
            },
        )

        self.assertEqual(response.status_code, 302)

        owned = OwnedEquipment.objects.filter(
            character=self.character
        )

        self.assertEqual(owned.count(), 4)

        for equipment, power in [
            (self.equipment, 51),
            (second, 327),
        ]:
            rows = owned.filter(equipment=equipment)
            self.assertEqual(rows.count(), 2)

            for row in rows:
                self.assertEqual(row.enhancement_level, 2)
                self.assertEqual(row.battle_power, power)
                self.assertFalse(row.is_equipped)

        log = AdminChangeLog.objects.get(
            action_type="equipment_grant"
        )
        self.assertEqual(
            log.changes["equipment_types"]["after"], 2
        )
        self.assertEqual(
            log.changes["quantity"]["after"], 2
        )

    def test_admin_multiple_grant_overflow_is_rejected(self):
        second = self.create_second_grant_equipment()
        old_gold = self.character.gold

        response = self.client.post(
            reverse("admin_player_edit", args=[self.character.pk]),
            {
                "gold": old_gold + 500,
                "grant_equipment_ids": [
                    self.equipment.pk,
                    second.pk,
                ],
                "grant_quantity": 1,
                "grant_enhancement_level": 10**14,
            },
            follow=True,
        )

        self.assertContains(
            response,
            "データベースの保存可能範囲を超えます",
        )

        self.character.refresh_from_db()
        self.assertEqual(self.character.gold, old_gold)
        self.assertFalse(
            self.character.owned_equipments.exists()
        )
        self.assertFalse(AdminChangeLog.objects.exists())

    def test_admin_multiple_grant_invalid_input_is_rejected(self):
        old_gold = self.character.gold

        for ids, quantity in [
            ([self.equipment.pk, 999999], 1),
            ([self.equipment.pk], 0),
            ([self.equipment.pk], 101),
        ]:
            with self.subTest(ids=ids, quantity=quantity):
                response = self.client.post(
                    reverse(
                        "admin_player_edit",
                        args=[self.character.pk],
                    ),
                    {
                        "gold": old_gold + 500,
                        "grant_equipment_ids": ids,
                        "grant_quantity": quantity,
                        "grant_enhancement_level": 2,
                    },
                )

                self.assertEqual(response.status_code, 302)
                self.character.refresh_from_db()
                self.assertEqual(self.character.gold, old_gold)
                self.assertFalse(
                    self.character.owned_equipments.exists()
                )
                self.assertFalse(
                    AdminChangeLog.objects.exists()
                )

    def test_admin_update_without_equipment_grant(
        self,
    ):
        """
        装備を選択していない場合は、
        プレイヤー情報だけ更新され、
        装備は付与されないことを確認。
        """

        response = self.client.post(
            reverse(
                "admin_player_edit",
                args=[self.character.id],
            ),
            {
                "level": 10,
                "exp": 50,
                "gold": 999,
                "max_hp": self.character.max_hp,
                "max_mp": self.character.max_mp,
                "strength": self.character.strength,
                "intelligence": self.character.intelligence,
                "dexterity": self.character.dexterity,
                "agility": self.character.agility,
                "vitality": self.character.vitality,
                "luck": self.character.luck,

                "grant_equipment_id": "",
                "grant_quantity": 1,
                "grant_enhancement_level": 0,
            },
        )

        self.assertEqual(
            response.status_code,
            302,
        )

        self.character.refresh_from_db()

        self.assertEqual(
            self.character.level,
            10,
        )

        self.assertEqual(
            self.character.exp,
            50,
        )

        self.assertEqual(
            self.character.gold,
            999,
        )

        self.assertEqual(
            OwnedEquipment.objects.filter(
                character=self.character,
            ).count(),
            0,
        )

    def test_admin_rejects_zero_quantity(
        self,
    ):
        """
        付与個数が0の場合、
        装備を付与しないことを確認。
        """

        response = self.client.post(
            reverse(
                "admin_player_edit",
                args=[self.character.id],
            ),
            {
                "level": self.character.level,
                "exp": self.character.exp,
                "gold": self.character.gold,
                "max_hp": self.character.max_hp,
                "max_mp": self.character.max_mp,
                "strength": self.character.strength,
                "intelligence": self.character.intelligence,
                "dexterity": self.character.dexterity,
                "agility": self.character.agility,
                "vitality": self.character.vitality,
                "luck": self.character.luck,

                "grant_equipment_id":
                    self.equipment.id,

                "grant_quantity":
                    0,

                "grant_enhancement_level":
                    0,
            },
        )

        self.assertEqual(
            OwnedEquipment.objects.filter(
                character=self.character,
            ).count(),
            0,
        )


    def test_admin_rejects_negative_enhancement_level(
        self,
    ):
        """
        +値がマイナスの場合、
        装備を付与しないことを確認。
        """

        response = self.client.post(
            reverse(
                "admin_player_edit",
                args=[self.character.id],
            ),
            {
                "level": self.character.level,
                "exp": self.character.exp,
                "gold": self.character.gold,
                "max_hp": self.character.max_hp,
                "max_mp": self.character.max_mp,
                "strength": self.character.strength,
                "intelligence": self.character.intelligence,
                "dexterity": self.character.dexterity,
                "agility": self.character.agility,
                "vitality": self.character.vitality,
                "luck": self.character.luck,

                "grant_equipment_id":
                    self.equipment.id,

                "grant_quantity":
                    1,

                "grant_enhancement_level":
                    -1,
            },
        )

        self.assertEqual(
            OwnedEquipment.objects.filter(
                character=self.character,
            ).count(),
            0,
        )


    def test_admin_rejects_nonexistent_equipment(
        self,
    ):
        """
        存在しない装備IDの場合、
        装備を付与しないことを確認。
        """

        response = self.client.post(
            reverse(
                "admin_player_edit",
                args=[self.character.id],
            ),
            {
                "level": self.character.level,
                "exp": self.character.exp,
                "gold": self.character.gold,
                "max_hp": self.character.max_hp,
                "max_mp": self.character.max_mp,
                "strength": self.character.strength,
                "intelligence": self.character.intelligence,
                "dexterity": self.character.dexterity,
                "agility": self.character.agility,
                "vitality": self.character.vitality,
                "luck": self.character.luck,

                "grant_equipment_id":
                    999999,

                "grant_quantity":
                    1,

                "grant_enhancement_level":
                    0,
            },
        )

        self.assertEqual(
            OwnedEquipment.objects.filter(
                character=self.character,
            ).count(),
            0,
        )
