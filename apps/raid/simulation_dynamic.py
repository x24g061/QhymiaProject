"""育成段階連動型補正の比較測定専用。"""

from apps.battle.engine.character_stats import (
    get_character_base_combat_stat,
)

from .engine import RaidBattleEngine
from .balance import RAID_BASE_STAT_PERCENT


MODES = {
    "E1": (50, 400, 1000),
    "E2": (150, 1200, 3000),
    "E3": (300, 2400, 10000),
}


def diminishing_boost(value, multiplier, k):

    value = max(0, value)

    if multiplier < 1 or k <= 0:
        raise ValueError("補正条件が不正です")

    return (
        value
        + (multiplier - 1)
        * k * value / (k + value)
    )


class DynamicRaidEngine(RaidBattleEngine):

    MODE = "E2"

    def get_player_base_stat(self, stat_name):

        stat_k, _, _ = MODES[self.MODE]

        base = getattr(
            self, "_base_stats", {}
        ).get(stat_name)

        if base is None:

            base = get_character_base_combat_stat(
                self.character,
                stat_name,
            )

        multiplier = (
            RAID_BASE_STAT_PERCENT.get(
                stat_name, 100
            ) / 100
        )

        boosted = diminishing_boost(
            base,
            multiplier,
            stat_k,
        )

        buff_percent = self.buff_effects.get(
            f"{stat_name}_percent",
            100,
        )

        return boosted * buff_percent / 100

    def get_player_max_hp(self):

        _, hp_k, _ = MODES[self.MODE]

        base_hp = super(
            RaidBattleEngine, self
        ).get_player_max_hp()

        boosted = diminishing_boost(
            base_hp,
            10,
            hp_k,
        )

        return max(
            1,
            int(
                boosted
                * self.buff_effects["max_hp_percent"]
                / 100
            ),
        )

    def deal_target_damage(
        self,
        damage,
        magic=False,
    ):

        if self.enemy_hp <= 0:
            return 0

        _, _, damage_k = MODES[self.MODE]

        boosted = diminishing_boost(
            max(0, int(damage)),
            100,
            damage_k,
        )

        damage = max(
            1,
            int(boosted)
            * self.buff_effects["damage_percent"]
            * self.part_effects["damage_taken_percent"]
            // 10000,
        )

        if self.shield_hits > 0:

            self.shield_hits -= 1

            damage = max(
                1,
                damage * 30 // 100,
            )

            self.logs.append(
                "理外結界によりダメージが軽減された！"
            )

        damage = min(
            self.enemy_hp,
            damage,
        )

        self.enemy_hp -= damage

        return damage
