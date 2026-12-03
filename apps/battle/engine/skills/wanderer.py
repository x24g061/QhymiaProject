import random

# ============================================================
# 放浪人スキル
# ============================================================

class WandererSkillsMixin:

    # ========================================================
    # 核心を突く
    # ========================================================

    def skill_strike_core(self):
        def roll_base_damage():
            multiplier = random.uniform(0.5, 1.0)
            strength = self.get_player_stat("strength")
            luck = self.get_player_stat("luck")
            return (strength + luck * 1.2) * multiplier

        self.player_physical_skill_hit(
            skill_name="核心を突く",
            base_damage=roll_base_damage,
            attribute="light",
        )


    # ========================================================
    # 一時休息
    # ========================================================

    def skill_short_rest(self):
        strength = self.get_player_stat(
            "strength"
        )

        heal_amount = max(
            1,
            int(strength * 0.5),
        )

        before_hp = min(
            self.player_hp,
            self.player_max_hp,
        )

        self.player_hp = before_hp

        self.player_hp = min(
            self.player_max_hp,
            self.player_hp + heal_amount,
        )

        actual_heal = max(
            0,
            self.player_hp - before_hp,
        )

        self.logs.append(
            f"一時休息！ "
            f"{self.character.name}のHPが"
            f"{actual_heal}回復！ "
            f"（HP {self.player_hp}"
            f"/{self.player_max_hp}）"
        )


    # ========================================================
    # 歩行者
    # ========================================================

    def skill_walker(self):
        self.walker_turns = 3

        self.logs.append(
            "歩行者！ "
            "3行動の間、"
            "AGI -30%、STR +20%、DEX +5%！"
        )


    # ========================================================
    # 蜃気楼
    # ========================================================

    def skill_mirage(self):
        self.mirage_active = True

        self.logs.append(
            "蜃気楼を発動！ "
            "攻撃が全体化された！"
        )
