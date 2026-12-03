from django.urls import path

from .consumers import (
    ChatConsumer,
    SupportChatConsumer,
    DirectChatConsumer,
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

    path(
        "ws/direct/<int:user_id>/",
        DirectChatConsumer.as_asgi(),
    ),
]