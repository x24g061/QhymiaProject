from django.urls import path

from . import views


app_name = "chat"


urlpatterns = [

    # オープンチャット利用規約
    path(
        "terms/",
        views.chat_terms,
        name="terms",
    ),

    # チャットメッセージ取得
    path(
        "messages/",
        views.get_messages,
        name="get_messages",
    ),

    # チャット送信
    path(
        "send/",
        views.send_message,
        name="send_message",
    ),

    path(
        "support/",
        views.support_chat,
        name="support",
    ),

    path(
        "direct/",
        views.direct_chat_list,
        name="direct_chat_list",
    ),

    path(
        "direct/<int:user_id>/",
        views.direct_chat,
        name="direct_chat",
    ),

    path(
        "direct/<int:user_id>/favorite/",
        views.toggle_direct_chat_favorite,
        name="toggle_direct_chat_favorite",
    ),

]