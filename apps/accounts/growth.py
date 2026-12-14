import random


# ============================================================
# レベルアップに必要なEXP
# ============================================================

EXP_PER_LEVEL = 100
MAX_LEVEL = 100
MAX_OVERFLOW_EXP = 2000
REINCARNATION_EXP_CLAIM_MAX_LEVEL = 10
REINCARNATION_EXP_CLAIM_COST = 100


def clear_pending_reincarnation_exp(character):
    character.pending_reincarnation_exp = 0
    character.reincarnation_exp_generation = None


def enforce_character_exp_limits(character):
    if character.level >= MAX_LEVEL:
        character.exp = min(character.exp, MAX_OVERFLOW_EXP)
    if not 1 <= character.level <= REINCARNATION_EXP_CLAIM_MAX_LEVEL:
        clear_pending_reincarnation_exp(character)


def calculate_initial_points(reincarnations):
    """新方式で最初から育成した場合の累積初期配分。"""
    return 125 * min(reincarnations, 150) + 100 * max(reincarnations - 150, 0)


def next_reincarnation_points(character):
    """旧方式の配分資産を保護した、次回回帰の再配分総数。"""
    return (
        calculate_initial_points(character.reincarnation_count + 1)
        + character.legacy_reincarnation_points
    )


def calculate_growth_count(reincarnations, level_up_number):
    """Lv1→2を1として、追加抽選を99回へ整数で均等分散する。"""
    if not 1 <= level_up_number <= 99:
        raise ValueError("レベルアップ番号は1〜99で指定してください。")
    extra = 25 * max(reincarnations - 150, 0)
    return 5 + extra * level_up_number // 99 - extra * (level_up_number - 1) // 99

# ============================================================
# 職業ごとの成長ウェイト
# ============================================================
#
# 数字が大きい能力ほど
# レベルアップ時に選ばれやすくなる。
#
# 1レベルにつき5回＋151回帰以降の追加分を抽選。
# 同じ能力が複数回選ばれることもある。
# ============================================================

JOB_GROWTH_WEIGHTS = {
    "grappler": {
        "hp": 2,
        "mp": 1,
        "strength": 3,
        "intelligence": 1,
        "dexterity": 2,
        "agility": 2,
        "vitality": 2,
        "luck": 1,
    },

    "warrior": {
        "hp": 3,
        "mp": 1,
        "strength": 3,
        "intelligence": 1,
        "dexterity": 1,
        "agility": 1,
        "vitality": 3,
        "luck": 1,
    },

    "hunter": {
        "hp": 1,
        "mp": 2,
        "strength": 2,
        "intelligence": 1,
        "dexterity": 3,
        "agility": 2,
        "vitality": 1,
        "luck": 2,
    },

    "wizard": {
        "hp": 1,
        "mp": 3,
        "strength": 1,
        "intelligence": 4,
        "dexterity": 1,
        "agility": 1,
        "vitality": 1,
        "luck": 1,
    },

    "priest": {
        "hp": 1,
        "mp": 3,
        "strength": 1,
        "intelligence": 3,
        "dexterity": 1,
        "agility": 2,
        "vitality": 2,
        "luck": 2,
    },

    "wanderer": {
        "hp": 2,
        "mp": 1,
        "strength": 2,
        "intelligence": 1,
        "dexterity": 2,
        "agility": 2,
        "vitality": 1,
        "luck": 3,
    },

    "gambler": {
        "hp": 2,
        "mp": 2,
        "strength": 1,
        "intelligence": 1,
        "dexterity": 1,
        "agility": 1,
        "vitality": 1,
        "luck": 5,
    },

    "assassin": {
        "hp": 1,
        "mp": 2,
        "strength": 1,
        "intelligence": 1,
        "dexterity": 3,
        "agility": 3,
        "vitality": 2,
        "luck": 1,
    },
}


# ============================================================
# 種族ごとの成長ウェイト
# ============================================================

RACE_GROWTH_WEIGHTS = {
    "human": {
        "hp": 2,
        "mp": 2,
        "strength": 2,
        "intelligence": 1,
        "dexterity": 2,
        "agility": 2,
        "vitality": 1,
        "luck": 3,
    },

    "elf": {
        "hp": 2,
        "mp": 2,
        "strength": 1,
        "intelligence": 3,
        "dexterity": 2,
        "agility": 3,
        "vitality": 1,
        "luck": 1,
    },

    "dwarf": {
        "hp": 3,
        "mp": 1,
        "strength": 2,
        "intelligence": 2,
        "dexterity": 2,
        "agility": 1,
        "vitality": 3,
        "luck": 1,
    },

    "dragonia": {
        "hp": 3,
        "mp": 1,
        "strength": 3,
        "intelligence": 2,
        "dexterity": 1,
        "agility": 2,
        "vitality": 3,
        "luck": 1,
    },

    "witch": {
        "hp": 1,
        "mp": 3,
        "strength": 1,
        "intelligence": 4,
        "dexterity": 3,
        "agility": 1,
        "vitality": 1,
        "luck": 1,
    },

    "fairy": {
        "hp": 1,
        "mp": 2,
        "strength": 1,
        "intelligence": 2,
        "dexterity": 4,
        "agility": 2,
        "vitality": 1,
        "luck": 2,
    },

    "demonia": {
        "hp": 2,
        "mp": 2,
        "strength": 3,
        "intelligence": 3,
        "dexterity": 1,
        "agility": 2,
        "vitality": 1,
        "luck": 1,
    },
}


