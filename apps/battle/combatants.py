from apps.battle.engine.character_stats import (
    get_character_battle_max_resource,
)
import math


EQUIPMENT_DEX_DEBUFF_RATE = 0.05


# ============================================================
# 戦闘参加者の共通クラス
# ============================================================

class Combatant:
    """
    戦闘に参加するキャラクターの共通クラス。

    プレイヤーと敵の両方が持つ、

    ・名前
    ・HP
    ・MP
    ・イニシアチブ

    をここで管理する。
    """

    def __init__(
        self,
        name,
        max_hp,
        max_mp,
        hp=None,
        mp=None,
    ):
        self.name = name

        self.max_hp = max_hp
        self.max_mp = max_mp

        # HPが指定されていなければ最大HPから開始
        if hp is None:
            hp = max_hp

        # MPが指定されていなければ最大MPから開始
        if mp is None:
            mp = max_mp

        # 最大値を超えないようにする
        self.hp = min(
            max(0, hp),
            max_hp,
        )

        self.mp = min(
            max(0, mp),
            max_mp,
        )

        # 行動順を決めるためのゲージ
        self.initiative = 0

        # 敵スキルから受ける状態異常も戦闘内だけで管理する。
        self.sleep_turns = 0
        self.poison_turns = 0
        self.paralysis_turns = 0
        self.dex_debuff_rate = 0.0
        self.dex_debuff_turns = 0
        self.equipment_dex_debuff_rate = 0.0
        self.resurrection_active = False


    def consume_stamina(self, amount):
        # ST未導入の通常敵・既存データでは消費しない。
        if getattr(self, "stamina", None) is not None:
            self.stamina = max(0, self.stamina - amount)

    def tick_dex_debuff(self):
        if self.dex_debuff_turns > 0:
            self.dex_debuff_turns -= 1
            if self.dex_debuff_turns == 0:
                self.dex_debuff_rate = 0.0
        # 装備衰弱の有効期間は対象の次の1行動。
        self.equipment_dex_debuff_rate = 0.0

    def apply_dex_debuff(self, value):
        rate = self.dex_debuff_rate + self.equipment_dex_debuff_rate
        return max(0, value) * (1.0 - min(rate, 1.0))

    def is_alive(self):
        """
        生存しているか判定する。
        """

        return self.hp > 0


    def take_damage(self, damage):
        """
        ダメージを受ける。
        HPは0未満にならない。
        """

        damage = max(
            0,
            int(damage),
        )

        self.hp = max(
            0,
            self.hp - damage,
        )

        return damage


    def heal(self, amount):
        """
        HPを回復する。
        最大HPを超えない。
        """

        amount = max(
            0,
            int(amount),
        )

        before_hp = self.hp

        self.hp = min(
            self.max_hp,
            self.hp + amount,
        )

        # 実際に回復した量を返す
        return (
            self.hp
            - before_hp
        )


# ============================================================
# プレイヤー
# ============================================================

class PlayerCombatant(Combatant):
    """
    戦闘中のプレイヤーを表すクラス。
    """

    def __init__(
        self,
        character,
        starting_stamina=100,
        starting_hp=None,
        starting_mp=None,
    ):

        self.character = character

        # ========================================
        # 戦闘中の最大HP・MP
        # ========================================

        max_hp = get_character_battle_max_resource(
            character,
            "hp",
        )

        max_mp = get_character_battle_max_resource(
            character,
            "mp",
        )
        # ========================================
        # 戦闘開始時HP
        # ========================================

        if starting_hp is not None:
            # 闘技場など、
            # 外部から開始HPを指定する場合
            current_hp = min(
                max(0, starting_hp),
                max_hp,
            )

        elif (
            character.current_hp
            >= character.max_hp
        ):
            # 通常探索で全回復状態なら、
            # 職業補正後の最大HPから開始する
            current_hp = max_hp

        else:
            current_hp = min(
                character.current_hp,
                max_hp,
            )

        # ========================================
        # 戦闘開始時MP
        # ========================================

        if starting_mp is not None:
            # 闘技場など、
            # 外部から開始MPを指定する場合
            current_mp = min(
                max(0, starting_mp),
                max_mp,
            )

        elif (
            character.current_mp
            >= character.max_mp
        ):
            current_mp = max_mp

        else:
            current_mp = min(
                character.current_mp,
                max_mp,
            )

        # 共通クラスの初期化
        super().__init__(
            name=character.name,
            max_hp=max_hp,
            max_mp=max_mp,
            hp=current_hp,
            mp=current_mp,
        )

        # ========================================
        # 戦闘中スタミナ
        # ========================================
        #
        # 探索戦闘では100STから開始する。
        #
        # DB上のcurrent_staminaは直接変更せず、
        # 今回の戦闘中だけこの値を使用する。
        #
        # starting_staminaを外から渡せるようにしておくことで、
        # 将来の闘技場では前戦のSTを引き継げる。
        # ========================================

        self.max_stamina = (
            character.max_stamina
        )

        self.stamina = min(
            self.max_stamina,
            max(
                0,
                starting_stamina,
            ),
        )


    def consume_stamina(
        self,
        amount,
    ):
        """
        戦闘中スタミナを消費する。

        0未満にはならない。
        """

        self.stamina = max(
            0,
            self.stamina - amount,
        )


# ============================================================
# 敵
# ============================================================

class EnemyCombatant(Combatant):
    """
    戦闘中の敵1体を表すクラス。

    Enemyモデルは敵の基本データ。
    EnemyCombatantは、
    「今回の戦闘に出てきた敵」を表す。
    """

    def __init__(self, enemy):

        self.enemy = enemy
        self.max_stamina = getattr(enemy, "max_stamina", None)
        self.stamina = self.max_stamina
        self.skill_actor = None

        super().__init__(
            name=enemy.name,
            max_hp=enemy.max_hp,
            max_mp=enemy.max_mp,
        )

        # ========================================
        # 状態異常
        # ========================================

        # 睡眠
        self.sleep_turns = 0

        # 毒
        self.poison_turns = 0

        # 麻痺
        self.paralysis_turns = 0
