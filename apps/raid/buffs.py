from dataclasses import dataclass


REQUIRED_BUFF_COUNT = 3

MIN_GUARANTEED_ACTIONS = 2
MAX_PLAYER_ACTIONS = 30


class RaidBuffError(ValueError):
    pass


@dataclass(frozen=True)
class RaidBuff:

    code: str
    name: str
    category: str
    description: str


DIVINE_GAMBLE = RaidBuff(
    "divine_gamble", "神々への賭博", "ギャンブラー専用",
    "3枠使用。オールインの勝利で10倍、JACKPOTで125倍攻撃して連鎖抽選。初回敗北で即死。",
)


RAID_BUFFS = {

    "war_god": RaidBuff(
        code="war_god",
        name="戦神の加護",
        category="attack",
        description="STRが2倍になる。",
    ),

    "magic_god": RaidBuff(
        code="magic_god",
        name="魔神の祝福",
        category="attack",
        description="INTが2倍になる。",
    ),

    "godspeed": RaidBuff(
        code="godspeed",
        name="神速の刻印",
        category="speed",
        description="AGIが1.5倍になり、命中率が15ポイント上昇する。",
    ),

    "immortal_body": RaidBuff(
        code="immortal_body",
        name="不滅の肉体",
        category="defense",
        description="最大HPとVITが2倍になる。",
    ),

    "abyss_eye": RaidBuff(
        code="abyss_eye",
        name="深淵の眼",
        category="attack",
        description="敵の物理・魔法防御力を25%無視する。",
    ),

    "fortune": RaidBuff(
        code="fortune",
        name="運命の寵愛",
        category="special",
        description="クリティカル率が30ポイント上昇し、会心威力が1.2倍になる。",
    ),

    "life_cycle": RaidBuff(
        code="life_cycle",
        name="生命の循環",
        category="heal",
        description="自身の行動終了時に最大HPの5%回復する。",
    ),

    "limit_break": RaidBuff(
        code="limit_break",
        name="限界突破",
        category="attack",
        description="最終与ダメージが1.2倍になる。",
    ),

    "soul_echo": RaidBuff(
        code="soul_echo",
        name="魂の残響",
        category="special",
        description="死亡時に一度だけHP全回復で復活する。",
    ),
}


# ========================================
# バフ選択の検証
# ========================================

def validate_raid_buffs(buff_codes):

    if not isinstance(buff_codes, (list, tuple)):
        raise RaidBuffError(
            "バフの指定形式が不正です。"
        )

    if tuple(buff_codes) == (DIVINE_GAMBLE.code,):
        return tuple(buff_codes)

    if len(buff_codes) != REQUIRED_BUFF_COUNT:
        raise RaidBuffError(
            "バフは3種類選択してください。"
        )

    if any(
        not isinstance(code, str)
        or code not in RAID_BUFFS
        for code in buff_codes
    ):
        raise RaidBuffError(
            "存在しないバフが選択されています。"
        )

    if len(set(buff_codes)) != REQUIRED_BUFF_COUNT:
        raise RaidBuffError(
            "同じバフは複数選択できません。"
        )

    return tuple(buff_codes)


# ========================================
# 選択されたバフの効果
# ========================================

def get_raid_buff_effects(buff_codes):

    selected = set(
        validate_raid_buffs(buff_codes)
    )

    return {

        "strength_percent":
            200 if "war_god" in selected else 100,

        "intelligence_percent":
            200 if "magic_god" in selected else 100,

        "agility_percent":
            150 if "godspeed" in selected else 100,

        "vitality_percent":
            200 if "immortal_body" in selected else 100,

        "max_hp_percent":
            200 if "immortal_body" in selected else 100,

        "defense_ignore_percent":
            25 if "abyss_eye" in selected else 0,

        "critical_rate_bonus":
            30 if "fortune" in selected else 0,

        "hit_rate_bonus":
            15 if "godspeed" in selected else 0,

        "critical_damage_percent":
            120 if "fortune" in selected else 100,

        "heal_per_action_percent":
            5 if "life_cycle" in selected else 0,

        "damage_percent":
            120 if "limit_break" in selected else 100,

        "revive_count":
            1 if "soul_echo" in selected else 0,

    }


def validate_character_buffs(character, buff_codes):
    selected = validate_raid_buffs(buff_codes)
    if DIVINE_GAMBLE.code in selected and character.job != "gambler":
        raise RaidBuffError("神々への賭博はギャンブラー専用です。")
    return selected


def get_raid_buff_choices(job=None):
    choices = list(RAID_BUFFS.values())
    if job == "gambler":
        choices.append(DIVINE_GAMBLE)
    return choices


# ========================================
# 戦闘用能力値へのバフ適用
# ========================================

def apply_raid_stat_buffs(base_stats, buff_codes):

    effects = get_raid_buff_effects(buff_codes)

    stats = dict(base_stats)

    for field in (
        "strength",
        "intelligence",
        "agility",
        "vitality",
        "max_hp",
    ):

        if field in stats:

            stats[field] = (
                stats[field]
                * effects[f"{field}_percent"]
                // 100
            )

    return stats
