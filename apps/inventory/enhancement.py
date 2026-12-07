"""現行ゲームで使う装備戦闘力の計算。"""

from django.db import connection


# ランク別の基礎戦闘力と、強化倍率の100倍。
EQUIPMENT_POWER_BY_RANK = {
    "F": (12, 180),
    "E": (16, 180),
    "D": (26, 180),
    "C": (36, 180),
    "B": (46, 180),
    "A": (56, 190),
    "S": (86, 195),
}


def calculate_equipment_battle_power(rank, enhancement_level):
    """+12までは厳密な累乗、+13以降は+11→+12の増分を加算する。"""
    if enhancement_level < 0:
        raise ValueError("強化値は0以上にしてください。")
    if rank not in EQUIPMENT_POWER_BY_RANK:
        raise ValueError("未対応の装備ランクです。")

    base_power, multiplier = EQUIPMENT_POWER_BY_RANK[rank]
    exponent = min(enhancement_level, 12)
    power = base_power * multiplier**exponent // 100**exponent
    if enhancement_level > 12:
        power_at_eleven = base_power * multiplier**11 // 100**11
        power += (enhancement_level - 12) * (power - power_at_eleven)
    return power


def get_storable_equipment_battle_power(rank, enhancement_level):
    """所持装備に保存可能な戦闘力を返す。"""
    power = calculate_equipment_battle_power(rank, enhancement_level)
    # 強化値と実績の最高強化値も同じ型で、戦闘力は常に強化値以上。
    _, max_value = connection.ops.integer_field_range("PositiveBigIntegerField")
    if power > max_value:
        raise ValueError("装備の戦闘力がデータベースの保存可能範囲を超えます。")
    return power
