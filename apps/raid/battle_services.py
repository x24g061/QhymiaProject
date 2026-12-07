from datetime import timedelta
from uuid import UUID

from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.accounts.models import Character

from .models import (
    RaidSession,
    RaidSessionPart,
    RaidParticipant,
    RaidPartContribution,
    RaidBattleHistory,
)

from .services import RaidError
from .timeout_services import is_raid_time_expired
from .engine import RaidBattleEngine

from .buffs import (
    validate_raid_buffs,
    RaidBuffError,
)

from .part_effects import is_part_attackable


RAID_COOLDOWN_SECONDS = 40


def get_raid_cooldown_remaining(participant, *, debug_mode=False):

    if debug_mode:
        return 0

    if participant is None:
        return 0

    if participant.last_attempt_at is None:
        return 0

    import math

    elapsed = (
        timezone.now()
        - participant.last_attempt_at
    ).total_seconds()

    return max(
        0,
        math.ceil(
            RAID_COOLDOWN_SECONDS - elapsed
        ),
    )


@transaction.atomic
def challenge_raid_boss(
    character,
    session_id,
    buff_codes,
    target_code="body",
    request_id=None,
    *,
    debug_mode=False,
):

    if request_id is not None:

        try:
            request_id = UUID(str(request_id))

        except (ValueError, TypeError, AttributeError):
            raise RaidError(
                "戦闘リクエストIDが不正です。"
            )

    # ========================================
    # バフ選択の検証
    # ========================================

    try:
        buff_codes = validate_raid_buffs(
            buff_codes
        )

    except RaidBuffError as exc:
        raise RaidError(str(exc)) from exc

    # ========================================
    # キャラクターのロック
    # ========================================

    character = (
        Character.objects
        .select_for_update()
        .get(pk=character.pk)
    )

    # ========================================
    # 戦闘リクエストの重複確認
    # ========================================

    if request_id is not None:

        previous = (
            RaidBattleHistory.objects
            .select_related("participant")
            .filter(request_id=request_id)
            .first()
        )

        if previous is not None:

            if (
                previous.participant.character_id
                != character.pk
                or previous.participant.session_id
                != session_id
            ):
                raise RaidError(
                    "戦闘リクエストIDが不正です。"
                )

            if not previous.result_data:
                raise RaidError(
                    "保存された戦闘結果がありません。"
                )

            return previous.result_data

    # ========================================
    # 共有ボスHPのロック
    # ========================================

    session = (
        RaidSession.objects
        .select_for_update()
        .select_related("boss")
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

    if is_raid_time_expired(session):
        raise RaidError(
            "レイドの制限時間が終了しました。"
        )

    if session.current_hp <= 0:
        raise RaidError(
            "レイドボスは討伐済みです。"
        )

    if session.parts.count() != 5:
        raise RaidError(
            "部位データが不足しています。"
        )

    # ========================================
    # 攻撃対象の検証
    # ========================================

    target_part = None

    if target_code != "body":

        target_part = (
            RaidSessionPart.objects
            .select_for_update()
            .select_related("part")
            .filter(
                session=session,
                part__code=target_code,
            )
            .first()
        )

        if target_part is None:
            raise RaidError(
                "存在しない攻撃対象です。"
            )

        if not is_part_attackable(target_part):
            raise RaidError(
                "この部位には攻撃できません。"
            )

    # ========================================
    # 参加者情報
    # ========================================

    participant, _ = (
        RaidParticipant.objects.get_or_create(
            session=session,
            character=character,
        )
    )

    remaining = get_raid_cooldown_remaining(
        participant,
        debug_mode=debug_mode,
    )

    if remaining > 0:

        raise RaidError(
            f"あと{remaining}秒で挑戦できます。"
        )

    # ========================================
    # レイド戦闘
    # ========================================

    engine = RaidBattleEngine(
        character=character,
        session=session,
        buff_codes=buff_codes,
        target_part=target_part,
    )

    result = engine.run()

    now = timezone.now()

    if is_raid_time_expired(session, now=now):
        raise RaidError(
            "戦闘中にレイドの制限時間が終了しました。"
        )

    # ========================================
    # 実際のダメージ確定
    # ========================================

    boss_hp_before = session.current_hp

    damage = min(
        session.current_hp,
        max(0, int(result["damage"])),
    )

    part_broken = False

    part_hp_before = None
    part_hp_after = None

    # ========================================
    # 部位HPの減少
    # ========================================

    if target_part is not None:

        part_hp_before = target_part.current_hp

        damage = min(
            damage,
            target_part.current_hp,
        )

        target_part.current_hp -= damage

        part_hp_after = target_part.current_hp

        if target_part.current_hp == 0:

            target_part.broken_at = now

            part_broken = True

        target_part.save(
            update_fields=[
                "current_hp",
                "broken_at",
            ],
        )

        # 部位破壊貢献度

        contribution, _ = (
            RaidPartContribution.objects
            .get_or_create(
                participant=participant,
                session_part=target_part,
            )
        )

        contribution.total_damage += damage
        contribution.attack_count += 1

        contribution.save(
            update_fields=[
                "total_damage",
                "attack_count",
            ],
        )

    # ========================================
    # 本体HPの減少
    # ========================================

    session.current_hp -= damage

    defeated = session.current_hp == 0

    if defeated:

        session.status = (
            RaidSession.Status.DEFEATED
        )

        session.ended_at = now

    session.save(
        update_fields=[
            "current_hp",
            "status",
            "ended_at",
        ],
    )

    # ========================================
    # 戦闘結果の確定
    # ========================================

    if defeated:
        battle_result = "victory"

    elif part_broken:
        battle_result = "part_broken"

    elif result["player_hp"] <= 0:
        battle_result = "defeat"

    else:
        battle_result = "draw"

    # ========================================
    # 累計ダメージ・挑戦回数
    # ========================================

    participant.total_damage += damage
    participant.attempt_count += 1
    participant.last_attempt_at = now

    participant.save(
        update_fields=[
            "total_damage",
            "attempt_count",
            "last_attempt_at",
        ],
    )

    # ========================================
    # 戦闘履歴の保存
    # ========================================

    try:

        with transaction.atomic():

            history = RaidBattleHistory.objects.create(
                participant=participant,
                damage=damage,
                boss_hp_before=boss_hp_before,
                boss_hp_after=session.current_hp,
                result=battle_result,
                request_id=request_id,
            )

    except IntegrityError as exc:

        if (
            request_id is not None
            and RaidBattleHistory.objects.filter(
                request_id=request_id,
            ).exists()
        ):

            raise RaidError(
                "この戦闘リクエストはすでに使用されています。"
            ) from exc

        raise

    # ========================================
    # 討伐報酬の確定
    # ========================================

    rewards_finalized = False

    if defeated:

        from .reward_services import finalize_raid_rewards

        finalize_raid_rewards(session.pk)

        rewards_finalized = True

    # ========================================
    # 戦闘結果画面に渡す情報
    # ========================================

    result.update({

        "result": battle_result,

        "damage": damage,

        "session_id": session.pk,

        "history_id": history.pk,

        "boss_name": session.boss.name,

        "boss_max_hp": session.max_hp,

        "boss_hp_before": boss_hp_before,

        "boss_hp_after": session.current_hp,

        "boss_defeated": defeated,
        "rewards_finalized": rewards_finalized,

        "target_code": target_code,

        "part_broken": part_broken,

        "part_hp_before": part_hp_before,

        "part_hp_after": part_hp_after,

        "total_damage": participant.total_damage,

        "attempt_count": participant.attempt_count,

        "cooldown_seconds": 0 if debug_mode else RAID_COOLDOWN_SECONDS,

    })

    if part_broken:

        result["logs"].append(
            f"{target_part.part.name}を破壊した！"
        )

    if defeated:

        result["logs"].append(
            f"{session.boss.name}を討伐した！"
        )

    # 表示用の戦闘結果を保存する。
    # 現在の結果画面ではタイムラインを使用しないため、
    # 重複するデータは保存対象から除外する。

    history.result_data = {
        key: value
        for key, value in result.items()
        if key != "timeline"
    }

    history.save(
        update_fields=["result_data"],
    )

    return result
