from django.urls import path
from channels.security.websocket import AllowedHostsOriginValidator

from .consumers import AchievementNotificationConsumer


websocket_urlpatterns = [
    path(
        "ws/achievement-notifications/",
        AllowedHostsOriginValidator(
            AchievementNotificationConsumer.as_asgi()
        ),
    ),
]
