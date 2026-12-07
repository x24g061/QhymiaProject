from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest import skipUnless
from unittest.mock import patch
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.db import connection, connections
from django.test import TransactionTestCase

from apps.accounts.models import Character
from apps.inventory.models import Item, InventoryItem

from .exchange import (
    SHARD,
    FRAGMENT,
    CORE,
    TREASURE,
)

from .models import (
    RaidExchangeHistory,
    RaidTreasureHistory,
)

from .exchange_services import exchange_raid_materials
from .treasure_services import open_raid_treasure
from .services import RaidError


CLOCK = "CT短縮時計（1日）"


@skipUnless(
    connection.vendor == "postgresql",
    "PostgreSQL専用の並行処理テスト",
)
class RaidRewardConcurrencyTests(TransactionTestCase):

    def setUp(self):

        # TransactionTestCaseのDB初期化に対応するため
        # 必要なマスターデータを準備する

        for name in (SHARD, FRAGMENT, CORE):

            Item.objects.update_or_create(
                name=name,
                defaults={
                    "category": Item.Category.MATERIAL,
                    "is_usable": False,
                    "npc_purchasable": False,
                    "npc_sellable": False,
                    "market_sellable": False,
                },
            )

        Item.objects.update_or_create(
            name=TREASURE,
            defaults={
                "category": Item.Category.CONSUMABLE,
                "is_usable": True,
                "npc_purchasable": False,
                "npc_sellable": False,
                "market_sellable": False,
            },
        )

        Item.objects.get_or_create(
            name=CLOCK,
            defaults={
                "category": Item.Category.CONSUMABLE,
                "is_usable": True,
                "cooldown_reduction_days": 1,
                "buy_price": 1000,
            },
        )

        self.characters = []

        for index in (1, 2):

            user = get_user_model().objects.create_user(
                user_id=f"raid_reward_{index}",
                email=f"raid-reward-{index}@example.com",
                password="testpass123",
            )

            character = Character.objects.create(
                user=user,
                name=f"報酬並行試験勇者{index}",
                race="human",
                job="wanderer",
            )

            self.characters.append(character)

        self.first = self.characters[0]
        self.second = self.characters[1]

        reward = self.prepare_claim_reward(self.first)
        self.material_session = reward.participant.session
        reward.delete()


    # ========================================
    # アイテム所持数の設定
    # ========================================

    def grant(self, character, name, quantity):

        from .material_services import (
            register_material_lot,
            RAID_MATERIAL_NAMES,
        )

        from .treasure_lot_services import (
            register_treasure_lot,
        )

        item = Item.objects.get(name=name)

        InventoryItem.objects.update_or_create(
            character=character,
            item=item,
            defaults={"quantity": quantity},
        )

        if name in RAID_MATERIAL_NAMES:
            register_material_lot(
                character=character,
                session=self.material_session,
                item=item,
                quantity=quantity,
            )

        elif name == TREASURE:
            register_treasure_lot(
                character=character,
                session=self.material_session,
                quantity=quantity,
            )

    def quantity(self, character, name):

        return (
            InventoryItem.objects.filter(
                character=character,
                item__name=name,
            ).values_list(
                "quantity",
                flat=True,
            ).first()
            or 0
        )

    # ========================================
    # 並行実行の共通処理
    # ========================================

    def parallel(self, operations):

        barrier = Barrier(2)

        def worker(operation):

            action, character_id, code, request_id = operation

            connections.close_all()

            try:

                character = Character.objects.get(
                    pk=character_id,
                )

                barrier.wait(timeout=10)

                if action == "exchange":

                    result = exchange_raid_materials(
                        character,
                        code,
                        request_id,
                    )

                elif action == "open":

                    result = open_raid_treasure(
                        character,
                        request_id,
                    )

                elif action == "claim":

                    from .reward_services import claim_raid_reward

                    result = claim_raid_reward(
                        character,
                        code,
                    )

                    return "ok", result["reward_id"]

                else:

                    raise RuntimeError(
                        "未知のテスト操作です"
                    )

                return "ok", result.pk

            except RaidError as exc:

                return "rejected", str(exc)

            finally:

                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as executor:

            futures = [
                executor.submit(worker, operation)
                for operation in operations
            ]

            return [
                future.result(timeout=20)
                for future in futures
            ]

    def exchange_operation(
        self,
        character,
        code="cooldown_clock_1",
        request_id=None,
    ):

        return (
            "exchange",
            character.pk,
            code,
            request_id or uuid4(),
        )

    def open_operation(
        self,
        character,
        request_id=None,
    ):

        return (
            "open",
            character.pk,
            None,
            request_id or uuid4(),
        )

    def assert_statuses(self, results, expected):

        self.assertCountEqual(
            [result[0] for result in results],
            expected,
        )

    # ========================================
    # 1. 同じUUIDによる同時交換
    # ========================================

    def test_same_request_parallel_exchange(self):

        self.grant(self.first, SHARD, 100)

        request_id = uuid4()

        results = self.parallel([
            self.exchange_operation(
                self.first,
                request_id=request_id,
            ),
            self.exchange_operation(
                self.first,
                request_id=request_id,
            ),
        ])

        self.assert_statuses(
            results, ["ok", "ok"]
        )

        self.assertEqual(
            results[0][1],
            results[1][1],
        )

        self.assertEqual(
            self.quantity(self.first, SHARD), 80
        )

        self.assertEqual(
            self.quantity(self.first, CLOCK), 1
        )

        self.assertEqual(
            RaidExchangeHistory.objects.count(), 1
        )

    # ========================================
    # 2. 素材不足になる同時交換
    # ========================================

    def test_parallel_exchange_insufficient(self):

        self.grant(self.first, SHARD, 20)

        results = self.parallel([
            self.exchange_operation(self.first),
            self.exchange_operation(self.first),
        ])

        self.assert_statuses(
            results, ["ok", "rejected"]
        )

        self.assertEqual(
            self.quantity(self.first, SHARD), 0
        )

        self.assertEqual(
            self.quantity(self.first, CLOCK), 1
        )

        self.assertEqual(
            RaidExchangeHistory.objects.count(), 1
        )

    # ========================================
    # 3. 素材が十分な同時交換
    # ========================================

    def test_parallel_exchange_sufficient(self):

        self.grant(self.first, SHARD, 40)

        results = self.parallel([
            self.exchange_operation(self.first),
            self.exchange_operation(self.first),
        ])

        self.assert_statuses(
            results, ["ok", "ok"]
        )

        self.assertEqual(
            self.quantity(self.first, SHARD), 0
        )

        self.assertEqual(
            self.quantity(self.first, CLOCK), 2
        )

        self.assertEqual(
            RaidExchangeHistory.objects.count(), 2
        )

    # ========================================
    # 4. 複数プレイヤーの同時交換
    # ========================================

    def test_different_players_exchange(self):

        self.grant(self.first, SHARD, 20)
        self.grant(self.second, SHARD, 20)

        results = self.parallel([
            self.exchange_operation(self.first),
            self.exchange_operation(self.second),
        ])

        self.assert_statuses(
            results, ["ok", "ok"]
        )

        for character in self.characters:

            self.assertEqual(
                self.quantity(character, SHARD), 0
            )

            self.assertEqual(
                self.quantity(character, CLOCK), 1
            )

        self.assertEqual(
            RaidExchangeHistory.objects.count(), 2
        )

    # ========================================
    # 5. 同じUUIDによる同時開封
    # ========================================

    @patch(
        "apps.raid.treasure_services.roll_treasure",
        return_value=(SHARD, 10),
    )
    def test_same_request_parallel_open(self, roll):

        self.grant(self.first, TREASURE, 2)

        request_id = uuid4()

        results = self.parallel([
            self.open_operation(
                self.first,
                request_id,
            ),
            self.open_operation(
                self.first,
                request_id,
            ),
        ])

        self.assert_statuses(
            results, ["ok", "ok"]
        )

        self.assertEqual(
            results[0][1],
            results[1][1],
        )

        self.assertEqual(roll.call_count, 1)

        self.assertEqual(
            self.quantity(self.first, TREASURE), 1
        )

        self.assertEqual(
            self.quantity(self.first, SHARD), 10
        )

        self.assertEqual(
            RaidTreasureHistory.objects.count(), 1
        )

    # ========================================
    # 6. 宝箱1個に対する同時開封
    # ========================================

    @patch(
        "apps.raid.treasure_services.roll_treasure",
        return_value=(SHARD, 10),
    )
    def test_parallel_open_insufficient(self, roll):

        self.grant(self.first, TREASURE, 1)

        results = self.parallel([
            self.open_operation(self.first),
            self.open_operation(self.first),
        ])

        self.assert_statuses(
            results, ["ok", "rejected"]
        )

        self.assertEqual(roll.call_count, 1)

        self.assertEqual(
            self.quantity(self.first, TREASURE), 0
        )

        self.assertEqual(
            self.quantity(self.first, SHARD), 10
        )

        self.assertEqual(
            RaidTreasureHistory.objects.count(), 1
        )

    # ========================================
    # 7. 宝箱2個に対する同時開封
    # ========================================

    @patch(
        "apps.raid.treasure_services.roll_treasure",
        return_value=(SHARD, 10),
    )
    def test_parallel_open_sufficient(self, roll):

        self.grant(self.first, TREASURE, 2)

        results = self.parallel([
            self.open_operation(self.first),
            self.open_operation(self.first),
        ])

        self.assert_statuses(
            results, ["ok", "ok"]
        )

        self.assertEqual(roll.call_count, 2)

        self.assertEqual(
            self.quantity(self.first, TREASURE), 0
        )

        self.assertEqual(
            self.quantity(self.first, SHARD), 20
        )

        self.assertEqual(
            RaidTreasureHistory.objects.count(), 2
        )

    # ========================================
    # 8. 複数プレイヤーの同時開封
    # ========================================

    @patch(
        "apps.raid.treasure_services.roll_treasure",
        return_value=(SHARD, 10),
    )
    def test_different_players_open(self, roll):

        self.grant(self.first, TREASURE, 1)
        self.grant(self.second, TREASURE, 1)

        results = self.parallel([
            self.open_operation(self.first),
            self.open_operation(self.second),
        ])

        self.assert_statuses(
            results, ["ok", "ok"]
        )

        self.assertEqual(roll.call_count, 2)

        for character in self.characters:

            self.assertEqual(
                self.quantity(character, TREASURE), 0
            )

            self.assertEqual(
                self.quantity(character, SHARD), 10
            )

        self.assertEqual(
            RaidTreasureHistory.objects.count(), 2
        )

    # ========================================
    # 9. 素材交換と開封の同時実行
    # ========================================

    @patch(
        "apps.raid.treasure_services.roll_treasure",
        return_value=(SHARD, 10),
    )
    def test_exchange_and_open(self, roll):

        self.grant(self.first, SHARD, 20)
        self.grant(self.first, TREASURE, 1)

        results = self.parallel([
            self.exchange_operation(self.first),
            self.open_operation(self.first),
        ])

        self.assert_statuses(
            results, ["ok", "ok"]
        )

        self.assertEqual(
            self.quantity(self.first, SHARD), 10
        )

        self.assertEqual(
            self.quantity(self.first, TREASURE), 0
        )

        self.assertEqual(
            self.quantity(self.first, CLOCK), 1
        )

        self.assertEqual(
            RaidExchangeHistory.objects.count(), 1
        )

        self.assertEqual(
            RaidTreasureHistory.objects.count(), 1
        )

    # ========================================
    # 10. 宝箱交換と開封の同時実行
    # ========================================

    @patch(
        "apps.raid.treasure_services.roll_treasure",
        return_value=(SHARD, 10),
    )
    def test_treasure_exchange_and_open(self, roll):

        self.grant(self.first, SHARD, 100)
        self.grant(self.first, FRAGMENT, 5)
        self.grant(self.first, TREASURE, 1)

        results = self.parallel([
            self.exchange_operation(
                self.first,
                code="treasure",
            ),
            self.open_operation(self.first),
        ])

        self.assert_statuses(
            results, ["ok", "ok"]
        )

        self.assertEqual(
            self.quantity(self.first, SHARD), 10
        )

        self.assertEqual(
            self.quantity(self.first, FRAGMENT), 0
        )

        self.assertEqual(
            self.quantity(self.first, TREASURE), 1
        )

        self.assertEqual(
            RaidExchangeHistory.objects.count(), 1
        )

        self.assertEqual(
            RaidTreasureHistory.objects.count(), 1
        )


    # ========================================
    # 報酬受取用のテストデータ
    # ========================================

    def prepare_claim_reward(
        self,
        character,
        shard=0,
        treasure=0,
    ):

        from django.utils import timezone

        from .models import (
            RaidBoss,
            RaidSession,
            RaidParticipant,
            RaidReward,
        )

        boss, _ = RaidBoss.objects.get_or_create(
            code="acherodia",
            defaults={
                "name": "アケロディア",
                "level": 9999,
                "max_hp": 1000000000,
                "max_mp": 10000000,
                "strength": 100000,
                "intelligence": 100000,
                "dexterity": 50000,
                "agility": 30000,
                "vitality": 100000,
                "luck": 9999,
                "attribute": "none",
                "is_enabled": True,
            },
        )

        session = RaidSession.objects.create(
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

        participant = RaidParticipant.objects.create(
            session=session,
            character=character,
            total_damage=100000000,
            attempt_count=1,
        )

        return RaidReward.objects.create(
            participant=participant,
            ranking=1,
            damage_at_defeat=100000000,
            shard_count=shard,
            treasure_count=treasure,
            title_codes=[],
        )

    def claim_operation(self, character, reward):

        return (
            "claim",
            character.pk,
            reward.pk,
            None,
        )

    # ========================================
    # 11. 報酬受取と素材交換
    # ========================================

    def test_claim_and_exchange(self):

        self.grant(self.first, SHARD, 20)

        reward = self.prepare_claim_reward(
            self.first,
            shard=100,
        )

        results = self.parallel([
            self.claim_operation(
                self.first,
                reward,
            ),
            self.exchange_operation(
                self.first,
            ),
        ])

        self.assert_statuses(
            results,
            ["ok", "ok"],
        )

        reward.refresh_from_db()

        self.assertIsNotNone(
            reward.claimed_at
        )

        self.assertEqual(
            self.quantity(self.first, SHARD),
            100,
        )

        self.assertEqual(
            self.quantity(self.first, CLOCK),
            1,
        )

        self.assertEqual(
            RaidExchangeHistory.objects.count(),
            1,
        )

    # ========================================
    # 12. 報酬受取と宝箱開封
    # ========================================

    @patch(
        "apps.raid.treasure_services.roll_treasure",
        return_value=(SHARD, 10),
    )
    def test_claim_and_open(self, roll):

        self.grant(self.first, TREASURE, 1)

        reward = self.prepare_claim_reward(
            self.first,
            shard=100,
            treasure=1,
        )

        results = self.parallel([
            self.claim_operation(
                self.first,
                reward,
            ),
            self.open_operation(
                self.first,
            ),
        ])

        self.assert_statuses(
            results,
            ["ok", "ok"],
        )

        reward.refresh_from_db()

        self.assertIsNotNone(
            reward.claimed_at
        )

        self.assertEqual(
            self.quantity(self.first, SHARD),
            110,
        )

        self.assertEqual(
            self.quantity(self.first, TREASURE),
            1,
        )

        self.assertEqual(
            RaidTreasureHistory.objects.count(),
            1,
        )

        self.assertEqual(
            roll.call_count,
            1,
        )

    # ========================================
    # 13. 素材未所持で報酬受取と交換
    # ========================================

    def test_claim_and_exchange_without_materials(self):

        reward = self.prepare_claim_reward(
            self.first,
            shard=100,
        )

        claim_result, exchange_result = self.parallel([
            self.claim_operation(
                self.first,
                reward,
            ),
            self.exchange_operation(
                self.first,
            ),
        ])

        self.assertEqual(
            claim_result[0],
            "ok",
        )

        reward.refresh_from_db()

        self.assertIsNotNone(
            reward.claimed_at
        )

        if exchange_result[0] == "ok":

            self.assertEqual(
                self.quantity(self.first, SHARD),
                80,
            )

            self.assertEqual(
                self.quantity(self.first, CLOCK),
                1,
            )

            self.assertEqual(
                RaidExchangeHistory.objects.count(),
                1,
            )

        else:

            self.assertEqual(
                exchange_result[0],
                "rejected",
            )

            self.assertIn(
                "不足",
                exchange_result[1],
            )

            self.assertEqual(
                self.quantity(self.first, SHARD),
                100,
            )

            self.assertEqual(
                self.quantity(self.first, CLOCK),
                0,
            )

            self.assertFalse(
                RaidExchangeHistory.objects.exists()
            )