# ============================================================
# 属性成長
# ============================================================

ATTRIBUTE_DISPLAY_NAMES = {
    "fire": "炎",
    "water": "水",
    "grass": "草",
    "rock": "岩",
    "light": "光",
    "dark": "闇",
}


def get_attribute_growth_weights(character):
    """
    キャラクターごとの
    属性成長ウェイトを取得する。

    初期値は全属性1。

    専用アイテムなどで
    各ウェイトを増加させることで、
    その属性が成長しやすくなる。
    """

    return {
        "fire": character.fire_growth_weight,
        "water": character.water_growth_weight,
        "grass": character.grass_growth_weight,
        "rock": character.rock_growth_weight,
        "light": character.light_growth_weight,
        "dark": character.dark_growth_weight,
    }


def apply_attribute_growth(
    character,
    attribute_name,
):
    """
    選ばれた属性を+1する。
    """

    current_value = getattr(
        character,
        attribute_name,
    )

    setattr(
        character,
        attribute_name,
        current_value + 1,
    )

    display_name = ATTRIBUTE_DISPLAY_NAMES[
        attribute_name
    ]

    return f"{display_name} +1"


def roll_attribute_growth(character):
    """
    1レベル分の属性成長。

    6属性から重み付きで3回抽選する。

    random.choices()なので
    同じ属性が複数回選ばれることもある。
    """

    growth_weights = (
        get_attribute_growth_weights(
            character
        )
    )

    attribute_names = list(
        growth_weights.keys()
    )

    weights = list(
        growth_weights.values()
    )

    # 3回・重複ありで抽選
    selected_attributes = random.choices(
        population=attribute_names,
        weights=weights,
        k=3,
    )

    growth_logs = []

    for attribute_name in selected_attributes:

        result = apply_attribute_growth(
            character,
            attribute_name,
        )

        growth_logs.append(
            result
        )

    return growth_logs


# ============================================================
# 職業 + 種族の成長ウェイトを作る
# ============================================================

def get_growth_weights(character):
    """
    キャラクターの

    職業ウェイト
    +
    種族ウェイト

    を合算して返す。
    """

    job_weights = JOB_GROWTH_WEIGHTS[
        character.job
    ]

    race_weights = RACE_GROWTH_WEIGHTS[
        character.race
    ]

    combined_weights = {}

    for stat_name in job_weights:
        combined_weights[stat_name] = (
            job_weights[stat_name]
            + race_weights[stat_name]
        )

    return combined_weights


# ============================================================
# 1回分の能力成長
# ============================================================

def apply_stat_growth(character, stat_name):
    """
    抽選された能力を1回成長させる。

    HP:
        最大HP +8
        現在HP +8

    MP:
        最大MP +3

    その他:
        +1
    """

    # ===== HP =====

    if stat_name == "hp":

        character.max_hp += 8
        character.current_hp += 8

        return "HP +8"

    # ===== MP =====

    if stat_name == "mp":

        character.max_mp += 3

        return "MP +3"

    # ===== その他の能力 =====

    current_value = getattr(
        character,
        stat_name,
    )

    setattr(
        character,
        stat_name,
        current_value + 1,
    )

    # ログ表示用
    display_names = {
        "strength": "STR",
        "intelligence": "INT",
        "dexterity": "DEX",
        "agility": "AGI",
        "vitality": "VIT",
        "luck": "LUK",
    }

    return (
        f"{display_names[stat_name]} +1"
    )


# ============================================================
# 1レベル分の成長
# ============================================================

def level_up_once(character):
    """
    1レベルアップさせる。

    1レベルにつき、

    ・基礎能力を5回＋高回帰の追加分抽選
    ・属性を3回抽選

    どちらも重複抽選あり。
    """

    # 増加前のLvがレベルアップ番号（Lv50→51は50回目）。
    growth_count = calculate_growth_count(character.reincarnation_count, character.level)

    # ===== レベル +1 =====

    character.level += 1


    # ========================================================
    # 基礎能力成長
    # ========================================================

    growth_weights = get_growth_weights(
        character
    )

    stat_names = list(
        growth_weights.keys()
    )

    weights = list(
        growth_weights.values()
    )

    # 基本5回＋追加分・重複あり。属性の3回抽選とは別枠。
    selected_stats = random.choices(
        population=stat_names,
        weights=weights,
        k=growth_count,
    )

    stat_growth_logs = []

    for stat_name in selected_stats:

        result = apply_stat_growth(
            character,
            stat_name,
        )

        stat_growth_logs.append(
            result
        )


    # ========================================================
    # 属性成長
    # ========================================================

    attribute_growth_logs = (
        roll_attribute_growth(
            character
        )
    )


    # ========================================================
    # 今回のレベルアップ結果
    # ========================================================

    return {
        "stat_growths": stat_growth_logs,
        "attribute_growths": attribute_growth_logs,
    }



