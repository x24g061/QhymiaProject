from django.db import transaction, IntegrityError
from django.utils import timezone

from .models import RaidBoss, RaidSession, RaidSessionPart


class RaidError(Exception):
    pass


# ========================================
# レイドボス召喚
# ========================================

@transaction.atomic
def summon_raid_boss(
    user,
    max_hp=None,
    *,
    is_test=False,
):

    boss = (
        RaidBoss.objects
        .select_for_update()
        .filter(
            code="acherodia",
            is_enabled=True,
        )
        .first()
    )

    if boss is None:
        raise RaidError(
            "召喚可能なレイドボスが存在しません。"
        )

    if RaidSession.objects.filter(
        status=RaidSession.Status.ACTIVE,
    ).exists():
        raise RaidError(
            "すでにレイドボスが召喚されています。"
        )

    if type(is_test) is not bool:
        raise RaidError(
            "召喚モードが不正です。"
        )

    if not is_test and max_hp is not None:
        raise RaidError(
            "正式召喚では最大HPを指定できません。"
        )

    hp = boss.max_hp if max_hp is None else max_hp

    if type(hp) is not int or not 1 <= hp <= 10**15:
        raise RaidError(
            "最大HPは1以上、1000兆以下で指定してください。"
        )

    try:
        with transaction.atomic():
            session = RaidSession.objects.create(
                boss=boss,
                max_hp=hp,
                current_hp=hp,
                status=RaidSession.Status.ACTIVE,
                summoned_by=user,
                is_test=is_test,
            )

            parts = list(boss.parts.all())

            if len(parts) != 5:
                raise RaidError(
                    "レイドボスの部位データが不足しています。"
                )

            RaidSessionPart.objects.bulk_create([
                RaidSessionPart(
                    session=session,
                    part=part,
                    max_hp=max(1, hp * part.hp_ratio // 100),
                    current_hp=max(1, hp * part.hp_ratio // 100),
                )
                for part in parts
            ])

    except IntegrityError as exc:
        raise RaidError(
            "レイドボスの召喚に失敗しました。"
        ) from exc

    return session


# ========================================
# レイドボス強制消滅
# ========================================

@transaction.atomic
def cancel_raid_boss(session_id):

    session = (
        RaidSession.objects
        .select_for_update()
        .filter(
            pk=session_id,
            status=RaidSession.Status.ACTIVE,
        )
        .first()
    )

    if session is None:
        raise RaidError(
            "対象のレイドボスは召喚されていません。"
        )

    session.status = RaidSession.Status.CANCELLED
    session.ended_at = timezone.now()

    session.save(
        update_fields=["status", "ended_at"],
    )

    return session


# ========================================
# レイドボスHP全回復
# ========================================

@transaction.atomic
def heal_raid_boss(session_id):

    session = (
        RaidSession.objects
        .select_for_update()
        .filter(
            pk=session_id,
            status=RaidSession.Status.ACTIVE,
        )
        .first()
    )

    if session is None:
        raise RaidError(
            "対象のレイドボスは召喚されていません。"
        )

    if not session.is_test:
        raise RaidError(
            "正式召喚中はHPを回復できません。"
            "HP全回復はテスト召喚専用です。"
        )

    session.current_hp = session.max_hp

    session.save(
        update_fields=["current_hp"],
    )

    return session


# ========================================
# 現在召喚中のレイドボス取得
# ========================================

def get_active_raid():

    return (
        RaidSession.objects
        .select_related("boss")
        .filter(
            status=RaidSession.Status.ACTIVE,
        )
        .first()
    )
