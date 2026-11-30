from asgiref.sync import async_to_sync

from channels.db import database_sync_to_async
from channels.layers import get_channel_layer
from channels.testing import WebsocketCommunicator

from django.contrib.auth import get_user_model
from django.contrib.auth.models import AnonymousUser
from django.test import TransactionTestCase

from apps.accounts.models import Character

from .models import Achievement, CharacterAchievement
from .consumers import AchievementNotificationConsumer
from .notifications import achievement_group_name


class AchievementWebSocketTests(TransactionTestCase):


    def setUp(self):

        self.user = get_user_model().objects.create_user(
            user_id="ws_achievement_test",
            email="ws-achievement@example.com",
            password="testpass123",
        )

        self.character = Character.objects.create(
            user=self.user,
            name="WS実績テスト",
        )

        self.other_user = get_user_model().objects.create_user(
            user_id="ws_achievement_other",
            email="ws-other@example.com",
            password="testpass123",
        )

        self.other_character = Character.objects.create(
            user=self.other_user,
            name="WS別ユーザー",
        )

        self.achievement, _ = Achievement.objects.get_or_create(
            code="level_100",
            defaults={
                "name": "成長の証",
                "title_name": "成長の証",
                "description": "Lv.100に到達する",
                "category": Achievement.Category.GROWTH,
                "rank": Achievement.Rank.F,
                "condition_type": Achievement.Condition.LEVEL,
                "target_value": 100,
                "is_hidden": False,
                "is_active": True,
            },
        )

    def create_record(self, character=None, pending=True):

        return CharacterAchievement.objects.create(
            character=character or self.character,
            achievement=self.achievement,
            notification_pending=pending,
        )

    def communicator(self, user):

        communicator = WebsocketCommunicator(
            AchievementNotificationConsumer.as_asgi(),
            "/ws/achievement-notifications/",
        )

        communicator.scope["user"] = user

        return communicator

    @database_sync_to_async
    def is_pending(self, record_id):

        return CharacterAchievement.objects.get(
            pk=record_id
        ).notification_pending

    # 01: ログイン済みユーザーの接続
    def test_authenticated_connection(self):

        async def scenario():

            ws = self.communicator(self.user)

            try:
                connected, _ = await ws.connect()
                self.assertTrue(connected)
            finally:
                await ws.disconnect()

        async_to_sync(scenario)()

    # 02: 未ログインユーザーの接続拒否
    def test_anonymous_connection_rejected(self):

        async def scenario():

            ws = self.communicator(AnonymousUser())

            try:
                connected, code = await ws.connect()

                self.assertFalse(connected)
                self.assertEqual(code, 4401)
            finally:
                await ws.disconnect()

        async_to_sync(scenario)()

    # 03: オフライン時に保存された通知の取得
    def test_pending_notification_on_connect(self):

        record = self.create_record()

        async def scenario():

            ws = self.communicator(self.user)

            try:
                connected, _ = await ws.connect()
                self.assertTrue(connected)

                data = await ws.receive_json_from()

                self.assertEqual(
                    data["type"],
                    "achievement_notifications",
                )

                self.assertEqual(
                    data["notifications"][0]["notification_id"],
                    record.pk,
                )

                self.assertTrue(
                    await self.is_pending(record.pk)
                )
            finally:
                await ws.disconnect()

        async_to_sync(scenario)()

    # 04: 通知受信確認
    def test_acknowledge_notification(self):

        record = self.create_record()

        async def scenario():

            ws = self.communicator(self.user)

            try:
                connected, _ = await ws.connect()
                self.assertTrue(connected)

                await ws.receive_json_from()

                await ws.send_json_to({
                    "type": "ack",
                    "notification_id": record.pk,
                })

                # 後続のイベントでACK処理の完了を確認
                await get_channel_layer().group_send(
                    achievement_group_name(self.user.pk),
                    {"type": "achievement.notification"},
                )

                self.assertTrue(
                    await ws.receive_nothing(timeout=0.5)
                )

                self.assertFalse(
                    await self.is_pending(record.pk)
                )
            finally:
                await ws.disconnect()

        async_to_sync(scenario)()

    # 05: 他人の通知は取得できない
    def test_other_user_notification_hidden(self):

        self.create_record(
            character=self.other_character
        )

        async def scenario():

            ws = self.communicator(self.user)

            try:
                connected, _ = await ws.connect()
                self.assertTrue(connected)

                self.assertTrue(
                    await ws.receive_nothing(timeout=0.5)
                )
            finally:
                await ws.disconnect()

        async_to_sync(scenario)()

    # 06: 他人の通知を既読にできない
    def test_cannot_ack_other_user_notification(self):

        record = self.create_record(
            character=self.other_character
        )

        own_record = self.create_record()

        async def scenario():

            ws = self.communicator(self.user)

            try:
                connected, _ = await ws.connect()
                self.assertTrue(connected)

                await ws.receive_json_from()

                await ws.send_json_to({
                    "type": "ack",
                    "notification_id": record.pk,
                })

                # ACK後の応答を受信
                data = await ws.receive_json_from()

                self.assertEqual(
                    data["notifications"][0]["notification_id"],
                    own_record.pk,
                )

                self.assertTrue(
                    await self.is_pending(record.pk)
                )
            finally:
                await ws.disconnect()

        async_to_sync(scenario)()

    # 07: 通知済みの実績は再送しない
    def test_read_notification_not_sent(self):

        self.create_record(pending=False)

        async def scenario():

            ws = self.communicator(self.user)

            try:
                connected, _ = await ws.connect()
                self.assertTrue(connected)

                self.assertTrue(
                    await ws.receive_nothing(timeout=0.5)
                )
            finally:
                await ws.disconnect()

        async_to_sync(scenario)()

    # 08: オンライン中の通知受信
    def test_realtime_notification(self):

        async def scenario():

            ws = self.communicator(self.user)

            try:
                connected, _ = await ws.connect()
                self.assertTrue(connected)

                record = await database_sync_to_async(
                    self.create_record
                )()

                await get_channel_layer().group_send(
                    achievement_group_name(self.user.pk),
                    {"type": "achievement.notification"},
                )

                data = await ws.receive_json_from()

                self.assertEqual(
                    data["notifications"][0]["notification_id"],
                    record.pk,
                )
            finally:
                await ws.disconnect()

        async_to_sync(scenario)()

    # 09: 未確認通知は再接続時に再送
    def test_unacknowledged_notification_on_reconnect(self):

        record = self.create_record()

        async def scenario():

            first = self.communicator(self.user)

            try:
                connected, _ = await first.connect()
                self.assertTrue(connected)

                await first.receive_json_from()
            finally:
                await first.disconnect()

            second = self.communicator(self.user)

            try:
                connected, _ = await second.connect()
                self.assertTrue(connected)

                data = await second.receive_json_from()

                self.assertEqual(
                    data["notifications"][0]["notification_id"],
                    record.pk,
                )
            finally:
                await second.disconnect()

        async_to_sync(scenario)()
