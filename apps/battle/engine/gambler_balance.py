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
