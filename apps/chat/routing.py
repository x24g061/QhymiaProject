from django.urls import path

from .consumers import (
    ChatConsumer,
    SupportChatConsumer,
)


websocket_urlpatterns = [
    path(
        "ws/chat/",
        ChatConsumer.as_asgi(),
    ),

    path(
        "ws/support/<int:user_id>/",
        SupportChatConsumer.as_asgi(),
    ),
]