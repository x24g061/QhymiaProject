import random

from django.db import transaction

from apps.accounts.beginner_buff import (
    is_beginner_buff_active,
    BEGINNER_DROP_MULTIPLIER,
)

from apps.inventory.enhancement import calculate_equipment_battle_power
from apps.inventory.models import (
    Equipment,
    InventoryItem,
    Item,
    OwnedEquipment,
)

from .models import FloorDropItem


# ============================================================
# 探索ドロップ率
# ============================================================

# 通常探索では2.5%
EXPLORATION_DROP_RATE = 0.025


def grant_exploration_drop(
    character,
    floor,
    guaranteed=False,
    debug_drop_rate=None,
):
    """
    探索勝利時のドロップ抽選。

    通常:
        2.5%でドロップ

    ビギナーバフ:
        通常抽選に加えて装備品の追加抽選あり

    DEBUG MODE:
        debug_drop_rate に指定された
        0～100%の確率でドロップする。
        通常率・ビギナーバフより優先する。

    guaranteed=True:
        抽選を省略して必ずドロップ。

    当選後:
        FloorDropItemのdrop_weightを使って
        その階層の候補から1つ選ぶ。
    """

    # ========================================================
    # この階層の候補取得
    # ========================================================

    candidates = list(
        FloorDropItem.objects
        .filter(
            floor=floor,
        )
        .select_related(
            "item",
        )
    )

    # 候補がなければ何も落ちない
    if not candidates:
        return None


    # ========================================================
    # ドロップ判定
    # ========================================================

    equipment_bonus_only = False

    if not guaranteed:

        roll = random.random()

        # ====================================================
        # DEBUG MODE
        # ====================================================

        if debug_drop_rate is not None:

            debug_drop_rate = max(
                0,
                min(
                    100,
                    int(debug_drop_rate),
                ),
            )

            effective_drop_rate = (
                debug_drop_rate / 100
            )

            if roll >= effective_drop_rate:
                return None

        # ====================================================
        # 通常モード
        # ====================================================

        else:

            if roll >= EXPLORATION_DROP_RATE:

                if not is_beginner_buff_active(
                    character.user
                ):
                    return None

                boosted_rate = min(
                    1.0,
                    (
                        EXPLORATION_DROP_RATE
                        * BEGINNER_DROP_MULTIPLIER
                    ),
                )

                if roll >= boosted_rate:
                    return None

                equipment_bonus_only = True


    # ========================================================
    # 階層内の候補から重み付き抽選
    # ========================================================

    selected_drop = random.choices(
        candidates,
        weights=[
            max(
                1,
                drop.drop_weight,
            )
            for drop in candidates
        ],
        k=1,
    )[0]

    item = selected_drop.item


    # ========================================================
    # ビギナーバフの追加抽選では装備品のみ対象
    # ========================================================

    if (
        equipment_bonus_only
        and item.category != Item.Category.EQUIPMENT
    ):
        return None


    # ========================================================
    # 装備品
    # ========================================================

    if item.category == Item.Category.EQUIPMENT:

        try:
            equipment = item.equipment_data

        except Equipment.DoesNotExist:
            return None

        with transaction.atomic():

            owned_equipment = (
                OwnedEquipment.objects.create(
                    character=character,
                    equipment=equipment,
                    enhancement_level=0,
                    battle_power=calculate_equipment_battle_power(equipment.rank, 0),
                    is_equipped=False,
                )
            )

        return {
            "kind": "equipment",
            "name": item.name,
            "rank": equipment.rank,
            "slot": (
                equipment.get_slot_display()
            ),
            "battle_power": (
                owned_equipment.battle_power
            ),
        }


    # ========================================================
    # 通常アイテム
    # ========================================================

    with transaction.atomic():

        inventory_item, created = (
            InventoryItem.objects.get_or_create(
                character=character,
                item=item,
                defaults={
                    "quantity": 1,
                },
            )
        )

        if not created:

            inventory_item.quantity += 1

            inventory_item.save(
                update_fields=[
                    "quantity",
                    "updated_at",
                ]
            )

    return {
        "kind": "item",
        "name": item.name,
        "quantity": 1,
    }

# ============================================================
# 闘技場ドロップ
# ============================================================

ARENA_BASE_DROP_RATE = 0.025
ARENA_STREAK_BONUS_RATE = 0.0075
ARENA_MAX_DROP_RATE = 0.10

ARENA_EQUIPMENT_SHARE = 0.19
ARENA_MAX_FLOOR = 100
ARENA_REWARD_EXPLORATION_FLOORS = 12

ARENA_SEED_NAMES = (
    "火の種",
    "水の種",
    "草の種",
    "岩の種",
    "光の種",
    "闇の種",
)


def get_arena_reward_floor(arena_floor):
    if (
        type(arena_floor) is not int
        or not 1 <= arena_floor <= ARENA_MAX_FLOOR
    ):
        raise ValueError("不正な闘技場階層です。")

    return (
        1
        + (arena_floor - 1)
        * ARENA_REWARD_EXPLORATION_FLOORS
        // ARENA_MAX_FLOOR
    )


def get_arena_drop_rate(win_streak):
    return min(
        ARENA_BASE_DROP_RATE
        + max(0, win_streak) * ARENA_STREAK_BONUS_RATE,
        ARENA_MAX_DROP_RATE,
    )


@transaction.atomic
def grant_arena_drop(
    character,
    win_streak,
    guaranteed=False,
    *,
    arena_floor,
):
    """
    B3報酬方式。

    ドロップ当選後:
        属性の種 81%
        装備品 19%

    装備は闘技場階層に対応する探索階層の
    ドロップ候補と抽選重みを使用する。
    """

    reward_floor = get_arena_reward_floor(arena_floor)
    drop_rate = get_arena_drop_rate(win_streak)

    if not guaranteed:
        if random.random() >= drop_rate:
            return None

    equipment_reward = (
        random.random() >= 1.0 - ARENA_EQUIPMENT_SHARE
    )

    if equipment_reward:

        candidates = list(
            FloorDropItem.objects.filter(
                floor=reward_floor,
                item__category=Item.Category.EQUIPMENT,
                item__equipment_data__isnull=False,
            )
            .select_related("item", "item__equipment_data")
            .order_by("item__name")
        )

        if not candidates:
            return None

        selected = random.choices(
            candidates,
            weights=[
                max(1, drop.drop_weight)
                for drop in candidates
            ],
            k=1,
        )[0]

        equipment = selected.item.equipment_data

        owned = OwnedEquipment.objects.create(
            character=character,
            equipment=equipment,
            enhancement_level=0,
            battle_power=calculate_equipment_battle_power(
                equipment.rank, 0
            ),
            is_equipped=False,
        )

        return {
            "kind": "equipment",
            "name": selected.item.name,
            "quantity": 1,
            "rank": equipment.rank,
            "slot": equipment.get_slot_display(),
            "battle_power": owned.battle_power,
            "drop_rate": drop_rate,
        }

    candidates = list(
        Item.objects.filter(
            name__in=ARENA_SEED_NAMES,
            category=Item.Category.CONSUMABLE,
        ).order_by("name")
    )

    if not candidates:
        return None

    item = random.choice(candidates)

    inventory_item, created = (
        InventoryItem.objects.get_or_create(
            character=character,
            item=item,
            defaults={"quantity": 1},
        )
    )

    if not created:
        inventory_item.quantity += 1
        inventory_item.save(update_fields=["quantity"])

    return {
        "kind": "item",
        "name": item.name,
        "quantity": 1,
        "drop_rate": drop_rate,
    }
