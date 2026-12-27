from channels.db import database_sync_to_async

from .access_policy import game_access_allowed


class BanProtectedConsumerMixin:
    """
    Recheck account access for every incoming WebSocket
    or channel-layer event, not only on initial connection.
    """

    async def dispatch(self, message):
        event_type = message.get("type")

        if event_type == "websocket.disconnect":
            return await super().dispatch(message)

        if getattr(self, "_ban_access_closed", False):
            return

        user = self.scope.get("user")

        if user is None or not user.is_authenticated:
            self._ban_access_closed = True
            await self.close(code=4401)
            return

        allowed = await database_sync_to_async(
            game_access_allowed
        )(user.pk)

        if not allowed:
            self._ban_access_closed = True
            await self.close(code=4403)
            return

        return await super().dispatch(message)
