from channels.db import database_sync_to_async
from channels.generic.websocket import AsyncJsonWebsocketConsumer
from django.contrib.auth import get_user_model
from django.templatetags.static import static

from apps.accounts.models import (
    Character,
    AdminModeAuthorizedUser,
)

from apps.achievements.services import get_public_title_data

from .models import (
    ChatMessage,
    AdminSupportConversation,
    AdminSupportMessage,
)


class ChatConsumer(
    AsyncJsonWebsocketConsumer
):

    # Qhymiaではチャットルームは1つだけ
    group_name = "global_chat"


    # ========================================
    # WebSocket接続
    # ========================================

    async def connect(self):

        user = self.scope["user"]

        # 未ログインユーザーは接続させない
        if not user.is_authenticated:
            await self.close(
                code=4401
            )
            return


        # 全ユーザー共通チャットへ参加
        await self.channel_layer.group_add(
            self.group_name,
            self.channel_name,
        )


        # WebSocket接続を許可
        await self.accept()


    # ========================================
    # WebSocket切断
    # ========================================

    async def disconnect(
        self,
        close_code,
    ):

        await self.channel_layer.group_discard(
            self.group_name,
            self.channel_name,
        )


    # ========================================
    # ユーザーからメッセージ受信
    # ========================================

    async def receive_json(
        self,
        content,
        **kwargs,
    ):

        message = str(
            content.get(
                "message",
                ""
            )
        ).strip()


        # 空メッセージ
        if not message:

            await self.send_json(
                {
                    "type": "error",
                    "error":
                        "メッセージを入力してください。",
                }
            )

            return


        # 200文字制限
        if len(message) > 200:

            await self.send_json(
                {
                    "type": "error",
                    "error":
                        "メッセージは200文字以内で入力してください。",
                }
            )

            return


        # DBへ保存
        chat_data = (
            await self.create_chat_message(
                self.scope["user"].pk,
                message,
            )
        )


        # キャラクターがない場合
        if "error" in chat_data:

            await self.send_json(
                {
                    "type": "error",
                    "error":
                        chat_data["error"],
                }
            )

            return


        # ========================================
        # 接続中の全ユーザーへ一斉送信
        # ========================================

        await self.channel_layer.group_send(
            self.group_name,
            {
                "type":
                    "chat.message",

                "message":
                    chat_data,
            },
        )


    # ========================================
    # 全ユーザーへチャットを送信
    # ========================================

    async def chat_message(
        self,
        event,
    ):

        await self.send_json(
            {
                "type":
                    "chat_message",

                "message":
                    event["message"],
            }
        )


    # ========================================
    # DBへチャット保存
    # ========================================

    @database_sync_to_async
    def create_chat_message(
        self,
        user_id,
        message,
    ):

        character = (
            Character.objects
            .filter(
                user_id=user_id
            )
            .first()
        )


        if not character:

            return {
                "error":
                    "キャラクターが作成されていません。"
            }


        chat = (
            ChatMessage.objects.create(
                character=character,
                message=message,
            )
        )


        return {
            "id": chat.id,

            "character_id":
                character.id,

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

            "created_at": (
                chat.created_at.strftime(
                    "%Y/%m/%d/%H:%M:%S"
                )
            ),
        }

