from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest.mock import patch

from django.db import close_old_connections, connections
from django.test import Client, TestCase, TransactionTestCase
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import Character, User
from apps.achievements.models import AchievementStats, CharacterAchievement
from apps.inventory.models import Equipment, InventoryItem, Item, OwnedEquipment
from apps.inventory.services import determine_special_effect
from apps.shop.models import MarketListing


def create_equipment(name):
    return Equipment.objects.create(
        item=Item.objects.create(name=name, category=Item.Category.EQUIPMENT, market_sellable=True),
        slot=Equipment.Slot.WEAPON,
        rank=Equipment.Rank.F,
        style=Equipment.Style.PHYSICAL,
        base_battle_power=11,
    )


def selection(materials, count=1, **parameters):
    first = materials[0]
    return {
        "bulk_synthesis": "1",
        "material_mode": "individual",
        "material_group": f"{first.equipment_id}:{first.enhancement_level}",
        "equipment_ids": [material.pk for material in materials],
        "material_effects": [material.special_effect for material in materials],
        "synthesis_count": count,
        **parameters,
    }


class SynthesisMaterialSelectionTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user(user_id="synthesis-selection", email="material-select@example.invalid")
        cls.character = Character.objects.create(user=cls.user, name="合成試験", gold=100)
        cls.other_character = Character.objects.create(
            user=User.objects.create_user(user_id="other-synthesis", email="other-owner@example.invalid"),
            name="別の所有者",
        )
        cls.equipment = create_equipment("素材選択の剣")
        cls.other_equipment = create_equipment("別種の剣")

    def setUp(self):
        self.client.force_login(self.user)
        self.url = reverse("inventory:synthesis")

    def material(self, effect="", **overrides):
        return OwnedEquipment.objects.create(**{
            "character": self.character, "equipment": self.equipment,
            "battle_power": 11, "special_effect": effect, **overrides,
        })

    def list_material(self, material):
        return MarketListing.objects.create(
            seller=self.character, item=self.equipment.item, owned_equipment=material, unit_price=1,
        )

    def assert_rejected(self, payload, error):
        before = list(OwnedEquipment.objects.order_by("pk").values())
        response = self.client.post(self.url, payload, follow=True)
        self.assertContains(response, error)
        self.assertEqual(list(OwnedEquipment.objects.order_by("pk").values()), before)
        self.character.refresh_from_db()
        self.assertEqual(self.character.gold, 100)
        self.assertFalse(AchievementStats.objects.filter(character=self.character, synthesis_count__gt=0).exists())

    @patch("apps.inventory.services.determine_synthesis_result", return_value="success")
    def test_automatic_selection_prioritizes_unmodified_then_lower_power(self, _):
        special = self.material("poison")
        strong = self.material(battle_power=15)
        weak = [self.material(battle_power=10) for _ in range(4)]
        response = self.client.get(self.url)
        group = response.context["synthesis_groups"][0]
        self.assertEqual(group["selected_material_ids"].split(","), [
            str(material.pk) for material in [*weak, strong, special]
        ])
        self.assertContains(response, 'name="material_mode" value="auto" checked')
        self.client.post(self.url, {
            "bulk_synthesis": "1", "selected_materials": group["selected_material_ids"],
            "synthesis_count": "1",
        })
        self.assertCountEqual(
            OwnedEquipment.objects.filter(enhancement_level=0).values_list("pk", flat=True),
            [weak[-1].pk, strong.pk, special.pk],
        )

    @patch("apps.inventory.services.determine_synthesis_result", return_value="success")
    def test_individual_catalog_includes_all_eligible_instances_and_consumes_exact_ids(self, _):
        ordinary = [self.material() for _ in range(31)]
        poison1, poison2 = self.material("poison"), self.material("poison")
        weakness = self.material("dex_down")
        equipped = self.material(is_equipped=True)
        other_level = self.material(enhancement_level=1)
        other_owner = self.material(character=self.other_character)
        listed = self.material()
        self.list_material(listed)
        response = self.client.get(self.url)
        group = f"{self.equipment.pk}:0"
        self.assertContains(response, 'id="synthesis-review"')
        catalog = response.context["material_catalog"][group]["materials"]
        self.assertCountEqual([material["id"] for material in catalog], [
            str(material.pk) for material in [*ordinary, poison1, poison2, weakness]
        ])
        self.assertEqual({material["effectLabel"] for material in catalog}, {"無名", "毒牙", "衰弱"})
        self.assertFalse({str(material.pk) for material in (equipped, listed, other_level, other_owner)} & {
            material["id"] for material in catalog
        })
        response = self.client.post(self.url, selection([poison2, weakness, ordinary[-1]]), follow=True)
        self.assertContains(response, "1回の合成が完了しました")
        self.assertFalse(OwnedEquipment.objects.filter(pk__in=[poison2.pk, weakness.pk, ordinary[-1].pk]).exists())
        self.assertTrue(OwnedEquipment.objects.filter(pk=poison1.pk).exists())
        self.assertTrue(OwnedEquipment.objects.filter(pk=ordinary[0].pk).exists())
        self.assertEqual(self.client.get(reverse("inventory:inventory")).status_code, 200)

    @patch("apps.inventory.services.determine_synthesis_result")
    def test_bulk_preserves_batch_order_and_updates_q_guarantees_achievements(self, normal_roll):
        self.character.last_synthesis_date = timezone.localdate()
        self.character.daily_synthesis_count = 2
        self.character.save(update_fields=["last_synthesis_date", "daily_synthesis_count"])
        stats = AchievementStats.objects.create(character=self.character, synthesis_count=8)
        guarantee = InventoryItem.objects.create(
            character=self.character, item=Item.objects.get(name="合成成功保証書"), quantity=3,
        )
        materials = [self.material(effect) for effect in ["poison", "", "dex_down", "physical_damage", "", ""]]
        order = [5, 3, 1, 4, 0, 2]
        with patch("apps.inventory.services.determine_special_effect", wraps=determine_special_effect) as effects:
            response = self.client.post(self.url, selection(
                [materials[index] for index in order], 2, use_guarantee="on", confirmed_cost="10",
            ), follow=True)
        self.assertContains(response, "2回の合成が完了しました")
        self.assertContains(response, "消費Q：10Q")
        normal_roll.assert_not_called()
        self.assertEqual([[item.pk for item in call.args[0]] for call in effects.call_args_list], [
            [materials[index].pk for index in order[:3]], [materials[index].pk for index in order[3:]],
        ])
        self.character.refresh_from_db()
        stats.refresh_from_db()
        guarantee.refresh_from_db()
        self.assertEqual((self.character.daily_synthesis_count, self.character.gold, guarantee.quantity), (4, 90, 1))
        self.assertEqual((stats.synthesis_count, stats.synthesis_success_count), (10, 2))
        self.assertTrue(CharacterAchievement.objects.filter(
            character=self.character, achievement__code="synthesis_10",
        ).exists())
        self.assertEqual(list(OwnedEquipment.objects.filter(character=self.character).values_list(
            "enhancement_level", flat=True,
        )), [1, 1])

    def test_rejects_invalid_selections_before_consuming_any_batch(self):
        valid = [self.material() for _ in range(6)]
        listed = self.material()
        self.list_material(listed)
        foreign = self.material(character=self.other_character)
        mismatched = self.material(equipment=self.other_equipment)
        enhanced = self.material(enhancement_level=1)
        equipped = self.material(is_equipped=True)
        for payload, error in (
            (selection([valid[0], valid[0], valid[1]]), "同じ所持装備は複数回選択できません"),
            (selection([*valid[:5], valid[0]], 2), "同じ所持装備は複数回選択できません"),
            (selection([*valid[:5], foreign], 2), "所持していません"),
            (selection([*valid[:2], mismatched]), "同じ装備を3つ選んでください"),
            (selection([*valid[:2], enhanced]), "同じ+値の装備を3つ選んでください"),
            (selection([*valid[:2], equipped]), "装備中の装備は合成できません"),
            (selection([*valid[:2], listed]), "出品中の装備は合成できません"),
            (selection(valid[:2]), "合成には1回につき装備が3つ必要です"),
            (selection(valid, 11), "合成回数は1〜10回"),
            (selection(valid, 2, use_guarantee="on"), "合成成功保証書が不足"),
        ):
            with self.subTest(error=error):
                self.assert_rejected(payload, error)

    def test_rejects_missing_material_and_changes_to_group_or_effect(self):
        materials = [self.material() for _ in range(4)]
        deleted = materials[-1]
        payload = selection([*materials[:2], deleted])
        deleted.delete()
        self.assert_rejected(payload, "すでに消費されたか")
        payload = selection(materials[:3])
        OwnedEquipment.objects.filter(pk=materials[0].pk).update(special_effect="poison")
        self.assert_rejected(payload, "選択した素材が変更されています")
        payload["material_effects"][0] = "poison"
        OwnedEquipment.objects.filter(pk__in=payload["equipment_ids"]).update(enhancement_level=1)
        self.assert_rejected(payload, "選択した素材が変更されています")

    def test_rejects_stale_cost_and_insufficient_q(self):
        materials = [self.material() for _ in range(3)]
        self.character.daily_synthesis_count = 3
        self.character.last_synthesis_date = timezone.localdate()
        self.character.save(update_fields=["daily_synthesis_count", "last_synthesis_date"])
        self.assert_rejected(selection(materials, confirmed_cost="0"), "合成料金が変わりました")
        self.character.gold = 9
        self.character.save(update_fields=["gold"])
        response = self.client.post(self.url, selection(materials, confirmed_cost="10"), follow=True)
        self.assertContains(response, "合成に必要なQが不足しています")
        self.assertEqual(OwnedEquipment.objects.filter(pk__in=[item.pk for item in materials]).count(), 3)

    def test_authentication_csrf_and_valid_token(self):
        materials = [self.material() for _ in range(3)]
        payload = selection(materials)
        self.assertEqual(Client().post(self.url, payload).status_code, 302)
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.user)
        self.assertEqual(client.post(self.url, payload).status_code, 403)
        self.assertEqual(OwnedEquipment.objects.count(), 3)
        client.get(self.url)
        response = client.post(self.url, payload, headers={"X-CSRFToken": client.cookies["csrftoken"].value}, follow=True)
        self.assertContains(response, "1回の合成が完了しました")


