"""ギャンブラーのレイド専用攻撃補正（G1）。"""

CHARACTER_POINTS = (
    (0, 0),
    (170, 820),
    (286, 755),
    (1340, 400),
    (8200, 9900),
    (16851, 24100),
)

EQUIPMENT_POINTS = (
    (0, 0),
    (936, 0),
    (134497, 1500000),
    (2100287, 23500000),
)


def interpolate(value, points):
    value = max(0.0, float(value))

    for i in range(1, len(points)):
        x0, y0 = points[i - 1]
        x1, y1 = points[i]

        if value <= x1 or i == len(points) - 1:
            return y0 + (
                (value - x0) * (y1 - y0) / (x1 - x0)
            )

    raise AssertionError("Invalid interpolation points")


def character_bonus(luck):
    return interpolate(luck, CHARACTER_POINTS)


def equipment_bonus(luck):
    return interpolate(luck, EQUIPMENT_POINTS)


def attack_bonus(character_luck, equipment_luck):
    return (
        character_bonus(character_luck)
        + equipment_bonus(equipment_luck)
    )
