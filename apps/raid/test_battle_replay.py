from datetime import timedelta
from uuid import uuid4
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import Character

from .models import (
    RaidBattleHistory,
    RaidParticipant,
    RaidReward,
)

from .services import summon_raid_boss


class RaidBattleReplayTests(TestCase):

    def setUp(self):

        self.user = get_user_model().objects.create_user(
            user_id="raid_replay_test",
            email="raid-replay@example.com",
            password="testpass123",
        )

        self.character = Character.objects.create(
            user=self.user,
            name="再送信試験勇者",
            race="human",
            job="wanderer",
        )

        self.raid = summon_raid_boss(
            user=self.user,
        )

        self.client.force_login(self.user)

        self.request_id = str(uuid4())

        self.payload = {
            "session_id": self.raid.pk,
            "request_id": self.request_id,
            "target_code": "body",
            "buffs": [
                "war_god",
                "abyss_eye",
                "limit_break",
            ],
        }

    def attack(self, damage=1000, payload=None):

        with patch(
            "apps.raid.battle_services.RaidBattleEngine"
        ) as engine:

            engine.return_value.run.return_value = {
                "damage": damage,
                "result": "defeat",
                "player_hp": 0,
                "player_actions": 2,
                "enemy_actions": 5,
                "phase": 1,
                "logs": ["再送信テスト戦闘"],
                "timeline": [],
            }

            response = self.client.post(
                reverse("raid:challenge"),
                self.payload if payload is None else payload,
            )

            return response, engine.call_count

    def clear_cooldown(self):

        RaidParticipant.objects.filter(
            session=self.raid,
        ).update(
            last_attempt_at=(
                timezone.now()
                - timedelta(seconds=11)
            )
        )

    # 01: 挑戦画面にUUIDが発行される

    def test_request_id_issued(self):

        response = self.client.get(
            reverse("raid:home")
        )

        self.assertEqual(response.status_code, 200)

        self.assertTrue(
            response.context["request_id"]
        )

        self.assertContains(
            response,
            'name="request_id"',
        )

    # 02: 戦闘後にリダイレクト

    def test_post_redirects_to_result(self):

        response, count = self.attack()

        history = RaidBattleHistory.objects.get()

        self.assertEqual(count, 1)

        self.assertRedirects(
            response,
            reverse(
                "raid:battle_result",
                args=[history.pk],
            ),
        )

    # 03: 戦闘結果がDBに保存される

    def test_result_data_saved(self):

        self.attack()

        history = RaidBattleHistory.objects.get()

        self.assertEqual(
            history.result_data["damage"],
            1000,
        )

        self.assertEqual(
            history.result_data["history_id"],
            history.pk,
        )

        self.assertIn(
            "再送信テスト戦闘",
            history.result_data["logs"],
        )

    # 04: 結果画面の再読み込み

    def test_refresh_does_not_attack(self):

        response, _ = self.attack()

        for _ in range(3):

            page = self.client.get(response.url)

            self.assertEqual(
                page.status_code, 200
            )

        self.raid.refresh_from_db()

        self.assertEqual(
            self.raid.current_hp,
            self.raid.max_hp - 1000,
        )

        self.assertEqual(
            RaidBattleHistory.objects.count(),
            1,
        )

    # 05: 同じPOSTを連続送信

    def test_duplicate_post(self):

        first, first_count = self.attack()

        second, second_count = self.attack()

        self.assertEqual(first_count, 1)
        self.assertEqual(second_count, 0)

        self.assertEqual(
            first.url, second.url
        )

        self.assertEqual(
            RaidBattleHistory.objects.count(),
            1,
        )

    # 06: クールタイム経過後の再送信

    def test_duplicate_after_cooldown(self):

        first, _ = self.attack()

        self.clear_cooldown()

        second, count = self.attack()

        self.assertEqual(count, 0)
        self.assertEqual(first.url, second.url)

        self.assertEqual(
            RaidBattleHistory.objects.count(),
            1,
        )

        participant = RaidParticipant.objects.get()

        self.assertEqual(
            participant.attempt_count, 1
        )

        self.assertEqual(
            participant.total_damage, 1000
        )

    # 07: 討伐後の再送信

    def test_duplicate_after_defeat(self):

        first, _ = self.attack(
            self.raid.max_hp
        )

        second, count = self.attack(
            self.raid.max_hp
        )

        self.assertEqual(count, 0)
        self.assertEqual(first.url, second.url)

        self.assertEqual(
            RaidReward.objects.count(), 1
        )

        self.assertEqual(
            RaidBattleHistory.objects.count(),
            1,
        )

    # 08: 新しいUUIDなら再挑戦できる

    def test_new_request_after_cooldown(self):

        self.attack()

        self.clear_cooldown()

        payload = {
            **self.payload,
            "request_id": str(uuid4()),
        }

        response, count = self.attack(
            payload=payload
        )

        self.assertEqual(count, 1)
        self.assertEqual(response.status_code, 302)

        self.assertEqual(
            RaidBattleHistory.objects.count(),
            2,
        )

    # 09: 不正なUUIDを拒否

    def test_invalid_request_id(self):

        for invalid in ("", "abc", "123"):

            with self.subTest(value=invalid):

                payload = {
                    **self.payload,
                    "request_id": invalid,
                }

                response, count = self.attack(
                    payload=payload
                )

                self.assertEqual(count, 0)

                self.assertRedirects(
                    response,
                    reverse("raid:home"),
                )

        self.assertFalse(
            RaidBattleHistory.objects.exists()
        )

    # 10: 他人の戦闘結果の閲覧禁止

    def test_other_player_cannot_view_result(self):

        response, _ = self.attack()

        other = get_user_model().objects.create_user(
            user_id="raid_replay_other",
            email="raid-replay-other@example.com",
            password="testpass123",
        )

        Character.objects.create(
            user=other,
            name="再送信第二勇者",
            race="human",
            job="wanderer",
        )

        self.client.force_login(other)

        page = self.client.get(response.url)

        self.assertEqual(
            page.status_code, 404
        )

    # 11: 他人のUUIDの再利用禁止

    def test_other_player_cannot_reuse_request_id(self):

        self.attack()

        other = get_user_model().objects.create_user(
            user_id="raid_replay_other_id",
            email="raid-replay-other-id@example.com",
            password="testpass123",
        )

        Character.objects.create(
            user=other,
            name="再送信第三勇者",
            race="human",
            job="wanderer",
        )

        self.client.force_login(other)

        response, count = self.attack()

        self.assertEqual(count, 0)

        self.assertRedirects(
            response,
            reverse("raid:home"),
        )

        self.assertEqual(
            RaidBattleHistory.objects.count(),
            1,
        )

    # 12: 結果表示URLへのPOST禁止

    def test_result_requires_get(self):

        response, _ = self.attack()

        result = self.client.post(
            response.url
        )

        self.assertEqual(
            result.status_code, 405
        )
