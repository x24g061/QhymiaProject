import json

from django.contrib.auth.decorators import login_required
from django.db import models
from django.http import JsonResponse
from django.shortcuts import (
    render,
    redirect,
    get_object_or_404,
)
from django.templatetags.static import static
from django.views.decorators.http import require_GET, require_POST

from apps.achievements.services import (
    get_public_title_data,
    preload_public_titles,
)

from .models import (
    ChatMessage,
    AdminSupportConversation,
    DirectConversation,
    DirectMessage,
    DirectChatFavorite,
)


@require_GET
@login_required
def get_messages(request):
    messages = (
        ChatMessage.objects
        .select_related("character")
        .order_by("-created_at")[:50]
    )

    preload_public_titles(
        chat.character
        for chat in messages
    )

    data = [
        {
            "id": chat.id,

            # プレイヤー詳細画面へのリンク用
            "character_id": chat.character.id,

            "character_name": chat.character.name,

            **get_public_title_data(chat.character),

            "character_image_url": (
                static(
                    chat.character.character_image_path
                )
                if chat.character.character_image_path
                else None
            ),

            "message": chat.message,

            # 例: 2026/11/26/10:35:03
            "created_at": (
                chat.created_at.strftime(
                    "%Y/%m/%d/%H:%M:%S"
                )
            ),
        }
        for chat in reversed(messages)
    ]

    return JsonResponse({
        "messages": data
    })


@require_POST
@login_required
def send_message(request):
    try:
        data = json.loads(
            request.body
        )

    except (
        json.JSONDecodeError,
        UnicodeDecodeError,
    ):
        return JsonResponse(
            {
                "error":
                    "送信データが正しくありません"
            },
            status=400,
        )

    if not isinstance(
        data,
        dict,
    ):
        return JsonResponse(
            {
                "error":
                    "送信データが正しくありません"
            },
            status=400,
        )

    message = data.get(
        "message",
        "",
    )

    if not isinstance(
        message,
        str,
    ):
        return JsonResponse(
            {
                "error":
                    "送信データが正しくありません"
            },
            status=400,
        )

    message = message.strip()

    if not message:
        return JsonResponse(
            {
                "error":
                    "メッセージを入力してください"
            },
            status=400,
        )

    if len(message) > 200:
        return JsonResponse(
            {
                "error":
                    "メッセージは200文字以内で入力してください"
            },
            status=400,
        )

    try:
        character = (
            request.user.character
        )

    except Exception:
        return JsonResponse(
            {
                "error":
                    "キャラクターが作成されていません"
            },
            status=400,
        )

    chat = (
        ChatMessage.objects.create(
            character=character,
            message=message,
        )
    )

    return JsonResponse({
        "success": True,

        "message": {
            "id": chat.id,

            # プレイヤー詳細画面へのリンク用
            "character_id": character.id,

            "character_name":
                character.name,

            **get_public_title_data(character),

            "character_image_url": (
                static(
                    character.character_image_path
                )
                if character.character_image_path
                else None
            ),

            "message":
                chat.message,

            # 例: 2026/11/26/10:35:03
            "created_at": (
                chat.created_at.strftime(
                    "%Y/%m/%d/%H:%M:%S"
                )
            ),
        }
    })


# ========================================
# オープンチャット利用規約
# ========================================

@login_required
def chat_terms(request):

    return render(
        request,
        "chat_terms.html",
    )

@login_required
def support_chat(request):

    player_ban = getattr(
        request.user,
        "player_ban",
        None,
    )

    from apps.accounts.access_policy import support_access_allowed

    # Active BAN or recorded BOT warning / penalty.
    if not support_access_allowed(request.user.pk):
        return redirect("home")

    conversation, _ = (
        AdminSupportConversation.objects
        .get_or_create(
            user=request.user,
        )
    )

    # 運営から届いたメッセージを既読にする
    (
        conversation.messages
        .filter(
            sender_type="admin",
            is_read_by_player=False,
        )
        .update(
            is_read_by_player=True,
        )
    )

    support_messages = (
        conversation.messages
        .select_related("sender")
        .order_by("created_at")
    )

    character = getattr(
        request.user,
        "character",
        None,
    )

    return render(
        request,
        "support_chat.html",
        {
            "conversation":
                conversation,

            "support_messages":
                support_messages,

            "target_character":
                character,

            "target_user":
                request.user,

            "is_admin_support":
                False,

            "support_banned":
                bool(
                    player_ban
                    and player_ban.is_currently_banned()
                ),
        },
    )

    # ========================================