class SupportChatConsumer(
    AsyncJsonWebsocketConsumer
):

    async def connect(self):

        user = self.scope["user"]

        if not user.is_authenticated:
            await self.close(code=4401)
            return

        self.target_user_id = int(
            self.scope["url_route"]["kwargs"]["user_id"]
        )

        allowed = await self.can_access_support_chat(
            user.pk,
            self.target_user_id,
        )

        if not allowed:
            await self.close(code=4403)
            return

        self.group_name = (
            f"support_chat_{self.target_user_id}"
        )

        await self.channel_layer.group_add(
            self.group_name,
            self.channel_name,
        )

        await self.accept()


    async def disconnect(
        self,
        close_code,
    ):

        if hasattr(
            self,
            "group_name",
        ):
            await self.channel_layer.group_discard(
                self.group_name,
                self.channel_name,
            )


    async def receive_json(
        self,
        content,
        **kwargs,
    ):

        message = str(
            content.get(
                "message",
                ""
            )
        ).strip()

        if not message:

            await self.send_json(
                {
                    "type": "error",
                    "error":
                        "メッセージを入力してください。",
                }
            )

            return

        if len(message) > 500:

            await self.send_json(
                {
                    "type": "error",
                    "error":
                        "メッセージは500文字以内で入力してください。",
                }
            )

            return

        result = await self.create_support_message(
            self.scope["user"].pk,
            self.target_user_id,
            message,
        )

        if "error" in result:

            await self.send_json(
                {
                    "type": "error",
                    "error":
                        result["error"],
                }
            )

            return

        await self.channel_layer.group_send(
            self.group_name,
            {
                "type":
                    "support.message",

                "message":
                    result,
            },
        )


    async def support_message(
        self,
        event,
    ):

        await self.send_json(
            {
                "type":
                    "support_message",

                "message":
                    event["message"],
            }
        )


    @database_sync_to_async
    def can_access_support_chat(
        self,
        user_id,
        target_user_id,
    ):

        User = get_user_model()

        try:
            user = User.objects.get(
                pk=user_id,
            )

            target_user = User.objects.get(
                pk=target_user_id,
            )

        except User.DoesNotExist:
            return False

        # 対象プレイヤー本人
        if user.pk == target_user.pk:

            player_ban = getattr(
                user,
                "player_ban",
                None,
            )

            return (
                player_ban is not None
                and player_ban.is_currently_banned()
            )

        # 管理者権限を持つユーザー
        return (
            AdminModeAuthorizedUser.objects
            .filter(
                user=user,
            )
            .exists()
        )


    @database_sync_to_async
    def create_support_message(
        self,
        sender_user_id,
        target_user_id,
        message,
    ):

        User = get_user_model()

        try:
            sender = User.objects.get(
                pk=sender_user_id,
            )

            target_user = User.objects.get(
                pk=target_user_id,
            )

        except User.DoesNotExist:

            return {
                "error":
                    "ユーザーが見つかりません。",
            }

        is_player = (
            sender.pk == target_user.pk
        )

        if is_player:

            player_ban = getattr(
                sender,
                "player_ban",
                None,
            )

            if (
                player_ban is None
                or not player_ban.is_currently_banned()
            ):

                return {
                    "error":
                        "現在このチャットは利用できません。",
                }

            sender_type = (
                AdminSupportMessage.SENDER_PLAYER
            )

        else:

            is_admin = (
                AdminModeAuthorizedUser.objects
                .filter(
                    user=sender,
                )
                .exists()
            )

            if not is_admin:

                return {
                    "error":
                        "管理者権限がありません。",
                }

            sender_type = (
                AdminSupportMessage.SENDER_ADMIN
            )

        conversation, _ = (
            AdminSupportConversation.objects
            .get_or_create(
                user=target_user,
            )
        )

        support_message = (
            AdminSupportMessage.objects.create(
                conversation=
                    conversation,

                sender=
                    sender,

                sender_type=
                    sender_type,

                message=
                    message,

                is_read_by_admin=(
                    sender_type
                    == AdminSupportMessage.SENDER_ADMIN
                ),

                is_read_by_player=(
                    sender_type
                    == AdminSupportMessage.SENDER_PLAYER
                ),
            )
        )

        if (
            sender_type
            == AdminSupportMessage.SENDER_ADMIN
        ):

            sender_name = "運営"

        else:

            character = getattr(
                sender,
                "character",
                None,
            )

            sender_name = (
                character.name
                if character
                else sender.user_id
            )

        return {
            "id":
                support_message.id,

            "sender_type":
                sender_type,

            "sender_name":
                sender_name,

            "message":
                support_message.message,

            "created_at":
                support_message
                .created_at
                .strftime(
                    "%Y/%m/%d/%H:%M:%S"
                ),
        }