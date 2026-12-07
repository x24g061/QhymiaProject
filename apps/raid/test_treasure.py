from uuid import uuid4
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase, Client
from django.urls import reverse

from apps.accounts.models import Character
from apps.inventory.models import Item, InventoryItem

from .exchange import SHARD, FRAGMENT, CORE, TREASURE
from django.utils import timezone
from .models import RaidTreasureHistory, RaidBoss, RaidSession
from .treasure_lot_services import register_treasure_lot
from .material_services import register_material_lot, RAID_MATERIAL_NAMES
from .services import RaidError
from .treasure import (
    TREASURE_DROPS,
    SEED_NAMES,
    roll_treasure,
)
from .treasure_services import open_raid_treasure


class RaidTreasureTests(TestCase):

    def setUp(self):

        self.user = get_user_model().objects.create_user(
            user_id="raid_treasure_test",
            email="raid-treasure@example.com",
            password="testpass123",
        )

        self.character = Character.objects.create(
            user=self.user,
            name="宝箱試験勇者",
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

        self.treasure = self.grant(TREASURE, 3)

    def grant(self, name, quantity):

        item = Item.objects.get(name=name)

        inventory = InventoryItem.objects.create(
            character=self.character,
            item=item,
            quantity=quantity,
        )

        if name == TREASURE:
            register_treasure_lot(
                character=self.character,
                session=self.session,
                quantity=quantity,
            )

        elif name in RAID_MATERIAL_NAMES:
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

    def open(self, request_id=None):

        return open_raid_treasure(
            self.character,
            request_id or uuid4(),
        )

    def test_probability_total(self):

        self.assertEqual(
            sum(d.weight for d in TREASURE_DROPS),
            100,
        )

        self.assertTrue(
            all(d.weight > 0 for d in TREASURE_DROPS)
        )

    def test_all_drop_boundaries(self):

        expected = [
            (0, SHARD, 10),
            (34, SHARD, 10),
            (35, SHARD, 25),
            (59, SHARD, 25),
            (60, FRAGMENT, 1),
            (74, FRAGMENT, 1),
            (75, "火の種", 1),
            (84, "火の種", 1),
            (85, "CT短縮時計（1日）", 1),
            (94, "CT短縮時計（1日）", 1),
            (95, "CT短縮時計（7日）", 1),
            (98, "CT短縮時計（7日）", 1),
            (99, "CT短縮時計（30日）", 1),
        ]

        for roll, name, quantity in expected:

            with self.subTest(roll=roll):

                with patch(
                    "apps.raid.treasure.randbelow",
                    return_value=roll,
                ), patch(
                    "apps.raid.treasure.choice",
                    return_value="火の種",
                ):

                    self.assertEqual(
                        roll_treasure(),
                        (name, quantity),
                    )

    def test_all_reward_items_exist(self):

        names = set(SEED_NAMES)

        names.update(
            d.item_name
            for d in TREASURE_DROPS
            if d.item_name != "random_seed"
        )

        for name in names:

            with self.subTest(name=name):

                self.assertTrue(
                    Item.objects.filter(
                        name=name,
                    ).exists()
                )

    def test_forbidden_items_excluded(self):

        names = {
            d.item_name
            for d in TREASURE_DROPS
        }

        for name in (
            CORE,
            TREASURE,
            "デ・バーガー",
            "合成成功保証書",
            "ボス挑戦チケット",
            "時短時計（1日）",
            "時短時計（7日）",
            "時短時計（30日）",
        ):

            self.assertNotIn(name, names)
            self.assertNotIn(name, SEED_NAMES)

    def test_treasure_is_usable(self):

        self.assertTrue(
            Item.objects.get(name=TREASURE).is_usable
        )

    @patch(
        "apps.raid.treasure_services.roll_treasure",
        return_value=(SHARD, 10),
    )
    def test_open_treasure(self, roll):

        result = self.open()

        self.assertEqual(result.item_name, SHARD)
        self.assertEqual(result.quantity, 10)
        self.assertEqual(self.quantity(TREASURE), 2)
        self.assertEqual(self.quantity(SHARD), 10)

    @patch(
        "apps.raid.treasure_services.roll_treasure",
        return_value=(SHARD, 10),
    )
    def test_existing_inventory(self, roll):

        self.grant(SHARD, 20)

        self.open()

        self.assertEqual(
            self.quantity(SHARD), 30
        )

    @patch(
        "apps.raid.treasure_services.roll_treasure",
        return_value=(SHARD, 10),
    )
    def test_duplicate_request(self, roll):

        request_id = uuid4()

        first = self.open(request_id)
        second = self.open(request_id)

        self.assertEqual(first.pk, second.pk)
        self.assertEqual(roll.call_count, 1)
        self.assertEqual(self.quantity(TREASURE), 2)
        self.assertEqual(self.quantity(SHARD), 10)

    def test_no_treasure(self):

        self.treasure.delete()

        with self.assertRaises(RaidError):
            self.open()

        self.assertFalse(
            RaidTreasureHistory.objects.exists()
        )

    def test_invalid_request(self):

        with self.assertRaises(RaidError):
            self.open("invalid")

        self.assertEqual(
            self.quantity(TREASURE), 3
        )

    @patch(
        "apps.raid.treasure_services.roll_treasure",
        return_value=("存在しないアイテム", 1),
    )
    def test_missing_reward_rollback(self, roll):

        with self.assertRaises(RaidError):
            self.open()

        self.assertEqual(
            self.quantity(TREASURE), 3
        )

    @patch(
        "apps.raid.treasure_services.roll_treasure",
        return_value=(SHARD, 10),
    )
    def test_history_failure_rollback(self, roll):

        with patch(
            "apps.raid.treasure_services."
            "RaidTreasureHistory.objects.create",
            side_effect=RuntimeError("test"),
        ):

            with self.assertRaises(RuntimeError):
                self.open()

        self.assertEqual(self.quantity(TREASURE), 3)
        self.assertEqual(self.quantity(SHARD), 0)

    def test_treasure_page(self):

        response = self.client.get(
            reverse("raid:treasure")
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["quantity"], 3)
        self.assertContains(response, "深淵の宝箱")

    @patch(
        "apps.raid.treasure_services.roll_treasure",
        return_value=(SHARD, 10),
    )
    def test_open_post_and_refresh(self, roll):

        response = self.client.post(
            reverse("raid:treasure_open"),
            {
                "request_id": str(uuid4()),
            },
        )

        self.assertRedirects(
            response,
            reverse("raid:treasure"),
        )

        self.client.get(response.url)
        self.client.get(response.url)

        self.assertEqual(self.quantity(TREASURE), 2)
        self.assertEqual(roll.call_count, 1)

    def test_open_requires_post(self):

        response = self.client.get(
            reverse("raid:treasure_open"),
        )

        self.assertEqual(response.status_code, 405)

    def test_csrf_required(self):

        client = Client(enforce_csrf_checks=True)
        client.force_login(self.user)

        response = client.post(
            reverse("raid:treasure_open"),
            {
                "request_id": str(uuid4()),
            },
        )

        self.assertEqual(response.status_code, 403)

    def test_inventory_redirect(self):

        response = self.client.post(
            reverse(
                "inventory:use_item",
                args=[self.treasure.pk],
            )
        )

        self.assertRedirects(
            response,
            reverse("raid:treasure"),
        )

        self.assertEqual(
            self.quantity(TREASURE), 3
        )

    def test_login_required(self):

        self.client.logout()

        response = self.client.get(
            reverse("raid:treasure")
        )

        self.assertEqual(response.status_code, 302)