# 個人チャット
# ========================================

@login_required
def direct_chat(
    request,
    user_id,
):

    target_user = get_object_or_404(
        request.user.__class__,
        id=user_id,
    )

    # 自分自身とのチャットは禁止
    if target_user.id == request.user.id:
        return redirect("home")


    first_user, second_user = sorted(
        [
            request.user,
            target_user,
        ],
        key=lambda user: user.id,
    )


    conversation, _ = (
        DirectConversation.objects
        .get_or_create(
            user1=first_user,
            user2=second_user,
        )
    )


    # 自分宛ての未読を既読にする
    (
        conversation.messages
        .filter(
            recipient=request.user,
            is_read=False,
        )
        .update(
            is_read=True,
        )
    )


    direct_messages = (
        conversation.messages
        .select_related(
            "sender",
            "recipient",
        )
        .order_by(
            "created_at",
        )
    )


    target_character = getattr(
        target_user,
        "character",
        None,
    )


    is_favorite = (
        DirectChatFavorite.objects
        .filter(
            user=request.user,
            favorite_user=target_user,
        )
        .exists()
    )


    return render(
        request,
        "direct_chat.html",
        {
            "conversation":
                conversation,

            "direct_messages":
                direct_messages,

            "target_user":
                target_user,

            "target_character":
                target_character,

            "is_favorite":
                is_favorite,
        },
    )


# ========================================
# チャットお気に入り切り替え
# ========================================

@require_POST
@login_required
def toggle_direct_chat_favorite(
    request,
    user_id,
):

    target_user = get_object_or_404(
        request.user.__class__,
        id=user_id,
    )


    if target_user.id == request.user.id:

        return JsonResponse(
            {
                "error":
                    "自分自身はお気に入り登録できません"
            },
            status=400,
        )


    existing = (
        DirectChatFavorite.objects
        .filter(
            user=request.user,
            favorite_user=target_user,
        )
        .first()
    )


    if existing:

        existing.delete()

        return JsonResponse(
            {
                "success": True,
                "is_favorite": False,
            }
        )


    favorite_count = (
        DirectChatFavorite.objects
        .filter(
            user=request.user,
        )
        .count()
    )


    if favorite_count >= 3:

        return JsonResponse(
            {
                "error":
                    "お気に入りは3人まで登録できます"
            },
            status=400,
        )


    DirectChatFavorite.objects.create(
        user=request.user,
        favorite_user=target_user,
    )


    return JsonResponse(
        {
            "success": True,
            "is_favorite": True,
        }
    )


# ========================================
# すべてのチャット一覧
# ========================================

@login_required
def direct_chat_list(
    request,
):

    conversations = (
        DirectConversation.objects
        .filter(
            models.Q(
                user1=request.user,
            )
            |
            models.Q(
                user2=request.user,
            )
        )
        .select_related(
            "user1",
            "user2",
        )
        .order_by(
            "-updated_at",
        )
    )


    chat_rows = []


    for conversation in conversations:

        other_user = (
            conversation.get_other_user(
                request.user,
            )
        )


        other_character = getattr(
            other_user,
            "character",
            None,
        )


        last_message = (
            conversation.messages
            .order_by(
                "-created_at",
            )
            .first()
        )


        unread_count = (
            conversation.messages
            .filter(
                recipient=request.user,
                is_read=False,
            )
            .count()
        )


        is_favorite = (
            DirectChatFavorite.objects
            .filter(
                user=request.user,
                favorite_user=other_user,
            )
            .exists()
        )


        chat_rows.append(
            {
                "conversation":
                    conversation,

                "user":
                    other_user,

                "character":
                    other_character,

                "last_message":
                    last_message,

                "unread_count":
                    unread_count,

                "is_favorite":
                    is_favorite,
            }
        )


    return render(
        request,
        "direct_chat_list.html",
        {
            "chat_rows":
                chat_rows,
        },
    )