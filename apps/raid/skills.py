from dataclasses import dataclass


@dataclass(frozen=True)
class RaidSkill:

    code: str
    name: str
    mp_cost: int
    weight: int
    description: str


RAID_SKILLS = {

    "abyss_claw": RaidSkill(
        "abyss_claw",
        "深淵裂爪",
        1000,
        40,
        "STR250%の物理攻撃。物理防御30%無視。",
    ),

    "void_collapse": RaidSkill(
        "void_collapse",
        "虚無崩壊",
        2000,
        30,
        "INT300%の魔法攻撃。魔法防御50%無視。",
    ),

    "chrono_erosion": RaidSkill(
        "chrono_erosion",
        "時空侵蝕",
        3000,
        10,
        "行動ゲージを半減し、3回分のゲージ蓄積を妨害。",
    ),

    "anomaly_shield": RaidSkill(
        "anomaly_shield",
        "理外結界",
        3000,
        10,
        "次の3回の被ダメージを70%軽減。",
    ),

    "life_devour": RaidSkill(
        "life_devour",
        "生命侵喰",
        5000,
        15,
        "最大HP30%の固定ダメージと最大MP20%の消失。",
    ),

    "world_eclipse": RaidSkill(
        "world_eclipse",
        "世界終蝕",
        10000,
        5,
        "予兆の次のボス行動で最大HP90%の固定ダメージ。",
    ),

}
