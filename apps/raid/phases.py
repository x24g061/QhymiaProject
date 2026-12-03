from dataclasses import dataclass


@dataclass(frozen=True)
class RaidPhase:

    number: int
    name: str
    stat_percent: int
    skill_codes: tuple[str, ...]


RAID_PHASES = (

    RaidPhase(
        number=1,
        name="深淵の目覚め",
        stat_percent=100,
        skill_codes=(
            "abyss_claw",
            "void_collapse",
        ),
    ),

    RaidPhase(
        number=2,
        name="災厄の顕現",
        stat_percent=125,
        skill_codes=(
            "abyss_claw",
            "void_collapse",
            "chrono_erosion",
            "anomaly_shield",
        ),
    ),

    RaidPhase(
        number=3,
        name="世界侵蝕",
        stat_percent=150,
        skill_codes=(
            "abyss_claw",
            "void_collapse",
            "chrono_erosion",
            "anomaly_shield",
            "life_devour",
        ),
    ),

    RaidPhase(
        number=4,
        name="終焉の胎動",
        stat_percent=200,
        skill_codes=(
            "abyss_claw",
            "void_collapse",
            "chrono_erosion",
            "anomaly_shield",
            "life_devour",
            "world_eclipse",
        ),
    ),

    RaidPhase(
        number=5,
        name="原初への回帰",
        stat_percent=300,
        skill_codes=(
            "abyss_claw",
            "void_collapse",
            "chrono_erosion",
            "anomaly_shield",
            "life_devour",
            "world_eclipse",
        ),
    ),
)


def get_raid_phase(current_hp, max_hp):

    if max_hp <= 0:
        raise ValueError("最大HPが不正です。")

    if not 0 <= current_hp <= max_hp:
        raise ValueError("現在HPが不正です。")

    hp = current_hp * 100

    if hp <= max_hp * 10:
        return RAID_PHASES[4]

    if hp <= max_hp * 25:
        return RAID_PHASES[3]

    if hp <= max_hp * 50:
        return RAID_PHASES[2]

    if hp <= max_hp * 75:
        return RAID_PHASES[1]

    return RAID_PHASES[0]


def get_available_raid_skills(phase, part_effects):

    disabled = part_effects.get(
        "disabled_skills", set()
    )

    return tuple(
        code
        for code in phase.skill_codes
        if code not in disabled
    )


def get_effective_boss_stats(session):

    from .part_effects import get_part_effects

    phase = get_raid_phase(
        session.current_hp,
        session.max_hp,
    )

    effects = get_part_effects(session)

    stats = {}

    for field in (
        "strength",
        "intelligence",
        "dexterity",
        "agility",
        "vitality",
        "luck",
    ):

        base = getattr(session.boss, field)

        stats[field] = max(
            0,
            base
            * phase.stat_percent
            * effects[f"{field}_percent"]
            // 10000,
        )

    return stats
