from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

from django.db import close_old_connections, connections
from django.test import Client, TransactionTestCase
from django.urls import reverse

from apps.accounts.models import Character, User
from apps.inventory.models import (
    Item, InventoryItem, Equipment, OwnedEquipment,
)
from apps.shop.models import (
    ShopStock, MarketListing, MarketSaleNotification,
)


class EconomySecurityConcurrencyTests(TransactionTestCase):

    def setUp(self):
        self.seller = self.create_character("seller")
        self.buyer1 = self.create_character("buyer1")
        self.buyer2 = self.create_character("buyer2")

        self.item = Item.objects.create(
            name="セキュリティ検証素材",
            category="material",
            buy_price=10,
            market_sellable=True,
            npc_purchasable=True,
        )

    def create_character(self, name):
        user = User.objects.create_user(
            user_id=f"security-{name}",
            email=f"security-{name}@example.invalid",
        )
        return Character.objects.create(
            user=user,
            name=f"検証{name}",
            gold=1000,
        )

    def post(self, character, url, data):
        client = Client()
        client.force_login(character.user)
        return client.post(url, data)

    def race(self, *requests):
        barrier = Barrier(len(requests))

        def submit(request):
            close_old_connections()
            try:
                character, url, data = request
                client = Client()
                client.force_login(character.user)
                barrier.wait(timeout=10)
                return client.post(url, data).status_code
            finally:
                connections.close_all()

        with ThreadPoolExecutor(
            max_workers=len(requests)
        ) as executor:
            futures = [
                executor.submit(submit, request)
                for request in requests
            ]
            statuses = [
                future.result(timeout=30)
                for future in futures
            ]

        for status in statuses:
            self.assertEqual(status, 302)

    def total_gold(self):
        return sum(
            Character.objects.filter(
                pk__in=[
                    self.seller.pk,
                    self.buyer1.pk,
                    self.buyer2.pk,
                ]
            ).values_list("gold", flat=True)
        )

    def create_material_listing(self, seller=None):
        seller = seller or self.seller

        inventory = InventoryItem.objects.create(
            character=seller,
            item=self.item,
            quantity=1,
        )

        self.post(
            seller,
            reverse(
                "shop:create_market_listing",
                args=[inventory.pk],
            ),
            {"quantity": 1, "unit_price": 100},
        )

        return MarketListing.objects.get(
            seller=seller,
            status=MarketListing.Status.LISTED,
        )

    def test_SEC01_concurrent_equipment_purchase(self):
        from apps.inventory.test_synthesis_material_selection import (
            create_equipment,
        )

        master = create_equipment("セキュリティ検証用の剣")

        owned = OwnedEquipment.objects.create(
            character=self.seller,
            equipment=master,
            battle_power=master.base_battle_power,
        )

        self.post(
            self.seller,
            reverse(
                "shop:create_equipment_listing",
                args=[owned.pk],
            ),
            {"unit_price": 100},
        )

        listing = MarketListing.objects.get(
            owned_equipment=owned,
            status=MarketListing.Status.LISTED,
        )

        url = reverse(
            "shop:buy_market_listing",
            args=[listing.pk],
        )

        self.race(
            (self.buyer1, url, {"quantity": 1}),
            (self.buyer2, url, {"quantity": 1}),
        )

        owned.refresh_from_db()
        listing.refresh_from_db()
        self.seller.refresh_from_db()

        self.assertEqual(
            listing.status, MarketListing.Status.SOLD
        )
        self.assertIn(
            owned.character_id,
            [self.buyer1.pk, self.buyer2.pk],
        )
        self.assertEqual(self.seller.gold, 1100)
        self.assertEqual(self.total_gold(), 3000)
        self.assertEqual(
            MarketSaleNotification.objects.filter(
                listing=listing
            ).count(),
            1,
        )

    def test_SEC02_purchase_and_cancel(self):
        listing = self.create_material_listing()

        self.race(
            (
                self.buyer1,
                reverse(
                    "shop:buy_market_listing",
                    args=[listing.pk],
                ),
                {"quantity": 1},
            ),
            (
                self.seller,
                reverse(
                    "shop:cancel_market_listing",
                    args=[listing.pk],
                ),
                {},
            ),
        )

        listing.refresh_from_db()

        self.assertIn(
            listing.status,
            [
                MarketListing.Status.SOLD,
                MarketListing.Status.CANCELLED,
            ],
        )

        total_quantity = sum(
            InventoryItem.objects.filter(
                item=self.item
            ).values_list("quantity", flat=True)
        )

        self.assertEqual(total_quantity, 1)
        self.assertEqual(self.total_gold(), 3000)

        expected_owner = (
            self.buyer1
            if listing.status == MarketListing.Status.SOLD
            else self.seller
        )

        self.assertEqual(
            InventoryItem.objects.get(
                item=self.item
            ).character_id,
            expected_owner.pk,
        )

    def test_SEC03_concurrent_npc_purchase(self):
        stock = ShopStock.objects.create(
            item=self.item,
            stock=1,
        )

        url = reverse(
            "shop:buy_item",
            args=[stock.pk],
        )

        self.race(
            (self.buyer1, url, {"quantity": 1}),
            (self.buyer2, url, {"quantity": 1}),
        )

        stock.refresh_from_db()

        self.assertEqual(stock.stock, 0)

        total_quantity = sum(
            InventoryItem.objects.filter(
                item=self.item
            ).values_list("quantity", flat=True)
        )

        self.assertEqual(total_quantity, 1)
        self.assertEqual(self.total_gold(), 2990)

    def test_SEC06_concurrent_reciprocal_purchase(self):
        listing1 = self.create_material_listing(
            self.buyer1
        )
        listing2 = self.create_material_listing(
            self.buyer2
        )

        self.race(
            (
                self.buyer1,
                reverse(
                    "shop:buy_market_listing",
                    args=[listing2.pk],
                ),
                {"quantity": 1},
            ),
            (
                self.buyer2,
                reverse(
                    "shop:buy_market_listing",
                    args=[listing1.pk],
                ),
                {"quantity": 1},
            ),
        )

        listing1.refresh_from_db()
        listing2.refresh_from_db()

        self.assertEqual(
            listing1.status, MarketListing.Status.SOLD
        )
        self.assertEqual(
            listing2.status, MarketListing.Status.SOLD
        )
        self.assertEqual(self.total_gold(), 3000)

        for buyer in (self.buyer1, self.buyer2):
            buyer.refresh_from_db()
            self.assertEqual(buyer.gold, 1000)
            self.assertEqual(
                InventoryItem.objects.get(
                    character=buyer,
                    item=self.item,
                ).quantity,
                1,
            )

    def create_clock(self, owner):
        item = Item.objects.create(
            name="セキュリティ検証時計",
            category="consumable",
            is_usable=True,
            cooldown_reduction_days=1,
            market_sellable=True,
        )

        return InventoryItem.objects.create(
            character=owner,
            item=item,
            quantity=1,
        )

    def test_SEC04_concurrent_item_use(self):
        from datetime import timedelta
        from django.utils import timezone

        inventory = self.create_clock(self.buyer1)

        url = reverse(
            "inventory:use_item",
            args=[inventory.pk],
        )

        before = timezone.now()

        self.race(
            (self.buyer1, url, {}),
            (self.buyer1, url, {}),
        )

        self.buyer1.refresh_from_db()

        self.assertFalse(
            InventoryItem.objects.filter(
                pk=inventory.pk
            ).exists()
        )

        expires = (
            self.buyer1.exploration_cooldown_reduced_until
        )

        self.assertIsNotNone(expires)
        self.assertGreaterEqual(
            expires,
            before + timedelta(days=1),
        )
        self.assertLessEqual(
            expires,
            timezone.now() + timedelta(days=1),
        )

    def test_SEC05_item_use_and_market_listing(self):
        inventory = self.create_clock(self.buyer1)

        use_url = reverse(
            "inventory:use_item",
            args=[inventory.pk],
        )

        list_url = reverse(
            "shop:create_market_listing",
            args=[inventory.pk],
        )

        self.race(
            (self.buyer1, use_url, {}),
            (
                self.buyer1,
                list_url,
                {"quantity": 1, "unit_price": 100},
            ),
        )

        self.buyer1.refresh_from_db()

        used = (
            self.buyer1.exploration_cooldown_reduced_until
            is not None
        )

        listed = MarketListing.objects.filter(
            seller=self.buyer1,
            item_id=inventory.item_id,
            status=MarketListing.Status.LISTED,
        ).exists()

        self.assertNotEqual(used, listed)

        self.assertFalse(
            InventoryItem.objects.filter(
                pk=inventory.pk
            ).exists()
        )

        self.assertEqual(self.total_gold(), 3000)

    def test_SEC07_invalid_purchase_quantities(self):
        stock = ShopStock.objects.create(
            item=self.item,
            stock=2,
        )

        listing = self.create_material_listing()

        for quantity in ("0", "-1", "abc", "1.5", "99999999999999999999"):
            with self.subTest(quantity=quantity):

                self.post(
                    self.buyer1,
                    reverse(
                        "shop:buy_item",
                        args=[stock.pk],
                    ),
                    {"quantity": quantity},
                )

                self.post(
                    self.buyer1,
                    reverse(
                        "shop:buy_market_listing",
                        args=[listing.pk],
                    ),
                    {"quantity": quantity},
                )

                stock.refresh_from_db()
                listing.refresh_from_db()

                self.assertEqual(stock.stock, 2)
                self.assertEqual(listing.quantity, 1)
                self.assertEqual(
                    listing.status,
                    MarketListing.Status.LISTED,
                )
                self.assertEqual(self.total_gold(), 3000)

                self.assertFalse(
                    InventoryItem.objects.filter(
                        character=self.buyer1,
                        item=self.item,
                    ).exists()
                )

    def test_SEC08_invalid_listing_prices(self):
        inventory = InventoryItem.objects.create(
            character=self.seller,
            item=self.item,
            quantity=1,
        )

        url = reverse(
            "shop:create_market_listing",
            args=[inventory.pk],
        )

        for price in ("0", "-1", "abc", "1.5", "99999999999999999999"):
            with self.subTest(price=price):

                response = self.post(
                    self.seller,
                    url,
                    {"quantity": 1, "unit_price": price},
                )

                self.assertEqual(response.status_code, 302)

                inventory.refresh_from_db()

                self.assertEqual(inventory.quantity, 1)
                self.assertFalse(
                    MarketListing.objects.filter(
                        seller=self.seller
                    ).exists()
                )

                self.assertEqual(self.total_gold(), 3000)

    def test_SEC09_other_users_item_cannot_be_used(self):
        inventory = self.create_clock(self.seller)

        self.post(
            self.buyer1,
            reverse(
                "inventory:use_item",
                args=[inventory.pk],
            ),
            {},
        )

        inventory.refresh_from_db()
        self.seller.refresh_from_db()
        self.buyer1.refresh_from_db()

        self.assertEqual(inventory.quantity, 1)
        self.assertIsNone(
            self.seller.exploration_cooldown_reduced_until
        )
        self.assertIsNone(
            self.buyer1.exploration_cooldown_reduced_until
        )

    def test_SEC10_other_users_equipment_cannot_be_changed(self):
        from apps.inventory.test_synthesis_material_selection import (
            create_equipment,
        )

        master = create_equipment("所有権検証の剣")

        owned = OwnedEquipment.objects.create(
            character=self.seller,
            equipment=master,
            battle_power=11,
            is_equipped=False,
        )

        response = self.post(
            self.buyer1,
            reverse(
                "inventory:equip_equipment",
                args=[owned.pk],
            ),
            {},
        )

        self.assertEqual(response.status_code, 404)

        owned.refresh_from_db()
        self.assertFalse(owned.is_equipped)

        owned.is_equipped = True
        owned.save(update_fields=["is_equipped"])

        response = self.post(
            self.buyer1,
            reverse(
                "inventory:unequip_equipment",
                args=[owned.pk],
            ),
            {},
        )

        self.assertEqual(response.status_code, 404)

        owned.refresh_from_db()
        self.assertTrue(owned.is_equipped)
        self.assertEqual(
            owned.character_id,
            self.seller.pk,
        )

    def test_SEC11_market_seller_gold_overflow(self):
        limit = 2_147_483_647

        self.seller.gold = limit
        self.seller.save(update_fields=["gold"])

        listing = self.create_material_listing()

        response = self.post(
            self.buyer1,
            reverse(
                "shop:buy_market_listing",
                args=[listing.pk],
            ),
            {"quantity": 1},
        )

        self.assertEqual(response.status_code, 302)

        self.seller.refresh_from_db()
        self.buyer1.refresh_from_db()
        listing.refresh_from_db()

        self.assertEqual(self.seller.gold, limit)
        self.assertEqual(self.buyer1.gold, 1000)
        self.assertEqual(
            listing.status,
            MarketListing.Status.LISTED,
        )
        self.assertEqual(listing.quantity, 1)

    def test_SEC12_market_inventory_overflow(self):
        limit = 2_147_483_647

        inventory = InventoryItem.objects.create(
            character=self.buyer1,
            item=self.item,
            quantity=limit,
        )

        listing = self.create_material_listing()

        response = self.post(
            self.buyer1,
            reverse(
                "shop:buy_market_listing",
                args=[listing.pk],
            ),
            {"quantity": 1},
        )

        self.assertEqual(response.status_code, 302)

        inventory.refresh_from_db()
        listing.refresh_from_db()

        self.assertEqual(inventory.quantity, limit)
        self.assertEqual(self.total_gold(), 3000)
        self.assertEqual(
            listing.status,
            MarketListing.Status.LISTED,
        )
        self.assertEqual(listing.quantity, 1)

    def test_SEC13_npc_inventory_overflow(self):
        limit = 2_147_483_647

        inventory = InventoryItem.objects.create(
            character=self.buyer1,
            item=self.item,
            quantity=limit,
        )

        stock = ShopStock.objects.create(
            item=self.item,
            stock=1,
        )

        response = self.post(
            self.buyer1,
            reverse(
                "shop:buy_item",
                args=[stock.pk],
            ),
            {"quantity": 1},
        )

        self.assertEqual(response.status_code, 302)

        inventory.refresh_from_db()
        stock.refresh_from_db()

        self.assertEqual(inventory.quantity, limit)
        self.assertEqual(stock.stock, 1)
        self.assertEqual(self.total_gold(), 3000)

    def test_SEC14_cancel_inventory_overflow(self):
        limit = 2_147_483_647

        listing = self.create_material_listing()

        inventory = InventoryItem.objects.create(
            character=self.seller,
            item=self.item,
            quantity=limit,
        )

        response = self.post(
            self.seller,
            reverse(
                "shop:cancel_market_listing",
                args=[listing.pk],
            ),
            {},
        )

        self.assertEqual(response.status_code, 302)

        inventory.refresh_from_db()
        listing.refresh_from_db()

        self.assertEqual(inventory.quantity, limit)
        self.assertEqual(
            listing.status,
            MarketListing.Status.LISTED,
        )
        self.assertEqual(listing.quantity, 1)

    def test_SEC15_fish_sale_gold_overflow(self):
        limit = 2_147_483_647

        self.seller.gold = limit
        self.seller.save(update_fields=["gold"])

        fish, _ = Item.objects.get_or_create(
            name="コモンの魚",
            defaults={
                "category": "material",
                "npc_sellable": True,
            },
        )

        inventory = InventoryItem.objects.create(
            character=self.seller,
            item=fish,
            quantity=1,
        )

        response = self.post(
            self.seller,
            reverse(
                "shop:sell_fish",
                args=[inventory.pk],
            ),
            {"quantity": 1},
        )

        self.assertEqual(response.status_code, 302)

        inventory.refresh_from_db()
        self.seller.refresh_from_db()

        self.assertEqual(self.seller.gold, limit)
        self.assertEqual(inventory.quantity, 1)

    def test_SEC16_market_exact_limit(self):
        limit = 2_147_483_647

        self.seller.gold = limit - 100
        self.seller.save(update_fields=["gold"])

        inventory = InventoryItem.objects.create(
            character=self.buyer1,
            item=self.item,
            quantity=limit - 1,
        )

        listing = self.create_material_listing()

        response = self.post(
            self.buyer1,
            reverse("shop:buy_market_listing", args=[listing.pk]),
            {"quantity": 1},
        )

        self.assertEqual(response.status_code, 302)

        self.seller.refresh_from_db()
        self.buyer1.refresh_from_db()
        inventory.refresh_from_db()
        listing.refresh_from_db()

        self.assertEqual(self.seller.gold, limit)
        self.assertEqual(self.buyer1.gold, 900)
        self.assertEqual(inventory.quantity, limit)
        self.assertEqual(listing.status, MarketListing.Status.SOLD)

    def test_SEC17_npc_exact_inventory_limit(self):
        limit = 2_147_483_647

        inventory = InventoryItem.objects.create(
            character=self.buyer1,
            item=self.item,
            quantity=limit - 1,
        )

        stock = ShopStock.objects.create(
            item=self.item,
            stock=1,
        )

        response = self.post(
            self.buyer1,
            reverse("shop:buy_item", args=[stock.pk]),
            {"quantity": 1},
        )

        self.assertEqual(response.status_code, 302)

        inventory.refresh_from_db()
        stock.refresh_from_db()
        self.buyer1.refresh_from_db()

        self.assertEqual(inventory.quantity, limit)
        self.assertEqual(stock.stock, 0)
        self.assertEqual(self.buyer1.gold, 990)

    def test_SEC18_cancel_exact_inventory_limit(self):
        limit = 2_147_483_647
        listing = self.create_material_listing()

        inventory = InventoryItem.objects.create(
            character=self.seller,
            item=self.item,
            quantity=limit - 1,
        )

        response = self.post(
            self.seller,
            reverse("shop:cancel_market_listing", args=[listing.pk]),
            {},
        )

        self.assertEqual(response.status_code, 302)

        inventory.refresh_from_db()
        listing.refresh_from_db()

        self.assertEqual(inventory.quantity, limit)
        self.assertEqual(listing.status, MarketListing.Status.CANCELLED)

    def test_SEC19_fish_sale_exact_gold_limit(self):
        limit = 2_147_483_647

        self.seller.gold = limit - 2
        self.seller.save(update_fields=["gold"])

        fish, _ = Item.objects.get_or_create(
            name="コモンの魚",
            defaults={
                "category": "material",
                "npc_sellable": True,
            },
        )

        inventory = InventoryItem.objects.create(
            character=self.seller,
            item=fish,
            quantity=1,
        )

        response = self.post(
            self.seller,
            reverse("shop:sell_fish", args=[inventory.pk]),
            {"quantity": 1},
        )

        self.assertEqual(response.status_code, 302)

        self.seller.refresh_from_db()

        self.assertEqual(self.seller.gold, limit)
        self.assertFalse(
            InventoryItem.objects.filter(pk=inventory.pk).exists()
        )
