from uuid import uuid4
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase, Client
from django.urls import reverse

from apps.accounts.models import Character
from apps.inventory.models import Item, InventoryItem

from django.utils import timezone
from .models import RaidExchangeHistory, RaidBoss, RaidSession
from .material_services import register_material_lot, RAID_MATERIAL_NAMES

from .exchange import (
    SHARD,
    FRAGMENT,
    CORE,
    TREASURE,
    RAID_EXCHANGE_RECIPES,
)

from .exchange_services import exchange_raid_materials

from .services import RaidError


class RaidExchangeTests(TestCase):

    def setUp(self):

        self.user = get_user_model().objects.create_user(
            user_id="raid_exchange_test",
            email="raid-exchange@example.com",
            password="testpass123",
        )

        self.character = Character.objects.create(
            user=self.user,
            name="交換所試験勇者",
            race="human",
            job="wanderer",
        )

        self.client.force_login(self.user)

        boss = RaidBoss.objects.get(code="acherodia")

        self.session = RaidSession.objects.create(
            boss=boss,
            max_hp=boss.max_hp,
            max_mp=boss.max_mp,
            strength=boss.strength,
            intelligence=boss.intelligence,
            dexterity=boss.dexterity,
            agility=boss.agility,
            vitality=boss.vitality,
            luck=boss.luck,
            current_hp=0,
            status=RaidSession.Status.DEFEATED,
            is_test=False,
            ended_at=timezone.now(),
        )

        self.grant(SHARD, 100)
        self.grant(FRAGMENT, 5)
        self.grant(CORE, 1)

    def grant(self, name, quantity):

        item = Item.objects.get(name=name)

        inventory = InventoryItem.objects.create(
            character=self.character,
            item=item,
            quantity=quantity,
        )

        if name in RAID_MATERIAL_NAMES:
            register_material_lot(
                character=self.character,
                session=self.session,
                item=item,
                quantity=quantity,
            )

        return inventory

    def quantity(self, name):

        return (
            InventoryItem.objects.filter(
                character=self.character,
                item__name=name,
            ).values_list(
                "quantity",
                flat=True,
            ).first()
            or 0
        )

    def exchange(self, code, request_id=None):

        return exchange_raid_materials(
            self.character,
            code,
            request_id or uuid4(),
        )

    def test_recipe_count(self):

        self.assertEqual(
            len(RAID_EXCHANGE_RECIPES),
            26,
        )

    def test_exchange_gambler_change_item(self):

        self.exchange("job_gambler")

        self.assertEqual(
            self.quantity(SHARD),
            70,
        )

        self.assertEqual(
            self.quantity("ギャンブラーの職業変更証"),
            1,
        )

    def test_all_recipe_items_exist(self):

        for recipe in RAID_EXCHANGE_RECIPES:

            with self.subTest(
                item=recipe.item_name
            ):

                self.assertTrue(
                    Item.objects.filter(
                        name=recipe.item_name,
                    ).exists()
                )

    def test_admin_items_excluded(self):

        names = {
            recipe.item_name
            for recipe in RAID_EXCHANGE_RECIPES
        }

        for forbidden in [
            "デ・バーガー",
            "ボス挑戦チケット",
            "合成成功保証書",
        ]:

            self.assertNotIn(
                forbidden,
                names,
            )

    def test_exchange_clock(self):

        self.exchange("cooldown_clock_1")

        self.assertEqual(
            self.quantity(SHARD),
            80,
        )

        self.assertEqual(
            self.quantity("CT短縮時計（1日）"),
            1,
        )

    def test_exchange_existing_item(self):

        self.grant(
            "CT短縮時計（1日）",
            3,
        )

        self.exchange("cooldown_clock_1")

        self.assertEqual(
            self.quantity("CT短縮時計（1日）"),
            4,
        )

    def test_multiple_materials(self):

        self.exchange("treasure")

        self.assertEqual(
            self.quantity(SHARD),
            0,
        )

        self.assertEqual(
            self.quantity(FRAGMENT),
            0,
        )

        self.assertEqual(
            self.quantity(TREASURE),
            1,
        )

    def test_core_exchange(self):

        self.exchange("treasure_bundle")

        self.assertEqual(
            self.quantity(CORE),
            0,
        )

        self.assertEqual(
            self.quantity(TREASURE),
            5,
        )

    def test_insufficient_materials(self):

        with self.assertRaises(RaidError):

            self.exchange("cooldown_clock_30")

        self.assertEqual(
            self.quantity(SHARD),
            100,
        )

        self.assertEqual(
            self.quantity(FRAGMENT),
            5,
        )

    def test_invalid_recipe(self):

        with self.assertRaises(RaidError):

            self.exchange("デ・バーガー")

        self.assertFalse(
            RaidExchangeHistory.objects.exists()
        )

    def test_invalid_uuid(self):

        with self.assertRaises(RaidError):

            self.exchange(
                "cooldown_clock_1",
                "invalid",
            )

    def test_duplicate_exchange(self):

        request_id = uuid4()

        first = self.exchange(
            "cooldown_clock_1",
            request_id,
        )

        second = self.exchange(
            "cooldown_clock_1",
            request_id,
        )

        self.assertEqual(first.pk, second.pk)

        self.assertEqual(
            self.quantity(SHARD),
            80,
        )

        self.assertEqual(
            self.quantity("CT短縮時計（1日）"),
            1,
        )

    def test_changed_recipe_rejected(self):

        request_id = uuid4()

        self.exchange(
            "cooldown_clock_1",
            request_id,
        )

        with self.assertRaises(RaidError):

            self.exchange(
                "treasure",
                request_id,
            )

    def test_exchange_rollback(self):

        with patch(
            "apps.raid.exchange_services."
            "RaidExchangeHistory.objects.create",
            side_effect=RuntimeError("test"),
        ):

            with self.assertRaises(RuntimeError):

                self.exchange("treasure")

        self.assertEqual(
            self.quantity(SHARD),
            100,
        )

        self.assertEqual(
            self.quantity(FRAGMENT),
            5,
        )

        self.assertEqual(
            self.quantity(TREASURE),
            0,
        )

    def test_exchange_page(self):

        response = self.client.get(
            reverse("raid:exchange")
        )

        self.assertEqual(
            response.status_code,
            200,
        )

        self.assertContains(
            response,
            "災厄の交易所",
        )

        self.assertEqual(
            len(response.context["rows"]),
            26,
        )

    def test_exchange_post(self):

        response = self.client.post(
            reverse("raid:exchange_execute"),
            {
                "recipe_code": "treasure",
                "request_id": str(uuid4()),
            },
        )

        self.assertRedirects(
            response,
            reverse("raid:exchange"),
        )

        self.assertEqual(
            self.quantity(TREASURE),
            1,
        )

    def test_execute_requires_post(self):

        response = self.client.get(
            reverse("raid:exchange_execute"),
        )

        self.assertEqual(
            response.status_code,
            405,
        )

    def test_csrf_required(self):

        client = Client(
            enforce_csrf_checks=True,
        )

        client.force_login(self.user)

        response = client.post(
            reverse("raid:exchange_execute"),
            {
                "recipe_code": "treasure",
                "request_id": str(uuid4()),
            },
        )

        self.assertEqual(
            response.status_code,
            403,
        )

    def test_login_required(self):

        self.client.logout()

        response = self.client.get(
            reverse("raid:exchange"),
        )

        self.assertEqual(
            response.status_code,
            302,
        )
