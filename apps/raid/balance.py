# ========================================
# レイド専用バランス補正
# ベータ版 調整E（育成段階連動型）
# ========================================

import math


RAID_BASE_STAT_PERCENT = {
    "strength": 1000,
    "intelligence": 1000,
    "dexterity": 500,
    "agility": 1000,
    "vitality": 1000,
    "luck": 100,
}

RAID_BASE_HP_PERCENT = 1000

RAID_BASE_DAMAGE_PERCENT = 10000

RAID_BOSS_DEFENSE_PERCENT = 1

# ボス通常ダメージ倍率：0.3%
RAID_BOSS_DAMAGE_PERCENT = 0.3

# プレイヤー専用行動ゲージ補正
RAID_MIN_PLAYER_GAUGE_GAIN = 30.0
RAID_MAX_PLAYER_GAUGE_GAIN = 95.0
RAID_PLAYER_GAUGE_AGI_WEIGHT = 60.0


def calculate_raid_player_gauge_gain(
    effective_agi,
    reference_agi,
):

    reference = max(1.0, float(reference_agi))
    agility = max(0.0, float(effective_agi))

    ratio = agility / reference

    gain = (
        RAID_MIN_PLAYER_GAUGE_GAIN
        + RAID_PLAYER_GAUGE_AGI_WEIGHT
        * math.sqrt(ratio)
    )

    return min(
        RAID_MAX_PLAYER_GAUGE_GAIN,
        max(RAID_MIN_PLAYER_GAUGE_GAIN, gain),
    )


def scale_raid_boss_damage(damage):

    return max(
        1,
        int(
            damage
            * (RAID_BOSS_DAMAGE_PERCENT / 100)
        ),
    )


# ========================================
# 育成段階連動型の逓減補正
# ========================================

RAID_STAT_BOOST_K = 150
RAID_HP_BOOST_K = 1200
RAID_DAMAGE_BOOST_K = 3000


def diminishing_boost(value, multiplier, k):

    value = max(0, value)

    if multiplier < 1 or k <= 0:
        raise ValueError("補正条件が不正です")

    return (
        value
        + (multiplier - 1)
        * k * value / (k + value)
    )


def boost_raid_stat(value, stat_name):

    multiplier = (
        RAID_BASE_STAT_PERCENT.get(stat_name, 100)
        / 100
    )

    return diminishing_boost(
        value,
        multiplier,
        RAID_STAT_BOOST_K,
    )


def boost_raid_hp(value):

    return diminishing_boost(
        value,
        RAID_BASE_HP_PERCENT / 100,
        RAID_HP_BOOST_K,
    )


def boost_raid_damage(value):

    return diminishing_boost(
        max(0, int(value)),
        RAID_BASE_DAMAGE_PERCENT / 100,
        RAID_DAMAGE_BOOST_K,
    )
