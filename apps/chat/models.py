from django.conf import settings
from django.db import models

from apps.accounts.models import Character


class ChatMessage(models.Model):
    character = models.ForeignKey(
        Character,
        on_delete=models.CASCADE,
        related_name="chat_messages"
    )

    message = models.CharField(max_length=200)

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at"]

    def __str__(self):
        return f"{self.character.name}: {self.message[:20]}"

# ========================================
# 運営サポートチャット
# ========================================

class AdminSupportConversation(models.Model):

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="admin_support_conversation",
    )

    created_at = models.DateTimeField(
        auto_now_add=True,
    )

    updated_at = models.DateTimeField(
        auto_now=True,
    )

    class Meta:
        ordering = [
            "-updated_at",
        ]

    def __str__(self):
        return (
            f"運営チャット: "
            f"{self.user.user_id}"
        )


class AdminSupportMessage(models.Model):

    SENDER_PLAYER = "player"
    SENDER_ADMIN = "admin"

    SENDER_CHOICES = [
        (
            SENDER_PLAYER,
            "プレイヤー",
        ),
        (
            SENDER_ADMIN,
            "運営",
        ),
    ]

    conversation = models.ForeignKey(
        AdminSupportConversation,
        on_delete=models.CASCADE,
        related_name="messages",
    )

    sender = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="admin_support_messages",
    )

    sender_type = models.CharField(
        max_length=10,
        choices=SENDER_CHOICES,
    )

    message = models.CharField(
        max_length=500,
    )

    created_at = models.DateTimeField(
        auto_now_add=True,
    )

    is_read_by_admin = models.BooleanField(
        default=False,
    )

    is_read_by_player = models.BooleanField(
        default=False,
    )

    class Meta:
        ordering = [
            "created_at",
        ]

    def __str__(self):
        return (
            f"{self.get_sender_type_display()}: "
            f"{self.message[:30]}"
        )