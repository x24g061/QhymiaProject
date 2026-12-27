from channels.db import database_sync_to_async
from channels.generic.websocket import AsyncJsonWebsocketConsumer
from apps.accounts.websocket_access import BanProtectedConsumerMixin
from apps.accounts.access_policy import support_access_allowed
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
    DirectConversation,
    DirectMessage,
)


class ChatConsumer(
    BanProtectedConsumerMixin,
    AsyncJsonWebsocketConsumer,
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

    async def dispatch(self, message):
        event_type = message.get("type")

        if event_type == "websocket.disconnect":
            return await super().dispatch(message)

        if getattr(self, "_support_access_closed", False):
            return

        if event_type != "websocket.connect":
            user = self.scope.get("user")

            allowed = (
                user is not None
                and user.is_authenticated
                and hasattr(self, "target_user_id")
                and await self.can_access_support_chat(
                    user.pk,
                    self.target_user_id,
                )
            )

            if not allowed:
                self._support_access_closed = True
                await self.close(code=4403)
                return

        return await super().dispatch(message)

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

        if not user.is_active:
            return False

        # 対象プレイヤー本人
        if user.pk == target_user.pk:
            return support_access_allowed(user.pk)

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

        if not sender.is_active:
            return {"error": "ユーザーが利用できません。"}

        if is_player:

            if not support_access_allowed(sender.pk):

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

        # ============================================================
# プレイヤー個人チャット
# ============================================================

class DirectChatConsumer(
    BanProtectedConsumerMixin,
    AsyncJsonWebsocketConsumer,
):

    # ========================================
    # WebSocket接続
    # ========================================

    async def connect(self):

        user = self.scope["user"]

        if not user.is_authenticated:
            await self.close(
                code=4401,
            )
            return


        self.target_user_id = int(
            self.scope[
                "url_route"
            ][
                "kwargs"
            ][
                "user_id"
            ]
        )


        # 自分自身とのチャットは禁止
        if (
            user.pk
            == self.target_user_id
        ):
            await self.close(
                code=4403,
            )
            return


        allowed = (
            await self.can_access_direct_chat(
                user.pk,
                self.target_user_id,
            )
        )


        if not allowed:
            await self.close(
                code=4403,
            )
            return


        # どちらから接続しても
        # 同じグループ名になるようにする
        first_id, second_id = sorted(
            [
                user.pk,
                self.target_user_id,
            ]
        )


        self.group_name = (
            f"direct_chat_"
            f"{first_id}_"
            f"{second_id}"
        )


        await self.channel_layer.group_add(
            self.group_name,
            self.channel_name,
        )


        await self.accept()


    # ========================================
    # WebSocket切断
    # ========================================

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


    # ========================================
    # メッセージ受信
    # ========================================

    async def receive_json(
        self,
        content,
        **kwargs,
    ):

        message = str(
            content.get(
                "message",
                "",
            )
        ).strip()


        if not message:

            await self.send_json(
                {
                    "type":
                        "error",

                    "error":
                        "メッセージを入力してください。",
                }
            )

            return


        if len(message) > 500:

            await self.send_json(
                {
                    "type":
                        "error",

                    "error":
                        "メッセージは500文字以内で入力してください。",
                }
            )

            return


        result = (
            await self.create_direct_message(
                self.scope["user"].pk,
                self.target_user_id,
                message,
            )
        )


        if "error" in result:

            await self.send_json(
                {
                    "type":
                        "error",

                    "error":
                        result["error"],
                }
            )

            return


        await self.channel_layer.group_send(
            self.group_name,
            {
                "type":
                    "direct.message",

                "message":
                    result,
            },
        )


    # ========================================
    # グループからメッセージ受信
    # ========================================

    async def direct_message(
        self,
        event,
    ):

        message_data = (
            event["message"]
        )


        # この接続中ユーザーが受信者なら
        # その場で既読にする
        if (
            message_data[
                "recipient_id"
            ]
            == self.scope["user"].pk
        ):

            await self.mark_message_read(
                message_data["id"]
            )


        await self.send_json(
            {
                "type":
                    "direct_message",

                "message":
                    message_data,
            }
        )


    # ========================================
    # 個人チャット利用可否
    # ========================================

    @database_sync_to_async
    def can_access_direct_chat(
        self,
        user_id,
        target_user_id,
    ):

        User = get_user_model()


        if user_id == target_user_id:
            return False


        return (
            User.objects
            .filter(
                pk=target_user_id,
                is_active=True,
            )
            .exists()
        )


    # ========================================
    # DBへメッセージ保存
    # ========================================

    @database_sync_to_async
    def create_direct_message(
        self,
        sender_user_id,
        target_user_id,
        message,
    ):

        User = get_user_model()


        try:

            sender = (
                User.objects.get(
                    pk=sender_user_id,
                )
            )

            recipient = (
                User.objects.get(
                    pk=target_user_id,
                    is_active=True,
                )
            )

        except User.DoesNotExist:

            return {
                "error":
                    "ユーザーが見つかりません。",
            }


        if sender.pk == recipient.pk:

            return {
                "error":
                    "自分自身には送信できません。",
            }


        first_user, second_user = sorted(
            [
                sender,
                recipient,
            ],
            key=lambda user: user.pk,
        )


        conversation, _ = (
            DirectConversation.objects
            .get_or_create(
                user1=first_user,
                user2=second_user,
            )
        )


        direct_message = (
            DirectMessage.objects.create(
                conversation=
                    conversation,

                sender=
                    sender,

                recipient=
                    recipient,

                message=
                    message,

                is_read=False,
            )
        )


        # 最近話した順を更新するため
        # Conversationのupdated_atも更新
        conversation.save(
            update_fields=[
                "updated_at",
            ]
        )


        sender_character = getattr(
            sender,
            "character",
            None,
        )


        return {
            "id":
                direct_message.id,

            "sender_id":
                sender.pk,

            "recipient_id":
                recipient.pk,

            "sender_name": (
                sender_character.name
                if sender_character
                else sender.user_id
            ),

            "message":
                direct_message.message,

            "created_at": (
                direct_message
                .created_at
                .strftime(
                    "%Y/%m/%d/%H:%M:%S"
                )
            ),
        }


    # ========================================
    # 既読処理
    # ========================================

    @database_sync_to_async
    def mark_message_read(
        self,
        message_id,
    ):

        DirectMessage.objects.filter(
            pk=message_id,
            recipient_id=
                self.scope["user"].pk,
            is_read=False,
        ).update(
            is_read=True,
        )