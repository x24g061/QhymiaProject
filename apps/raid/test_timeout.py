from datetime import timedelta
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from unittest import skipUnless
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.db import connection, connections
from django.test import TestCase, TransactionTestCase
from django.utils import timezone

from apps.accounts.models import Character
from apps.achievements.models import CharacterAchievement

from .models import (
    RaidBoss,
    RaidSession,
    RaidParticipant,
    RaidBattleHistory,
    RaidPartContribution,
    RaidReward,
)

from .services import summon_raid_boss, RaidError
from .battle_services import challenge_raid_boss
from .reward_services import (
    finalize_raid_rewards,
    claim_raid_reward,
)
from .timeout_services import (
    get_raid_deadline,
    get_raid_remaining_seconds,
    is_raid_time_expired,
    expire_raid_sessions,
)


class RaidTimeoutTests(TestCase):

    def setUp(self):
        self.user = get_user_model().objects.create_user(
            user_id="raid_timeout_test",
            email="raid-timeout@example.com",
            password="testpass123",
        )

        self.character = Character.objects.create(
            user=self.user,
            name="時間切れ試験勇者",
            race="human",
            job="wanderer",
        )

        RaidBoss.objects.filter(
            code="acherodia",
        ).update(max_hp=1_000_000_000)

        self.raid = summon_raid_boss(user=self.user)

        self.buffs = [
            "war_god",
            "abyss_eye",
            "limit_break",
        ]

        self.deadline = (
            self.raid.summoned_at
            + timedelta(hours=24)
        )

    def battle_result(self, damage=100000):
        return {
            "damage": damage,
            "result": "defeat",
            "player_hp": 0,
            "player_actions": 2,
            "enemy_actions": 5,
            "phase": 1,
            "logs": [],
            "timeline": [],
        }

    def attack(self, target="body"):
        return challenge_raid_boss(
            character=self.character,
            session_id=self.raid.pk,
            buff_codes=self.buffs,
            target_code=target,
        )

    def enable_test_raid(self):
        self.raid.is_test = True
        self.raid.save(update_fields=["is_test"])

    def assert_no_battle_records(self):
        self.assertFalse(
            RaidParticipant.objects.filter(
                session=self.raid,
            ).exists()
        )
        self.assertFalse(
            RaidBattleHistory.objects.filter(
                participant__session=self.raid,
            ).exists()
        )
        self.assertFalse(
            RaidPartContribution.objects.filter(
                participant__session=self.raid,
            ).exists()
        )
        self.assertFalse(
            RaidReward.objects.filter(
                participant__session=self.raid,
            ).exists()
        )

    # 01: 正式召喚の討伐期限

    def test_official_deadline(self):
        self.assertEqual(
            get_raid_deadline(self.raid),
            self.deadline,
        )

    # 02: テスト召喚には期限がない

    def test_test_raid_has_no_deadline(self):
        self.enable_test_raid()

        self.assertIsNone(
            get_raid_deadline(self.raid)
        )
        self.assertIsNone(
            get_raid_remaining_seconds(self.raid)
        )
        self.assertFalse(
            is_raid_time_expired(
                self.raid,
                now=self.deadline + timedelta(days=10),
            )
        )

    # 03: 期限判定の境界値

    def test_deadline_boundary(self):
        before = self.deadline - timedelta(
            microseconds=1
        )

        self.assertFalse(
            is_raid_time_expired(
                self.raid, now=before
            )
        )
        self.assertTrue(
            is_raid_time_expired(
                self.raid, now=self.deadline
            )
        )
        self.assertTrue(
            is_raid_time_expired(
                self.raid,
                now=self.deadline + timedelta(seconds=1),
            )
        )

    # 04: 残り時間の計算

    def test_remaining_seconds(self):
        self.assertEqual(
            get_raid_remaining_seconds(
                self.raid,
                now=self.raid.summoned_at,
            ),
            86400,
        )

        self.assertEqual(
            get_raid_remaining_seconds(
                self.raid,
                now=self.deadline - timedelta(
                    microseconds=1
                ),
            ),
            1,
        )

        self.assertEqual(
            get_raid_remaining_seconds(
                self.raid,
                now=self.deadline,
            ),
            0,
        )

        self.assertEqual(
            get_raid_remaining_seconds(
                self.raid,
                now=self.deadline + timedelta(seconds=1),
            ),
            0,
        )

    # 05: 期限直前の攻撃成功

    def test_attack_before_deadline(self):
        before = self.deadline - timedelta(seconds=1)
        initial_hp = self.raid.current_hp

        with patch(
            "django.utils.timezone.now",
            return_value=before,
        ), patch(
            "apps.raid.battle_services.RaidBattleEngine.run",
            return_value=self.battle_result(),
        ):
            self.attack()

        self.raid.refresh_from_db()

        self.assertEqual(
            self.raid.current_hp,
            initial_hp - 100000,
        )
        self.assertEqual(
            self.raid.status,
            RaidSession.Status.ACTIVE,
        )

    # 06: 期限到達時の攻撃拒否

    def test_attack_at_deadline_rejected(self):
        initial_hp = self.raid.current_hp

        with patch(
            "django.utils.timezone.now",
            return_value=self.deadline,
        ), patch(
            "apps.raid.battle_services.RaidBattleEngine.run",
        ) as run:
            with self.assertRaises(RaidError):
                self.attack()

            run.assert_not_called()

        self.raid.refresh_from_db()
        self.assertEqual(self.raid.current_hp, initial_hp)
        self.assert_no_battle_records()

    # 07: 期限経過後の攻撃拒否

    def test_attack_after_deadline_rejected(self):
        initial_hp = self.raid.current_hp

        with patch(
            "django.utils.timezone.now",
            return_value=self.deadline + timedelta(seconds=1),
        ), patch(
            "apps.raid.battle_services.RaidBattleEngine.run",
        ) as run:
            with self.assertRaises(RaidError):
                self.attack()

            run.assert_not_called()

        self.raid.refresh_from_db()
        self.assertEqual(self.raid.current_hp, initial_hp)
        self.assert_no_battle_records()

    # 08: 戦闘中の時間切れとロールバック

    def test_deadline_during_battle(self):
        initial_hp = self.raid.current_hp

        part = self.raid.parts.get(
            part__code="left_arm",
        )
        initial_part_hp = part.current_hp

        clock = [
            self.deadline - timedelta(seconds=1)
        ]

        def fake_run():
            clock[0] = self.deadline
            return self.battle_result(
                damage=initial_part_hp
            )

        with patch(
            "django.utils.timezone.now",
            side_effect=lambda: clock[0],
        ), patch(
            "apps.raid.battle_services.RaidBattleEngine.run",
            side_effect=fake_run,
        ) as run:
            with self.assertRaises(RaidError):
                self.attack("left_arm")

            run.assert_called_once()

        self.raid.refresh_from_db()
        part.refresh_from_db()

        self.assertEqual(
            self.raid.current_hp,
            initial_hp,
        )
        self.assertEqual(
            part.current_hp,
            initial_part_hp,
        )
        self.assertIsNone(part.broken_at)
        self.assert_no_battle_records()

    # 09: 期限前には終了しない

    def test_expiration_before_deadline(self):
        count = expire_raid_sessions(
            now=self.deadline - timedelta(seconds=1)
        )

        self.raid.refresh_from_db()

        self.assertEqual(count, 0)
        self.assertEqual(
            self.raid.status,
            RaidSession.Status.ACTIVE,
        )

    # 10: 討伐失敗への変更とHPの維持

    def test_expiration_preserves_hp(self):
        initial_hp = self.raid.current_hp

        parts_before = list(
            self.raid.parts.order_by("pk").values_list(
                "pk", "current_hp", "broken_at",
            )
        )

        count = expire_raid_sessions(
            now=self.deadline + timedelta(minutes=5)
        )

        self.raid.refresh_from_db()

        self.assertEqual(count, 1)
        self.assertEqual(
            self.raid.status,
            RaidSession.Status.EXPIRED,
        )
        self.assertEqual(
            self.raid.ended_at,
            self.deadline,
        )
        self.assertEqual(
            self.raid.current_hp,
            initial_hp,
        )
        self.assertEqual(
            list(
                self.raid.parts.order_by("pk").values_list(
                    "pk", "current_hp", "broken_at",
                )
            ),
            parts_before,
        )

    # 11: 二重終了の防止

    def test_expiration_is_idempotent(self):
        self.assertEqual(
            expire_raid_sessions(now=self.deadline),
            1,
        )
        self.assertEqual(
            expire_raid_sessions(
                now=self.deadline + timedelta(minutes=1)
            ),
            0,
        )

        self.raid.refresh_from_db()

        self.assertEqual(
            self.raid.ended_at,
            self.deadline,
        )

    # 12: 討伐失敗時の報酬・称号付与防止

    def test_expired_raid_rewards_rejected(self):
        with patch(
            "apps.raid.battle_services.RaidBattleEngine.run",
            return_value=self.battle_result(),
        ):
            self.attack()

        participant = RaidParticipant.objects.get(
            session=self.raid,
            character=self.character,
        )

        expire_raid_sessions(now=self.deadline)

        with self.assertRaises(RaidError):
            finalize_raid_rewards(self.raid.pk)

        self.assertFalse(
            RaidReward.objects.filter(
                participant__session=self.raid,
            ).exists()
        )

        # 不正な報酬レコードが存在しても受取不可
        reward = RaidReward.objects.create(
            participant=participant,
            ranking=1,
            damage_at_defeat=100000,
            shard_count=100,
            title_codes=["raid_participant"],
        )

        with self.assertRaises(RaidError):
            claim_raid_reward(
                self.character,
                reward.pk,
            )

        reward.refresh_from_db()
        self.assertIsNone(reward.claimed_at)

        self.assertFalse(
            CharacterAchievement.objects.filter(
                character=self.character,
                achievement__condition_type="raid_event",
            ).exists()
        )

    # 13: 討伐済みレイドの保護

    def test_defeated_raid_not_expired(self):
        with patch(
            "apps.raid.battle_services.RaidBattleEngine.run",
            return_value=self.battle_result(
                self.raid.current_hp
            ),
        ):
            self.attack()

        self.raid.refresh_from_db()
        ended_at = self.raid.ended_at

        self.assertEqual(
            self.raid.status,
            RaidSession.Status.DEFEATED,
        )

        self.assertEqual(
            expire_raid_sessions(
                now=self.deadline + timedelta(days=1)
            ),
            0,
        )

        self.raid.refresh_from_db()

        self.assertEqual(
            self.raid.status,
            RaidSession.Status.DEFEATED,
        )
        self.assertEqual(self.raid.ended_at, ended_at)

    # 14: 時間切れ後の再召喚

    def test_resummon_after_expiration(self):
        with patch(
            "django.utils.timezone.now",
            return_value=self.deadline,
        ):
            new_raid = summon_raid_boss(
                user=self.user,
            )

        self.raid.refresh_from_db()

        self.assertNotEqual(
            new_raid.pk,
            self.raid.pk,
        )
        self.assertEqual(
            self.raid.status,
            RaidSession.Status.EXPIRED,
        )
        self.assertEqual(
            new_raid.status,
            RaidSession.Status.ACTIVE,
        )

    # 15: テスト召喚は24時間経過後も戦闘可能

    def test_test_raid_attack_after_24_hours(self):
        self.enable_test_raid()
        initial_hp = self.raid.current_hp

        now = self.deadline + timedelta(days=1)

        with patch(
            "django.utils.timezone.now",
            return_value=now,
        ), patch(
            "apps.raid.battle_services.RaidBattleEngine.run",
            return_value=self.battle_result(),
        ):
            self.assertEqual(
                expire_raid_sessions(now=now),
                0,
            )
            self.attack()

        self.raid.refresh_from_db()

        self.assertEqual(
            self.raid.status,
            RaidSession.Status.ACTIVE,
        )
        self.assertEqual(
            self.raid.current_hp,
            initial_hp - 100000,
        )

    # 16: 管理コマンドによる終了処理

    def test_expire_management_command(self):
        from io import StringIO

        output = StringIO()

        with patch(
            "django.utils.timezone.now",
            return_value=self.deadline,
        ):
            call_command(
                "expire_raid_sessions",
                stdout=output,
            )

        self.raid.refresh_from_db()

        self.assertEqual(
            self.raid.status,
            RaidSession.Status.EXPIRED,
        )
        self.assertIn("1件", output.getvalue())


