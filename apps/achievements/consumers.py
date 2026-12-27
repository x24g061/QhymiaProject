from channels.db import database_sync_to_async
from channels.generic.websocket import AsyncJsonWebsocketConsumer
from apps.accounts.websocket_access import BanProtectedConsumerMixin

from .models import CharacterAchievement
from .notifications import achievement_group_name


class AchievementNotificationConsumer(
    BanProtectedConsumerMixin,
    AsyncJsonWebsocketConsumer,
):

    async def connect(self):

        user = self.scope["user"]

        if not user.is_authenticated:
            await self.close(code=4401)
            return

        self.user_id = user.pk

        self.group_name = achievement_group_name(
            self.user_id
        )

        await self.channel_layer.group_add(
            self.group_name,
            self.channel_name,
        )

        await self.accept()

        # 接続時に未通知実績を取得
        await self.send_pending_notifications()

    async def disconnect(self, close_code):

        if hasattr(self, "group_name"):

            await self.channel_layer.group_discard(
                self.group_name,
                self.channel_name,
            )

    async def achievement_notification(self, event):

        await self.send_pending_notifications()

    async def send_pending_notifications(self):

        notifications = (
            await self.get_pending_notifications()
        )

        if notifications:

            await self.send_json({
                "type": "achievement_notifications",
                "notifications": notifications,
            })

    async def receive_json(self, content, **kwargs):

        if not isinstance(content, dict):
            return

        if content.get("type") != "ack":
            return

        notification_id = content.get(
            "notification_id"
        )

        if (
            type(notification_id) is not int
            or not 0 < notification_id < 2**63
        ):
            return

        await self.mark_notification_received(
            notification_id
        )

        await self.send_pending_notifications()

    @database_sync_to_async
    def get_pending_notifications(self):

        records = (
            CharacterAchievement.objects
            .filter(
                character__user_id=self.user_id,
                notification_pending=True,
            )
            .select_related("achievement")
            .order_by("unlocked_at", "pk")[:50]
        )

        return [
            {
                "notification_id": record.pk,
                "rank": record.achievement.rank,
                "name": record.achievement.title_name,
            }
            for record in records
        ]

    @database_sync_to_async
    def mark_notification_received(
        self,
        notification_id,
    ):

        CharacterAchievement.objects.filter(
            pk=notification_id,
            character__user_id=self.user_id,
            notification_pending=True,
        ).update(
            notification_pending=False,
        )