class SynthesisMaterialConcurrencyTests(TransactionTestCase):
    def setUp(self):
        self.user = User.objects.create_user(user_id="concurrent-synth")
        self.character = Character.objects.create(user=self.user, name="並行合成", gold=50)
        self.equipment = create_equipment("並行合成の剣")
        self.materials = [OwnedEquipment.objects.create(
            character=self.character, equipment=self.equipment, battle_power=11,
        ) for _ in range(3)]
        self.synthesis = (reverse("inventory:synthesis"), selection(self.materials))
        self.first_id = self.materials[0].pk

    def race(self, first, second):
        ready = Barrier(2)

        def submit(request):
            close_old_connections()
            try:
                client = Client()
                client.force_login(self.user)
                ready.wait(timeout=10)
                return client.post(*request).status_code
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as executor:
            futures = [executor.submit(submit, request) for request in (first, second)]
            statuses = [future.result(timeout=20) for future in futures]
        self.assertEqual(statuses[0], 302)
        self.assertIn(statuses[1], (302, 404))
        self.character.refresh_from_db()

    @patch("apps.inventory.services.determine_synthesis_result", return_value="success")
    def test_two_posts_consume_and_record_the_batch_once(self, _):
        self.race(self.synthesis, self.synthesis)
        self.assertEqual(self.character.daily_synthesis_count, 1)
        self.assertEqual(OwnedEquipment.objects.get(character=self.character).enhancement_level, 1)
        self.assertEqual(AchievementStats.objects.get(character=self.character).synthesis_count, 1)

    @patch("apps.inventory.services.determine_synthesis_result", return_value="success")
    def test_synthesis_and_market_listing_are_exclusive(self, _):
        listing_url = reverse("shop:create_equipment_listing", args=[self.first_id])
        self.race(self.synthesis, (listing_url, {"unit_price": 2}))
        listed = MarketListing.objects.filter(owned_equipment_id=self.first_id, status=MarketListing.Status.LISTED)
        if self.character.daily_synthesis_count:
            self.assertEqual(self.character.daily_synthesis_count, 1)
            self.assertFalse(MarketListing.objects.exists())
            self.assertEqual(OwnedEquipment.objects.filter(character=self.character).count(), 1)
        else:
            self.assertTrue(listed.exists())
            self.assertEqual(OwnedEquipment.objects.filter(character=self.character).count(), 3)

    @patch("apps.inventory.services.determine_synthesis_result", return_value="success")
    def test_synthesis_and_equipping_are_exclusive(self, _):
        equip_url = reverse("inventory:equip_equipment", args=[self.first_id])
        self.race(self.synthesis, (equip_url, {}))
        if self.character.daily_synthesis_count:
            self.assertEqual(self.character.daily_synthesis_count, 1)
            self.assertFalse(OwnedEquipment.objects.filter(pk=self.first_id).exists())
            self.assertFalse(OwnedEquipment.objects.filter(character=self.character, is_equipped=True).exists())
        else:
            self.assertTrue(OwnedEquipment.objects.get(pk=self.first_id).is_equipped)
            self.assertEqual(OwnedEquipment.objects.filter(character=self.character).count(), 3)
