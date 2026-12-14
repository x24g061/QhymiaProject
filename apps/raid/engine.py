import random

from types import SimpleNamespace

from apps.battle.services import BattleEngine

from apps.battle.engine.character_stats import (
    get_character_base_combat_stat,
)

from apps.battle.initiative import (
    calculate_gauge_gain,
    action_priority,
)

from apps.battle.timeline import (
    exploration_turn_snapshot,
)

from apps.battle.engine.gambler_balance import get_luck_components
from .gambler_balance import attack_bonus
from .buffs import (
    DIVINE_GAMBLE,
    validate_character_buffs,
    get_raid_buff_effects,
)

from .protection import RaidProtection

from .phases import (
    get_raid_phase,
    get_available_raid_skills,
    get_effective_boss_stats,
)

from .part_effects import (
    get_part_effects,
    is_part_attackable,
)

from .skills import RAID_SKILLS

from .balance import (
    boost_raid_stat,
    boost_raid_hp,
    boost_raid_damage,
    RAID_BOSS_DEFENSE_PERCENT,
    calculate_raid_player_gauge_gain,
    scale_raid_boss_damage,
)


def divine_gamble_roll():
    return random.random()


class RaidBattleEngine(BattleEngine):

    MAX_LOOPS = 3000

    def __init__(
        self,
        character,
        session,
        buff_codes,
        target_part=None,
    ):

        self.raid_session = session
        self.shield_penetration = 0
        self.gambler_attack_bonus = (
            attack_bonus(*get_luck_components(character))
            if character.job == "gambler" else 0
        )

        self.buff_codes = validate_character_buffs(
            character, buff_codes
        )

        self.buff_effects = get_raid_buff_effects(
            self.buff_codes
        )

        self.protection = RaidProtection.from_buffs(
            self.buff_codes
        )

        self.part_effects = get_part_effects(
            session
        )

        self.phase = get_raid_phase(
            session.current_hp,
            session.max_hp,
        )

        self.boss_stats = get_effective_boss_stats(
            session
        )

        if session.status != "active":
            raise ValueError(
                "レイドボスは召喚されていません。"
            )

        if session.current_hp <= 0:
            raise ValueError(
                "レイドボスは討伐済みです。"
            )

        self.target_part = target_part

        if target_part is not None:

            if target_part.session_id != session.pk:
                raise ValueError(
                    "攻撃対象が不正です。"
                )

            if not is_part_attackable(target_part):
                raise ValueError(
                    "攻撃できない部位です。"
                )

            target_hp = min(
                target_part.current_hp,
                session.current_hp,
            )

            target_max_hp = target_part.max_hp

            target_name = (
                f"{session.boss.name}"
                f"（{target_part.part.name}）"
            )

        else:

            target_hp = session.current_hp
            target_max_hp = session.max_hp
            target_name = session.boss.name

        self.initial_target_hp = target_hp

        self.shield_hits = 0
        self.chrono_ticks = 0
        self.eclipse_pending = False
        self.enemy_action_count = 0
        self._has_run = False

        # 既存エンジンに渡す戦闘専用の敵データ。
        # Enemyテーブルには保存しない。

        enemy = SimpleNamespace(
            name=target_name,
            max_hp=target_max_hp,
            max_mp=session.max_mp,
            attribute="neutral",
            is_boss=False,
            max_stamina=None,
            **self.boss_stats,
        )

        super().__init__(
            character=character,
            enemies=enemy,
            floor=1,
            starting_stamina=character.max_stamina,
        )

        # 戦闘中だけHP・MP・STを全回復
        self.player_combatant.max_hp = self.player_max_hp
        self.player_combatant.max_mp = self.player_max_mp

        self.player_hp = self.player_max_hp
        self.player_mp = self.player_max_mp

        self.enemy_hp = target_hp

        # 装備・職業補正済みの基本能力値を保持する。
        self._base_stats = {
            field: get_character_base_combat_stat(
                character, field
            )
            for field in (
                "strength",
                "intelligence",
                "dexterity",
                "agility",
                "vitality",
                "luck",
            )
        }

    # ========================================
    # プレイヤー能力値
    # ========================================

    def get_player_base_stat(self, stat_name):

        base = getattr(
            self, "_base_stats", {}
        ).get(stat_name)

        if base is None:
            base = get_character_base_combat_stat(
                self.character,
                stat_name,
            )

        percent = self.buff_effects.get(
            f"{stat_name}_percent",
            100,
        )

        return (
            boost_raid_stat(base, stat_name)
            * percent
            / 100
        )

    def get_player_max_hp(self):

        hp = super().get_player_max_hp()

        return max(
            1,
            int(
                boost_raid_hp(hp)
                * self.buff_effects["max_hp_percent"]
                / 100
            ),
        )

    # ========================================
    # 敵の防御力無視
    # ========================================

    def get_enemy_stat(
        self,
        stat_name,
        combatant=None,
    ):

        value = super().get_enemy_stat(
            stat_name,
            combatant,
        )

        if stat_name in (
            "vitality",
            "intelligence",
        ):

            ignore = self.buff_effects[
                "defense_ignore_percent"
            ]

            value *= (
                RAID_BOSS_DEFENSE_PERCENT
                * (100 - ignore)
                / 10000
            )

        return value

    # ========================================
    # クリティカル率補正
    # ========================================

    def adjust_target_hit_rate(self, hit_rate):

        rate = super().adjust_target_hit_rate(
            hit_rate
        )

        return min(
            99,
            rate + self.buff_effects["hit_rate_bonus"],
        )

    def calculate_critical_multiplier(self, luck):

        multiplier = (
            super().calculate_critical_multiplier(luck)
        )

        return (
            multiplier
            * self.buff_effects["critical_damage_percent"]
            / 100
        )

    def calculate_critical_rate(
        self,
        attacker_luck,
        defender_luck,
    ):

        rate = super().calculate_critical_rate(
            attacker_luck,
            defender_luck,
        )

        return min(
            100,
            rate
            + self.buff_effects[
                "critical_rate_bonus"
            ],
        )

    # ========================================
    # レイド専用与ダメージ処理
    # ========================================

    def get_gambler_attack_luck(self):
        ratio = self.get_active_gambler_ratios().attack
        return super().get_gambler_attack_luck() + self.gambler_attack_bonus / ratio

    def get_skill_mp_cost(self, skill):
        if skill.code == "all_in" and self.buff_codes == (DIVINE_GAMBLE.code,):
            return 20
        return super().get_skill_mp_cost(skill)

    def skill_all_in(self):
        if self.buff_codes != (DIVINE_GAMBLE.code,):
            return super().skill_all_in()
        if getattr(self, "gambler_all_in_used", False):
            self.logs.append("オールインはこの戦闘で使用済み！")
            return 0

        self.gambler_all_in_used = True
        total = 0
        for draw in range(101):  # 初回1回＋追加抽選最大100回
            roll = divine_gamble_roll()
            if roll < 122 / 300:
                if draw == 0:
                    self.gambler_all_in_fatal = True
                    self.resurrection_active = False
                    self.player_combatant.resurrection_active = False
                    self.player_hp = 0
                    self.logs.append("神々への賭博！ 敗北！")
                else:
                    self.logs.append("連鎖抽選：敗北！ 連鎖終了！")
                break

            jackpot = roll >= 253 / 300
            multiplier = 125 if jackpot else 10
            label = "JACKPOT" if jackpot else "勝利"
            self.logs.append(f"神々への賭博！ {label}！ {multiplier}倍攻撃！")
            self.shield_penetration = 100 if jackpot else 50
            try:
                total += self.gambler_damage(multiplier, "オールイン")
            finally:
                self.shield_penetration = 0
            if self.enemy_hp <= 0 or self.player_hp <= 0 or (draw == 0 and not jackpot):
                break
        else:
            self.logs.append("連鎖抽選の上限に到達！")
        return total

    def deal_target_damage(
        self,
        damage,
        magic=False,
        attribute="neutral",
    ):

        if self.enemy_hp <= 0:
            return 0

        damage = max(
            1,
            int(boost_raid_damage(damage))
            * self.buff_effects["damage_percent"]
            * self.part_effects[
                "damage_taken_percent"
            ]
            // 10000,
        )

        # 理外結界
        if self.shield_hits > 0:

            self.shield_hits -= 1

            damage = max(
                1,
                damage * (30 + 70 * self.shield_penetration // 100) // 100,
            )

            self.logs.append(
                f"理外結界を{self.shield_penetration}%貫通！"
                if self.shield_penetration else "理外結界によりダメージが軽減された！"
            )

        damage = min(
            self.enemy_hp,
            damage,
        )

        self.enemy_hp -= damage

        return damage

    # ========================================
    # ボスの状態異常耐性
    # ========================================

    def apply_equipment_status_effects(self):

        # レイドボスには装備由来の
        # 毒・麻痺・衰弱を付与しない。
        return

    def log_boss_status_immunity(self, status_name):

        self.logs.append(
            f"{self.enemy.name}は"
            f"完全耐性により{status_name}を無効化した！"
        )

    def skill_sleep_arrow(self):

        hit = self.player_physical_skill_hit(
            skill_name="睡眠矢",
            base_damage=(
                self.get_player_stat("strength") * 1.8
            ),
            attribute="water",
        )

        if hit and self.enemy_hp > 0:
            if self.roll_percent(35):
                self.log_boss_status_immunity("睡眠")

    def skill_poison_arrow(self):

        hit = self.player_physical_skill_hit(
            skill_name="毒矢",
            base_damage=(
                self.get_player_stat("strength") * 1.5
            ),
            attribute="dark",
        )

        if hit and self.enemy_hp > 0:
            if self.roll_percent(50):
                self.log_boss_status_immunity("毒")

    def skill_poison_dagger(self):

        hit = self.player_physical_skill_hit(
            skill_name="ポイズンダガー",
            base_damage=(
                self.get_player_stat("strength") * 1.2
            ),
            attribute="grass",
        )

        if not hit or self.enemy_hp <= 0:
            return

        self.log_boss_status_immunity("DEX低下")

        if self.roll_percent(60):
            self.log_boss_status_immunity("毒")

    def skill_judgement(self):

        hit = self.player_magic_skill_hit(
            skill_name="ジャッジメント",
            base_damage=(
                self.get_player_stat("intelligence")
                * 2.0
                * random.uniform(0.75, 1.0)
            ),
            attribute="fire",
        )

        if hit and self.enemy_hp > 0:
            if self.roll_percent(50):
                self.log_boss_status_immunity("麻痺")

    def skill_purification(self):

        had_chrono = self.chrono_ticks > 0

        self.chrono_ticks = 0
        self.purification_guard = True

        if had_chrono:

            self.logs.append(
                "浄化！ 時空侵蝕を解除した！"
            )

        else:

            self.logs.append("浄化！")

        self.logs.append(
            "次に受ける時空侵蝕を"
            "1回無効化する！"
        )

    def skill_flashbang(self):

        if self.enemy_hp <= 0:
            return

        self.logs.append("フラッシュバング！")

        if self.roll_percent(50):
            # 既存スキルと乱数消費を揃える。
            random.randint(1, 3)
            self.log_boss_status_immunity("麻痺")
        else:
            self.logs.append(
                f"{self.enemy.name}には効かなかった！"
            )

    def clear_boss_status(self):

        boss = self.enemy_combatant

        boss.sleep_turns = 0
        boss.poison_turns = 0
        boss.paralysis_turns = 0
        boss.dex_debuff_rate = 0.0
        boss.equipment_dex_debuff_rate = 0.0

    # ========================================
    # 死亡保護
    # ========================================

    def resolve_player_death(self):

        # オールイン敗北時は死亡保護を無視する
        if getattr(self, "gambler_all_in_fatal", False):
            self.player_hp = 0
            return

        if self.player_hp > 0:
            return

        hp, effect = (
            self.protection.resolve_lethal_damage(
                self.player_hp,
                self.player_max_hp,
            )
        )

        self.player_hp = hp

        if effect == "divine_protection":

            self.logs.append(
                "神命保護！ HP1で耐えた！"
            )

        elif effect == "soul_echo":

            self.logs.append(
                "魂の残響！ HP全回復で復活した！"
            )

    def process_action_status(
        self,
        combatant,
    ):

        if combatant is self.enemy_combatant:
            self.clear_boss_status()
            return True

        if self.protection.is_protected:

            combatant.sleep_turns = 0
            combatant.paralysis_turns = 0

        result = super().process_action_status(
            combatant
        )

        self.resolve_player_death()

        if (
            self.protection.is_protected
            and self.player_hp > 0
        ):
            return True

        return result

    # ========================================
    # プレイヤー行動終了
    # ========================================

    def finish_player_action(
        self,
        action_code,
    ):

        super().finish_player_action(
            action_code
        )

        # オールインによる自滅は復活・回復不可
        if getattr(self, "gambler_all_in_fatal", False):
            self.player_hp = 0

            # 即死した行動も正常に記録する
            self.protection.finish_action(
                0,
                self.player_max_hp,
                acted=action_code != "skip",
            )

            self.clear_boss_status()
            return

        self.resolve_player_death()

        hp, healed = (
            self.protection.finish_action(
                self.player_hp,
                self.player_max_hp,
                acted=action_code != "skip",
            )
        )

        self.player_hp = hp

        if healed > 0:

            self.logs.append(
                f"生命の循環！ HPが{healed}回復！"
            )

        self.clear_boss_status()

    # ========================================
    # ボスからのダメージ
    # ========================================

    def get_boss_hit_rate(self):

        hit_rate = self.calculate_hit_rate(
            attacker_dex=self.boss_stats["dexterity"],
            defender_agi=self.get_player_stat("agility"),
        )

        if self.hide_turns > 0:
            hit_rate *= 0.90

        if self.stealth_active:
            hit_rate = max(50, hit_rate - 10)

        return hit_rate

    def receive_boss_damage(
        self,
        damage,
        skill_name,
        magic=False,
        fixed=False,
    ):

        if not fixed:

            if (
                not self.is_gambler()
                and not self.roll_percent(self.get_boss_hit_rate())
            ):
                self.logs.append(
                    f"{skill_name}！ しかし攻撃は外れた！"
                )
                return

            # レイド専用攻撃ダメージ補正
            damage = scale_raid_boss_damage(damage)

            if (
                not magic
                and self.steel_body_turns > 0
            ):
                damage *= 0.60

            if self.solid_stance_turns > 0:
                damage *= 0.80

            damage = (
                self.apply_player_received_damage_race_bonus(
                    damage
                )
            )

            damage *= (
                self.get_attack_equipment_multiplier(
                    "damage_reduction"
                )
            )

        if not fixed and self.is_gambler():
            damage = self.apply_gambler_received_damage(damage)

            if damage == 0:
                return

        damage = max(1, int(damage))

        before_hp = self.player_hp

        self.player_hp = max(
            0,
            self.player_hp - damage,
        )

        self.logs.append(
            f"{skill_name}！ "
            f"{self.character.name}に"
            f"{damage}ダメージ！"
        )

        hp_before_revive = self.player_hp

        self.resolve_player_death()

        # 反射は実際に失ったHPを基準とする。
        # レイドボスの巨大な火力による
        # 過剰な反射ダメージを防ぐ。

        lost_hp = max(
            0,
            before_hp - (
                self.player_hp
                if self.protection.is_protected
                else hp_before_revive
            ),
        )

        if (
            self.shadow_step_turns > 0
            and lost_hp > 0
            and self.enemy_hp > 0
        ):

            reflected = self.deal_target_damage(
                max(1, lost_hp * 40 // 100)
            )

            self.logs.append(
                f"シャドウステップ！ "
                f"{reflected}反射ダメージ！"
            )

        if (
            self.player_hp > 0
            and self.enemy_hp > 0
            and self.counter_stance_turns > 0
            and self.counter_remaining > 0
        ):

            self.counter_remaining -= 1

            self.player_physical_skill_hit(
                skill_name="反撃",
                base_damage=(
                    self.get_player_stat(
                        "strength"
                    ) * 1.3
                ),
                attribute="neutral",
            )

        self.clear_boss_status()

    # ========================================
    # ボス専用行動
    # ========================================

    def enemy_turn(self):

        self.enemy_action_count += 1

        self.clear_boss_status()

        # 世界終蝕の予兆後
        if self.eclipse_pending:

            self.eclipse_pending = False

            damage = (
                self.player_max_hp
                * 90
                * self.part_effects[
                    "ultimate_power_percent"
                ]
                // 10000
            )

            self.receive_boss_damage(
                damage,
                "世界終蝕",
                fixed=True,
            )

            return

        skills = [
            RAID_SKILLS[code]
            for code in get_available_raid_skills(
                self.phase,
                self.part_effects,
            )
            if RAID_SKILLS[code].mp_cost
            <= self.enemy_combatant.mp
        ]

        if not skills:

            self.receive_boss_damage(
                self.boss_stats["strength"]
                - self.get_effective_defense_stat("vitality") * 0.5,
                "アケロディアの通常攻撃",
            )

            return

        skill = random.choices(
            skills,
            weights=[
                skill.weight
                for skill in skills
            ],
            k=1,
        )[0]

        self.enemy_combatant.mp -= skill.mp_cost

        self.execute_raid_skill(skill.code)

    def execute_raid_skill(self, code):

        if code == "abyss_claw":

            damage = (
                self.boss_stats["strength"]
                * 2.5
                * self.part_effects[
                    "claw_power_percent"
                ] / 100
                - self.get_effective_defense_stat("vitality") * 0.5 * 0.7
            )

            self.receive_boss_damage(
                damage,
                "深淵裂爪",
            )

        elif code == "void_collapse":

            damage = (
                self.boss_stats["intelligence"]
                * 3.0
                - self.get_effective_defense_stat("intelligence") * 0.3 * 0.5
            )

            self.receive_boss_damage(
                damage,
                "虚無崩壊",
                magic=True,
            )

        elif code == "chrono_erosion":

            if self.protection.is_protected:

                self.logs.append(
                    "神命保護により時空侵蝕を無効化！"
                )

            else:

                if self.purification_guard:

                    self.purification_guard = False

                    self.logs.append(
                        "浄化の効果により"
                        "時空侵蝕を無効化！"
                    )

                    return

                self.player_initiative *= 0.5
                self.chrono_ticks = 3

                self.logs.append(
                    "時空侵蝕！ 行動ゲージが減少！"
                )

        elif code == "anomaly_shield":

            self.shield_hits = 3

            self.logs.append(
                "理外結界！ 次の3回の被弾を軽減！"
            )

        elif code == "life_devour":

            self.player_mp = max(
                0,
                self.player_mp
                - self.player_max_mp * 20 // 100,
            )

            self.receive_boss_damage(
                self.player_max_hp * 30 // 100,
                "生命侵喰",
                fixed=True,
            )

        elif code == "world_eclipse":

            self.eclipse_pending = True

            self.logs.append(
                "世界終蝕の予兆！ "
                "次のボス行動で発動する！"
            )

    # ========================================
    # レイド戦闘ループ
    # ========================================

    def run(self):

        if self._has_run:
            raise RuntimeError(
                "同じ戦闘は再実行できません。"
            )

        self._has_run = True

        timeline = []

        reference_agi = max(
            1.0,
            self.get_effective_initiative_stat(),
            self.boss_stats["agility"],
        )

        self.logs.append(
            f"{self.character.name} VS "
            f"{self.enemy.name}"
        )

        self.logs.append(
            f"PHASE {self.phase.number} "
            f"{self.phase.name}"
        )

        self.logs.append(
            "神命保護：最低2回の行動を保証！"
        )

        for _ in range(self.MAX_LOOPS):

            if (
                self.player_hp <= 0
                or self.enemy_hp <= 0
                or self.protection.action_limit_reached
            ):
                break

            player_agi = self.get_effective_initiative_stat()

            enemy_agi = self.boss_stats[
                "agility"
            ]

            player_before = self.player_initiative
            enemy_before = self.enemy_initiative

            player_gain = (
                calculate_raid_player_gauge_gain(
                    player_agi,
                    reference_agi,
                )
            )

            enemy_gain = calculate_gauge_gain(
                enemy_agi,
                reference_agi,
            )

            if (
                self.chrono_ticks > 0
                and not self.protection.is_protected
            ):

                player_gain *= 0.5
                self.chrono_ticks -= 1

            self.player_initiative += player_gain
            self.enemy_initiative += enemy_gain

            ready = []

            if self.player_initiative >= 100:

                ready.append((
                    action_priority(
                        player_before,
                        player_gain,
                        player_agi,
                        0,
                    ),
                    "player",
                ))

            if self.enemy_initiative >= 100:

                ready.append((
                    action_priority(
                        enemy_before,
                        enemy_gain,
                        enemy_agi,
                        1,
                    ),
                    "enemy",
                ))

            ready.sort(
                key=lambda item: item[0]
            )

            for _, side in ready:

                if (
                    self.player_hp <= 0
                    or self.enemy_hp <= 0
                    or self.protection.action_limit_reached
                ):
                    break

                start = len(self.logs)

                if side == "player":

                    if self.player_initiative < 100:
                        continue

                    self.player_initiative -= 100

                    action_code = self.player_turn()

                    self.finish_player_action(
                        action_code
                    )

                    actor = self.character.name

                else:

                    # 先行したボスの時空侵蝕などで
                    # ゲージが減った場合にも対応
                    self.enemy_initiative -= 100

                    self.enemy_turn()

                    actor = self.enemy.name

                timeline.append(
                    exploration_turn_snapshot(
                        self,
                        side,
                        actor,
                        self.logs[start:],
                        len(timeline) + 1,
                    )
                )

        damage = max(
            0,
            self.initial_target_hp
            - self.enemy_hp,
        )

        if self.enemy_hp <= 0:

            result = (
                "part_broken"
                if self.target_part is not None
                else "victory"
            )

        elif self.player_hp <= 0:

            result = "defeat"

        else:

            result = "draw"

        return {
            "result": result,
            "damage": damage,
            "player_hp": self.player_hp,
            "player_max_hp": self.player_max_hp,
            "player_mp": self.player_mp,
            "player_actions":
                self.protection.player_actions,
            "completed_actions":
                self.protection.completed_actions,
            "skipped_actions":
                self.protection.skipped_actions,
            "enemy_actions":
                self.enemy_action_count,
            "enemy_hp": self.enemy_hp,
            "phase": self.phase.number,
            "buff_codes": list(self.buff_codes),
            "logs": self.logs,
            "timeline": timeline,
            "exp_gained": 0,
        }
