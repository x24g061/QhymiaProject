
from django.db import transaction
from apps.shop.models import MarketListing
from .models import InventoryItem, OwnedEquipment
import random


# ========================================
# 装備強化バランス
# ========================================
# 基礎戦闘力11を基準とした強化テーブル
# +0 ～ +11
ENHANCEMENT_POWER_TABLE = [
    11, 23, 43, 76, 132, 231,
    412, 757, 1413, 2647, 5240, 9588,
]

# ランク別の強化係数
# 10 = 100%
RANK_ENHANCEMENT_RATE = {
    "F": 10,
    "E": 9,
    "D": 8,
    "C": 7,
    "B": 6,
    "A": 5,
    "S": 4,
}



def calculate_equipment_battle_power(
    base_battle_power,
    rank,
    enhancement_level,
):
    """
    装備戦闘力を計算する。

    +0～+11：既存の強化テーブル
    +12以降：1段階ごとに1.20倍

    ランク別の強化係数も適用する。
    """

    if enhancement_level < 0:
        raise ValueError(
            "強化値は0以上にしてください。"
        )

    if rank not in RANK_ENHANCEMENT_RATE:
        raise ValueError(
            "未対応の装備ランクです。"
        )

    # +0～+11は既存テーブルを使用
    if enhancement_level < len(
        ENHANCEMENT_POWER_TABLE
    ):
        reference_power = (
            ENHANCEMENT_POWER_TABLE[enhancement_level]
        )

    else:
        # +11の基準戦闘力から開始
        reference_power = (
            ENHANCEMENT_POWER_TABLE[-1]
        )

        # +12以降は1段階につき1.20倍
        for _ in range(
            11,
            enhancement_level,
        ):
            reference_power = (
                reference_power * 6 // 5
            )

    rate = RANK_ENHANCEMENT_RATE[rank]

    # ランク別補正を適用
    return (
        base_battle_power
        * (110 + (reference_power - 11) * rate)
        // 110
    )

# ========================================
# 特殊能力の抽選
# ========================================

SPECIAL_EFFECT_CHANCE = 0.15
SPECIAL_EFFECT_INHERITANCE_CHANCE = 0.50

def determine_special_effect(
    equipments,
    new_level,
):
    """継承・全10種からの新規付与・無名を排他的に抽選する。"""

    existing_effects = sorted({
        equipment.special_effect
        for equipment in equipments
        if equipment.special_effect
    })

    if not existing_effects and new_level < 6:
        return ""

    roll = random.random()
    inheritance_chance = SPECIAL_EFFECT_INHERITANCE_CHANCE if existing_effects else 0
    if roll < inheritance_chance:
        return random.choice(existing_effects)
    if roll < inheritance_chance + SPECIAL_EFFECT_CHANCE:
        return random.choice(OwnedEquipment.SpecialEffect.values)
    return ""


def _lock_equipment_for_change(character, owned_equipment):
    # 合成・出品と同じ順番でロックし、取得済みの素材が消費されていないか再確認する。
    type(character).objects.select_for_update().get(pk=character.pk)
    equipment = (
        OwnedEquipment.objects.select_for_update(of=("self",))
        .select_related("equipment")
        .filter(pk=owned_equipment.pk, character=character)
        .first()
    )
    if equipment is None:
        raise ValueError("この装備は所持していません。")
    return equipment

# ========================================
# 装備する
# ========================================

@transaction.atomic
def equip_item(
    character,
    owned_equipment,
):
    """
    所持装備を装着する。

    同じ部位には1つしか装備できないため、
    すでに同部位の装備があれば先に外す。
    """

    owned_equipment = _lock_equipment_for_change(character, owned_equipment)
    if MarketListing.objects.filter(
        owned_equipment=owned_equipment,
        status=MarketListing.Status.LISTED,
    ).exists():
        raise ValueError("出品中の装備は装備できません。")

    slot = (
        owned_equipment
        .equipment
        .slot
    )

    # ========================================
    # 同じ部位の装備を解除
    # ========================================

    same_slot_equipments = (
        OwnedEquipment.objects
        .filter(
            character=character,
            is_equipped=True,
            equipment__slot=slot,
        )
        .exclude(
            id=owned_equipment.id,
        )
    )

    same_slot_equipments.update(
        is_equipped=False,
    )

    # ========================================
    # 指定装備を装着
    # ========================================

    owned_equipment.is_equipped = True

    owned_equipment.save(
        update_fields=[
            "is_equipped",
            "updated_at",
        ]
    )

    return owned_equipment


