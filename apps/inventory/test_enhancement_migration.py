from django.db import connection
from django.db.migrations.exceptions import IrreversibleError
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase

from apps.accounts.models import Character, User
from apps.shop.models import MarketListing

from .models import Equipment, Item, OwnedEquipment


class EquipmentEnhancementMigrationTests(TransactionTestCase):
    original = ("inventory", "0012_add_debug_burger")
    widened = ("inventory", "0013_widen_owned_equipment_fields")
    migrated = ("inventory", "0014_equipment_enhancement_v31")

    def start_from(self, node):
        executor = MigrationExecutor(connection)
        self.assertFalse(OwnedEquipment.objects.exists())
        # このテストDBのデータ移行記録だけを外し、移行前データから前進できるようにする。
        # 0014はデータ移行のみなので、0013までのスキーマ変更は正規の手順で検証できる。
        executor.recorder.record_unapplied(*self.migrated)
        self.addCleanup(lambda: MigrationExecutor(connection).migrate([self.migrated]))
        MigrationExecutor(connection).migrate([node])

    def create_master(self, rank, index):
        return Equipment.objects.create(
            item=Item.objects.create(name=f"移行試験{index}", category="equipment"),
            rank=rank, slot="weapon" if index % 2 else "head",
            style="physical" if index % 2 else "magic",
            base_battle_power=101 + index, strength_rate=35, intelligence_rate=65,
        )

    def test_forward_migration_updates_all_states_and_refuses_reverse(self):
        self.start_from(self.original)
        seller, buyer = [
            Character.objects.create(
                user=User.objects.create_user(
                    user_id=f"migrate-equip-{index}", email=f"migrate-equip-{index}@example.invalid",
                ),
                name=f"移行の所有者{index}",
            )
            for index in (1, 2)
        ]
        cases = (
            ("F", 0, 12, 12), ("F", 11, 12, 7712), ("E", 12, 16, 18509), ("D", 13, 26, 43445),
            ("C", 15, 36, 97172), ("B", 20, 46, 242422), ("A", 1000, 56, 58130413),
            ("S", 1_000_000, 86, 126647740176),
        )
        rows = []
        for index, (rank, level, base, power) in enumerate(cases):
            master = self.create_master(rank, index)
            owned = OwnedEquipment.objects.create(
                character=seller if index % 2 else buyer, equipment=master,
                enhancement_level=level, battle_power=859 + index,
                is_equipped=index == 0, special_effect="poison" if index % 2 else "",
            )
            rows.append((
                Equipment.objects.filter(pk=master.pk).values().get() | {"base_battle_power": base},
                OwnedEquipment.objects.filter(pk=owned.pk).values().get() | {"battle_power": power},
            ))
        listing = MarketListing.objects.create(
            seller=seller, item_id=rows[1][0]["item_id"], owned_equipment_id=rows[1][1]["id"], unit_price=37,
        )
        listing_before = MarketListing.objects.filter(pk=listing.pk).values().get()

        MigrationExecutor(connection).migrate([self.migrated])
        for master, owned in rows:
            self.assertEqual(Equipment.objects.filter(pk=master["id"]).values().get(), master)
            self.assertEqual(OwnedEquipment.objects.filter(pk=owned["id"]).values().get(), owned)
        self.assertEqual(MarketListing.objects.filter(pk=listing.pk).values().get(), listing_before)
        with self.assertRaises(IrreversibleError):
            MigrationExecutor(connection).migrate([self.widened])

    def test_out_of_range_migration_rolls_back_updates(self):
        self.start_from(self.widened)
        master = self.create_master("S", 0)
        character = Character.objects.create(user=User.objects.create_user(user_id="migration-overflow"),
                                             name="移行上限試験")
        owned = OwnedEquipment.objects.create(
            character=character, equipment=master, enhancement_level=2**63 - 1, battle_power=17,
        )
        try:
            with self.assertRaisesMessage(ValueError, f"所持装備ID {owned.pk}"):
                MigrationExecutor(connection).migrate([self.migrated])
            master.refresh_from_db()
            owned.refresh_from_db()
            self.assertEqual((master.base_battle_power, owned.battle_power), (101, 17))
            self.assertNotIn(self.migrated, MigrationExecutor(connection).recorder.applied_migrations())
        finally:
            owned.delete()
