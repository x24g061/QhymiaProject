# ========================================
# レイド累計ダメージ報酬
# ========================================

DAMAGE_REWARD_TABLE = (
    (10_000_000_000, 500),
    (5_000_000_000, 400),
    (3_000_000_000, 300),
    (1_000_000_000, 200),
    (500_000_000, 150),
    (300_000_000, 125),
    (100_000_000, 100),
    (50_000_000, 50),
    (10_000_000, 25),
    (1_000_000, 10),
    (100_000, 5),
    (1, 1),
)


def calculate_shard_count(total_damage):
    """累計ダメージから欠片の獲得数を計算する。"""

    if type(total_damage) is not int:
        raise ValueError(
            "ダメージは整数で指定してください。"
        )

    if total_damage < 0:
        raise ValueError(
            "ダメージを負数にはできません。"
        )

    for threshold, count in DAMAGE_REWARD_TABLE:

        if total_damage >= threshold:
            return count

    return 0


# ========================================
# レイド限定称号
# ========================================

RAID_TITLE_DEFINITIONS = {

    "raid_rank_1": {
        "name": "深淵を屠る者",
        "rank": "S",
        "description": "レイドダメージランキングで1位を獲得する。",
    },

    "raid_rank_2": {
        "name": "災厄を超えし者",
        "rank": "A",
        "description": "レイドダメージランキングで2位を獲得する。",
    },

    "raid_rank_3": {
        "name": "原初に抗う者",
        "rank": "A",
        "description": "レイドダメージランキングで3位を獲得する。",
    },

    "raid_last_attack": {
        "name": "終焉の執行者",
        "rank": "S",
        "description": "レイドボスに最後の一撃を与える。",
    },

    "raid_participant": {
        "name": "深淵の生還者",
        "rank": "C",
        "description": "レイドボスの討伐に貢献する。",
    },

    "raid_beta_participant": {
        "name": "世界の黎明を知る者",
        "rank": "S",
        "description": "ベータ版レイドボスの討伐に貢献する。",
    },

    "raid_full_part_contributor": {
        "name": "災厄を解体せし者",
        "rank": "A",
        "description": "全5部位の破壊に貢献する。",
    },

}


def calculate_title_codes(
    total_damage,
    ranking=None,
    is_last_attack=False,
    is_beta=False,
    is_full_part_contributor=False,
):
    """討伐結果から獲得対象の称号コードを返す。"""

    if total_damage <= 0:
        return []

    codes = ["raid_participant"]

    if ranking in (1, 2, 3):
        codes.append(f"raid_rank_{ranking}")

    if is_last_attack:
        codes.append("raid_last_attack")

    if is_beta:
        codes.append("raid_beta_participant")

    if is_full_part_contributor:
        codes.append(
            "raid_full_part_contributor"
        )

    return codes
