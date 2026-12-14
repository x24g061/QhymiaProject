"""ギャンブラー専用のLUK動的補正。"""

from typing import NamedTuple


class GamblerRatios(NamedTuple):
    attack: float
    initiative: float
    defense: float


# 採用仕様 D2
# LUK, 攻撃参照倍率, 行動速度参照倍率, 防御参照倍率
GAMBLER_BALANCE_POINTS = (
    (0,     0.65, 0.50, 0.30),
    (150,   0.65, 0.50, 0.30),
    (300,   1.10, 0.80, 0.55),
    (1000,  1.35, 1.00, 0.80),
    (3000,  1.15, 0.85, 0.65),
    (10000, 1.05, 0.80, 0.50),
)


def get_gambler_ratios(luck):
    """基礎LUKに応じた補正倍率を線形補間で取得する。"""

    luck = max(0, luck)

    for left, right in zip(
        GAMBLER_BALANCE_POINTS,
        GAMBLER_BALANCE_POINTS[1:],
    ):
        if luck <= right[0]:
            t = (luck - left[0]) / (right[0] - left[0])

            return GamblerRatios(
                *(
                    a + (b - a) * t
                    for a, b in zip(left[1:], right[1:])
                )
            )

    return GamblerRatios(
        *GAMBLER_BALANCE_POINTS[-1][1:]
    )


# 正式採用仕様 N2-F
GAMBLER_EQUIPMENT_RATIOS = GamblerRatios(
    attack=1.00,
    initiative=1.25,
    defense=1.25,
)


def get_luck_components(character):
    """キャラクター由来と装備由来のLUKを分離する。"""
    from apps.battle.engine.character_stats import (
        get_character_base_combat_stat,
    )

    character_luck = get_character_base_combat_stat(
        character,
        "luck",
        equipped_items=[],
    )

    total_luck = get_character_base_combat_stat(
        character,
        "luck",
    )

    equipment_luck = max(
        0.0,
        total_luck - character_luck,
    )

    return character_luck, equipment_luck


def blend_gambler_ratios(
    character_luck,
    equipment_luck,
    equipment_ratios,
):
    """LUK構成比による補正倍率の加重平均。"""

    total_luck = character_luck + equipment_luck
    base_ratios = get_gambler_ratios(character_luck)

    if equipment_luck == 0 or total_luck <= 0:
        return base_ratios

    return GamblerRatios(
        *(
            (
                character_luck * base_ratio
                + equipment_luck * equipment_ratio
            ) / total_luck
            for base_ratio, equipment_ratio in zip(
                base_ratios,
                equipment_ratios,
            )
        )
    )


def get_character_gambler_ratios(character):
    """戦闘開始時に正式採用仕様N2-Fの補正を取得する。"""

    character_luck, equipment_luck = (
        get_luck_components(character)
    )

    return blend_gambler_ratios(
        character_luck,
        equipment_luck,
        GAMBLER_EQUIPMENT_RATIOS,
    )
