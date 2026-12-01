from dataclasses import dataclass

from .buffs import (
    MIN_GUARANTEED_ACTIONS,
    MAX_PLAYER_ACTIONS,
    get_raid_buff_effects,
)


@dataclass
class RaidProtection:

    player_actions: int = 0
    skipped_actions: int = 0
    revive_remaining: int = 0
    heal_per_action_percent: int = 0

    @classmethod
    def from_buffs(cls, buff_codes):

        effects = get_raid_buff_effects(buff_codes)

        return cls(
            revive_remaining=effects["revive_count"],
            heal_per_action_percent=effects[
                "heal_per_action_percent"
            ],
        )

    @property
    def completed_actions(self):
        return self.player_actions - self.skipped_actions

    @property
    def is_protected(self):

        return (
            self.completed_actions
            < MIN_GUARANTEED_ACTIONS
        )

    @property
    def action_limit_reached(self):

        return (
            self.player_actions
            >= MAX_PLAYER_ACTIONS
        )

    def resolve_lethal_damage(self, hp, max_hp):

        # 生存している場合
        if hp > 0:
            return min(hp, max_hp), None

        # 最低行動保証
        if self.is_protected:
            return 1, "divine_protection"

        # 魂の残響
        if self.revive_remaining > 0:

            self.revive_remaining -= 1

            return max_hp, "soul_echo"

        # 通常の死亡
        return 0, None

    def finish_action(self, hp, max_hp, *, acted=True):

        if self.action_limit_reached:
            raise ValueError(
                "最大行動回数に達しています。"
            )

        self.player_actions += 1

        if not acted:
            self.skipped_actions += 1
            return max(0, hp), 0

        # 死亡している場合は回復しない
        if hp <= 0:
            return 0, 0

        heal = (
            max_hp
            * self.heal_per_action_percent
            // 100
        )

        after_hp = min(
            max_hp,
            hp + heal,
        )

        return after_hp, after_hp - hp
