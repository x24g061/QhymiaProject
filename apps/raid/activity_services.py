from datetime import timedelta

from django.contrib.auth import get_user_model
from django.db.models import Exists, OuterRef
from django.utils import timezone

from apps.accounts.models import PlayerBan

from .models import RaidActivitySnapshot


ACTIVITY_WINDOW_MINUTES = 60
SNAPSHOT_INTERVAL_MINUTES = 5
PEAK_WINDOW_HOURS = 6


def get_active_player_count(*, now=None):

    now = now or timezone.now()

    cutoff = now - timedelta(
        minutes=ACTIVITY_WINDOW_MINUTES,
    )

    active_bans = PlayerBan.objects.filter(
        user_id=OuterRef("pk"),
        is_active=True,
        expires_at__gt=now,
    )

    return (
        get_user_model().objects.filter(
            is_active=True,
            character__isnull=False,
            last_activity_at__gte=cutoff,
            last_activity_at__lte=now,
        )
        .annotate(
            currently_banned=Exists(active_bans),
        )
        .filter(currently_banned=False)
        .count()
    )


def record_activity_snapshot():

    now = timezone.now()

    recorded_at = now.replace(
        minute=(
            now.minute
            // SNAPSHOT_INTERVAL_MINUTES
            * SNAPSHOT_INTERVAL_MINUTES
        ),
        second=0,
        microsecond=0,
    )

    count = get_active_player_count(now=now)

    snapshot, created = (
        RaidActivitySnapshot.objects.get_or_create(
            recorded_at=recorded_at,
            defaults={
                "active_player_count": count,
            },
        )
    )

    return snapshot, created


def get_peak_activity_snapshot(*, now=None):

    now = now or timezone.now()

    cutoff = now - timedelta(
        hours=PEAK_WINDOW_HOURS,
    )

    return (
        RaidActivitySnapshot.objects.filter(
            recorded_at__gte=cutoff,
            recorded_at__lte=now,
        )
        .order_by(
            "-active_player_count",
            "-recorded_at",
        )
        .first()
    )


# ========================================
# 古い活動人数記録の削除
# ========================================

ACTIVITY_RETENTION_DAYS = 7


def prune_activity_snapshots(*, now=None):
    now = now or timezone.now()

    cutoff = now - timedelta(
        days=ACTIVITY_RETENTION_DAYS,
    )

    deleted, _ = (
        RaidActivitySnapshot.objects
        .filter(recorded_at__lt=cutoff)
        .delete()
    )

    return deleted