# ============================================================
# 探索終了時のEXP処理
# ============================================================

# ============================================================
# 共通EXP・レベルアップ処理
# ============================================================

def apply_character_exp(
    character,
    gained_exp,
    *,
    recover_hp_mp=False,
):
    """
    EXPを加算し、必要ならレベルアップする。

    recover_hp_mp=True の場合だけ、
    通常のHP/MPを全回復する。
    """

    if gained_exp < 0:
        raise ValueError("獲得EXPは0以上にしてください。")

    # 闘技場・持ち越しEXP受け取りでは成長前の通常HP/MPを維持する。
    original_hp = character.current_hp
    original_mp = character.current_mp

    character.exp += gained_exp

    level_up_results = []

    while (
        character.level < MAX_LEVEL
        and character.exp >= EXP_PER_LEVEL
    ):

        character.exp -= EXP_PER_LEVEL

        growth_result = level_up_once(character)

        level_up_results.append({
            "level": character.level,
            "growths": growth_result["stat_growths"],
            "attribute_growths": (
                growth_result["attribute_growths"]
            ),
        })

    enforce_character_exp_limits(character)

    # 探索の場合のみ通常HP/MPを回復
    if recover_hp_mp:
        # 探索では全回復
        character.current_hp = character.max_hp
        character.current_mp = character.max_mp

    else:
        character.current_hp = original_hp
        character.current_mp = original_mp

    character.save()

    return {
        "gained_exp": gained_exp,
        "level_up_count": len(level_up_results),
        "level_ups": level_up_results,
        "current_level": character.level,
        "remaining_exp": character.exp,
    }


# ============================================================
# 探索用EXP処理（従来の動作を維持）
# ============================================================

def apply_exploration_exp(character, gained_exp):
    return apply_character_exp(
        character,
        gained_exp,
        recover_hp_mp=True,
    )


#将来の属性ウェイト増加用
def increase_attribute_growth_weight(
    character,
    attribute_name,
    amount=1,
):
    """
    属性成長ウェイトを増加させる。

    仕様:
    ・対象属性を+1
    ・対象属性の上限は15
    ・他属性のうち1より大きいものから
      ランダムで1つ選んで-1
    ・下げられる属性がない場合は
      対象属性だけ+1
    """

    # 存在しない属性名を防止
    if attribute_name not in ATTRIBUTE_DISPLAY_NAMES:
        raise ValueError(
            "存在しない属性です。"
        )

    field_name = (
        f"{attribute_name}_growth_weight"
    )

    current_weight = getattr(
        character,
        field_name,
    )

    # 上限15
    if current_weight >= 15:
        raise ValueError(
            "この属性成長値はすでに上限です。"
        )

    # 対象属性を+1
    setattr(
        character,
        field_name,
        current_weight + amount,
    )

    # ========================================================
    # 他属性から下げられる候補を探す
    # ========================================================

    decrease_candidates = []

    for other_attribute in ATTRIBUTE_DISPLAY_NAMES:

        # 今回上げる属性自身は除外
        if other_attribute == attribute_name:
            continue

        other_field_name = (
            f"{other_attribute}_growth_weight"
        )

        other_weight = getattr(
            character,
            other_field_name,
        )

        # 下限1なので、
        # 1より大きい属性だけ候補
        if other_weight > 1:
            decrease_candidates.append(
                other_attribute
            )

    # ========================================================
    # 下げられる属性があればランダムで-1
    # ========================================================

    decreased_attribute = None

    if decrease_candidates:

        decreased_attribute = random.choice(
            decrease_candidates
        )

        decreased_field_name = (
            f"{decreased_attribute}_growth_weight"
        )

        decreased_value = getattr(
            character,
            decreased_field_name,
        )

        setattr(
            character,
            decreased_field_name,
            decreased_value - 1,
        )

        character.save(
            update_fields=[
                field_name,
                decreased_field_name,
            ]
        )

    else:
        # 他属性が全部1なら
        # 対象属性だけ+1
        character.save(
            update_fields=[
                field_name,
            ]
        )

    return {
        "increased": attribute_name,
        "decreased": decreased_attribute,
        "new_value": getattr(
            character,
            field_name,
        ),
    }