# ========================================
# 装備を外す
# ========================================

@transaction.atomic
def unequip_item(
    character,
    owned_equipment,
):
    """
    装備を外す。
    """

    owned_equipment = _lock_equipment_for_change(character, owned_equipment)

    owned_equipment.is_equipped = False

    owned_equipment.save(
        update_fields=[
            "is_equipped",
            "updated_at",
        ]
    )

    return owned_equipment



# ========================================
# 合成条件の確認
# ========================================

def validate_synthesis_equipments(equipments, *, count=1):
    """
    装備合成に使う3つの装備が
    合成条件を満たしているか確認する。
    """

    # ========================================
    # 3つちょうど選択されているか
    # ========================================

    if len(equipments) != count * 3:
        return False, "合成には1回につき装備が3つ必要です。"

    # ========================================
    # 同じ装備個体の重複を禁止
    # ========================================

    equipment_instance_ids = [
        equipment.id
        for equipment in equipments
    ]

    if len(set(equipment_instance_ids)) != count * 3:
        return False, "同じ所持装備は複数回選択できません。"

    # ========================================
    # 装備中の装備を除外
    # ========================================

    if any(
        equipment.is_equipped
        for equipment in equipments
    ):
        return False, "装備中の装備は合成できません。"

    # ========================================
    # 同じ種類の装備か確認
    # ========================================

    equipment_ids = {
        equipment.equipment_id
        for equipment in equipments
    }

    if len(equipment_ids) != 1:
        return False, "同じ装備を3つ選んでください。"

    # ========================================
    # 同じ強化値か確認
    # ========================================

    enhancement_levels = {
        equipment.enhancement_level
        for equipment in equipments
    }

    if len(enhancement_levels) != 1:
        return False, "同じ+値の装備を3つ選んでください。"

    # ========================================
    # フリーマーケット出品中チェック
    # ========================================

    is_listed = MarketListing.objects.filter(
        owned_equipment_id__in=equipment_instance_ids,
        status=MarketListing.Status.LISTED,
    ).exists()

    if is_listed:
        return (
            False,
            "フリーマーケットに出品中の装備は合成できません。",
        )

    # ========================================
    # すべての条件を満たした場合のみ許可
    # ========================================

    return True, ""


def lock_synthesis_materials(character, requested_ids, *, count=1):
    """キャラクター行のロック取得後に素材を再検証し、指定順で返す。"""
    if len(requested_ids) != count * 3:
        raise ValueError("合成には1回につき装備が3つ必要です。")
    if len(set(requested_ids)) != len(requested_ids):
        raise ValueError("同じ所持装備は複数回選択できません。")

    by_id = {
        material.pk: material
        for material in OwnedEquipment.objects.select_for_update(of=("self",))
        .select_related("equipment", "equipment__item")
        .filter(pk__in=requested_ids, character=character)
        .order_by("pk")
    }
    if len(by_id) != len(requested_ids):
        raise ValueError("選択した装備はすでに消費されたか、所持していません。")

    materials = [by_id[pk] for pk in requested_ids]
    valid, message = validate_synthesis_equipments(materials, count=count)
    if not valid:
        raise ValueError(message)
    return materials
# ========================================
# 合成失敗率
# ========================================

# 強化値ごとの基本失敗率
SYNTHESIS_FAILURE_RATES = (
    5, 7, 10, 15, 20, 25,
    30, 35, 40, 45, 50,
    52, 54, 56, 58, 60,
)

