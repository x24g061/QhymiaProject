from datetime import timedelta

from django.utils import timezone

from .models import RaidSession


EXCHANGE_PERIOD_HOURS = {
    "acherodia": 72,
}


def get_exchange_deadline(session):
    """正式レイドの交換期限を返す。"""

    hours = EXCHANGE_PERIOD_HOURS.get(
        session.boss.code
    )

    if (
        hours is None
        or session.is_test
        or session.status != RaidSession.Status.DEFEATED
        or session.current_hp != 0
        or session.ended_at is None
    ):
        return None

    return session.ended_at + timedelta(hours=hours)


def is_exchange_period_open(session, now=None):
    """交換所の営業期間内か判定する。"""

    now = timezone.now() if now is None else now
    deadline = get_exchange_deadline(session)

    if deadline is None:
        return False

    return session.ended_at <= now < deadline


def get_open_exchange_sessions(boss_code="acherodia", now=None):
    """現在交換可能な正式討伐セッション。"""

    now = timezone.now() if now is None else now
    hours = EXCHANGE_PERIOD_HOURS.get(boss_code)

    if hours is None:
        return RaidSession.objects.none()

    return RaidSession.objects.filter(
        boss__code=boss_code,
        status=RaidSession.Status.DEFEATED,
        is_test=False,
        current_hp=0,
        ended_at__lte=now,
        ended_at__gt=now - timedelta(hours=hours),
    )
