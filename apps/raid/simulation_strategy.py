"""レイド攻略順序の比較。隔離テストDB専用。"""

from collections import Counter, defaultdict

from django.utils import timezone
from django.db.models import F

from apps.battle import simulation_v2 as sim
from apps.battle.boss_simulation import seeded_random

from .battle_services import (
    challenge_raid_boss,
)
from .models import RaidParticipant, RaidSession
from .part_effects import is_part_attackable
from .phases import get_raid_phase


ROUTES = {
    "A": (
        "body",
    ),
    "B": (
        "left_arm",
        "right_arm",
        "abyss_eye",
        "outer_shell",
        "origin_core",
        "body",
    ),
    "C": (
        "abyss_eye",
        "left_arm",
        "right_arm",
        "outer_shell",
        "origin_core",
        "body",
    ),
    "D": (
        "outer_shell",
        "abyss_eye",
        "left_arm",
        "right_arm",
        "origin_core",
        "body",
    ),
}


POPULATIONS = {
    "beginner": (200, 600, 2000),
    "mixed": (
        200, 600, 2000, 5000,
        10000, 25000, 50000, 85000,
    ),
    "advanced": (
        10000, 25000, 50000, 85000,
    ),
    "elite": (85000,),
}


def choose_buffs(job, phase):

    attack = (
        "magic_god"
        if job in ("wizard", "priest")
        else "war_god"
    )

    if phase <= 2:

        return (
            attack,
            "godspeed",
            "limit_break",
        )

    return (
        attack,
        "godspeed",
        "life_cycle",
    )


def choose_target(session, route):

    sim.require_isolation()

    parts = {
        part.part.code: part
        for part in session.parts.select_related("part")
    }

    for code in ROUTES[route]:

        if code == "body":
            return code

        part = parts[code]

        if part.current_hp == 0:
            continue

        if not is_part_attackable(part):
            raise RuntimeError(
                f"攻略順序が不正です: {code}"
            )

        return code

    raise RuntimeError("攻撃対象がありません")


def execute_attempt(
    character,
    session,
    buffs,
    target,
    seed,
):

    sim.require_isolation()

    if not session.is_test:
        raise RuntimeError(
            "テスト召喚以外は測定禁止"
        )

    from unittest.mock import patch

    # 隔離DB・テスト召喚内の測定時のみ
    # クールダウン判定を無効化する。
    with (
        seeded_random(seed),
        patch(
            "apps.raid.battle_services."
            "get_raid_cooldown_remaining",
            return_value=0,
        ),
    ):

        result = challenge_raid_boss(
            character=character,
            session_id=session.pk,
            buff_codes=buffs,
            target_code=target,
        )

    session.refresh_from_db()

    return result


