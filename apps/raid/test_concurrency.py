from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest import skipUnless
from unittest.mock import patch
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.db import connection, connections
from django.test import TransactionTestCase

from apps.accounts.models import Character

from .models import (
    RaidBoss,
    RaidBossPart,
    RaidSession,
    RaidParticipant,
    RaidBattleHistory,
    RaidReward,
    RaidPartContribution,
)

from .services import (
    summon_raid_boss,
    RaidError,
)

from .battle_services import challenge_raid_boss


@skipUnless(
    connection.vendor == "postgresql",
    "PostgreSQL専用の並行処理テスト",
)
class RaidConcurrencyTests(TransactionTestCase):

    def setUp(self):

        # TransactionTestCaseによるDB初期化に対応
        boss, _ = RaidBoss.objects.get_or_create(
            code="acherodia",
            defaults={
                "name": "アケロディア",
                "max_hp": 1000000000,
            },
        )

        parts = [
            ("abyss_eye", "深淵の眼", 10, False),
            ("left_arm", "左腕", 5, False),
            ("right_arm", "右腕", 5, False),
            ("outer_shell", "背部外殻", 10, False),
            ("origin_core", "原初の心核", 20, True),
        ]

        for index, (code, name, ratio, locked) in enumerate(parts):

            RaidBossPart.objects.get_or_create(
                boss=boss,
                code=code,
                defaults={
                    "name": name,
                    "hp_ratio": ratio,
                    "requires_other_parts": locked,
                    "display_order": index,
                },
            )

        User = get_user_model()

        self.user1 = User.objects.create_user(
            user_id="raid_parallel_1",
            email="raid-parallel-1@example.com",
            password="testpass123",
        )

        self.user2 = User.objects.create_user(
            user_id="raid_parallel_2",
            email="raid-parallel-2@example.com",
            password="testpass123",
        )

        self.character1 = Character.objects.create(
            user=self.user1,
            name="並行試験勇者1",
            race="human",
            job="wanderer",
        )

        self.character2 = Character.objects.create(
            user=self.user2,
            name="並行試験勇者2",
            race="human",
            job="wanderer",
        )

        # 並行処理検証用の固定HP
        RaidBoss.objects.filter(
            code="acherodia",
        ).update(max_hp=1_000_000_000)

        self.raid = summon_raid_boss(
            user=self.user1,
        )

        self.buffs = [
            "war_god",
            "abyss_eye",
            "limit_break",
        ]

    def parallel_attack(
        self,
        damage,
        same_character=False,
        same_request=False,
        target="body",
    ):

        barrier = Barrier(2)

        request1 = uuid4()

        request2 = (
            request1 if same_request else uuid4()
        )

        character2 = (
            self.character1
            if same_character
            else self.character2
        )

        def worker(character_id, request_id):

            try:

                character = Character.objects.get(
                    pk=character_id,
                )

                barrier.wait(timeout=10)

                result = challenge_raid_boss(
                    character=character,
                    session_id=self.raid.pk,
                    buff_codes=self.buffs,
                    target_code=target,
                    request_id=request_id,
                )

                return (
                    "ok",
                    result["history_id"],
                )

            except RaidError as exc:

                return ("rejected", str(exc))

            finally:

                connections.close_all()

        with patch(
            "apps.raid.battle_services.RaidBattleEngine.run"
        ) as run:

            run.side_effect = lambda: {
                "damage": damage,
                "result": "defeat",
                "player_hp": 0,
                "player_actions": 2,
                "enemy_actions": 5,
                "phase": 1,
                "logs": ["並行処理テスト"],
                "timeline": [],
            }

            with ThreadPoolExecutor(max_workers=2) as pool:

                first = pool.submit(
                    worker,
                    self.character1.pk,
                    request1,
                )

                second = pool.submit(
                    worker,
                    character2.pk,
                    request2,
                )

                results = [
                    first.result(timeout=20),
                    second.result(timeout=20),
                ]

            execution_count = run.call_count

        self.raid.refresh_from_db()

        return results, execution_count

    # 01: 別プレイヤーによる同時攻撃

    def test_two_players_share_damage(self):

        results, count = self.parallel_attack(
            damage=100000,
        )

        self.assertEqual(
            [r[0] for r in results].count("ok"),
            2,
        )

        self.assertEqual(count, 2)

        self.assertEqual(
            self.raid.current_hp,
            999800000,
        )

        self.assertEqual(
            RaidBattleHistory.objects.count(),
            2,
        )

        self.assertEqual(
            RaidParticipant.objects.count(),
            2,
        )

    # 02: 同じプレイヤーによる同時攻撃

    def test_same_player_cooldown(self):

        results, count = self.parallel_attack(
            damage=100000,
            same_character=True,
        )

        self.assertEqual(
            sorted(r[0] for r in results),
            ["ok", "rejected"],
        )

        self.assertEqual(count, 1)

        self.assertEqual(
            self.raid.current_hp,
            999900000,
        )

        self.assertEqual(
            RaidBattleHistory.objects.count(),
            1,
        )

    # 03: 同じUUIDの同時送信

    def test_same_request_id(self):

        results, count = self.parallel_attack(
            damage=100000,
            same_character=True,
            same_request=True,
        )

        self.assertEqual(results[0], results[1])
        self.assertEqual(results[0][0], "ok")

        self.assertEqual(count, 1)

        self.assertEqual(
            self.raid.current_hp,
            999900000,
        )

        self.assertEqual(
            RaidBattleHistory.objects.count(),
            1,
        )

        participant = RaidParticipant.objects.get()

        self.assertEqual(
            participant.attempt_count, 1
        )

    # 04: 別プレイヤーによるUUID競合

    def test_different_players_same_uuid(self):

        results, count = self.parallel_attack(
            damage=100000,
            same_request=True,
        )

        self.assertEqual(
            sorted(r[0] for r in results),
            ["ok", "rejected"],
        )

        self.assertEqual(
            self.raid.current_hp,
            999900000,
        )

        self.assertEqual(
            RaidBattleHistory.objects.count(),
            1,
        )

        self.assertEqual(
            RaidParticipant.objects.count(),
            1,
        )

    # 05: 同時討伐

    def test_concurrent_defeat(self):

        results, count = self.parallel_attack(
            damage=1000000000,
        )

        self.assertEqual(
            sorted(r[0] for r in results),
            ["ok", "rejected"],
        )

        self.assertEqual(count, 1)

        self.assertEqual(
            self.raid.current_hp, 0
        )

        self.assertEqual(
            self.raid.status,
            RaidSession.Status.DEFEATED,
        )

        self.assertEqual(
            RaidBattleHistory.objects.count(),
            1,
        )

        self.assertEqual(
            RaidReward.objects.count(),
            1,
        )

        self.assertEqual(
            RaidReward.objects.filter(
                is_last_attack=True,
            ).count(),
            1,
        )

    # 06: 同時部位破壊

    def test_concurrent_part_break(self):

        results, count = self.parallel_attack(
            damage=50000000,
            target="left_arm",
        )

        self.assertEqual(
            sorted(r[0] for r in results),
            ["ok", "rejected"],
        )

        self.assertEqual(count, 1)

        part = self.raid.parts.get(
            part__code="left_arm",
        )

        self.assertEqual(part.current_hp, 0)

        self.assertEqual(
            self.raid.current_hp,
            950000000,
        )

        self.assertEqual(
            RaidPartContribution.objects.count(),
            1,
        )

        self.assertEqual(
            RaidPartContribution.objects.get().total_damage,
            50000000,
        )

    # ========================================
    # 報酬受取の並行処理
    # ========================================

    def prepare_claim_rewards(self):

        from apps.inventory.models import Item
        from apps.achievements.models import Achievement
        from .rewards import RAID_TITLE_DEFINITIONS

        # TransactionTestCaseによるマスター消去に対応

        Item.objects.get_or_create(
            name="アケロディアの欠片",
            defaults={
                "category": "material",
                "buy_price": 0,
                "sell_price": 0,
                "is_usable": False,
                "npc_purchasable": False,
                "npc_sellable": False,
                "market_sellable": False,
            },
        )

        title = RAID_TITLE_DEFINITIONS["raid_participant"]

        Achievement.objects.get_or_create(
            code="raid_participant",
            defaults={
                "name": title["name"],
                "title_name": title["name"],
                "description": title["description"],
                "rank": title["rank"],
                "category": "other",
                "condition_type": "raid_event",
                "target_value": 1,
                "is_hidden": True,
                "is_limited": True,
                "is_active": True,
            },
        )

        self.raid.current_hp = 0
        self.raid.status = RaidSession.Status.DEFEATED

        from django.utils import timezone

        self.raid.ended_at = timezone.now()

        self.raid.save(
            update_fields=[
                "current_hp",
                "status",
                "ended_at",
            ],
        )

        rewards = []

        for rank, character in enumerate(
            [self.character1, self.character2],
            start=1,
        ):

            participant = RaidParticipant.objects.create(
                session=self.raid,
                character=character,
                total_damage=500000000,
                attempt_count=1,
            )

            reward = RaidReward.objects.create(
                participant=participant,
                ranking=rank,
                damage_at_defeat=500000000,
                shard_count=100,
                title_codes=["raid_participant"],
            )

            rewards.append(reward)

        return rewards

    def parallel_claim(self, same_character=False):

        from .reward_services import claim_raid_reward

        reward1, reward2 = self.prepare_claim_rewards()

        barrier = Barrier(2)

        def worker(character_id, reward_id):

            try:

                character = Character.objects.get(
                    pk=character_id,
                )

                barrier.wait(timeout=10)

                claim_raid_reward(
                    character,
                    reward_id,
                )

                return "ok"

            except RaidError:

                return "rejected"

            finally:

                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:

            first = pool.submit(
                worker,
                self.character1.pk,
                reward1.pk,
            )

            second = pool.submit(
                worker,
                self.character1.pk
                if same_character else self.character2.pk,
                reward1.pk
                if same_character else reward2.pk,
            )

            return [
                first.result(timeout=20),
                second.result(timeout=20),
            ]

    # 07: 同一報酬の同時受取

    def test_same_reward_concurrent_claim(self):

        from apps.inventory.models import InventoryItem
        from apps.achievements.models import CharacterAchievement

        results = self.parallel_claim(
            same_character=True,
        )

        self.assertEqual(
            sorted(results),
            ["ok", "rejected"],
        )

        inventory = InventoryItem.objects.get(
            character=self.character1,
            item__name="アケロディアの欠片",
        )

        self.assertEqual(
            inventory.quantity,
            100,
        )

        self.assertEqual(
            RaidReward.objects.filter(
                claimed_at__isnull=False,
            ).count(),
            1,
        )

        self.assertEqual(
            CharacterAchievement.objects.filter(
                character=self.character1,
                achievement__code="raid_participant",
            ).count(),
            1,
        )

    # 08: 別プレイヤーの同時報酬受取

    def test_two_players_concurrent_claim(self):

        from apps.inventory.models import InventoryItem
        from apps.achievements.models import CharacterAchievement

        results = self.parallel_claim()

        self.assertEqual(
            results,
            ["ok", "ok"],
        )

        for character in [
            self.character1,
            self.character2,
        ]:

            inventory = InventoryItem.objects.get(
                character=character,
                item__name="アケロディアの欠片",
            )

            self.assertEqual(
                inventory.quantity,
                100,
            )

            self.assertEqual(
                CharacterAchievement.objects.filter(
                    character=character,
                    achievement__code="raid_participant",
                ).count(),
                1,
            )

        self.assertEqual(
            RaidReward.objects.filter(
                claimed_at__isnull=False,
            ).count(),
            2,
        )

    # ========================================
    # 管理者操作との競合
    # ========================================

    def parallel_admin_action(
        self,
        action,
        damage=100000,
        stats=None,
        target_code="body",
    ):

        from threading import Event

        from .services import (
            cancel_raid_boss,
            heal_raid_boss,
            update_raid_boss_stats,
            update_raid_master_stats,
        )

        battle_started = Event()
        release_battle = Event()
        admin_started = Event()

        def fake_run():

            battle_started.set()

            if not release_battle.wait(timeout=10):

                raise TimeoutError(
                    "戦闘処理の待機がタイムアウトしました"
                )

            return {
                "damage": damage,
                "result": "defeat",
                "player_hp": 0,
                "player_actions": 2,
                "enemy_actions": 5,
                "phase": 1,
                "logs": ["管理者操作競合テスト"],
                "timeline": [],
            }

        def battle_worker():

            try:

                character = Character.objects.get(
                    pk=self.character1.pk,
                )

                challenge_raid_boss(
                    character=character,
                    session_id=self.raid.pk,
                    buff_codes=self.buffs,
                    target_code=target_code,
                    request_id=uuid4(),
                )

                return "ok"

            except RaidError:

                return "rejected"

            finally:

                connections.close_all()

        def admin_worker():

            try:

                admin_started.set()

                if action == "cancel":

                    cancel_raid_boss(self.raid.pk)

                elif action == "heal":

                    heal_raid_boss(self.raid.pk)

                elif action == "update_stats":

                    update_raid_boss_stats(
                        self.raid.pk,
                        stats,
                    )

                elif action == "update_master_stats":

                    update_raid_master_stats(stats)

                else:

                    raise ValueError(
                        "無効なテスト操作"
                    )

                return "ok"

            except RaidError:

                return "rejected"

            finally:

                connections.close_all()

        with patch(
            "apps.raid.battle_services.RaidBattleEngine.run",
            side_effect=fake_run,
        ):

            with ThreadPoolExecutor(max_workers=2) as pool:

                battle_future = pool.submit(
                    battle_worker
                )

                try:

                    self.assertTrue(
                        battle_started.wait(timeout=10)
                    )

                    admin_future = pool.submit(
                        admin_worker
                    )

                    self.assertTrue(
                        admin_started.wait(timeout=10)
                    )

                finally:

                    release_battle.set()

                results = [
                    battle_future.result(timeout=20),
                    admin_future.result(timeout=20),
                ]

        self.raid.refresh_from_db()

        return results

    # 09: 戦闘中の強制消滅

    def test_cancel_during_battle(self):

        results = self.parallel_admin_action(
            "cancel",
        )

        self.assertEqual(
            results,
            ["ok", "ok"],
        )

        self.assertEqual(
            self.raid.status,
            RaidSession.Status.CANCELLED,
        )

        self.assertEqual(
            self.raid.current_hp,
            999900000,
        )

        self.assertEqual(
            RaidBattleHistory.objects.count(),
            1,
        )

        self.assertFalse(
            RaidReward.objects.exists()
        )

    # 10: 戦闘中のHP回復

    def test_heal_during_battle(self):

        self.raid.is_test = True
        self.raid.save(update_fields=["is_test"])

        results = self.parallel_admin_action(
            "heal",
        )

        self.assertEqual(
            results,
            ["ok", "ok"],
        )

        self.assertEqual(
            self.raid.status,
            RaidSession.Status.ACTIVE,
        )

        self.assertEqual(
            self.raid.current_hp,
            self.raid.max_hp,
        )

        participant = RaidParticipant.objects.get()

        self.assertEqual(
            participant.total_damage,
            100000,
        )

        self.assertEqual(
            RaidBattleHistory.objects.count(),
            1,
        )

    # 11: 討伐中の強制消滅

    def test_cancel_during_final_attack(self):

        results = self.parallel_admin_action(
            "cancel",
            damage=self.raid.max_hp,
        )

        self.assertEqual(
            results,
            ["ok", "rejected"],
        )

        self.assertEqual(
            self.raid.status,
            RaidSession.Status.DEFEATED,
        )

        self.assertEqual(
            self.raid.current_hp,
            0,
        )

        self.assertEqual(
            RaidReward.objects.count(),
            1,
        )

    # 12: 討伐中のHP回復


    def test_official_heal_during_battle_rejected(self):

        initial_hp = self.raid.current_hp

        results = self.parallel_admin_action(
            "heal",
        )

        self.assertEqual(
            results,
            ["ok", "rejected"],
        )

        self.raid.refresh_from_db()

        self.assertFalse(self.raid.is_test)

        self.assertEqual(
            self.raid.status,
            RaidSession.Status.ACTIVE,
        )

        self.assertEqual(
            self.raid.current_hp,
            initial_hp - 100000,
        )

        participant = RaidParticipant.objects.get(
            session=self.raid,
        )

        self.assertEqual(
            participant.total_damage,
            100000,
        )

        self.assertEqual(
            RaidBattleHistory.objects.filter(
                participant__session=self.raid,
            ).count(),
            1,
        )

        self.assertFalse(
            RaidReward.objects.filter(
                participant__session=self.raid,
            ).exists()
        )

    def test_heal_during_final_attack(self):

        results = self.parallel_admin_action(
            "heal",
            damage=self.raid.max_hp,
        )

        self.assertEqual(
            results,
            ["ok", "rejected"],
        )

        self.assertEqual(
            self.raid.status,
            RaidSession.Status.DEFEATED,
        )

        self.assertEqual(
            self.raid.current_hp,
            0,
        )

        self.assertEqual(
            RaidReward.objects.count(),
            1,
        )


    # ========================================
    # 能力値変更との競合
    # ========================================

    def make_edit_stats(self, **changes):
        from .services import RAID_EDITABLE_STATS

        stats = {
            field: getattr(self.raid, field)
            for field in RAID_EDITABLE_STATS
        }

        stats.update(changes)
        return stats

    def enable_test_raid(self):
        self.raid.is_test = True
        self.raid.save(update_fields=["is_test"])

    def test_stat_update_during_battle(self):
        self.enable_test_raid()

        results = self.parallel_admin_action(
            "update_stats",
            stats=self.make_edit_stats(
                strength=500000,
            ),
        )

        self.assertEqual(results, ["ok", "ok"])
        self.assertEqual(self.raid.strength, 500000)
        self.assertEqual(
            self.raid.current_hp,
            999900000,
        )

        self.assertEqual(
            RaidBattleHistory.objects.count(),
            1,
        )

    def test_max_hp_update_during_battle(self):
        self.enable_test_raid()

        results = self.parallel_admin_action(
            "update_stats",
            stats=self.make_edit_stats(
                max_hp=2_000_000_000,
            ),
        )

        self.assertEqual(results, ["ok", "ok"])

        self.assertEqual(
            self.raid.max_hp,
            2_000_000_000,
        )

        self.assertEqual(
            self.raid.current_hp,
            1_999_800_000,
        )

        history = RaidBattleHistory.objects.get()

        self.assertEqual(
            history.boss_hp_before,
            1_000_000_000,
        )

        self.assertEqual(
            history.boss_hp_after,
            999900000,
        )

    def test_max_hp_update_during_part_attack(self):
        self.enable_test_raid()

        part = self.raid.parts.get(
            part__code="abyss_eye",
        )

        old_part_hp = part.max_hp

        results = self.parallel_admin_action(
            "update_stats",
            damage=100000,
            target_code="abyss_eye",
            stats=self.make_edit_stats(
                max_hp=2_000_000_000,
            ),
        )

        self.assertEqual(results, ["ok", "ok"])

        part.refresh_from_db()

        self.assertEqual(
            part.max_hp,
            old_part_hp * 2,
        )

        self.assertEqual(
            part.current_hp,
            (old_part_hp - 100000) * 2,
        )

    def test_stat_update_during_final_attack(self):
        self.enable_test_raid()

        original_strength = self.raid.strength

        results = self.parallel_admin_action(
            "update_stats",
            damage=self.raid.max_hp,
            stats=self.make_edit_stats(
                strength=500000,
            ),
        )

        self.assertEqual(
            results,
            ["ok", "rejected"],
        )

        self.assertEqual(
            self.raid.status,
            RaidSession.Status.DEFEATED,
        )

        self.assertEqual(self.raid.current_hp, 0)

        self.assertEqual(
            self.raid.strength,
            original_strength,
        )

    def test_official_stat_update_during_battle(self):
        original_strength = self.raid.strength

        results = self.parallel_admin_action(
            "update_stats",
            stats=self.make_edit_stats(
                strength=500000,
            ),
        )

        self.assertEqual(
            results,
            ["ok", "rejected"],
        )

        self.assertEqual(
            self.raid.strength,
            original_strength,
        )

        self.assertEqual(
            self.raid.current_hp,
            999900000,
        )

    def test_master_update_during_battle(self):
        original_strength = self.raid.strength

        results = self.parallel_admin_action(
            "update_master_stats",
            stats=self.make_edit_stats(
                strength=500000,
                max_hp=2_000_000_000,
            ),
        )

        self.assertEqual(results, ["ok", "ok"])

        self.assertEqual(
            self.raid.strength,
            original_strength,
        )

        self.assertEqual(
            self.raid.max_hp,
            1_000_000_000,
        )

        self.assertEqual(
            self.raid.current_hp,
            999900000,
        )

        boss = RaidBoss.objects.get(
            code="acherodia",
        )

        self.assertEqual(boss.strength, 500000)

        self.assertEqual(
            boss.max_hp,
            2_000_000_000,
        )
