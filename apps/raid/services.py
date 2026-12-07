from django.db import transaction, IntegrityError
from django.utils import timezone

from .models import RaidBoss, RaidSession, RaidSessionPart
from .hp_services import calculate_raid_hp
from .timeout_services import (
    expire_raid_sessions,
    get_raid_deadline,
    is_raid_time_expired,
)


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

    expire_raid_sessions()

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

    if is_test:
        hp = boss.max_hp if max_hp is None else max_hp

        hp_result = {
            "hp": hp,
            "player_count": None,
            "peak_at": None,
            "source": "test",
        }
    else:
        try:
            hp_result = calculate_raid_hp(boss)
        except ValueError as exc:
            raise RaidError(str(exc)) from exc

        hp = hp_result["hp"]

    used_auto_hp = hp_result["source"] == "automatic"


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
                hp_calculation_source=hp_result["source"],
                peak_active_player_count=hp_result["player_count"],
                peak_activity_at=hp_result["peak_at"],
                applied_hp_per_player=(
                    boss.hp_per_active_player
                    if used_auto_hp else None
                ),
                applied_hp_min=(
                    boss.auto_hp_min
                    if used_auto_hp else None
                ),
                applied_hp_max=(
                    boss.auto_hp_max
                    if used_auto_hp else None
                ),
                max_mp=boss.max_mp,
                strength=boss.strength,
                intelligence=boss.intelligence,
                dexterity=boss.dexterity,
                agility=boss.agility,
                vitality=boss.vitality,
                luck=boss.luck,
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

    now = timezone.now()

    if is_raid_time_expired(session, now=now):
        session.status = RaidSession.Status.EXPIRED
        session.ended_at = get_raid_deadline(session)
    else:
        session.status = RaidSession.Status.CANCELLED
        session.ended_at = now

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
# テストレイドボス能力値変更
# ========================================

RAID_EDITABLE_STATS = (
    "max_hp",
    "max_mp",
    "strength",
    "intelligence",
    "dexterity",
    "agility",
    "vitality",
    "luck",
)

RAID_STAT_MAX = 10**15


@transaction.atomic
def update_raid_master_stats(stats):

    if not isinstance(stats, dict):
        raise RaidError("能力値の指定が不正です。")

    if set(stats) != set(RAID_EDITABLE_STATS):
        raise RaidError(
            "すべての能力値を指定してください。"
        )

    for field in RAID_EDITABLE_STATS:

        value = stats[field]
        minimum = 1 if field == "max_hp" else 0

        if (
            type(value) is not int
            or not minimum <= value <= RAID_STAT_MAX
        ):
            raise RaidError(
                f"{field}は{minimum}以上、"
                "1000兆以下の整数で指定してください。"
            )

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
            "対象のレイドボスが存在しません。"
        )

    for field, value in stats.items():
        setattr(boss, field, value)

    boss.save(
        update_fields=list(RAID_EDITABLE_STATS)
    )

    return boss


def scale_remaining_hp(current_hp, old_max_hp, new_max_hp):

    if current_hp == 0:
        return 0

    return min(
        new_max_hp,
        max(1, current_hp * new_max_hp // old_max_hp),
    )


@transaction.atomic
def update_raid_boss_stats(session_id, stats):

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
            "能力値変更はテスト召喚専用です。"
        )

    if session.current_hp <= 0:
        raise RaidError(
            "討伐済みのボスは変更できません。"
        )

    if not isinstance(stats, dict):
        raise RaidError("能力値の指定が不正です。")

    if set(stats) != set(RAID_EDITABLE_STATS):
        raise RaidError(
            "すべての能力値を指定してください。"
        )

    for field in RAID_EDITABLE_STATS:

        value = stats[field]
        minimum = 1 if field == "max_hp" else 0

        if (
            type(value) is not int
            or not minimum <= value <= RAID_STAT_MAX
        ):
            raise RaidError(
                f"{field}は{minimum}以上、"
                "1000兆以下の整数で指定してください。"
            )

    old_max_hp = session.max_hp
    new_max_hp = stats["max_hp"]

    if old_max_hp != new_max_hp:

        parts = list(
            session.parts
            .select_for_update()
            .select_related("part")
            .all()
        )

        if len(parts) != 5:
            raise RaidError(
                "部位データが不足しています。"
            )

        session.current_hp = scale_remaining_hp(
            session.current_hp,
            old_max_hp,
            new_max_hp,
        )

        for part in parts:

            new_part_max_hp = max(
                1,
                new_max_hp * part.part.hp_ratio // 100,
            )

            part.current_hp = scale_remaining_hp(
                part.current_hp,
                part.max_hp,
                new_part_max_hp,
            )

            part.max_hp = new_part_max_hp

            part.save(
                update_fields=[
                    "max_hp",
                    "current_hp",
                ],
            )

    for field, value in stats.items():
        setattr(session, field, value)

    session.save(
        update_fields=[
            *RAID_EDITABLE_STATS,
            "current_hp",
        ],
    )

    return session


# ========================================
# 現在召喚中のレイドボス取得
# ========================================

def get_active_raid():

    expire_raid_sessions()

    return (
        RaidSession.objects
        .select_related("boss")
        .filter(
            status=RaidSession.Status.ACTIVE,
        )
        .first()
    )


@transaction.atomic
def update_raid_auto_hp_settings(
    *,
    enabled,
    per_player,
    minimum,
    maximum,
):
    if type(enabled) is not bool:
        raise RaidError("自動HP設定が不正です。")

    for value in (per_player, minimum, maximum):
        if type(value) is not int or not 1 <= value <= RAID_STAT_MAX:
            raise RaidError(
                "HP設定は1以上、1000兆以下の整数で指定してください。"
            )

    if minimum > maximum:
        raise RaidError(
            "最低HPは最大HP以下にしてください。"
        )

    boss = (
        RaidBoss.objects.select_for_update()
        .filter(code="acherodia", is_enabled=True)
        .first()
    )

    if boss is None:
        raise RaidError("対象のレイドボスが存在しません。")

    boss.auto_hp_enabled = enabled
    boss.hp_per_active_player = per_player
    boss.auto_hp_min = minimum
    boss.auto_hp_max = maximum

    boss.save(update_fields=[
        "auto_hp_enabled",
        "hp_per_active_player",
        "auto_hp_min",
        "auto_hp_max",
    ])

    return boss
