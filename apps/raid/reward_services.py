from django.db import transaction

from .models import (
    RaidSession,
    RaidReward,
    RaidBattleHistory,
    RaidPartContribution,
)

from .services import RaidError

from .rewards import (
    calculate_shard_count,
    calculate_title_codes,
)


RANKING_TREASURE_REWARDS = {
    1: 3,
    2: 2,
    3: 1,
}


@transaction.atomic
def finalize_raid_rewards(session_id):
    """討伐済みレイドの報酬を確定する。"""

    # ========================================
    # レイドセッションのロック
    # ========================================

    session = (
        RaidSession.objects
        .select_for_update()
        .get(pk=session_id)
    )

    if (
        session.status != RaidSession.Status.DEFEATED
        or session.current_hp != 0
    ):
        raise RaidError(
            "討伐済みのレイドのみ報酬を確定できます。"
        )

    # ========================================
    # 確定済みの場合は再生成しない
    # ========================================

    existing_rewards = RaidReward.objects.filter(
        participant__session=session,
    )

    if existing_rewards.exists():
        return list(existing_rewards)

    # ========================================
    # ラストアタックの判定
    # ========================================

    last_attack = (
        RaidBattleHistory.objects
        .filter(
            participant__session=session,
            boss_hp_before__gt=0,
            boss_hp_after=0,
            damage__gt=0,
            result="victory",
        )
        .order_by("-created_at", "-pk")
        .first()
    )

    if last_attack is None:
        raise RaidError(
            "討伐時の戦闘履歴が見つかりません。"
        )

    last_participant_id = (
        last_attack.participant_id
    )

    # ========================================
    # 部位破壊状況
    # ========================================

    broken_part_ids = set(
        session.parts.filter(
            current_hp=0,
        ).values_list(
            "pk",
            flat=True,
        )
    )

    all_parts_broken = (
        len(broken_part_ids) == 5
        and session.parts.count() == 5
    )

    contributions = (
        RaidPartContribution.objects
        .filter(
            participant__session=session,
            session_part__session=session,
            session_part_id__in=broken_part_ids,
            total_damage__gt=0,
        )
        .values_list(
            "participant_id",
            "session_part_id",
        )
    )

    contribution_map = {}

    for participant_id, part_id in contributions:

        contribution_map.setdefault(
            participant_id,
            set(),
        ).add(part_id)

    # ========================================
    # ダメージランキング
    # ========================================

    participants = session.participants.filter(
        total_damage__gt=0,
    ).order_by(
        "-total_damage",
        "joined_at",
        "pk",
    )

    rewards = []

    # ========================================
    # 参加者別の報酬計算
    # ========================================

    for ranking, participant in enumerate(
        participants,
        start=1,
    ):

        damage = participant.total_damage

        contributed_parts = contribution_map.get(
            participant.pk,
            set(),
        )

        broken_part_count = len(
            contributed_parts
        )

        is_last_attack = (
            participant.pk == last_participant_id
        )

        is_full_part_contributor = (
            all_parts_broken
            and contributed_parts == broken_part_ids
        )

        shard_count = calculate_shard_count(
            damage
        )

        fragment_count = broken_part_count

        treasure_count = (
            RANKING_TREASURE_REWARDS.get(
                ranking,
                0,
            )
        )

        core_count = (
            1 if is_last_attack else 0
        )

        title_codes = calculate_title_codes(
            total_damage=damage,
            ranking=ranking,
            is_last_attack=is_last_attack,
            is_beta=session.is_beta,
            is_full_part_contributor=(
                is_full_part_contributor
            ),
        )

        # テスト召喚ではランキング記録のみ保存する。
        # アイテム・限定称号は付与しない。

        if session.is_test:

            shard_count = 0
            fragment_count = 0
            treasure_count = 0
            core_count = 0
            title_codes = []

        rewards.append(
            RaidReward(
                participant=participant,
                ranking=ranking,
                damage_at_defeat=damage,
                shard_count=shard_count,
                fragment_count=fragment_count,
                treasure_count=treasure_count,
                core_count=core_count,
                broken_part_count=broken_part_count,
                is_last_attack=is_last_attack,
                is_full_part_contributor=(
                    is_full_part_contributor
                ),
                title_codes=title_codes,
            )
        )

    return RaidReward.objects.bulk_create(
        rewards
    )


