from fractions import Fraction
from math import ceil, fsum


# ============================================================
# キャラクター共通ステータス計算
# ============================================================
#
# 探索・闘技場の両方で使用する、
# Character由来の基本的な戦闘ステータスを計算する。
#
# 戦闘中に変化するバフ・デバフや
# STによる疲労補正などはここでは扱わない。
# ============================================================


JOB_STAT_MULTIPLIERS = {
    "grappler": {
        "strength": 1.10,
    },
    "warrior": {
        "vitality": 1.10,
    },
    "hunter": {
        "dexterity": 1.10,
    },
    "wizard": {
        "intelligence": 1.10,
    },
    "wanderer": {
        "luck": 1.10,
    },
    "gambler": {
        "luck": 1.10,
    },
    "assassin": {
        "agility": 1.10,
    },
}

COMBAT_STAT_LABELS = {
    "strength": "STR",
    "intelligence": "INT",
    "dexterity": "DEX",
    "agility": "AGI",
    "vitality": "VIT",
    "luck": "LUK",
}


def get_character_attribute_values(character):
    return {
        attribute: getattr(character, attribute)
        for attribute in ("fire", "water", "grass", "rock", "light", "dark")
    }


def _get_equipped_items(character):
    return character.owned_equipments.filter(is_equipped=True).select_related("equipment")


def _count_equipped_effect(character, effect_code, equipped_items):
    if equipped_items is not None:
        return sum(owned.special_effect == effect_code for owned in equipped_items)

    from apps.inventory.models import OwnedEquipment

    return OwnedEquipment.objects.filter(
        character=character, is_equipped=True, special_effect=effect_code,
    ).count()


# ギャンブラー専用の装備LUK変換
GAMBLER_EQUIPMENT_LUCK_CONVERSION_PERCENT = 0.25

GAMBLER_EQUIPMENT_CONVERSION_STATS = (
    "strength",
    "intelligence",
    "dexterity",
    "agility",
    "vitality",
)


def get_equipment_stat_bonus(
    character,
    stat_name,
    *,
    equipped_items=None,
):
    """
    装備中アイテムによる
    ステータス補正値の合計を返す。
    """

    if equipped_items is None:
        equipped_items = _get_equipped_items(character)

    equipped_items = list(equipped_items)

    bonus = sum(
        owned.get_stat_bonus(stat_name)
        for owned in equipped_items
    )

    # ギャンブラーのみ、装備由来の他5能力値を
    # 0.25%分LUKへ加算する。
    if (
        getattr(character, "job", None) == "gambler"
        and stat_name == "luck"
    ):
        unused_bonus = sum(
            owned.get_stat_bonus(stat)
            for owned in equipped_items
            for stat in GAMBLER_EQUIPMENT_CONVERSION_STATS
        )

        bonus += (
            unused_bonus
            * Fraction(str(GAMBLER_EQUIPMENT_LUCK_CONVERSION_PERCENT)) // 100
        )

    return bonus


def get_character_base_combat_stat(
    character,
    stat_name,
    *,
    equipped_items=None,
):
    """
    Characterの基本戦闘ステータスを返す。

    対象:
    ・素のステータス
    ・装備補正
    ・職業補正
    ・装備特殊能力の常時補正
    ・常時発動型の種族補正

    戦闘中に変化する補正は含めない。
    """

    value = getattr(
        character,
        stat_name,
    )

    # ========================================
    # 装備補正
    # ========================================

    value += get_equipment_stat_bonus(
        character,
        stat_name,
        equipped_items=equipped_items,
    )

    # ========================================
    # 職業補正
    # ========================================

    job_modifiers = (
        JOB_STAT_MULTIPLIERS.get(
            character.job,
            {},
        )
    )

    value *= job_modifiers.get(
        stat_name,
        1.0,
    )

    # ========================================
    # 装備特殊能力によるステータス補正
    # ========================================

    special_effects = {
        "agility": ("agility_up", 1.005),
        "luck": ("luck_up", 1.01),
    }

    if stat_name in special_effects:
        effect_code, multiplier = special_effects[stat_name]
        effect_count = _count_equipped_effect(character, effect_code, equipped_items)

        value *= multiplier ** effect_count

    # ========================================
    # 常時発動型の種族補正
    # ========================================

    # ヒューマン「努力家」
    if (
        character.race == "human"
        and stat_name == "luck"
    ):
        value *= 1.15

    # ウィッチ「魔力循環」
    if (
        character.race == "witch"
        and stat_name == "intelligence"
    ):
        value *= 1.05

    return value


# ============================================================
# スタミナによる能力補正
# ============================================================

def get_stamina_stat_multiplier(
    current_stamina,
    max_stamina,
):
    """
    現在STから疲労による能力補正を返す。

    100% → 1.00倍
     50% → 0.75倍
      0% → 0.50倍
    """

    if max_stamina <= 0:
        return 0.50

    stamina_ratio = (
        current_stamina
        / max_stamina
    )

    stamina_ratio = min(
        1.0,
        max(
            0.0,
            stamina_ratio,
        ),
    )

    return (
        0.50
        + stamina_ratio * 0.50
    )


