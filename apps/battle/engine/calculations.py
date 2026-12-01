import random


# ============================================================
# 属性倍率
# ============================================================

ATTRIBUTE_MULTIPLIERS = {
    "fire": {
        "fire": 1.0,
        "water": 0.8,
        "grass": 1.2,
        "rock": 1.0,
        "light": 1.0,
        "dark": 1.0,
        "neutral": 1.0,
    },
    "water": {
        "fire": 1.2,
        "water": 1.0,
        "grass": 0.8,
        "rock": 1.0,
        "light": 1.0,
        "dark": 1.0,
        "neutral": 1.0,
    },
    "grass": {
        "fire": 0.8,
        "water": 1.2,
        "grass": 1.0,
        "rock": 1.2,
        "light": 1.0,
        "dark": 1.0,
        "neutral": 1.0,
    },
    "rock": {
        "fire": 1.2,
        "water": 1.0,
        "grass": 0.8,
        "rock": 0.8,
        "light": 1.0,
        "dark": 1.0,
        "neutral": 1.0,
    },
    "light": {
        "fire": 1.0,
        "water": 1.0,
        "grass": 1.0,
        "rock": 1.0,
        "light": 1.0,
        "dark": 1.2,
        "neutral": 1.0,
    },
    "dark": {
        "fire": 1.0,
        "water": 1.0,
        "grass": 1.0,
        "rock": 1.0,
        "light": 1.2,
        "dark": 1.0,
        "neutral": 1.0,
    },
    "neutral": {
        "fire": 1.0,
        "water": 1.0,
        "grass": 1.0,
        "rock": 1.0,
        "light": 1.0,
        "dark": 1.0,
        "neutral": 1.0,
    },
}

UNATTRIBUTED = ("neutral", "none")


def get_attribute_matchup(attack_attribute, target_attribute):
    if attack_attribute in UNATTRIBUTED or target_attribute in UNATTRIBUTED:
        return 1.0
    return ATTRIBUTE_MULTIPLIERS[attack_attribute][target_attribute]


# ============================================================
# 命中率
# ============================================================

def calculate_hit_rate(
    attacker_dex,
    defender_agi,
):
    denominator = (
        attacker_dex
        + defender_agi
    )

    if denominator <= 0:
        return 60

    hit_rate = (
        60
        + 39
        * attacker_dex
        / denominator
    )

    return min(
        99,
        max(
            0,
            hit_rate,
        ),
    )


# ============================================================
# 通常物理ダメージ
# ============================================================

def calculate_physical_damage(
    strength,
    defender_vit,
):
    base_damage = (
        strength
        * 1.0
    )

    damage = (
        base_damage
        - defender_vit
        * 0.5
    )

    return max(
        1,
        int(damage),
    )


# ============================================================
# クリティカル率
# ============================================================

def calculate_critical_rate(
    attacker_luck,
    defender_luck,
):
    """
    攻撃側・防御側のLUKから
    クリティカル率を計算する。
    """

    denominator = (
        attacker_luck
        + defender_luck
    )

    if denominator <= 0:
        return 5

    return (
        5
        + 45
        * attacker_luck
        / denominator
    )


# ============================================================
# クリティカル倍率
# ============================================================

def calculate_critical_multiplier(
    luck,
):
    """
    攻撃側LUKから
    クリティカル倍率を計算する。
    """

    return (
        1.5
        + (
            luck
            / (luck + 1000)
        )
        * 1.5
    )


# ============================================================
# 確率判定
# ============================================================

def roll_percent(rate):
    roll = random.uniform(
        0,
        100,
    )

    return rate >= 100 or roll < rate


# ============================================================
# BattleEngine 互換用Mixin
# ============================================================

class BattleCalculationsMixin:

    @staticmethod
    def calculate_hit_rate(
        attacker_dex,
        defender_agi,
    ):
        """
        BattleEngineから
        self.calculate_hit_rate(...)
        と呼べるようにする。
        """

        return calculate_hit_rate(
            attacker_dex,
            defender_agi,
        )


    @staticmethod
    def calculate_physical_damage(
        strength,
        defender_vit,
    ):
        """
        BattleEngineから
        self.calculate_physical_damage(...)
        と呼べるようにする。
        """

        return calculate_physical_damage(
            strength,
            defender_vit,
        )


    @staticmethod
    def roll_percent(rate):
        """
        BattleEngineから
        self.roll_percent(...)
        と呼べるようにする。
        """

        return roll_percent(rate)


    @staticmethod
    def calculate_critical_rate(
        attacker_luck,
        defender_luck,
    ):
        return calculate_critical_rate(
            attacker_luck,
            defender_luck,
        )


    @staticmethod
    def calculate_critical_multiplier(
        luck,
    ):
        return calculate_critical_multiplier(
            luck,
        )