def run_campaign(
    session,
    players,
    route,
    seed,
    max_attempts,
):

    sim.require_isolation()

    if not session.is_test:
        raise RuntimeError("テスト召喚が必要です")

    if not players:
        raise ValueError("参加者が存在しません")

    if session.current_hp != session.max_hp:
        raise ValueError("新品の召喚が必要です")

    if session.parts.exclude(
        current_hp=F("max_hp")
    ).exists():
        raise ValueError("部位HPが初期状態ではありません")

    initial_hp = session.max_hp

    target_attempts = Counter()
    target_damage = Counter()
    phase_attempts = Counter()
    phase_damage = Counter()
    player_damage = defaultdict(int)

    events = []
    total_damage = 0
    zero_damage = 0
    survived = 0
    attempts = 0

    for index in range(max_attempts):

        if session.current_hp == 0:
            break

        row, character = players[
            index % len(players)
        ]

        phase = get_raid_phase(
            session.current_hp,
            session.max_hp,
        ).number

        target = choose_target(
            session,
            route,
        )

        buffs = choose_buffs(
            row["job"],
            phase,
        )

        before_hp = session.current_hp

        result = execute_attempt(
            character,
            session,
            buffs,
            target,
            seed + index,
        )

        damage = result["damage"]
        attempts += 1

        assert 0 <= damage <= before_hp

        assert (
            before_hp - damage
            == session.current_hp
        )

        assert result["phase"] == phase

        total_damage += damage

        target_attempts[target] += 1
        target_damage[target] += damage

        phase_attempts[phase] += 1
        phase_damage[phase] += damage

        player_damage[
            row["target_stage"]
        ] += damage

        zero_damage += int(damage == 0)

        survived += int(
            result["player_hp"] > 0
        )

        if target != "body":

            assert (
                result["part_hp_before"]
                - result["part_hp_after"]
                == damage
            )

        if result["part_broken"]:

            events.append({
                "event": "part_broken",
                "target": target,
                "attempt": attempts,
                "boss_hp": session.current_hp,
            })

        if result["boss_defeated"]:

            events.append({
                "event": "defeated",
                "attempt": attempts,
                "boss_hp": 0,
            })

            break

    assert total_damage == (
        initial_hp - session.current_hp
    )

    defeated = (
        session.status
        == RaidSession.Status.DEFEATED
    )

    assert defeated == (
        session.current_hp == 0
    )

    # 攻略終了時のDB台帳検証
    from django.db.models import Sum
    from .models import (
        RaidBattleHistory,
        RaidPartContribution,
    )

    participants = RaidParticipant.objects.filter(
        session=session
    )

    participant_totals = participants.aggregate(
        damage=Sum("total_damage"),
        attempts=Sum("attempt_count"),
    )

    assert (
        participant_totals["damage"] or 0
    ) == total_damage

    assert (
        participant_totals["attempts"] or 0
    ) == attempts

    histories = RaidBattleHistory.objects.filter(
        participant__session=session
    ).order_by("pk")

    assert histories.count() == attempts

    expected_hp = initial_hp
    history_damage = 0

    for history in histories.iterator():

        assert history.boss_hp_before == expected_hp

        assert (
            history.boss_hp_before
            - history.boss_hp_after
            == history.damage
        )

        expected_hp = history.boss_hp_after
        history_damage += history.damage

    assert expected_hp == session.current_hp
    assert history_damage == total_damage

    for part in session.parts.select_related("part"):

        code = part.part.code

        contribution = RaidPartContribution.objects.filter(
            session_part=part
        ).aggregate(
            damage=Sum("total_damage"),
            attempts=Sum("attack_count"),
        )

        actual_damage = part.max_hp - part.current_hp

        assert actual_damage == target_damage[code]

        assert (
            contribution["damage"] or 0
        ) == actual_damage

        assert (
            contribution["attempts"] or 0
        ) == target_attempts[code]

        assert (
            part.broken_at is not None
        ) == (part.current_hp == 0)

    if route == "A":

        assert session.parts.filter(
            current_hp=0
        ).count() == 0

    elif defeated:

        assert session.parts.filter(
            current_hp=0
        ).count() == 5

    return {
        "route": route,
        "seed": seed,
        "players": len(players),
        "defeated": defeated,
        "attempts": attempts,
        "damage": total_damage,
        "remaining_hp": session.current_hp,
        "zero_damage_rate": (
            zero_damage / attempts
            if attempts else 0
        ),
        "survival_rate": (
            survived / attempts
            if attempts else 0
        ),
        "target_attempts": dict(target_attempts),
        "target_damage": dict(target_damage),
        "phase_attempts": dict(phase_attempts),
        "phase_damage": dict(phase_damage),
        "player_damage": dict(player_damage),
        "broken_parts": session.parts.filter(
            current_hp=0
        ).count(),
        "events": events,
    }


