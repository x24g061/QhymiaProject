from apps.battle.engine.gambler import GamblerCombatMixin
from apps.battle.combatants import EQUIPMENT_DEX_DEBUFF_RATE
from apps.battle.engine.calculations import UNATTRIBUTED, get_attribute_matchup
from apps.inventory.services import (
    get_equipment_special_multiplier,
)

# ============================================================
# BattleEngine 攻撃処理
# ============================================================

class BattleAttacksMixin(GamblerCombatMixin):

    def get_attack_equipment_multiplier(self, effect_code):
        return get_equipment_special_multiplier(self.character, effect_code)

    def get_target_skill_actor(self):
        return getattr(self.enemy_combatant, "skill_actor", None)

    def target_is_gambler(self):
        target = self.get_target_skill_actor()
        return (
            target is not None
            and target.is_gambler()
        )

    def get_target_defense_stat(self, stat_name):
        target = self.get_target_skill_actor()

        if target is not None and target.is_gambler():
            return target.get_effective_defense_stat(stat_name)

        return self.get_enemy_stat(stat_name)

    def adjust_target_hit_rate(self, hit_rate):
        target = self.get_target_skill_actor()
        if target is not None:
            if target.hide_turns > 0:
                hit_rate *= 0.90
            if target.stealth_active:
                hit_rate = max(50, hit_rate - 10)
        return hit_rate

    def apply_attack_attribute_modifiers(self, damage, attribute):
        target_attribute = self.enemy.attribute
        damage *= get_attribute_matchup(attribute, target_attribute)
        if (
            attribute not in UNATTRIBUTED
            and target_attribute not in UNATTRIBUTED
            and attribute == self.get_player_main_attribute()
        ):
            damage *= 1.15
        return damage

    def deal_target_damage(self, damage, magic=False, attribute="neutral"):
        """敵味方共通の被弾処理。反射・反撃から再反撃は発生させない。"""
        target = self.get_target_skill_actor()
        if target is not None:
            if magic:
                if target.frost_armor_turns > 0:
                    remaining_percent = 60 if get_attribute_matchup("water", attribute) > 1 else 70
                    damage = damage * remaining_percent / 100
            else:
                if target.steel_body_turns > 0:
                    damage *= 0.60
                if target.solid_stance_turns > 0:
                    damage *= 0.80
            damage = target.apply_player_received_damage_race_bonus(damage)
            damage *= target.get_attack_equipment_multiplier("damage_reduction")
        if target is not None and target.is_gambler():
            damage = target.apply_gambler_received_damage(damage)

            if damage == 0:
                return 0

        damage = max(1, int(damage))
        self.enemy_combatant.take_damage(damage)
        if target is not None and not getattr(self, "_is_counter_attack", False):
            if target.shadow_step_turns > 0 and self.player_hp > 0:
                reflected = max(1, int(damage * 0.40))
                self.player_combatant.take_damage(reflected)
                self.logs.append(
                    f"シャドウステップ！ {self.character.name}に"
                    f"{reflected}反射ダメージ！"
                )
            if (target.player_hp > 0 and self.player_hp > 0
                    and target.counter_stance_turns > 0
                    and target.counter_remaining > 0):
                target.counter_remaining -= 1
                target._is_counter_attack = True
                try:
                    target.player_physical_skill_hit(
                        skill_name="反撃",
                        base_damage=target.get_player_stat("strength") * 1.3,
                        attribute="neutral",
                    )
                finally:
                    target._is_counter_attack = False
        return damage

    # ========================================
    # 装備特殊能力：状態異常
    # ========================================

    def apply_equipment_status_effects(self):
        """
        攻撃命中時に装備の状態異常を抽選する。

        毒牙：0.5%で毒1行動
        痺れ刃：0.5%で麻痺1行動
        衰弱：5%でDEXを5%低下、1行動

        既存スキルの長い状態異常は
        短い効果で上書きしない。
        """

        if self.enemy_hp <= 0:
            return

        from apps.inventory.models import OwnedEquipment

        equipped_effects = set(
            OwnedEquipment.objects.filter(
                character=self.character,
                is_equipped=True,
                special_effect__in=[
                    "poison",
                    "paralysis",
                    "dex_down",
                ],
            ).values_list(
                "special_effect",
                flat=True,
            )
        )

        # ===== 毒牙 =====
        if (
            "poison" in equipped_effects
            and self.roll_percent(0.5)
        ):
            self.apply_target_debuff(
                "poison_turns", max(self.enemy_poison_turns, 1),
                f"{self.enemy.name}は装備の特殊能力で毒状態になった！",
            )

        # ===== 痺れ刃 =====
        if (
            "paralysis" in equipped_effects
            and self.roll_percent(0.5)
        ):
            self.apply_target_debuff(
                "paralysis_turns", 1,
                f"{self.enemy.name}は装備の特殊能力で麻痺状態になった！",
            )

        # ===== 衰弱 =====
        if (
            "dex_down" in equipped_effects
            and self.roll_percent(5)
        ):
            self.apply_target_debuff(
                "equipment_dex_debuff_rate", EQUIPMENT_DEX_DEBUFF_RATE,
                f"{self.enemy.name}は衰弱によりDEXが5%低下！",
            )

    def player_normal_attack(self):
        """プレイヤー通常攻撃。"""


        # ========================================================
        # 蜃気楼：通常攻撃
        # ========================================================

        if self.mirage_active:

            original_index = (
                self.current_enemy_index
            )

            target_indexes = (
                self.get_alive_enemy_indexes()
            )

            self.mirage_active = False

            self.logs.append(
                "蜃気楼の効果！ "
                "通常攻撃が敵全体になった！"
            )

            for index in target_indexes:

                if self.player_hp <= 0:
                    break

                if not (
                    self.enemy_combatants[index]
                    .is_alive()
                ):
                    continue

                self.current_enemy_index = index

                self.player_normal_attack()

            self.current_enemy_index = (
                original_index
            )

            return


        if getattr(self.character, "job", None) == "gambler":
            self.gambler_normal_attack()
            return

        hit_rate = self.calculate_hit_rate(
            attacker_dex=self.get_player_stat(
                "dexterity"
            ),
            defender_agi=self.get_enemy_stat("agility"),
        )

        hit_rate = self.adjust_target_hit_rate(hit_rate)
        if not self.target_is_gambler() and not self.roll_percent(hit_rate):

            self.logs.append(
                f"{self.character.name}の攻撃！ "
                "しかし外れた！"
            )

            return

        damage = self.calculate_physical_damage(
            strength=self.get_player_stat(
                "strength"
            ),
            defender_vit=self.get_target_defense_stat("vitality"),
        )

        # ===== クリティカル =====

        critical_rate = (
            self.calculate_critical_rate(
                attacker_luck=self.get_player_stat("luck"),
                defender_luck=self.get_enemy_stat("luck"),
            )
        )

        is_critical = self.roll_percent(
            critical_rate
        )

        if is_critical:

            critical_multiplier = (
                self.calculate_critical_multiplier(
                    self.get_player_stat("luck")
                )
            )

            damage *= critical_multiplier

        damage = self.apply_attack_attribute_modifiers(damage, "neutral")

        # ===== 睡眠中の被ダメージ補正 =====
        #
        # 睡眠中に通常攻撃を受けた場合も
        # ダメージ1.2倍。
        #
        # 攻撃後に睡眠解除。

        was_sleeping = (
            self.enemy_sleep_turns > 0
        )

        if was_sleeping:
            damage *= 1.20

        # ===== 種族による与ダメージ補正 =====

        damage = (
            self.apply_player_damage_race_bonus(
                damage
            )
        )
        # ===== 特殊能力：猛攻 =====
        damage *= self.get_attack_equipment_multiplier("physical_damage")
        # 最終的に整数化
        damage = max(
            1,
            int(damage),
        )

        damage = self.deal_target_damage(damage)
        if damage == 0:
            return

        # ===== 装備特殊能力：毒牙・痺れ刃 =====
        self.apply_equipment_status_effects()

        # ===== 睡眠解除 =====

        if was_sleeping:

            self.enemy_sleep_turns = 0

            self.logs.append(
                f"{self.enemy.name}は"
                "攻撃を受けて目を覚ました！"
            )

        if is_critical:

            self.logs.append(
                f"{self.character.name}の攻撃！ "
                f"クリティカル！ "
                f"{self.enemy.name}に"
                f"{damage}ダメージ！"
            )

        else:

            self.logs.append(
                f"{self.character.name}の攻撃！ "
                f"{self.enemy.name}に"
                f"{damage}ダメージ！"
            )

    def player_physical_skill_hit(
        self,
        skill_name,
        base_damage,
        attribute,
        hit_label=None,
        guaranteed_hit=False,
    ):
        """
        プレイヤーの物理スキル
        「1ヒット分」を処理する共通関数。
        命中後に基礎ダメージを抽選するスキルは base_damage に関数を渡せる。

        処理内容:
        1. 命中判定
        2. 敵VITによる物理防御
        3. クリティカル判定
        4. 属性相性
        5. 得意属性補正
        6. 最終ダメージ
        """

        # すでに敵を倒していた場合は何もしない
        if self.player_hp <= 0 or self.enemy_hp <= 0:
            return False

        # ログに表示する攻撃名
        #
        # hit_labelが指定されている場合、
        # 「ダブルパンチ 1撃目」などを表示できる。
        attack_name = (
            hit_label
            if hit_label is not None
            else skill_name
        )

        # ===== 命中判定 =====

        if not guaranteed_hit:

            hit_rate = self.calculate_hit_rate(
                attacker_dex=self.get_player_stat(
                    "dexterity"
                ),
                defender_agi=self.get_enemy_stat("agility"),
            )

            hit_rate = self.adjust_target_hit_rate(hit_rate)
            if not self.target_is_gambler() and not self.roll_percent(hit_rate):

                self.logs.append(
                    f"{attack_name}！ "
                    "しかし攻撃は外れた！"
                )

                return False

        # ===== 物理防御 =====
        #
        # 物理ダメージ:
        #
        # 基礎ダメージ
        # - 敵VIT ×0.5

        damage = (
            (base_damage() if callable(base_damage) else base_damage)
            - self.get_target_defense_stat("vitality") * 0.5
        )

        damage = max(
            1,
            damage,
        )

        # ===== クリティカル =====

        luck = self.get_player_stat(
            "luck"
        )

        critical_rate = (
            self.calculate_critical_rate(
                attacker_luck=luck,
                defender_luck=self.get_enemy_stat("luck"),
            )
        )

        is_critical = self.roll_percent(
            critical_rate
        )

        if is_critical:

            damage *= (
                self.calculate_critical_multiplier(
                    luck
                )
            )

        damage = self.apply_attack_attribute_modifiers(damage, attribute)

        # ===== 睡眠中の被ダメージ補正 =====
        #
        # 睡眠中に直接攻撃を受けた場合、
        # その攻撃のダメージは1.2倍。
        #
        # ダメージを受けた後に睡眠解除。

        was_sleeping = (
            self.enemy_sleep_turns > 0
        )

        if was_sleeping:
            damage *= 1.20

        # ===== 種族による与ダメージ補正 =====

        damage = (
            self.apply_player_damage_race_bonus(
                damage
            )
        )
        # ===== 特殊能力：猛攻 =====

        damage *= self.get_attack_equipment_multiplier("physical_damage")

        # ===== 最終ダメージ =====

        damage = max(
            1,
            int(damage),
        )

        damage = self.deal_target_damage(damage)
        if damage == 0:
            return False

        # ===== 装備特殊能力：毒牙・痺れ刃 =====
        self.apply_equipment_status_effects()

        # ===== 戦闘ログ =====

        if is_critical:

            self.logs.append(
                f"{attack_name}！ "
                f"クリティカル！ "
                f"{self.enemy.name}に"
                f"{damage}ダメージ！"
            )

        else:

            self.logs.append(
                f"{attack_name}！ "
                f"{self.enemy.name}に"
                f"{damage}ダメージ！"
            )

        # ===== 睡眠解除 =====

        if was_sleeping:

            self.enemy_sleep_turns = 0

            self.logs.append(
                f"{self.enemy.name}は"
                "攻撃を受けて目を覚ました！"
            )

        # 攻撃が命中したことを返す
        return True


    def player_magic_skill_hit(
        self,
        skill_name,
        base_damage,
        attribute,
        hit_label=None,
        ignore_magic_defense=False,
    ):
        """
        プレイヤーの魔法スキル
        「1ヒット分」を処理する共通関数。

        処理内容:
        1. 命中判定
        2. 敵INTによる魔法防御
        3. 属性相性
        4. 得意属性補正
        5. 睡眠中のダメージ補正
        6. 最終ダメージ

        魔法攻撃は現時点では
        クリティカル判定を行わない。
        """

        # すでに敵を倒していた場合
        if self.player_hp <= 0 or self.enemy_hp <= 0:
            return False

        # ログ表示名
        attack_name = (
            hit_label
            if hit_label is not None
            else skill_name
        )

        # ============================
        # 命中判定
        # ============================

        hit_rate = self.calculate_hit_rate(
            attacker_dex=self.get_player_stat(
                "dexterity"
            ),
            defender_agi=self.get_enemy_stat("agility"),
        )

        hit_rate = self.adjust_target_hit_rate(hit_rate)
        if not self.target_is_gambler() and not self.roll_percent(hit_rate):

            self.logs.append(
                f"{attack_name}！ "
                "しかし攻撃は外れた！"
            )

            return False

        # ============================
        # 魔法防御
        # ============================
        #
        # 通常の魔法:
        #
        # 基礎ダメージ
        # - 敵INT ×0.3
        #
        # メギドなど、
        # 防御無視スキルの場合は引かない。

        damage = base_damage

        if not ignore_magic_defense:
            damage -= (
                self.get_target_defense_stat("intelligence")
                * 0.3
            )

        damage = max(
            1,
            damage,
        )

        damage = self.apply_attack_attribute_modifiers(damage, attribute)

        # ============================
        # 睡眠中
        # ============================
        #
        # 睡眠中に攻撃された場合
        # ダメージ1.2倍。
        #
        # 攻撃後に目を覚ます。

        was_sleeping = (
            self.enemy_sleep_turns > 0
        )

        if was_sleeping:
            damage *= 1.20

        # ===== 種族による与ダメージ補正 =====

        damage = (
            self.apply_player_damage_race_bonus(
                damage
            )
        )

        # ===== 特殊能力：魔導 =====

        damage *= self.get_attack_equipment_multiplier("magic_damage")

        # ============================
        # 最終ダメージ
        # ============================

        damage = max(
            1,
            int(damage),
        )

        damage = self.deal_target_damage(damage, magic=True, attribute=attribute)
        if damage == 0:
            return False

        # ===== 装備特殊能力：毒牙・痺れ刃 =====
        self.apply_equipment_status_effects()

        self.logs.append(
            f"{attack_name}！ "
            f"{self.enemy.name}に"
            f"{damage}ダメージ！"
        )

        # 睡眠解除
        if was_sleeping:

            self.enemy_sleep_turns = 0

            self.logs.append(
                f"{self.enemy.name}は"
                "攻撃を受けて目を覚ました！"
            )

        return True


    # ========================================================
    # 敵行動
    # ========================================================

    def enemy_attack(self):
        """敵の通常攻撃。"""

        # ===== 命中率 =====

        hit_rate = self.calculate_hit_rate(
            attacker_dex=self.get_enemy_stat("dexterity"),
            defender_agi=self.get_player_stat(
                "agility"
            ),
        )

        # ===== ハイド =====
        #
        # ハイド中は敵の命中率を10%低下。

        if self.hide_turns > 0:
            hit_rate *= 0.90

        # ===== ステルス =====
        #
        # 回避率+10%
        # ＝敵の命中率を10ポイント低下。
        #
        # 最終回避率は最大50%なので、
        # 命中率は最低50%まで。

        if self.stealth_active:

            hit_rate -= 10

            hit_rate = max(
                50,
                hit_rate,
            )

        # ===== 命中判定 =====
        if not self.is_gambler() and not self.roll_percent(hit_rate):

            self.logs.append(
                f"{self.enemy.name}の攻撃！ "
                "しかし外れた！"
            )

            return

        damage = self.calculate_physical_damage(
            strength=self.enemy.strength,
            defender_vit=self.get_effective_defense_stat("vitality"),
        )

        critical_rate = (
            self.calculate_critical_rate(
                attacker_luck=self.get_enemy_stat("luck"),
                defender_luck=self.get_player_stat("luck"),
            )
        )

        is_critical = self.roll_percent(
            critical_rate
        )

        if is_critical:

            damage *= (
                self.calculate_critical_multiplier(
                    self.get_enemy_stat("luck")
                )
            )

        # ===== 鋼の体 =====
        #
        # 敵の通常攻撃は物理なので
        # 40%軽減する。

        if self.steel_body_turns > 0:

            damage *= 0.60

            self.logs.append(
                "「鋼の体」で"
                "物理ダメージを40%軽減！"
            )

        # ===== 盤石の構え =====

        if self.solid_stance_turns > 0:

            damage *= 0.80

            self.logs.append(
                "「盤石の構え」で"
                "物理ダメージを20%軽減！"
            )

        # ===== 種族による被ダメージ補正 =====

        damage = (
            self.apply_player_received_damage_race_bonus(
                damage
            )
        )

        # ===== 特殊能力：堅守 =====

        damage *= get_equipment_special_multiplier(
            self.character,
            "damage_reduction",
        )

        damage = max(
            1,
            int(damage),
        )

        if self.is_gambler():
            damage = self.apply_gambler_received_damage(damage)

            if damage == 0:
                return

        self.player_combatant.take_damage(damage)

        # ===== シャドウステップ =====
        #
        # 自分は通常通りダメージを受ける。
        # そのダメージの40%を敵へ返す。

        if (
            self.shadow_step_turns > 0
            and self.enemy_hp > 0
        ):

            reflect_damage = max(
                1,
                int(
                    damage * 0.40
                ),
            )

            self.enemy_combatant.take_damage(reflect_damage)

            self.logs.append(
                "シャドウステップ！ "
                f"{self.enemy.name}に"
                f"{reflect_damage}反射ダメージ！"
            )

        # ===== 反撃の構え =====

        should_counter = (
            self.player_hp > 0
            and self.enemy_hp > 0
            and self.counter_stance_turns > 0
            and self.counter_remaining > 0
        )

        if is_critical:

            self.logs.append(
                f"{self.enemy.name}の攻撃！ "
                f"クリティカル！ "
                f"{self.character.name}に"
                f"{damage}ダメージ！"
            )

        else:

            self.logs.append(
                f"{self.enemy.name}の攻撃！ "
                f"{self.character.name}に"
                f"{damage}ダメージ！"
            )

        if should_counter:

            self.counter_remaining -= 1

            strength = self.get_player_stat(
                "strength"
            )

            base_damage = (
                strength * 1.3
            )

            self.logs.append(
                f"{self.character.name}が反撃！"
            )

            self.player_physical_skill_hit(
                skill_name="反撃",
                base_damage=base_damage,
                attribute="neutral",
            )


    # ========================================================
    # 生存中の敵index
    # ========================================================

    def get_alive_enemy_indexes(self):
        """
        生存している敵のindex一覧を返す。
        """

        return [
            index
            for index, enemy
            in enumerate(
                self.enemy_combatants
            )
            if enemy.is_alive()
        ]


    # ========================================================
    # 物理全体攻撃
    # ========================================================

    def player_physical_skill_hit_all(
        self,
        skill_name,
        base_damage,
        attribute,
    ):
        """
        生存している敵全員へ
        物理スキルを1回ずつ当てる。
        """

        original_index = (
            self.current_enemy_index
        )

        alive_indexes = (
            self.get_alive_enemy_indexes()
        )

        for index in alive_indexes:

            self.current_enemy_index = index

            self.player_physical_skill_hit(
                skill_name=skill_name,
                base_damage=base_damage,
                attribute=attribute,
            )

        # 元々狙っていた敵へ戻す
        self.current_enemy_index = (
            original_index
        )


    # ========================================================
    # 魔法全体攻撃
    # ========================================================

    def player_magic_skill_hit_all(
        self,
        skill_name,
        base_damage,
        attribute,
    ):
        """
        生存している敵全員へ
        魔法スキルを1回ずつ当てる。
        """

        original_index = (
            self.current_enemy_index
        )

        alive_indexes = (
            self.get_alive_enemy_indexes()
        )

        for index in alive_indexes:

            self.current_enemy_index = index

            self.player_magic_skill_hit(
                skill_name=skill_name,
                base_damage=base_damage,
                attribute=attribute,
            )

        self.current_enemy_index = (
            original_index
        )
