from datetime import timedelta

from django.contrib.auth import get_user_model
from django.db import transaction
from django.utils import timezone

from apps.accounts.models import (
    AdminModeAuthorizedUser,
    PlayerBan,
)

from .models import BotEnforcementEvent


LEVEL_NAMES = {
    0: "通常",
    1: "監視対象",
    2: "要調査",
    3: "警告",
    4: "24時間停止",
    5: "7日間停止",
    6: "30日間停止",
    7: "永久BAN",
}

SUSPENSION_DURATIONS = {
    4: timedelta(hours=24),
    5: timedelta(days=7),
    6: timedelta(days=30),
    7: None,
}


class EnforcementError(ValueError):
    pass


def latest_event(user_id):
    return (
        BotEnforcementEvent.objects
        .filter(user_id=user_id)
        .order_by("-pk")
        .first()
    )


def effective_level(event, ban):
    if event is None:
        return 0

    if event.level < 4:
        return event.level

    if (
        ban is not None
        and ban.source == "anti_bot"
        and ban.is_currently_banned()
        and ban.banned_at == event.ban_started_at
    ):
        return event.level

    return 0


def get_enforcement_state(user_id):
    event = latest_event(user_id)

    ban = PlayerBan.objects.filter(
        user_id=user_id,
    ).first()

    level = effective_level(event, ban)

    return {
        "event_id": event.pk if event else 0,
        "level": level,
        "label": LEVEL_NAMES[level],
        "historical_level": event.level if event else 0,
    }


@transaction.atomic
def change_level(
    *,
    actor,
    target,
    level,
    reason,
    evidence="",
    expected_event_id,
    expected_level,
    confirmed=False,
):
    User = get_user_model()

    if not User.objects.filter(
        pk=actor.pk,
        is_active=True,
    ).exists():
        raise EnforcementError("Invalid administrator")

    if not AdminModeAuthorizedUser.objects.filter(
        user_id=actor.pk,
    ).exists():
        raise EnforcementError("Administrator authorization required")

    if actor.pk == target.pk:
        raise EnforcementError("Self-enforcement is forbidden")

    if type(level) is not int or level not in LEVEL_NAMES:
        raise EnforcementError("Invalid punishment level")

    if not isinstance(reason, str):
        raise EnforcementError("Invalid reason")

    reason = reason.strip()

    if not 1 <= len(reason) <= 2000:
        raise EnforcementError("Reason is required")

    if not isinstance(evidence, str):
        raise EnforcementError("Invalid evidence")

    evidence = evidence.strip()

    if len(evidence) > 4000:
        raise EnforcementError("Evidence is too long")

    if level >= 3:
        if confirmed is not True:
            raise EnforcementError("Explicit confirmation required")

        if not evidence:
            raise EnforcementError("Verified evidence required")

    target = User.objects.select_for_update().get(
        pk=target.pk
    )

    if AdminModeAuthorizedUser.objects.filter(
        user_id=target.pk,
    ).exists():
        raise EnforcementError(
            "Authorized administrator accounts are protected"
        )

    previous = latest_event(target.pk)

    ban = PlayerBan.objects.select_for_update().filter(
        user_id=target.pk,
    ).first()

    current = effective_level(previous, ban)

    event_id = previous.pk if previous else 0

    if (
        type(expected_event_id) is not int
        or type(expected_level) is not int
        or expected_event_id != event_id
        or expected_level != current
    ):
        raise EnforcementError("Stale enforcement state")

    if current == level:
        raise EnforcementError("Level is already selected")

    active = ban is not None and ban.is_currently_banned()

    if (
        active
        and ban.source == "anti_bot"
        and current < 4
    ):
        raise EnforcementError(
            "Inconsistent existing BOT suspension"
        )

    if active and ban.source == "manual" and level >= 4:
        raise EnforcementError(
            "Cannot replace an active manual BAN"
        )

    if active and ban.source == "anti_bot" and level < 4:
        if confirmed is not True:
            raise EnforcementError(
                "Explicit suspension release confirmation required"
            )

    now = timezone.now()
    expires_at = None
    ban_started_at = None

    if level >= 4:
        duration = SUSPENSION_DURATIONS[level]

        expires_at = (
            now + duration
            if duration is not None
            else None
        )

        PlayerBan.objects.update_or_create(
            user=target,
            defaults={
                "source": "anti_bot",
                "reason": reason,
                "banned_at": now,
                "expires_at": expires_at,
                "is_active": True,
                "banned_by": actor,
                "lifted_at": None,
            },
        )

        ban_started_at = now

    elif active and ban.source == "anti_bot":
        ban.is_active = False
        ban.lifted_at = now

        ban.save(
            update_fields=["is_active", "lifted_at"]
        )

    return BotEnforcementEvent.objects.create(
        user=target,
        actor=actor,
        actor_name=actor.user_id,
        previous_level=current,
        level=level,
        reason=reason,
        evidence=evidence,
        ban_started_at=ban_started_at,
        expires_at=expires_at,
    )
