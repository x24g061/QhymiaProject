import random


DICE_ROLL_MULTIPLIERS = (
    0.0, 0.5, 1.0, 1.5, 2.5, 4.0
)


class GamblerSkillsMixin:

    def gambler_self_damage(self, ratio):
        damage = min(
            self.player_hp,
            max(1, int(self.player_max_hp * ratio)),
        )

        self.player_hp -= damage

        self.logs.append(
            f"{self.character.name}は"
            f"{damage}の自傷ダメージを受けた！"
        )

        return damage

    # ==========================================
    # ダイスロール
    # ==========================================

    def skill_dice_roll(self):
        multiplier = random.choice(
            DICE_ROLL_MULTIPLIERS
        )

        self.logs.append(
            f"ダイスロール！ {multiplier:g}倍！"
        )

        return self.gambler_damage(
            multiplier,
            "ダイスロール",
        )

    # ==========================================
    # コイントス
    # ==========================================

    def skill_coin_toss(self):
        if random.random() < 0.5:
            before = self.player_hp

            self.player_hp = min(
                self.player_max_hp,
                self.player_hp + max(
                    1,
                    int(self.player_max_hp * 0.30),
                ),
            )

            healed = self.player_hp - before

            self.logs.append(
                f"コイントス！ 表！ "
                f"HPが{healed}回復！"
            )
        else:
            self.logs.append(
                "コイントス！ 裏！"
            )
            self.gambler_self_damage(0.10)

    # ==========================================
    # ロシアンルーレット
    # ==========================================

    def skill_russian_roulette(self):
        roll = random.random()

        if roll < 0.20:
            self.logs.append(
                "ロシアンルーレット！ 暴発！"
            )
            self.gambler_self_damage(0.20)
            return 0

        if roll < 0.40:
            self.logs.append(
                "ロシアンルーレット！ 不発！"
            )
            return 0

        if roll < 0.85:
            multiplier = 2.0
        else:
            multiplier = 6.0

        return self.gambler_damage(
            multiplier,
            "ロシアンルーレット",
        )

    # ==========================================
    # ダブルアップ
    # ==========================================

    def skill_double_up(self):
        successes = 0

        for attempt in range(4):
            if random.random() >= 0.5:
                self.logs.append(
                    f"ダブルアップ！ "
                    f"{attempt + 1}回目で失敗！"
                )
                break

            successes += 1

            self.logs.append(
                f"ダブルアップ！ "
                f"{successes}連続成功！"
            )

        multiplier = (
            0 if successes == 0
            else 2 ** (successes - 1)
        )

        self.logs.append(
            f"最終攻撃倍率：{multiplier}倍！"
        )

        return self.gambler_damage(
            multiplier,
            "ダブルアップ",
        )

    # ==========================================
    # オールイン
    # ==========================================

    def skill_all_in(self):
        if getattr(self, "gambler_all_in_used", False):
            self.logs.append(
                "オールインはこの戦闘で使用済み！"
            )
            return 0

        self.gambler_all_in_used = True

        roll = random.random()

        if roll < 0.32:
            self.logs.append(
                "オールイン！ 敗北！ "
                "すべてを失った！"
            )

            self.gambler_all_in_fatal = True
            self.resurrection_active = False

            # 実際の戦闘キャラクターの復活効果も解除
            combatant = getattr(
                self, "player_combatant", None
            )

            if combatant is not None:
                combatant.resurrection_active = False

            self.player_hp = 0

            return 0

        if roll < 0.58:
            self.logs.append(
                "オールイン！ 引き分け！"
            )
            return 0

        if roll < 0.93:
            self.logs.append(
                "オールイン！ 勝利！ 3倍攻撃！"
            )
            multiplier = 3.0
        else:
            self.logs.append(
                "ALL IN - JACKPOT！！！ "
                "18倍攻撃！！！"
            )
            multiplier = 18.0

        return self.gambler_damage(
            multiplier,
            "オールイン",
        )