# ============================================================
# 戦闘中の有効ステータス
# ============================================================

def get_character_combat_stat(
    character,
    stat_name,
    *,
    base_value=None,
    current_hp=None,
    max_hp=None,
    current_stamina=None,
    max_stamina=None,
    elf_agility_bonus=0.0,
    fighting_spirit_turns=0,
    walker_turns=0,
    freedom_active=False,
    freedom_bonus=0.0,
    hunter_eye_turns=0,
    hide_turns=0,
    healing_shield_turns=0,
):
    """
    探索・闘技場共通の
    戦闘中有効ステータスを返す。

    Character本体の能力値に加えて、

    ・装備
    ・職業
    ・種族
    ・戦闘中バフ
    ・ST疲労

    を反映する。
    """

    value = (
        get_character_base_combat_stat(character, stat_name)
        if base_value is None else base_value
    )

    # ========================================
    # 種族パッシブ
    # ========================================

    # ドラゴニア「竜血覚醒」
    if (
        character.race == "dragonia"
        and current_hp is not None
        and max_hp is not None
        and current_hp <= max_hp * 0.50
        and stat_name in (
            "strength",
            "vitality",
        )
    ):
        value *= 1.10

    # エルフ「森の加護」
    if (
        character.race == "elf"
        and stat_name == "agility"
    ):
        value *= (
            1.0
            + elf_agility_bonus
        )

    # ========================================
    # 戦闘中バフ
    # ========================================

    # 闘魂
    if (
        fighting_spirit_turns > 0
        and stat_name == "strength"
    ):
        value *= 1.10

    # 歩行者
    if walker_turns > 0:

        if stat_name == "agility":
            value *= 0.70

        elif stat_name == "strength":
            value *= 1.20

        elif stat_name == "dexterity":
            value *= 1.05

    # 行動原理：自由
    if freedom_active and stat_name in ("strength", "intelligence", "dexterity", "agility", "vitality", "luck"):
        value *= (
            1.0
            + freedom_bonus
        )

    # ハンターアイ
    if hunter_eye_turns > 0:

        if stat_name == "dexterity":
            value *= 1.10

        elif stat_name == "luck":
            value *= 1.05

    # ハイド
    if (
        hide_turns > 0
        and stat_name == "agility"
    ):
        value *= 0.90

    # ヒーリングシールド
    if (
        healing_shield_turns > 0
        and stat_name == "vitality"
    ):
        value *= 1.20

    # ========================================
    # ST疲労
    # ========================================

    if (
        stat_name in (
            "dexterity",
            "agility",
            "vitality",
            "luck",
        )
        and current_stamina is not None
        and max_stamina is not None
    ):
        value *= get_stamina_stat_multiplier(
            current_stamina,
            max_stamina,
        )

    return value


# ============================================================
# 与ダメージ種族補正
# ============================================================

def apply_character_damage_race_bonus(
    character,
    damage,
):
    """
    キャラクターが与えるダメージへの
    種族補正を適用する。
    """

    # デモニア
    if character.race == "demonia":
        damage *= 1.10

    return damage


# ============================================================
# 被ダメージ種族補正
# ============================================================

def apply_character_received_damage_race_bonus(
    character,
    damage,
):
    """
    キャラクターが受けるダメージへの
    種族補正を適用する。
    """

    # デモニア
    if character.race == "demonia":
        damage *= 1.10

    return damage

def get_character_battle_max_resource(
    character,
    resource_name,
    *,
    equipped_items=None,
):
    """
    戦闘中の最大HP・MPを計算する。

    プリースト：+5%
    生命：装備1個につき最大HP+0.5%
    精神：装備1個につき最大MP+1%

    結果は切り上げ。
    """

    special_effects = {
        "hp": ("max_hp_up", 1.005),
        "mp": ("max_mp_up", 1.01),
    }

    if resource_name not in special_effects:
        raise ValueError("未対応のリソースです。")

    value = getattr(
        character,
        f"max_{resource_name}",
    )

    # プリーストの既存補正
    if character.job == "priest":
        value = ceil(value * 1.05)

    # 特殊能力の装備数
    effect_code, multiplier = special_effects[resource_name]
    count = _count_equipped_effect(character, effect_code, equipped_items)

    return ceil(value * (multiplier ** count))


def get_character_battle_status(character):
    """装備中の一覧を一度取得し、表示用の常時補正済み能力値を返す。"""

    equipped_items = list(_get_equipped_items(character))
    max_hp = get_character_battle_max_resource(character, "hp", equipped_items=equipped_items)
    max_mp = get_character_battle_max_resource(character, "mp", equipped_items=equipped_items)
    stats = [
        {
            "label": label,
            "base": getattr(character, field),
            "value": get_character_base_combat_stat(
                character, field, equipped_items=equipped_items,
            ),
        }
        for field, label in COMBAT_STAT_LABELS.items()
    ]
    max_attribute = max(get_character_attribute_values(character).values())
    total = fsum([max_hp, max_mp, max_attribute, *(stat["value"] for stat in stats)])

    return {
        "max_hp": max_hp,
        "max_mp": max_mp,
        "stats": stats,
        "max_attribute": max_attribute,
        "battle_power": int(total),
    }
