# ========================================
# アケロディア 部位破壊効果
# ========================================

REQUIRED_CORE_PARTS = {
    "abyss_eye",
    "left_arm",
    "right_arm",
    "outer_shell",
}


def get_broken_part_codes(session):

    return set(
        session.parts
        .filter(current_hp=0)
        .values_list("part__code", flat=True)
    )


def is_core_unlocked(session):

    broken = get_broken_part_codes(session)

    return REQUIRED_CORE_PARTS.issubset(broken)


def is_part_attackable(session_part):

    from .models import RaidSessionPart, RaidSession

    current_part = (
        RaidSessionPart.objects
        .select_related("session", "part")
        .filter(pk=session_part.pk)
        .first()
    )

    if current_part is None:
        return False

    if current_part.session.status != RaidSession.Status.ACTIVE:
        return False

    if current_part.session.current_hp <= 0:
        return False

    if current_part.is_broken:
        return False

    if current_part.part.requires_other_parts:
        return is_core_unlocked(current_part.session)

    return True


def get_part_effects(session):

    broken = get_broken_part_codes(session)

    effects = {
        "strength_percent": 100,
        "intelligence_percent": 100,
        "dexterity_percent": 100,
        "agility_percent": 100,
        "vitality_percent": 100,
        "luck_percent": 100,
        "damage_taken_percent": 100,
        "claw_power_percent": 100,
        "ultimate_power_percent": 100,
        "disabled_skills": set(),
    }

    # 深淵の眼
    if "abyss_eye" in broken:

        effects["intelligence_percent"] -= 30
        effects["dexterity_percent"] -= 50

        effects["disabled_skills"].add(
            "chrono_erosion"
        )

    # 左腕
    if "left_arm" in broken:

        effects["strength_percent"] -= 20
        effects["claw_power_percent"] -= 25

    # 右腕
    if "right_arm" in broken:

        effects["strength_percent"] -= 20
        effects["claw_power_percent"] -= 25

    # 両腕破壊
    if {"left_arm", "right_arm"}.issubset(broken):

        effects["disabled_skills"].add(
            "abyss_claw"
        )

    # 背部外殻
    if "outer_shell" in broken:

        effects["vitality_percent"] -= 30

        effects["disabled_skills"].add(
            "anomaly_shield"
        )

    # 原初の心核
    if "origin_core" in broken:

        effects["damage_taken_percent"] += 50

        effects["disabled_skills"].add(
            "life_devour"
        )

    # 全部位破壊
    if (REQUIRED_CORE_PARTS | {"origin_core"}).issubset(broken):

        effects["ultimate_power_percent"] = 50

    return effects
