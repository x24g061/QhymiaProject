from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from apps.accounts.models import Character

from .models import RaidReward

from .services import (
    summon_raid_boss,
    cancel_raid_boss,
)

from .battle_services import challenge_raid_boss


class RaidHistoryViewTests(TestCase):

    def setUp(self):

        self.user = get_user_model().objects.create_user(
            user_id="raid_history_test",
            email="raid-history@example.com",
            password="testpass123",
        )

        self.character = Character.objects.create(
            user=self.user,
            name="討伐履歴試験勇者",
            race="human",
            job="wanderer",
        )

        self.raid = summon_raid_boss(
            user=self.user,
        )

        with patch(
            "apps.raid.battle_services.RaidBattleEngine"
        ) as engine:

            engine.return_value.run.return_value = {
                "damage": self.raid.max_hp,
                "result": "victory",
                "player_hp": 100,
                "logs": [],
                "timeline": [],
            }

            challenge_raid_boss(
                self.character,
                self.raid.pk,
                [
                    "war_god",
                    "abyss_eye",
                    "limit_break",
                ],
            )

        self.reward = RaidReward.objects.get(
            participant__character=self.character,
        )

        self.client.force_login(self.user)

    def history_url(self):

        return reverse("raid:history")

    def detail_url(self, raid=None):

        return reverse(
            "raid:history_detail",
            args=[(raid or self.raid).pk],
        )

    # 01: 討伐履歴一覧

    def test_history_page(self):

        response = self.client.get(
            self.history_url()
        )

        self.assertEqual(response.status_code, 200)

        self.assertEqual(
            response.context["page"].paginator.count,
            1,
        )

        self.assertContains(
            response, "アケロディア"
        )

    # 02: 討伐詳細

    def test_history_detail(self):

        response = self.client.get(
            self.detail_url()
        )

        self.assertEqual(response.status_code, 200)

        self.assertContains(
            response, "最終ダメージランキング"
        )

        self.assertEqual(
            response.context["participant_count"],
            1,
        )

    # 03: 確定済みランキング

    def test_final_ranking(self):

        response = self.client.get(
            self.detail_url()
        )

        rows = list(
            response.context["page"]
        )

        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0].ranking, 1)

        self.assertEqual(
            rows[0].damage_at_defeat,
            self.raid.max_hp,
        )

    # 04: ラストアタック

    def test_last_attack(self):

        response = self.client.get(
            self.detail_url()
        )

        self.assertEqual(
            response.context["last_attack"].pk,
            self.reward.pk,
        )

    # 05: 自分の討伐記録

    def test_my_reward(self):

        response = self.client.get(
            self.detail_url()
        )

        self.assertEqual(
            response.context["my_reward"].pk,
            self.reward.pk,
        )

    # 06: 全5部位の記録

    def test_part_records(self):

        response = self.client.get(
            self.detail_url()
        )

        self.assertEqual(
            len(response.context["parts"]),
            5,
        )

        self.assertEqual(
            response.context["broken_part_count"],
            0,
        )

    # 07: 召喚中イベントの除外

    def test_active_raid_excluded(self):

        active = summon_raid_boss(
            user=self.user,
        )

        response = self.client.get(
            self.history_url()
        )

        self.assertEqual(
            response.context["page"].paginator.count,
            1,
        )

        response = self.client.get(
            self.detail_url(active)
        )

        self.assertEqual(response.status_code, 404)

    # 08: 強制消滅イベントの除外

    def test_cancelled_raid_excluded(self):

        cancelled = summon_raid_boss(
            user=self.user,
        )

        cancel_raid_boss(cancelled.pk)

        response = self.client.get(
            self.history_url()
        )

        self.assertEqual(
            response.context["page"].paginator.count,
            1,
        )

        response = self.client.get(
            self.detail_url(cancelled)
        )

        self.assertEqual(response.status_code, 404)

    # 09: 未ログインでのアクセス制限

    def test_login_required(self):

        self.client.logout()

        for url in (
            self.history_url(),
            self.detail_url(),
        ):

            response = self.client.get(url)

            self.assertEqual(
                response.status_code, 302
            )

    # 10: 存在しないイベント

    def test_missing_event(self):

        response = self.client.get(
            reverse(
                "raid:history_detail",
                args=[999999999],
            )
        )

        self.assertEqual(response.status_code, 404)

    # 11: 未参加者もランキングを閲覧可能

    def test_nonparticipant_can_view_ranking(self):

        other_user = get_user_model().objects.create_user(
            user_id="raid_history_other",
            email="raid-history-other@example.com",
            password="testpass123",
        )

        Character.objects.create(
            user=other_user,
            name="討伐履歴第二勇者",
            race="human",
            job="wanderer",
        )

        self.client.force_login(other_user)

        response = self.client.get(
            self.detail_url()
        )

        self.assertEqual(response.status_code, 200)

        self.assertIsNone(
            response.context["my_reward"]
        )

        self.assertEqual(
            response.context["participant_count"],
            1,
        )

    # 12: 不正なページ番号への対応

    def test_invalid_page_number(self):

        for url in (
            self.history_url(),
            self.detail_url(),
        ):

            response = self.client.get(
                url, {"page": "invalid"}
            )

            self.assertEqual(
                response.status_code, 200
            )

            self.assertEqual(
                response.context["page"].number,
                1,
            )
