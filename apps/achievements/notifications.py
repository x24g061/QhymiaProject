from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer
from django.db import transaction

from .models import CharacterAchievement
from .services import unlock_achievements


def achievement_group_name(user_id):
    return f"achievement_user_{user_id}"


def send_achievement_notification(user_id):

    channel_layer = get_channel_layer()

    if channel_layer is None:
        return

    async_to_sync(channel_layer.group_send)(
        achievement_group_name(user_id),
        {
            "type": "achievement.notification",
        },
    )


@transaction.atomic
def unlock_with_pending_notification(character):

    newly_unlocked = unlock_achievements(character)

    if not newly_unlocked:
        return newly_unlocked

    achievement_ids = [
        achievement.pk
        for achievement in newly_unlocked
    ]

    CharacterAchievement.objects.filter(
        character=character,
        achievement_id__in=achievement_ids,
    ).update(
        notification_pending=True,
    )

    user_id = character.user_id

    transaction.on_commit(
        lambda: send_achievement_notification(user_id),
        robust=True,
    )

    return newly_unlocked
