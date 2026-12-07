from datetime import timedelta
from io import StringIO
from uuid import uuid4
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import Character
from apps.inventory.models import Item, InventoryItem

from .models import RaidBoss, RaidSession, RaidMaterialLot
from .exchange import SHARD, TREASURE
from .exchange_period import (
    get_exchange_deadline,
    is_exchange_period_open,
)
from .material_services import (
    register_material_lot,
    expire_raid_materials,
    get_valid_material_quantities,
    can_access_raid_exchange,
)
from .exchange_services import exchange_raid_materials
from .treasure_services import open_raid_treasure
from .treasure_lot_services import register_treasure_lot
from .services import RaidError


class RaidExchangeExpirationTests(TestCase):

    def setUp(self):
        self.now = timezone.now()

        self.user = get_user_model().objects.create_user(
            user_id="raid_expiration_test",
            email="raid-expiration@example.com",
            password="testpass123",
        )

        self.character = Character.objects.create(
            user=self.user,
            name="期限管理試験勇者",
            race="human",
            job="wanderer",
        )

        self.boss = RaidBoss.objects.get(code="acherodia")
        self.client.force_login(self.user)

    def session(self, hours_ago=0, is_test=False):
        return RaidSession.objects.create(
            boss=self.boss,
            max_hp=self.boss.max_hp,
            max_mp=self.boss.max_mp,
            strength=self.boss.strength,
            intelligence=self.boss.intelligence,
            dexterity=self.boss.dexterity,
            agility=self.boss.agility,
            vitality=self.boss.vitality,
            luck=self.boss.luck,
            current_hp=0,
            status=RaidSession.Status.DEFEATED,
            is_test=is_test,
            ended_at=self.now - timedelta(hours=hours_ago),
        )

    def grant(self, session, quantity):
        item = Item.objects.get(name=SHARD)

        register_material_lot(
            self.character, session, item, quantity
        )

        entry, created = InventoryItem.objects.get_or_create(
            character=self.character,
            item=item,
            defaults={"quantity": quantity},
        )

        if not created:
            entry.quantity += quantity
            entry.save(update_fields=["quantity"])

    def quantity(self, name=SHARD):
        return InventoryItem.objects.filter(
            character=self.character,
            item__name=name,
        ).values_list("quantity", flat=True).first() or 0

    def test_before_deadline(self):
        session = self.session()
        deadline = get_exchange_deadline(session)

        self.assertTrue(is_exchange_period_open(
            session, deadline - timedelta(seconds=1)
        ))

    def test_exact_deadline(self):
        session = self.session()

        self.assertFalse(is_exchange_period_open(
            session, get_exchange_deadline(session)
        ))

    def test_test_session_excluded(self):
        session = self.session(is_test=True)
        self.assertIsNone(get_exchange_deadline(session))

    def test_no_material_access_denied(self):
        self.session()

        self.assertFalse(
            can_access_raid_exchange(self.character)
        )

        response = self.client.get(reverse("raid:exchange"))
        self.assertEqual(response.status_code, 404)

    def test_valid_material_access(self):
        session = self.session()
        self.grant(session, 100)

        self.assertTrue(
            can_access_raid_exchange(self.character)
        )

        response = self.client.get(reverse("raid:exchange"))
        self.assertEqual(response.status_code, 200)

    def test_expired_material_removed(self):
        session = self.session()
        self.grant(session, 100)

        deadline = get_exchange_deadline(session)

        removed = expire_raid_materials(
            self.character, now=deadline
        )

        self.assertEqual(removed, 100)
        self.assertEqual(self.quantity(), 0)

    def test_multiple_sessions(self):
        old = self.session(hours_ago=48)
        new = self.session()

        self.grant(old, 100)
        self.grant(new, 50)

        expire_raid_materials(
            self.character,
            now=get_exchange_deadline(old),
        )

        self.assertEqual(self.quantity(), 50)

        self.assertEqual(
            get_valid_material_quantities(
                self.character,
                now=get_exchange_deadline(old),
            )[SHARD],
            50,
        )

    def test_oldest_material_consumed_first(self):
        old = self.session(hours_ago=48)
        new = self.session()

        self.grant(old, 30)
        self.grant(new, 100)

        exchange_raid_materials(
            self.character, "cooldown_clock_1", uuid4()
        )

        self.assertEqual(
            RaidMaterialLot.objects.get(
                session=old, character=self.character
            ).quantity,
            10,
        )

        self.assertEqual(
            RaidMaterialLot.objects.get(
                session=new, character=self.character
            ).quantity,
            100,
        )

        self.assertEqual(self.quantity(), 110)

    def test_exchange_after_deadline_rejected(self):
        session = self.session()
        self.grant(session, 100)

        with patch(
            "apps.raid.exchange_services.timezone.now",
            return_value=get_exchange_deadline(session),
        ):
            with self.assertRaises(RaidError):
                exchange_raid_materials(
                    self.character,
                    "cooldown_clock_1",
                    uuid4(),
                )

    def test_expired_treasure_material_not_granted(self):
        session = self.session(hours_ago=73)

        register_treasure_lot(
            self.character, session, 1
        )

        InventoryItem.objects.create(
            character=self.character,
            item=Item.objects.get(name=TREASURE),
            quantity=1,
        )

        with patch(
            "apps.raid.treasure_services.roll_treasure",
            return_value=(SHARD, 10),
        ):
            result = open_raid_treasure(
                self.character, uuid4()
            )

        self.assertEqual(self.quantity(), 0)
        self.assertEqual(self.quantity(TREASURE), 0)
        self.assertIn("期限切れ", result.item_name)

    def test_expiration_command(self):
        session = self.session()
        self.grant(session, 100)

        with patch(
            "django.utils.timezone.now",
            return_value=get_exchange_deadline(session),
        ):
            call_command(
                "expire_raid_materials",
                "--dry-run",
                stdout=StringIO(),
            )

            self.assertEqual(self.quantity(), 100)

            call_command(
                "expire_raid_materials",
                stdout=StringIO(),
            )

            self.assertEqual(self.quantity(), 0)

            call_command(
                "expire_raid_materials",
                stdout=StringIO(),
            )

            self.assertEqual(self.quantity(), 0)

    def test_post_without_material_rejected(self):
        self.session()

        response = self.client.post(
            reverse("raid:exchange_execute"),
            {
                "recipe_code": "cooldown_clock_1",
                "request_id": str(uuid4()),
            },
        )

        self.assertEqual(response.status_code, 404)

    def test_old_material_not_revived(self):
        old = self.session(hours_ago=48)
        self.grant(old, 100)

        deadline = get_exchange_deadline(old)
        self.session()

        expire_raid_materials(
            self.character, now=deadline
        )

        self.assertFalse(
            can_access_raid_exchange(
                self.character, now=deadline
            )
        )

        self.assertEqual(self.quantity(), 0)

    def test_untracked_material_not_accepted(self):
        self.session()

        InventoryItem.objects.create(
            character=self.character,
            item=Item.objects.get(name=SHARD),
            quantity=100,
        )

        self.assertFalse(
            can_access_raid_exchange(self.character)
        )

        with self.assertRaises(RaidError):
            exchange_raid_materials(
                self.character,
                "cooldown_clock_1",
                uuid4(),
            )