# ========================================
# レイド報酬アイテム
# ========================================

RAID_REWARD_ITEMS = {
    "shard_count": "アケロディアの欠片",
    "fragment_count": "アケロディアの破片",
    "treasure_count": "深淵の宝箱",
    "core_count": "アケロディアの心核",
}


# ========================================
# レイド報酬受取
# ========================================

@transaction.atomic
def claim_raid_reward(character, reward_id):
    """確定済みのレイド報酬を受け取る。"""

    from django.utils import timezone
    from django.db.models import F

    from apps.accounts.models import Character

    from apps.inventory.models import (
        Item,
        InventoryItem,
    )

    from apps.achievements.models import (
        Achievement,
        CharacterAchievement,
    )

    # ========================================
    # キャラクターのロック
    # ========================================

    character = (
        Character.objects
        .select_for_update()
        .get(pk=character.pk)
    )

    # ========================================
    # 報酬データの取得・ロック
    # ========================================

    reward = (
        RaidReward.objects
        .select_for_update(of=("self",))
        .select_related(
            "participant",
            "participant__session",
        )
        .filter(
            pk=reward_id,
            participant__character=character,
        )
        .first()
    )

    if reward is None:
        raise RaidError(
            "受け取れる報酬が見つかりません。"
        )

    # ========================================
    # 討伐状態の検証
    # ========================================

    session = reward.participant.session

    if session.is_test:

        raise RaidError(
            "テスト召喚では報酬を獲得できません。"
        )

    if (
        session.status != RaidSession.Status.DEFEATED
        or session.current_hp != 0
    ):
        raise RaidError(
            "討伐が完了していません。"
        )

    # ========================================
    # 二重受取の防止
    # ========================================

    if reward.claimed_at is not None:

        raise RaidError(
            "この報酬はすでに受取済みです。"
        )

    from .exchange_period import is_exchange_period_open
    from .material_services import (
        RAID_MATERIAL_NAMES,
        register_material_lot,
    )

    period_open = is_exchange_period_open(session)

    granted_items = []
    granted_titles = []

    # ========================================
    # 報酬アイテムの付与
    # ========================================

    for field_name, item_name in (
        RAID_REWARD_ITEMS.items()
    ):

        quantity = getattr(
            reward,
            field_name,
        )

        if quantity <= 0:
            continue

        item = Item.objects.filter(
            name=item_name,
        ).first()

        if item is None:

            raise RaidError(
                f"報酬アイテム「{item_name}」が登録されていません。"
            )

        if item_name in RAID_MATERIAL_NAMES:
            if not period_open:
                continue

            register_material_lot(
                character=character,
                session=session,
                item=item,
                quantity=quantity,
            )

        from .exchange import TREASURE
        from .treasure_lot_services import register_treasure_lot

        if item_name == TREASURE:
            register_treasure_lot(
                character=character,
                session=session,
                quantity=quantity,
            )

        inventory, created = (
            InventoryItem.objects.get_or_create(
                character=character,
                item=item,
                defaults={
                    "quantity": quantity,
                },
            )
        )

        if not created:

            InventoryItem.objects.filter(
                pk=inventory.pk,
            ).update(
                quantity=F("quantity") + quantity,
                updated_at=timezone.now(),
            )

        granted_items.append({
            "name": item_name,
            "quantity": quantity,
        })

    # ========================================
    # 限定称号の付与
    # ========================================

    for code in reward.title_codes:

        achievement = (
            Achievement.objects.filter(
                code=code,
                is_limited=True,
                is_active=True,
                condition_type="raid_event",
            ).first()
        )

        if achievement is None:

            raise RaidError(
                f"限定称号「{code}」が登録されていません。"
            )

        record, created = (
            CharacterAchievement.objects.get_or_create(
                character=character,
                achievement=achievement,
                defaults={
                    "notification_pending": True,
                },
            )
        )

        if created:

            granted_titles.append({
                "code": achievement.code,
                "name": achievement.title_name,
                "rank": achievement.rank,
            })

    # ========================================
    # 受取完了の記録
    # ========================================

    reward.claimed_at = timezone.now()

    reward.save(
        update_fields=["claimed_at"],
    )

    return {
        "reward_id": reward.pk,
        "items": granted_items,
        "titles": granted_titles,
        "claimed_at": reward.claimed_at,
    }