# 強化値ごとの大成功率
SYNTHESIS_GREAT_SUCCESS_RATES = (
    10, 9, 8, 7, 6, 5,
    4.5, 4, 3.5, 3, 2.5,
    2, 1.8, 1.6, 1.4, 1.2,
)

# 装備ランクによる失敗率補正
SYNTHESIS_RANK_FAILURE_BONUS = {
    "F": 0,
    "E": 3,
    "D": 6,
    "C": 9,
    "B": 12,
    "A": 15,
    "S": 20,
}

# 装備ランクによる大成功率補正
SYNTHESIS_RANK_GREAT_MULTIPLIER = {
    "F": 1.00,
    "E": 0.95,
    "D": 0.90,
    "C": 0.85,
    "B": 0.80,
    "A": 0.75,
    "S": 0.70,
}

SYNTHESIS_SUPER_SUCCESS_RATE = 1.0
SYNTHESIS_MIN_GREAT_SUCCESS_RATE = 1.1


def get_synthesis_failure_rate(
    rank,
    enhancement_level,
):
    """装備ランクと強化値から失敗率を取得する。"""

    index = max(0, min(enhancement_level, 15))

    return (
        SYNTHESIS_FAILURE_RATES[index]
        + SYNTHESIS_RANK_FAILURE_BONUS.get(rank, 0)
    )


def get_synthesis_rates(
    rank,
    enhancement_level,
):
    """合成結果ごとの確率を取得する。"""

    index = max(0, min(enhancement_level, 15))

    failure_rate = get_synthesis_failure_rate(
        rank,
        enhancement_level,
    )

    great_success_rate = max(
        SYNTHESIS_MIN_GREAT_SUCCESS_RATE,
        round(
            SYNTHESIS_GREAT_SUCCESS_RATES[index]
            * SYNTHESIS_RANK_GREAT_MULTIPLIER.get(rank, 1.0),
            2,
        ),
    )

    super_success_rate = SYNTHESIS_SUPER_SUCCESS_RATE

    success_rate = round(
        100
        - failure_rate
        - great_success_rate
        - super_success_rate,
        2,
    )

    return {
        "failure": failure_rate,
        "success": success_rate,
        "great_success": great_success_rate,
        "super_success": super_success_rate,
    }


def determine_synthesis_result(
    rank,
    enhancement_level,
):
    """合成結果を確率に応じて抽選する。"""

    rates = get_synthesis_rates(
        rank,
        enhancement_level,
    )

    roll = random.uniform(0, 100)

    if roll < rates["failure"]:
        return "failure"

    if roll < (
        rates["failure"]
        + rates["success"]
    ):
        return "success"

    if roll < (
        100 - rates["super_success"]
    ):
        return "great_success"

    return "super_success"


# ========================================
# 装備合成処理
# ========================================


