from datetime import timedelta
from math import ceil

from django.db import transaction
from django.utils import timezone

from .models import RaidSession


RAID_DURATION_HOURS = 24


def get_raid_deadline(session):
    """正式レイドの討伐期限を取得する。"""

    if session.is_test:
        return None

    return session.summoned_at + timedelta(
        hours=RAID_DURATION_HOURS
    )


def is_raid_time_expired(session, *, now=None):
    """討伐期限に到達したか判定する。"""

    now = timezone.now() if now is None else now

    deadline = get_raid_deadline(session)

    return (
        deadline is not None
        and now >= deadline
    )


def get_raid_remaining_seconds(session, *, now=None):
    """正式レイドの残り時間を秒数で取得する。"""

    now = timezone.now() if now is None else now

    deadline = get_raid_deadline(session)

    if deadline is None:
        return None

    if session.status != RaidSession.Status.ACTIVE:
        return 0

    return max(
        0,
        ceil((deadline - now).total_seconds()),
    )


@transaction.atomic
def expire_raid_sessions(*, now=None):
    """期限切れの正式レイドを討伐失敗にする。"""

    now = timezone.now() if now is None else now

    cutoff = now - timedelta(
        hours=RAID_DURATION_HOURS
    )

    sessions = (
        RaidSession.objects
        .select_for_update()
        .filter(
            status=RaidSession.Status.ACTIVE,
            is_test=False,
            summoned_at__lte=cutoff,
            current_hp__gt=0,
        )
        .order_by("pk")
    )

    expired_count = 0

    for session in sessions:

        session.status = RaidSession.Status.EXPIRED

        session.ended_at = get_raid_deadline(session)

        session.save(
            update_fields=[
                "status",
                "ended_at",
            ],
        )

        expired_count += 1

    return expired_count