@skipUnless(
    connection.vendor == "postgresql",
    "PostgreSQL専用の並行処理テスト",
)
class RaidTimeoutConcurrencyTests(TransactionTestCase):

    def setUp(self):
        # 既存の並行処理テストと同じデータを準備
        from .test_concurrency import RaidConcurrencyTests

        RaidConcurrencyTests.setUp(self)

        self.deadline = (
            self.raid.summoned_at
            + timedelta(hours=24)
        )

    # 17: 戦闘中の時間切れ処理との競合

    def test_expiration_during_battle(self):
        initial_hp = self.raid.current_hp

        battle_started = Event()
        expiration_started = Event()
        release_battle = Event()

        clock = [
            self.deadline - timedelta(seconds=1)
        ]

        def fake_run():
            battle_started.set()

            if not release_battle.wait(timeout=10):
                raise TimeoutError("戦闘待機タイムアウト")

            return {
                "damage": initial_hp,
                "result": "defeat",
                "player_hp": 0,
                "player_actions": 2,
                "enemy_actions": 5,
                "phase": 1,
                "logs": [],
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
                )

                return "ok"

            except RaidError:
                return "rejected"

            finally:
                connections.close_all()

        def expiration_worker():
            try:
                expiration_started.set()

                return expire_raid_sessions(
                    now=self.deadline,
                )

            finally:
                connections.close_all()

        with patch(
            "django.utils.timezone.now",
            side_effect=lambda: clock[0],
        ), patch(
            "apps.raid.battle_services.RaidBattleEngine.run",
            side_effect=fake_run,
        ):
            with ThreadPoolExecutor(max_workers=2) as pool:
                battle = pool.submit(battle_worker)

                try:
                    self.assertTrue(
                        battle_started.wait(timeout=10)
                    )

                    clock[0] = self.deadline

                    expiration = pool.submit(
                        expiration_worker
                    )

                    self.assertTrue(
                        expiration_started.wait(timeout=10)
                    )

                finally:
                    release_battle.set()

                self.assertEqual(
                    battle.result(timeout=20),
                    "rejected",
                )
                self.assertEqual(
                    expiration.result(timeout=20),
                    1,
                )

        self.raid.refresh_from_db()

        self.assertEqual(
            self.raid.status,
            RaidSession.Status.EXPIRED,
        )
        self.assertEqual(
            self.raid.current_hp,
            initial_hp,
        )
        self.assertEqual(
            self.raid.ended_at,
            self.deadline,
        )

        self.assertFalse(
            RaidParticipant.objects.filter(
                session=self.raid,
            ).exists()
        )
        self.assertFalse(
            RaidBattleHistory.objects.exists()
        )
        self.assertFalse(
            RaidReward.objects.exists()
        )