@transaction.atomic
def synthesize_equipments(
    character,
    equipments,
    use_guarantee=False,
):
    """
    3つの同一装備を合成する。

    成功:
        +1

    大成功:
        +2

    超大成功:
        +3

    失敗:
        素材3つ消失

    合成成功時の装備戦闘力には
    新しいランク別強化テーブルを適用する。

    未対応の強化値になった場合、
    素材とQを消費する前に中断する。
    """

    # ========================================
    # 二重実行防止
    # キャラクターをロックし、素材を最新のDBから再取得
    # ========================================

    character = (
        type(character).objects
        .select_for_update()
        .get(pk=character.pk)
    )

    equipments = lock_synthesis_materials(character, [item.pk for item in equipments])

    # ========================================
    # 合成成功保証書の所持確認
    # ========================================

    guarantee_inventory = None

    if use_guarantee:
        guarantee_inventory = (
            InventoryItem.objects
            .select_for_update()
            .filter(
                character=character,
                item__name="合成成功保証書",
                quantity__gte=1,
            )
            .first()
        )

        if guarantee_inventory is None:
            raise ValueError(
                "合成成功保証書を所持していません。"
            )

    # ========================================
    # 合成料金の確認
    # ========================================

    synthesis_cost = (
        character.get_synthesis_cost()
    )

    if character.gold < synthesis_cost:
        raise ValueError(
            "合成に必要なQが不足しています。"
        )

    # ========================================
    # 合成元の装備情報
    # ========================================

    source_equipment = equipments[0]

    equipment_master = (
        source_equipment.equipment
    )

    current_level = (
        source_equipment.enhancement_level
    )

    rank = equipment_master.rank

    # ========================================
    # 合成結果を抽選
    # ========================================

    if use_guarantee:
        result = "success"
    else:
        result = determine_synthesis_result(
            rank,
            current_level,
        )

    enhancement_increase = {
        "success": 1,
        "great_success": 2,
        "super_success": 3,
    }

    new_level = None
    new_battle_power = None
    special_effect = ""

    # ========================================
    # 合成成功時の強化値を計算
    # ========================================

    if result != "failure":

        new_level = (
            current_level
            + enhancement_increase[result]
        )

        # Qや素材を消費する前に検証する
        new_battle_power = (
            calculate_equipment_battle_power(
                equipment_master.base_battle_power,
                rank,
                new_level,
            )
        )
            # 特殊能力の引き継ぎ・抽選
        special_effect = determine_special_effect(
            equipments,
            new_level,
        )

    # ========================================
    # 必要Qを消費
    # ========================================

    if synthesis_cost > 0:

        character.gold -= synthesis_cost

        character.save(
            update_fields=[
                "gold",
            ]
        )

    # ========================================
    # 保証書を1個消費
    # ========================================

    if guarantee_inventory is not None:
        if guarantee_inventory.quantity == 1:
            guarantee_inventory.delete()
        else:
            guarantee_inventory.quantity -= 1
            guarantee_inventory.save(
                update_fields=["quantity"]
            )

    # ========================================
    # 素材3つを消費
    # ========================================

    equipment_ids = [
        equipment.id
        for equipment in equipments
    ]

    from apps.achievements.services import (
        unlock_achievements,
        record_synthesis,
    )

    # 素材が消失する前に既存の最高強化値を記録
    newly_unlocked = unlock_achievements(character)

    OwnedEquipment.objects.filter(
        id__in=equipment_ids
    ).delete()

    # ========================================
    # 合成回数を記録
    # ========================================

    character.record_synthesis_attempt()

    # ========================================
    # 合成失敗
    # ========================================

    if result == "failure":

        newly_unlocked.extend(
            record_synthesis(character, result)
        )

        return {
            "result": result,
            "equipment": None,
            "newly_unlocked_achievements": newly_unlocked,
        }

    # ========================================
    # 合成成功・新しい装備を作成
    # ========================================

    new_equipment = (
        OwnedEquipment.objects.create(
            character=character,
            equipment=equipment_master,
            enhancement_level=new_level,
            battle_power=new_battle_power,
            special_effect=special_effect,
            is_equipped=False,
        )
    )

    newly_unlocked.extend(
        record_synthesis(
            character,
            result,
            new_level,
        )
    )

    return {
        "result": result,
        "equipment": new_equipment,
        "newly_unlocked_achievements": newly_unlocked,
    }
# ========================================
# 戦闘用：装備特殊能力の倍率
# ========================================

SPECIAL_EFFECT_MULTIPLIERS = {
    "physical_damage": 1.005,
    "magic_damage": 1.005,
    "damage_reduction": 0.99,
}


def get_equipment_special_multiplier(
    character,
    effect_code,
):
    """
    装備中アイテムの特殊能力による
    ダメージ倍率を取得する。

    所持しているだけの装備は対象外。
    同じ能力が複数ある場合は効果を重ねる。
    """

    if effect_code not in SPECIAL_EFFECT_MULTIPLIERS:
        return 1.0

    effect_count = OwnedEquipment.objects.filter(
        character=character,
        is_equipped=True,
        special_effect=effect_code,
    ).count()

    return SPECIAL_EFFECT_MULTIPLIERS[effect_code] ** effect_count
