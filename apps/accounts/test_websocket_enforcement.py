from datetime import timedelta

from asgiref.sync import async_to_sync
from channels.db import database_sync_to_async
from channels.layers import get_channel_layer
from channels.testing import WebsocketCommunicator

from django.contrib.auth import get_user_model
from django.test import TransactionTestCase
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import (
    AdminModeAuthorizedUser,
    PlayerBan,
)

from apps.chat.consumers import (
    ChatConsumer,
    DirectChatConsumer,
    SupportChatConsumer,
)

from apps.shop.consumers import MarketNotificationConsumer
from apps.achievements.consumers import AchievementNotificationConsumer
from apps.anti_bot.enforcement import change_level

from .access_policy import (
    game_access_allowed,
    support_access_allowed,
)


class WebSocketEnforcementTests(TransactionTestCase):

    def setUp(self):
        User = get_user_model()

        self.user = User.objects.create_user(
            user_id="ws_test_player",
            email="ws-test@example.com",
        )

        self.other = User.objects.create_user(
            user_id="ws_test_other",
            email="ws-other@example.com",
        )

        self.admin = User.objects.create_user(
            user_id="ws_test_admin",
            email="ws-admin@example.com",
        )

        AdminModeAuthorizedUser.objects.create(
            user=self.admin,
        )

    def ban(self, permanent=True):
        return PlayerBan.objects.update_or_create(
            user=self.user,
            defaults={
                "reason": "Test suspension",
                "is_active": True,
                "expires_at": (
                    None
                    if permanent
                    else timezone.now() + timedelta(days=1)
                ),
            },
        )

    def communicator(self, consumer, target=None):
        app = consumer.as_asgi()

        async def authenticated_app(scope, receive, send):
            scope = dict(scope)
            scope["user"] = self.user

            scope["url_route"] = {
                "kwargs": {
                    "user_id": target,
                }
            }

            return await app(scope, receive, send)

        return WebsocketCommunicator(
            authenticated_app,
            "/ws/test/",
        )

    def test_banned_new_connections(self):
        self.ban()

        async def verify():
            for consumer in (
                ChatConsumer,
                DirectChatConsumer,
                MarketNotificationConsumer,
                AchievementNotificationConsumer,
            ):
                with self.subTest(consumer=consumer.__name__):
                    socket = self.communicator(
                        consumer,
                        self.other.pk,
                    )

                    connected, code = await socket.connect()

                    self.assertFalse(connected)
                    self.assertEqual(code, 4403)

                    await socket.disconnect()

        async_to_sync(verify)()

    def test_existing_chat_connection_after_ban(self):
        async def verify():
            socket = self.communicator(ChatConsumer)

            connected, _ = await socket.connect()
            self.assertTrue(connected)

            await database_sync_to_async(self.ban)()

            await socket.send_json_to(
                {"message": "Blocked test message"}
            )

            response = await socket.receive_output()

            self.assertEqual(
                response["type"],
                "websocket.close",
            )
            self.assertEqual(response["code"], 4403)

            await socket.disconnect()

        async_to_sync(verify)()

    def test_existing_direct_connection_after_ban(self):
        async def verify():
            socket = self.communicator(
                DirectChatConsumer,
                self.other.pk,
            )

            connected, _ = await socket.connect()
            self.assertTrue(connected)

            await database_sync_to_async(self.ban)()

            await socket.send_json_to(
                {"message": "Blocked direct message"}
            )

            response = await socket.receive_output()

            self.assertEqual(
                response["type"],
                "websocket.close",
            )

            self.assertEqual(response["code"], 4403)

            await socket.disconnect()

        async_to_sync(verify)()

    def test_outgoing_message_after_ban(self):
        async def verify():
            socket = self.communicator(ChatConsumer)

            connected, _ = await socket.connect()
            self.assertTrue(connected)

            await database_sync_to_async(self.ban)()

            await get_channel_layer().group_send(
                "global_chat",
                {
                    "type": "chat.message",
                    "message": {"test": True},
                },
            )

            response = await socket.receive_output()

            self.assertEqual(
                response["type"],
                "websocket.close",
            )
            self.assertEqual(response["code"], 4403)

            await socket.disconnect()

        async_to_sync(verify)()

    def test_normal_receiver(self):
        async def verify():
            socket = self.communicator(ChatConsumer)

            connected, _ = await socket.connect()
            self.assertTrue(connected)

            await get_channel_layer().group_send(
                "global_chat",
                {
                    "type": "chat.message",
                    "message": {"test": True},
                },
            )

            response = await socket.receive_json_from()

            self.assertEqual(
                response["type"],
                "chat_message",
            )

            await socket.disconnect()

        async_to_sync(verify)()

    def test_banned_player_can_contact_support(self):
        self.ban()

        async def verify():
            socket = self.communicator(
                SupportChatConsumer,
                self.user.pk,
            )

            connected, _ = await socket.connect()
            self.assertTrue(connected)

            await socket.send_json_to(
                {"message": "Test appeal"}
            )

            response = await socket.receive_json_from()

            self.assertEqual(
                response["type"],
                "support_message",
            )

            await socket.disconnect()

        async_to_sync(verify)()

    def test_warning_player_can_contact_support(self):
        change_level(
            actor=self.admin,
            target=self.user,
            level=3,
            reason="Test warning",
            evidence="Test evidence",
            confirmed=True,
            expected_event_id=0,
            expected_level=0,
        )

        self.assertTrue(support_access_allowed(self.user.pk))
        self.assertTrue(game_access_allowed(self.user.pk))

        async def verify():
            socket = self.communicator(
                SupportChatConsumer,
                self.user.pk,
            )

            connected, _ = await socket.connect()

            self.assertTrue(connected)

            await socket.disconnect()

        async_to_sync(verify)()

        self.client.force_login(self.user)

        response = self.client.get(
            reverse("chat:support")
        )

        self.assertEqual(response.status_code, 200)

    def test_unrelated_support_account_denied(self):
        self.assertFalse(support_access_allowed(self.user.pk))

        async def verify():
            socket = self.communicator(
                SupportChatConsumer,
                self.other.pk,
            )

            connected, code = await socket.connect()

            self.assertFalse(connected)
            self.assertEqual(code, 4403)

            await socket.disconnect()

        async_to_sync(verify)()

    def test_expired_suspension_allows_connection(self):
        self.ban()

        PlayerBan.objects.filter(user=self.user).update(
            expires_at=timezone.now() - timedelta(seconds=1)
        )

        self.assertTrue(game_access_allowed(self.user.pk))

        async def verify():
            socket = self.communicator(ChatConsumer)

            connected, _ = await socket.connect()
            self.assertTrue(connected)

            await socket.disconnect()

        async_to_sync(verify)()

    def test_http_routes_blocked_during_ban(self):
        self.ban()
        self.client.force_login(self.user)

        for path in (
            "/",
            "/battle/",
            "/battle/arena/",
            "/game/fishing/start/",
            "/shop/market/buy/1/",
        ):
            with self.subTest(path=path):
                response = self.client.post(path)

                self.assertEqual(response.status_code, 302)
                self.assertEqual(
                    response.url,
                    reverse("accounts:banned"),
                )

        response = self.client.get("/banned/")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "永久BAN")

    def test_inactive_account_denied(self):
        get_user_model().objects.filter(
            pk=self.user.pk,
        ).update(is_active=False)

        self.assertFalse(game_access_allowed(self.user.pk))
        self.assertFalse(support_access_allowed(self.user.pk))
