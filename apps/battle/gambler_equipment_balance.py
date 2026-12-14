"""ギャンブラーD3装備補正の比較検証用。"""

from apps.battle.engine.gambler_balance import (
    GamblerRatios,
    get_gambler_ratios,
    get_luck_components,
    blend_gambler_ratios,
)


D3_PROFILES = {
    "D2": None,
    "D3-A": GamblerRatios(1.00, 1.00, 1.00),
    "D3-B": GamblerRatios(1.10, 1.00, 1.25),
    "D3-C": GamblerRatios(1.00, 1.20, 1.50),
    "D3-D": GamblerRatios(2.00, 1.00, 1.25),
    "D3-E": GamblerRatios(1.10, 2.00, 1.25),
    "D3-F": GamblerRatios(1.10, 1.00, 2.50),
    "D3-G": GamblerRatios(2.00, 2.00, 2.50),
    "D4-A": GamblerRatios(1.10, 1.30, 1.25),
    "D4-B": GamblerRatios(1.10, 1.40, 1.25),
    "D4-C": GamblerRatios(1.10, 1.50, 1.25),
    "D4-D": GamblerRatios(1.10, 1.60, 1.25),
    "D4-E": GamblerRatios(1.10, 1.70, 1.25),
    "D4-F": GamblerRatios(1.10, 1.80, 1.25),
    "D5-A": GamblerRatios(1.10, 1.20, 1.25),
    "D5-B": GamblerRatios(1.10, 1.22, 1.25),
    "D5-C": GamblerRatios(1.10, 1.24, 1.25),
    "D5-D": GamblerRatios(1.10, 1.26, 1.25),
    "D5-E": GamblerRatios(1.10, 1.28, 1.25),
}


def calculate_equipment_ratios(
    character_luck,
    equipment_luck,
    plan,
):
    """D3補正を既存エンジン用の倍率に変換する。"""

    total_luck = character_luck + equipment_luck

    if plan == "D2":
        return get_gambler_ratios(total_luck)

    return blend_gambler_ratios(
        character_luck,
        equipment_luck,
        D3_PROFILES[plan],
    )


def get_equipment_gambler_ratios(character, plan):
    character_luck, equipment_luck = (
        get_luck_components(character)
    )

    return calculate_equipment_ratios(
        character_luck,
        equipment_luck,
        plan,
    )
