import random

from apps.battle.engine.gambler_balance import (
    GamblerRatios,
)


# 運命の賭博：攻撃倍率と抽選確率
GAMBLER_ATTACK_MULTIPLIERS = (
    (0.0, 15),
    (0.5, 20),
    (1.0, 30),
    (1.5, 20),
    (2.5, 10),
    (4.0, 5),
)


def roll_gambler_attack_multiplier():
    return random.choices(
        [multiplier for multiplier, _ in GAMBLER_ATTACK_MULTIPLIERS],
        weights=[
            weight for _, weight in GAMBLER_ATTACK_MULTIPLIERS
        ],
        k=1,
    )[0]



# 運命の賭博：防御倍率と抽選確率
GAMBLER_DEFENSE_MULTIPLIERS = (
    (0.0, 5),
    (0.7, 15),
    (0.9, 20),
    (1.0, 35),
    (1.3, 20),
    (1.5, 5),
)

GAMBLER_ATTACK_RATIO = 1.00
GAMBLER_PHYSICAL_DEFENSE_RATIO = 0.30
GAMBLER_MAGIC_DEFENSE_RATIO = 0.30
GAMBLER_INITIATIVE_RATIO = 0.50


def roll_gambler_defense_multiplier():
    return random.choices(
        [multiplier for multiplier, _ in GAMBLER_DEFENSE_MULTIPLIERS],
        weights=[
            weight for _, weight in GAMBLER_DEFENSE_MULTIPLIERS
        ],
        k=1,
    )[0]


class GamblerCombatMixin:

    def get_active_gambler_ratios(self):
        """戦闘開始時に決定した補正倍率を取得する。"""

        ratios = getattr(self, "gambler_ratios", None)

        if ratios is not None:
            return ratios

        # 初期化を省略する既存の単体テスト用。
        return GamblerRatios(
            GAMBLER_ATTACK_RATIO,
            GAMBLER_INITIATIVE_RATIO,
            GAMBLER_PHYSICAL_DEFENSE_RATIO,
        )

    def get_effective_initiative_stat(self):
        """行動ゲージ計算専用の能力値。"""
        if getattr(self.character, "job", None) == "gambler":
            return (
                self.get_player_stat("luck")
                * self.get_active_gambler_ratios().initiative
            )

        return self.get_player_stat("agility")



    def is_gambler(self):
        return getattr(self.character, "job", None) == "gambler"

    def get_effective_defense_stat(self, stat_name):
        """物理・魔法防御専用の参照値。"""

        if self.is_gambler():
            defense = self.get_active_gambler_ratios().defense

            ratios = {
                "vitality": defense,
                "intelligence": defense,
            }

            if stat_name in ratios:
                return (
                    self.get_player_stat("luck")
                    * ratios[stat_name]
                )

        return self.get_player_stat(stat_name)

    def apply_gambler_received_damage(self, damage):
        """ギャンブラー専用の被ダメージ抽選。"""

        if not self.is_gambler():
            return damage

        multiplier = roll_gambler_defense_multiplier()

        self.logs.append(
            f"運命の賭博！ 防御倍率 {multiplier:g}倍！"
        )

        if multiplier == 0:
            self.logs.append(
                f"{self.character.name}は攻撃を完全回避した！"
            )
            return 0

        return max(1, int(damage * multiplier))

    def gambler_normal_attack(self):
        """ギャンブラー専用の通常攻撃。"""

        multiplier = roll_gambler_attack_multiplier()

        self.logs.append(
            f"運命の賭博！ 攻撃倍率 {multiplier:g}倍！"
        )

        self.gambler_damage(
            multiplier=multiplier,
            attack_name="通常攻撃",
        )

    def get_gambler_attack_luck(self):
        return self.get_player_stat("luck")

    def gambler_damage(self, multiplier, attack_name):
        """LUK依存のギャンブラー専用攻撃処理。"""

        if self.player_hp <= 0 or self.enemy_hp <= 0:
            return 0

        if multiplier <= 0:
            self.logs.append(
                f"{attack_name}！ ハズレ！ ダメージなし！"
            )
            return 0

        luck = self.get_gambler_attack_luck()
        if hasattr(self, "get_target_defense_stat"):
            enemy_vit = self.get_target_defense_stat("vitality")
        else:
            enemy_vit = self.get_enemy_stat("vitality")

        base_damage = max(
            1,
            luck * self.get_active_gambler_ratios().attack
            - enemy_vit * 0.5,
        )

        damage = base_damage * multiplier

        was_sleeping = self.enemy_sleep_turns > 0

        if was_sleeping:
            damage *= 1.20

        damage = self.apply_player_damage_race_bonus(damage)

        damage *= self.get_attack_equipment_multiplier(
            "physical_damage"
        )

        damage = self.deal_target_damage(
            max(1, int(damage))
        )

        if damage == 0:
            return 0

        self.apply_equipment_status_effects()

        if was_sleeping:
            self.enemy_sleep_turns = 0
            self.logs.append(
                f"{self.enemy.name}は攻撃を受けて目を覚ました！"
            )

        self.logs.append(
            f"{self.character.name}の{attack_name}！ "
            f"{self.enemy.name}に{damage}ダメージ！"
        )

        return damage