def create_player(row, tactic="B"):
    """独立した測定用プレイヤーを作成・検証する。"""

    from uuid import uuid4

    from django.contrib.auth import get_user_model
    from django.db import transaction

    from apps.accounts.models import Character
    from apps.battle.models import SkillPreset
    from apps.inventory.models import OwnedEquipment

    from apps.battle.engine.character_stats import (
        get_character_base_combat_stat,
        get_character_battle_max_resource,
    )

    from apps.battle.skill_access import available_skills

    sim.require_isolation()

    with transaction.atomic():

        original = sim.prepare_profile(
            row, tactic
        )

        token = uuid4().hex[:16]

        User = get_user_model()

        user = User.objects.create(
            user_id=f"sim-{token}",
            email=f"{token}@example.invalid",
            signup_bonus_pending=False,
        )

        user.set_unusable_password()
        user.save(update_fields=["password"])

        fields = {
            field.attname: getattr(
                original, field.attname
            )
            for field in Character._meta.concrete_fields
            if not field.primary_key
            and field.name not in ("user", "name")
        }

        character = Character.objects.create(
            user=user,
            name=f"sim-{token}",
            **fields,
        )

        # 永久習得スキル
        character.permanent_skills.set(
            original.permanent_skills.all()
        )

        # 装備
        character.owned_equipments.all().delete()

        for item in original.owned_equipments.all():

            OwnedEquipment.objects.create(
                character=character,
                equipment=item.equipment,
                enhancement_level=item.enhancement_level,
                battle_power=item.battle_power,
                is_equipped=item.is_equipped,
                special_effect=item.special_effect,
            )

        # 戦術プリセット
        character.skill_presets.all().delete()

        for preset in original.skill_presets.all():

            skill = available_skills(character).get(
                pk=preset.skill_id
            )

            SkillPreset.objects.create(
                character=character,
                skill=skill,
                slot=preset.slot,
                use_count=preset.use_count,
            )

        character.refresh_from_db()

        # ==============================
        # 複製結果の検証
        # ==============================

        expected_skills = set(
            row.get("permanent_skill_codes", [])
        )

        actual_skills = set(
            character.permanent_skills.values_list(
                "code", flat=True
            )
        )

        if actual_skills != expected_skills:
            raise AssertionError(
                "永久習得スキルの複製不一致"
            )

        equipment_fields = (
            "equipment_id",
            "enhancement_level",
            "battle_power",
            "is_equipped",
            "special_effect",
        )

        def equipment_signature(target):

            return sorted(
                target.owned_equipments.values_list(
                    *equipment_fields
                )
            )

        if (
            equipment_signature(character)
            != equipment_signature(original)
        ):
            raise AssertionError(
                "装備の複製不一致"
            )

        expected_tactics = [
            (slot, code, uses)
            for slot, (code, uses) in enumerate(
                sim.profile_tactic(row, tactic), 1
            )
        ]

        actual_tactics = list(
            character.skill_presets
            .order_by("slot")
            .values_list(
                "slot", "skill__code", "use_count"
            )
        )

        if actual_tactics != expected_tactics:
            raise AssertionError(
                "戦術プリセットの複製不一致"
            )

        equipment_power = sum(
            character.owned_equipments.filter(
                is_equipped=True
            ).values_list(
                "battle_power", flat=True
            )
        )

        module = sim.baseline_module()

        actual_power = module.power(
            character,
            equipment_power,
        )

        if actual_power != row["power"]:
            raise AssertionError(
                "表示戦闘力の複製不一致"
            )

        actual_stats = {
            key: get_character_base_combat_stat(
                character, key
            )
            for key in sim.STAT_FIELDS[2:]
        }

        actual_stats.update({
            "max_hp": get_character_battle_max_resource(
                character, "hp"
            ),
            "max_mp": get_character_battle_max_resource(
                character, "mp"
            ),
        })

        # 現行エンジンで複製元の能力値を再評価する。
        # 旧combat_startは比較資料として保持する。
        expected_stats = {
            key: get_character_base_combat_stat(
                original, key
            )
            for key in sim.STAT_FIELDS[2:]
        }

        expected_stats.update({
            "max_hp": get_character_battle_max_resource(
                original, "hp"
            ),
            "max_mp": get_character_battle_max_resource(
                original, "mp"
            ),
        })

        if actual_stats != expected_stats:
            raise AssertionError(
                "戦闘開始時能力値の複製不一致: "
                f"expected={expected_stats}, "
                f"actual={actual_stats}"
            )

        return character
