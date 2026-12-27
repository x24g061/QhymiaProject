from django.contrib.auth import get_user_model
from django.db.models import Q
from django.utils import timezone

from .models import PlayerBan


def game_access_allowed(user_id):
    if not get_user_model().objects.filter(
        pk=user_id,
        is_active=True,
    ).exists():
        return False

    return not (
        PlayerBan.objects
        .filter(
            user_id=user_id,
            is_active=True,
        )
        .filter(
            Q(expires_at__isnull=True)
            | Q(expires_at__gt=timezone.now())
        )
        .exists()
    )


def support_access_allowed(user_id):
    from apps.anti_bot.models import BotEnforcementEvent

    if not get_user_model().objects.filter(
        pk=user_id,
        is_active=True,
    ).exists():
        return False

    active_ban = (
        PlayerBan.objects
        .filter(
            user_id=user_id,
            is_active=True,
        )
        .filter(
            Q(expires_at__isnull=True)
            | Q(expires_at__gt=timezone.now())
        )
        .exists()
    )

    if active_ban:
        return True

    # Allow appeals even after a recorded BOT penalty expires.
    return BotEnforcementEvent.objects.filter(
        user_id=user_id,
        level__gte=3,
    ).exists()
