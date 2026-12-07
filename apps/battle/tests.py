from datetime import timedelta as BeginnerTestTimedelta
from django.utils.timezone import now as beginner_test_now
from unittest.mock import patch
from datetime import timedelta

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import Character, User
from apps.accounts.growth import apply_exploration_exp
from apps.accounts.growth import apply_character_exp
from apps.battle.models import Enemy
from apps.battle.services import BattleEngine
from apps.battle.combatants import (
    PlayerCombatant,
    EnemyCombatant,
)
from apps.inventory.models import (
    Equipment,
    InventoryItem,
    Item,
    OwnedEquipment,
)
from apps.battle.models import (
    Enemy,
    FloorDropItem,
    FloorProgress,
)
from apps.battle.progression import (
    get_max_unlocked_floor,
    should_encounter_boss,
)
from apps.battle.drops import (
    grant_exploration_drop,
)
from apps.battle.arena_engine import (
    ArenaBattleEngine,
)
from apps.battle.models import (
    ArenaFloor,
    ArenaState,
)
from apps.battle.arena_services import (
    claim_vacant_arena_floor,
)
from apps.battle.arena_services import challenge_arena_master
from apps.battle.models import ArenaBattleHistory


class PlayerCombatantArenaTests(TestCase):

    def setUp(self):
        self.user = User.objects.create_user(
            date_joined=beginner_test_now() - BeginnerTestTimedelta(days=7),
            user_id="arena_combatant_user",
            email="arena_combatant@example.com",
            password="testpass123",
        )

        self.character = Character.objects.create(
            user=self.user,
            name="闘技場戦士",
            race="human",
            job="wanderer",
            max_hp=100,
            current_hp=80,
            max_mp=50,
            current_mp=40,
        )

    def test_arena_starting_hp_and_mp_override_character_values(self):
        """
        闘技場用HP / MPを指定した場合、
        Character.current_hp / current_mpではなく
        指定値から戦闘を開始する。
        """

        combatant = PlayerCombatant(
            self.character,
            starting_stamina=100,
            starting_hp=25,
            starting_mp=12,
        )

        self.assertEqual(
            combatant.hp,
            25,
        )

        self.assertEqual(
            combatant.mp,
            12,
        )

        self.assertEqual(
            combatant.stamina,
            100,
        )

    def test_default_starting_hp_and_mp_still_use_character_values(self):
        """
        闘技場用HP / MPを指定しない場合は、
        従来通りCharacterの値を使用する。
        """

        combatant = PlayerCombatant(
            self.character,
        )

        self.assertEqual(
            combatant.hp,
            80,
        )

        self.assertEqual(
            combatant.mp,
            40,
        )


class ArenaBattleEngineTests(TestCase):

    def setUp(self):
        self.challenger_user = User.objects.create_user(
            date_joined=beginner_test_now() - BeginnerTestTimedelta(days=7),
            user_id="arena_challenger",
            email="arena_challenger@example.com",
            password="testpass123",
        )

        self.defender_user = User.objects.create_user(
            date_joined=beginner_test_now() - BeginnerTestTimedelta(days=7),
            user_id="arena_defender",
            email="arena_defender@example.com",
            password="testpass123",
        )

        self.challenger = Character.objects.create(
            user=self.challenger_user,
            name="挑戦者",
            max_hp=100,
            current_hp=100,
            max_mp=50,
            current_mp=50,
        )

        self.defender = Character.objects.create(
            user=self.defender_user,
            name="防衛者",
            max_hp=120,
            current_hp=120,
            max_mp=60,
            current_mp=60,
        )

        self.floor = ArenaFloor.objects.get(
            floor=1,
        )

        self.challenger_state = ArenaState.objects.create(
            character=self.challenger,
            floor=self.floor,
            current_hp=35,
            current_mp=20,
        )

        self.defender_state = ArenaState.objects.create(
            character=self.defender,
            floor=self.floor,
            current_hp=70,
            current_mp=15,
        )

    def test_arena_engine_uses_arena_hp_and_mp(self):
        engine = ArenaBattleEngine(
            challenger=self.challenger,
            defender=self.defender,
            challenger_state=self.challenger_state,
            defender_state=self.defender_state,
        )

        self.assertEqual(
            engine.challenger_hp,
            35,
        )

        self.assertEqual(
            engine.challenger_mp,
            20,
        )

        self.assertEqual(
            engine.defender_hp,
            70,
        )

        self.assertEqual(
            engine.defender_mp,
            15,
        )

    def test_arena_stamina_always_starts_at_100(self):
        engine = ArenaBattleEngine(
            challenger=self.challenger,
            defender=self.defender,
            challenger_state=self.challenger_state,
            defender_state=self.defender_state,
        )

        self.assertEqual(
            engine.challenger_combatant.stamina,
            100,
        )

        self.assertEqual(
            engine.defender_combatant.stamina,
            100,
        )

    def test_cannot_battle_against_self(self):
        with self.assertRaises(ValueError):
            ArenaBattleEngine(
                challenger=self.challenger,
                defender=self.challenger,
                challenger_state=self.challenger_state,
                defender_state=self.challenger_state,
            )


    # ========================================
    # PvP通常攻撃：ミス
    # ========================================

    def test_challenger_normal_attack_miss(self):
        engine = ArenaBattleEngine(
            self.challenger,
            self.defender,
            self.challenger_state,
            self.defender_state,
        )

        with patch(
            "apps.battle.arena_engine.roll_percent",
            return_value=False,
        ):
            result = engine.challenger_normal_attack()

        self.assertFalse(result["hit"])
        self.assertEqual(result["damage"], 0)

        # 防衛者のHPは減らない
        self.assertEqual(engine.defender_hp, 70)

        # ミスしてもSTは5消費
        self.assertEqual(
            engine.challenger_combatant.stamina,
            95,
        )


    # ========================================
    # PvP通常攻撃：命中
    # ========================================

    def test_challenger_normal_attack_hit(self):
        engine = ArenaBattleEngine(
            self.challenger,
            self.defender,
            self.challenger_state,
            self.defender_state,
        )

        # 命中成功・クリティカル失敗
        with patch(
            "apps.battle.arena_engine.roll_percent",
            side_effect=[True, False],
        ):
            result = engine.challenger_normal_attack()

        self.assertTrue(result["hit"])
        self.assertFalse(result["critical"])
        self.assertGreater(result["damage"], 0)

        self.assertEqual(
            engine.defender_hp,
            max(0, 70 - result["damage"]),
        )

        self.assertEqual(
            engine.challenger_combatant.stamina,
            95,
        )

    # ========================================
    # PvP通常攻撃：防衛者も攻撃できる
    # ========================================

    def test_defender_normal_attack(self):
        engine = ArenaBattleEngine(
            self.challenger,
            self.defender,
            self.challenger_state,
            self.defender_state,
        )

        with patch(
            "apps.battle.arena_engine.roll_percent",
            side_effect=[True, False],
        ):
            result = engine.defender_normal_attack()

        self.assertTrue(result["hit"])
        self.assertGreater(result["damage"], 0)

        # 挑戦者がダメージを受ける
        self.assertEqual(
            engine.challenger_hp,
            max(0, 35 - result["damage"]),
        )

        # 防衛者のSTが減る
        self.assertEqual(
            engine.defender_combatant.stamina,
            95,
        )


    # ========================================================
    # 闘技場：装備特殊能力の状態異常テスト
    # ========================================================

    def test_arena_equipment_poison_can_defeat_player(self):
        """毒ダメージでプレイヤーのHPが0になる"""

        engine = ArenaBattleEngine(
            self.challenger,
            self.defender,
            self.challenger_state,
            self.defender_state,
        )

        engine.challenger_hp = 5

        engine.status_effects[self.challenger.pk]["poison"] = 1

        can_act = engine.process_status_before_action(
            self.challenger,
            engine.challenger_combatant,
        )

        self.assertFalse(can_act)
        self.assertEqual(engine.challenger_hp, 0)
        self.assertEqual(
            engine.status_effects[self.challenger.pk]["poison"],
            0,
        )

    def test_arena_equipment_paralysis_skips_action(self):
        """麻痺すると攻撃せず1行動を消費する"""

        engine = ArenaBattleEngine(
            self.challenger,
            self.defender,
            self.challenger_state,
            self.defender_state,
        )

        engine.status_effects[self.challenger.pk]["paralysis"] = 1

        before_hp = engine.defender_hp
        before_stamina = engine.challenger_combatant.stamina

        with patch(
            "apps.battle.arena_engine.roll_percent"
        ) as mock_roll:
            result = engine.challenger_normal_attack()

        self.assertFalse(result["hit"])
        self.assertEqual(result["damage"], 0)
        self.assertEqual(engine.defender_hp, before_hp)

        # 麻痺によるスキップではSTを消費しない仕様
        self.assertEqual(
            engine.challenger_combatant.stamina,
            before_stamina,
        )

        self.assertEqual(
            engine.status_effects[self.challenger.pk]["paralysis"],
            0,
        )

        # 探索共通の麻痺50%判定でスキップした。
        mock_roll.assert_called_once_with(50)

    def test_arena_equipment_dex_down_expires_after_action(self):
        """衰弱のDEX低下が命中判定に反映されて解除される"""

        engine = ArenaBattleEngine(
            self.challenger,
            self.defender,
            self.challenger_state,
            self.defender_state,
        )

        engine.status_effects[self.challenger.pk]["dex_down"] = 1

        with (
            patch.object(
                engine.challenger_actor,
                "get_player_base_stat",
                side_effect=lambda stat_name:
                    100 if stat_name == "dexterity" else 10,
            ),
            patch(
                "apps.battle.arena_engine.calculate_hit_rate",
                return_value=80,
            ) as mock_hit_rate,
            patch(
                "apps.battle.arena_engine.roll_percent",
                return_value=False,
            ),
        ):
            engine.challenger_normal_attack()

        # DEX100の5%低下 = 95
        self.assertEqual(
            mock_hit_rate.call_args.kwargs["attacker_dex"],
            95,
        )

        # 行動後に衰弱を解除
        self.assertEqual(
            engine.status_effects[self.challenger.pk]["dex_down"],
            0,
        )

    def test_arena_multiple_equipment_status_effects(self):
        """毒・麻痺・衰弱が同時に発生しても正常に動作する"""

        engine = ArenaBattleEngine(
            self.challenger,
            self.defender,
            self.challenger_state,
            self.defender_state,
        )

        status = engine.status_effects[self.challenger.pk]

        status["poison"] = 1
        status["paralysis"] = 1
        status["dex_down"] = 1

        before_hp = engine.challenger_hp

        # 1行動目：毒ダメージと麻痺を処理
        with patch("apps.battle.arena_engine.roll_percent", return_value=True):
            result = engine.challenger_normal_attack()

        self.assertFalse(result["hit"])
        self.assertEqual(engine.challenger_hp, before_hp - 10)

        self.assertEqual(status["poison"], 0)
        self.assertEqual(status["paralysis"], 0)

        # 探索の敵側と同様、skipでも行動終了時に装備衰弱を解除。
        self.assertEqual(status["dex_down"], 0)

        # 2行動目：攻撃を試み、衰弱が解除される
        with patch(
            "apps.battle.arena_engine.roll_percent",
            return_value=False,
        ):
            engine.challenger_normal_attack()

        self.assertEqual(status["dex_down"], 0)



    # ========================================
    # PvP通常攻撃：クリティカル
    # ========================================

    def test_critical_attack_increases_damage(self):
        normal_engine = ArenaBattleEngine(
            self.challenger,
            self.defender,
            self.challenger_state,
            self.defender_state,
        )

        critical_engine = ArenaBattleEngine(
            self.challenger,
            self.defender,
            self.challenger_state,
            self.defender_state,
        )

        # 通常命中
        with patch(
            "apps.battle.arena_engine.roll_percent",
            side_effect=[True, False],
        ):
            normal_result = (
                normal_engine.challenger_normal_attack()
            )

        # クリティカル命中
        with patch(
            "apps.battle.arena_engine.roll_percent",
            side_effect=[True, True],
        ):
            critical_result = (
                critical_engine.challenger_normal_attack()
            )

        self.assertTrue(critical_result["critical"])

        self.assertGreater(
            critical_result["damage"],
            normal_result["damage"],
        )


    # ========================================================
    # 闘技場：毒による勝敗判定の統合テスト
    # ========================================================

    def test_arena_challenger_poison_death_ends_battle(self):
        """挑戦者が毒で倒れたら防衛者の勝利となる"""

        engine = ArenaBattleEngine(
            self.challenger,
            self.defender,
            self.challenger_state,
            self.defender_state,
        )

        engine.challenger_hp = 5
        engine.status_effects[self.challenger.pk]["poison"] = 1

        # 挑戦者だけが次のtickで行動する
        engine.challenger_combatant.initiative = 100
        engine.defender_combatant.initiative = 0

        with (
            patch.object(
                engine,
                "get_combat_stat",
                return_value=0,
            ),
            patch.object(
                engine,
                "defender_normal_attack",
            ) as mock_defender_attack,
        ):
            result = engine.run(max_ticks=1)

        self.assertEqual(result["winner"], "defender")
        self.assertEqual(result["challenger_hp"], 0)

        # 挑戦者が毒で倒れた後に防衛者は行動しない
        mock_defender_attack.assert_not_called()

    def test_arena_defender_poison_death_ends_battle(self):
        """防衛者が毒で倒れたら挑戦者の勝利となる"""

        engine = ArenaBattleEngine(
            self.challenger,
            self.defender,
            self.challenger_state,
            self.defender_state,
        )

        engine.defender_hp = 5
        engine.status_effects[self.defender.pk]["poison"] = 1

        # 防衛者だけが次のtickで行動する
        engine.challenger_combatant.initiative = 0
        engine.defender_combatant.initiative = 100

        with (
            patch.object(
                engine,
                "get_combat_stat",
                return_value=0,
            ),
            patch.object(
                engine,
                "challenger_normal_attack",
            ) as mock_challenger_attack,
        ):
            result = engine.run(max_ticks=1)

        self.assertEqual(result["winner"], "challenger")
        self.assertEqual(result["defender_hp"], 0)

        # 防衛者が毒で倒れる前に挑戦者は行動していない
        mock_challenger_attack.assert_not_called()


    # ========================================
    # 自動戦闘：挑戦者の勝利
    # ========================================

    def test_run_challenger_wins(self):

        self.challenger.agility = 100
        self.defender.agility = 100

        engine = ArenaBattleEngine(
            self.challenger,
            self.defender,
            self.challenger_state,
            self.defender_state,
        )

        engine.defender_hp = 1

        with patch(
            "apps.battle.arena_engine.roll_percent",
            return_value=True,
        ):
            result = engine.run(max_ticks=5)

        self.assertEqual(
            result["winner"],
            "challenger",
        )

        self.assertEqual(
            engine.defender_hp,
            0,
        )

        # 倒された防衛者は行動しない
        self.assertEqual(
            engine.defender_combatant.stamina,
            100,
        )


    # ========================================
    # 自動戦闘：防衛者の勝利
    # ========================================

    def test_run_defender_wins(self):

        self.challenger.agility = 0
        self.defender.agility = 100

        engine = ArenaBattleEngine(
            self.challenger,
            self.defender,
            self.challenger_state,
            self.defender_state,
        )

        engine.challenger_hp = 1

        with patch(
            "apps.battle.arena_engine.roll_percent",
            return_value=True,
        ):
            result = engine.run(max_ticks=5)

        self.assertEqual(
            result["winner"],
            "defender",
        )

        self.assertEqual(
            engine.challenger_hp,
            0,
        )


    # ========================================
    # 自動戦闘：引き分け
    # ========================================

    def test_run_draw(self):

        engine = ArenaBattleEngine(
            self.challenger,
            self.defender,
            self.challenger_state,
            self.defender_state,
        )

        result = engine.run(max_ticks=1)

        self.assertEqual(
            result["winner"],
            "draw",
        )

        self.assertGreater(
            engine.challenger_hp,
            0,
        )

        self.assertGreater(
            engine.defender_hp,
            0,
        )


    # ========================================================
    # 闘技場：猛攻・堅守の特殊能力テスト
    # ========================================================

    def _get_arena_special_effect_damage(
        self,
        attacker_multiplier=1.0,
        defender_multiplier=1.0,
        defender_attacks=False,
        base_damage=100,
    ):
        """闘技場のダメージを固定条件で計算する"""

        engine = ArenaBattleEngine(
            self.challenger,
            self.defender,
            self.challenger_state,
            self.defender_state,
        )

        def special_multiplier(character, effect_code):
            if effect_code == "physical_damage":
                return attacker_multiplier

            if effect_code == "damage_reduction":
                return defender_multiplier

            return 1.0

        with (
            # HP下限の影響を除き、特殊能力倍率による差だけを検証する。
            patch.object(engine.challenger_combatant, "hp", base_damage + 100),
            patch.object(engine.defender_combatant, "hp", base_damage + 100),
            patch(
                "apps.battle.arena_engine.roll_percent",
                side_effect=[True, False],
            ),
            patch(
                "apps.battle.arena_engine.calculate_physical_damage",
                return_value=base_damage,
            ),
            patch(
                "apps.battle.arena_engine.apply_character_damage_race_bonus",
                side_effect=lambda character, damage: damage,
            ),
            patch(
                "apps.battle.arena_engine.apply_character_received_damage_race_bonus",
                side_effect=lambda character, damage: damage,
            ),
            patch(
                "apps.battle.arena_engine.get_equipment_special_multiplier",
                side_effect=special_multiplier,
            ) as mock_multiplier,
        ):
            if defender_attacks:
                result = engine.defender_normal_attack()

                expected_attacker = self.defender
                expected_defender = self.challenger
            else:
                result = engine.challenger_normal_attack()

                expected_attacker = self.challenger
                expected_defender = self.defender

        self.assertTrue(result["hit"])
        self.assertFalse(result["critical"])

        self.assertEqual(
            mock_multiplier.call_count,
            2,
        )

        self.assertEqual(
            mock_multiplier.call_args_list[0].args,
            (expected_attacker, "physical_damage"),
        )

        self.assertEqual(
            mock_multiplier.call_args_list[1].args,
            (expected_defender, "damage_reduction"),
        )

        return result["damage"]

    # ========================================
    # テスト1：挑戦者の猛攻
    # ========================================

    def test_arena_challenger_physical_special_effect(self):
        """挑戦者の猛攻で与ダメージが0.5%増加する"""

        normal_damage = self._get_arena_special_effect_damage(base_damage=250)

        special_damage = self._get_arena_special_effect_damage(
            attacker_multiplier=1.005,
            base_damage=250,
        )

        self.assertEqual(normal_damage, 250)
        self.assertEqual(special_damage, 251)

    # ========================================
    # テスト2：防衛者の堅守
    # ========================================

    def test_arena_defender_damage_reduction_effect(self):
        """防衛者の堅守で被ダメージが1%減少する"""

        normal_damage = self._get_arena_special_effect_damage()

        special_damage = self._get_arena_special_effect_damage(
            defender_multiplier=0.99,
        )

        self.assertEqual(normal_damage, 100)
        self.assertEqual(special_damage, 99)

    # ========================================
    # テスト3：防衛者の猛攻
    # ========================================

    def test_arena_defender_physical_special_effect(self):
        """防衛者の猛攻でも与ダメージが0.5%増加する"""

        normal_damage = self._get_arena_special_effect_damage(
            defender_attacks=True,
            base_damage=250,
        )

        special_damage = self._get_arena_special_effect_damage(
            attacker_multiplier=1.005,
            defender_attacks=True,
            base_damage=250,
        )

        self.assertEqual(normal_damage, 250)
        self.assertEqual(special_damage, 251)

    # ========================================
    # テスト4：挑戦者の堅守
    # ========================================

    def test_arena_challenger_damage_reduction_effect(self):
        """挑戦者の堅守でも被ダメージが1%減少する"""

        normal_damage = self._get_arena_special_effect_damage(
            defender_attacks=True,
        )

        special_damage = self._get_arena_special_effect_damage(
            defender_multiplier=0.99,
            defender_attacks=True,
        )

        self.assertEqual(normal_damage, 100)
        self.assertEqual(special_damage, 99)



class BattleEngineTests(TestCase):

    def setUp(self):
        """
        各テストで使う
        プレイヤーと敵を作成する。
        """

        self.user = User.objects.create_user(
            date_joined=beginner_test_now() - BeginnerTestTimedelta(days=7),
            user_id="battle_test_user",
            email="battle@example.com",
            password="testpass123",
        )

        self.character = Character.objects.create(
            user=self.user,
            name="テスト勇者",
            race="human",
            job="wanderer",
        )

        self.enemy = Enemy.objects.create(
            name="テストスライム",
            max_hp=30,
            max_mp=0,
            strength=5,
            intelligence=3,
            dexterity=4,
            agility=4,
            vitality=4,
            luck=3,
            attribute="grass",
            exp_min=7,
            exp_max=12,
        )

        self.engine = BattleEngine(
            self.character,
            self.enemy,
        )


    # ========================================================
    # 装備特殊能力：状態異常テスト
    # ========================================================

    def test_equipment_poison_effect(self):
        """毒牙：0.5%抽選で毒1ターンを付与する"""

        engine = BattleEngine(
            self.character,
            self.enemy,
        )

        with patch(
            "apps.inventory.models.OwnedEquipment.objects.filter"
        ) as mock_filter, patch.object(
            engine,
            "roll_percent",
            return_value=True,
        ) as mock_roll:

            mock_filter.return_value.values_list.return_value = [
                "poison",
            ]

            engine.apply_equipment_status_effects()

            self.assertEqual(
                engine.enemy_poison_turns,
                1,
            )

            mock_roll.assert_called_once_with(0.5)

    def test_equipment_paralysis_effect(self):
        """痺れ刃：0.5%抽選で麻痺1ターンを付与する"""

        engine = BattleEngine(
            self.character,
            self.enemy,
        )

        with patch(
            "apps.inventory.models.OwnedEquipment.objects.filter"
        ) as mock_filter, patch.object(
            engine,
            "roll_percent",
            return_value=True,
        ) as mock_roll:

            mock_filter.return_value.values_list.return_value = [
                "paralysis",
            ]

            engine.apply_equipment_status_effects()

            self.assertEqual(
                engine.enemy_paralysis_turns,
                1,
            )

            mock_roll.assert_called_once_with(0.5)

    def test_equipment_dex_down_effect(self):
        """衰弱：5%抽選でDEXを5%低下させる"""

        engine = BattleEngine(
            self.character,
            self.enemy,
        )

        with patch(
            "apps.inventory.models.OwnedEquipment.objects.filter"
        ) as mock_filter, patch.object(
            engine,
            "roll_percent",
            return_value=True,
        ) as mock_roll:

            mock_filter.return_value.values_list.return_value = [
                "dex_down",
            ]

            engine.apply_equipment_status_effects()

            self.assertEqual(
                engine.enemy_combatant.equipment_dex_debuff_rate,
                0.05,
            )

            mock_roll.assert_called_once_with(5)

    def test_equipment_status_does_not_overwrite_longer_effect(self):
        """毒牙・痺れ刃は長い状態異常を上書きしない"""

        engine = BattleEngine(
            self.character,
            self.enemy,
        )

        # 既存スキルによる状態異常を再現
        engine.enemy_poison_turns = 5
        engine.enemy_paralysis_turns = 3

        with patch(
            "apps.inventory.models.OwnedEquipment.objects.filter"
        ) as mock_filter, patch.object(
            engine,
            "roll_percent",
            return_value=True,
        ):

            mock_filter.return_value.values_list.return_value = [
                "poison",
                "paralysis",
            ]

            engine.apply_equipment_status_effects()

        # 短い効果で上書きされていない
        self.assertEqual(
            engine.enemy_poison_turns,
            5,
        )

        self.assertEqual(
            engine.enemy_paralysis_turns,
            3,
        )

    def test_equipment_dex_debuff_expires_after_enemy_turn(self):
        """装備特殊能力「衰弱」が敵の1行動後に解除される"""

        engine = BattleEngine(
            self.character,
            self.enemy,
        )

        # 衰弱が発動した状態を再現
        engine.enemy_combatant.equipment_dex_debuff_rate = 0.05

        self.assertEqual(
            engine.enemy_combatant.equipment_dex_debuff_rate,
            0.05,
        )

        # 敵の攻撃処理を固定してテスト
        with patch.object(engine, "enemy_attack"):
            engine.enemy_turn()

        # 1行動後に解除される
        self.assertEqual(
            engine.enemy_combatant.equipment_dex_debuff_rate,
            0.0,
        )


    def test_physical_special_effect_increases_normal_attack_damage(self):
        """猛攻によって通常攻撃の最終ダメージが0.5%増加する"""

        engine = self.engine
        engine.enemy_hp = 500

        with (
            patch.object(
                engine,
                "roll_percent",
                side_effect=[True, False],
            ),
            patch.object(
                engine,
                "apply_player_damage_race_bonus",
                return_value=250,
            ),
            patch.object(
                engine,
                "apply_equipment_status_effects",
            ),
            patch(
                "apps.battle.engine.attacks.get_equipment_special_multiplier",
                return_value=1.005,
            ) as mock_multiplier,
        ):
            engine.player_normal_attack()

        self.assertEqual(
            engine.enemy_hp,
            249,
        )

        mock_multiplier.assert_called_once_with(
            self.character,
            "physical_damage",
        )

    def test_magic_special_effect_increases_damage(self):
        """魔導によって魔法ダメージが0.5%増加する"""

        engine = self.engine
        engine.enemy_hp = 500

        with (
            patch.object(
                engine,
                "roll_percent",
                return_value=True,
            ),
            patch.object(
                engine,
                "get_player_main_attribute",
                return_value="neutral",
            ),
            patch.object(
                engine,
                "apply_player_damage_race_bonus",
                return_value=250,
            ),
            patch.object(
                engine,
                "apply_equipment_status_effects",
            ),
            patch(
                "apps.battle.engine.attacks.get_equipment_special_multiplier",
                return_value=1.005,
            ) as mock_multiplier,
        ):
            result = engine.player_magic_skill_hit(
                skill_name="テスト魔法",
                base_damage=100,
                attribute="fire",
            )

        self.assertTrue(result)

        # 250 × 1.005 = 251.25 を切り捨て
        self.assertEqual(engine.enemy_hp, 249)

        mock_multiplier.assert_called_once_with(
            self.character,
            "magic_damage",
        )

    def test_damage_reduction_special_effect(self):
        """堅守によって敵の攻撃ダメージが1%減少する"""

        engine = self.engine

        # テスト用にHPを十分確保
        engine.player_hp = 500

        with (
            patch.object(
                engine,
                "roll_percent",
                side_effect=[True, False],
            ),
            patch.object(
                engine,
                "calculate_physical_damage",
                return_value=100,
            ),
            patch.object(
                engine,
                "apply_player_received_damage_race_bonus",
                side_effect=lambda damage: damage,
            ),
            patch(
                "apps.battle.engine.attacks.get_equipment_special_multiplier",
                return_value=0.99,
            ) as mock_multiplier,
        ):
            engine.enemy_attack()

        # 100 × 0.99 = 99
        self.assertEqual(engine.player_hp, 401)

        mock_multiplier.assert_called_once_with(
            self.character,
            "damage_reduction",
        )


    def test_physical_special_effect_increases_skill_damage(self):
        """猛攻によって物理スキルのダメージが0.5%増加する"""

        engine = self.engine
        engine.enemy_hp = 500

        with (
            patch.object(
                engine,
                "roll_percent",
                return_value=False,
            ),
            patch.object(
                engine,
                "get_player_main_attribute",
                return_value="neutral",
            ),
            patch.object(
                engine,
                "apply_player_damage_race_bonus",
                return_value=250,
            ),
            patch.object(
                engine,
                "apply_equipment_status_effects",
            ),
            patch(
                "apps.battle.engine.attacks.get_equipment_special_multiplier",
                return_value=1.005,
            ) as mock_multiplier,
        ):
            result = engine.player_physical_skill_hit(
                skill_name="テスト物理スキル",
                base_damage=100,
                attribute="fire",
                guaranteed_hit=True,
            )

        self.assertTrue(result)

        # 250 × 1.005 = 251.25 を切り捨て
        self.assertEqual(
            engine.enemy_hp,
            249,
        )

        mock_multiplier.assert_called_once_with(
            self.character,
            "physical_damage",
        )


    def test_equipped_physical_effect_changes_actual_damage(self):
        """猛攻の装備・未装備が実際の通常攻撃に反映される"""

        from apps.inventory.models import (
            Item,
            Equipment,
            OwnedEquipment,
        )

        item = Item.objects.create(
            name="猛攻テスト剣",
            category=Item.Category.EQUIPMENT,
        )

        equipment = Equipment.objects.create(
            item=item,
            rank=Equipment.Rank.F,
            slot=Equipment.Slot.WEAPON,
            style=Equipment.Style.PHYSICAL,
            base_battle_power=10,
        )

        owned = OwnedEquipment.objects.create(
            character=self.character,
            equipment=equipment,
            battle_power=10,
            special_effect="physical_damage",
            is_equipped=False,
        )

        def attack_damage():
            engine = BattleEngine(
                self.character,
                self.enemy,
            )
            engine.enemy_hp = 500

            with (
                patch.object(
                    engine,
                    "roll_percent",
                    side_effect=[True, False],
                ),
                patch.object(
                    engine,
                    "apply_player_damage_race_bonus",
                    return_value=250,
                ),
                patch.object(
                    engine,
                    "apply_equipment_status_effects",
                ),
            ):
                engine.player_normal_attack()

            return 500 - engine.enemy_hp

        # 所持しているだけでは補正なし
        self.assertEqual(attack_damage(), 250)

        # 装備すると0.5%増加
        owned.is_equipped = True
        owned.save(update_fields=["is_equipped"])

        self.assertEqual(attack_damage(), 251)

        # 外すと元に戻る
        owned.is_equipped = False
        owned.save(update_fields=["is_equipped"])

        self.assertEqual(attack_damage(), 250)


    def test_equipped_magic_effect_changes_actual_damage(self):
        """魔導の装備状態が魔法ダメージに反映される"""

        from apps.inventory.models import Item, Equipment, OwnedEquipment

        item = Item.objects.create(
            name="魔導テスト杖",
            category=Item.Category.EQUIPMENT,
        )
        equipment = Equipment.objects.create(
            item=item,
            rank=Equipment.Rank.F,
            slot=Equipment.Slot.WEAPON,
            style=Equipment.Style.MAGIC,
            base_battle_power=10,
        )
        owned = OwnedEquipment.objects.create(
            character=self.character,
            equipment=equipment,
            battle_power=10,
            special_effect="magic_damage",
            is_equipped=False,
        )

        def attack_damage():
            engine = BattleEngine(self.character, self.enemy)
            engine.enemy_hp = 500

            with (
                patch.object(engine, "roll_percent", return_value=True),
                patch.object(
                    engine,
                    "get_player_main_attribute",
                    return_value="neutral",
                ),
                patch.object(
                    engine,
                    "apply_player_damage_race_bonus",
                    return_value=250,
                ),
                patch.object(engine, "apply_equipment_status_effects"),
            ):
                result = engine.player_magic_skill_hit(
                    skill_name="テスト魔法",
                    base_damage=100,
                    attribute="fire",
                )

            self.assertTrue(result)
            return 500 - engine.enemy_hp

        self.assertEqual(attack_damage(), 250)

        owned.is_equipped = True
        owned.save(update_fields=["is_equipped"])
        self.assertEqual(attack_damage(), 251)

        owned.is_equipped = False
        owned.save(update_fields=["is_equipped"])
        self.assertEqual(attack_damage(), 250)

    def test_equipped_defense_effect_changes_actual_damage(self):
        """堅守の装備状態が被ダメージに反映される"""

        from apps.inventory.models import Item, Equipment, OwnedEquipment

        item = Item.objects.create(
            name="堅守テスト鎧",
            category=Item.Category.EQUIPMENT,
        )
        equipment = Equipment.objects.create(
            item=item,
            rank=Equipment.Rank.F,
            slot=Equipment.Slot.WEAPON,
            style=Equipment.Style.PHYSICAL,
            base_battle_power=10,
        )
        owned = OwnedEquipment.objects.create(
            character=self.character,
            equipment=equipment,
            battle_power=10,
            special_effect="damage_reduction",
            is_equipped=False,
        )

        def received_damage():
            engine = BattleEngine(self.character, self.enemy)
            engine.player_hp = 500

            with (
                patch.object(
                    engine,
                    "roll_percent",
                    side_effect=[True, False],
                ),
                patch.object(
                    engine,
                    "calculate_physical_damage",
                    return_value=100,
                ),
                patch.object(
                    engine,
                    "apply_player_received_damage_race_bonus",
                    side_effect=lambda damage: damage,
                ),
            ):
                engine.enemy_attack()

            return 500 - engine.player_hp

        self.assertEqual(received_damage(), 100)

        owned.is_equipped = True
        owned.save(update_fields=["is_equipped"])
        self.assertEqual(received_damage(), 99)

        owned.is_equipped = False
        owned.save(update_fields=["is_equipped"])
        self.assertEqual(received_damage(), 100)


    def test_equipment_agility_and_luck_special_effects(self):
        """俊敏・幸運が装備状態に応じて戦闘ステータスを増加させる"""

        from apps.battle.engine.character_stats import (
            get_character_base_combat_stat,
        )
        from apps.inventory.models import Item, Equipment, OwnedEquipment

        item = Item.objects.create(
            name="ステータス特殊能力テスト装備",
            category=Item.Category.EQUIPMENT,
        )
        equipment = Equipment.objects.create(
            item=item,
            rank=Equipment.Rank.F,
            slot=Equipment.Slot.WEAPON,
            style=Equipment.Style.PHYSICAL,
            base_battle_power=10,
        )

        # 装備補正による差を避けるため、
        # このテストでは装備の通常ステータス加算を固定
        with patch(
            "apps.battle.engine.character_stats.get_equipment_stat_bonus",
            return_value=0,
        ):
            base_agi = get_character_base_combat_stat(
                self.character, "agility"
            )
            base_luk = get_character_base_combat_stat(
                self.character, "luck"
            )

            owned = OwnedEquipment.objects.create(
                character=self.character,
                equipment=equipment,
                battle_power=10,
                special_effect="agility_up",
                is_equipped=False,
            )

            self.assertEqual(
                get_character_base_combat_stat(
                    self.character, "agility"
                ),
                base_agi,
            )

            owned.is_equipped = True
            owned.save(update_fields=["is_equipped"])

            self.assertAlmostEqual(
                get_character_base_combat_stat(
                    self.character, "agility"
                ),
                base_agi * 1.005,
            )

            # 幸運の特殊能力に変更
            owned.special_effect = "luck_up"
            owned.save(update_fields=["special_effect"])

            self.assertAlmostEqual(
                get_character_base_combat_stat(
                    self.character, "luck"
                ),
                base_luk * 1.01,
            )

            # 装備を外すと元に戻る
            owned.is_equipped = False
            owned.save(update_fields=["is_equipped"])

            self.assertAlmostEqual(
                get_character_base_combat_stat(
                    self.character, "luck"
                ),
                base_luk,
            )

    def test_equipment_max_hp_and_mp_special_effects(self):
        """生命で最大HPが0.5%、精神で最大MPが1%増加する"""

        import math

        from apps.battle.engine.character_stats import (
            get_character_battle_max_resource,
        )
        from apps.inventory.models import Item, Equipment, OwnedEquipment

        # 数値を分かりやすく固定
        self.character.max_hp = 1000
        self.character.max_mp = 100
        self.character.save(update_fields=["max_hp", "max_mp"])

        item = Item.objects.create(
            name="リソース特殊能力テスト装備",
            category=Item.Category.EQUIPMENT,
        )
        equipment = Equipment.objects.create(
            item=item,
            rank=Equipment.Rank.F,
            slot=Equipment.Slot.WEAPON,
            style=Equipment.Style.PHYSICAL,
            base_battle_power=10,
        )
        owned = OwnedEquipment.objects.create(
            character=self.character,
            equipment=equipment,
            battle_power=10,
            special_effect="max_hp_up",
            is_equipped=False,
        )

        self.assertEqual(
            get_character_battle_max_resource(self.character, "hp"),
            1000,
        )

        owned.is_equipped = True
        owned.save(update_fields=["is_equipped"])

        self.assertEqual(
            get_character_battle_max_resource(self.character, "hp"),
            math.ceil(1000 * 1.005),
        )

        owned.special_effect = "max_mp_up"
        owned.save(update_fields=["special_effect"])

        self.assertEqual(
            get_character_battle_max_resource(self.character, "mp"),
            math.ceil(100 * 1.01),
        )

        owned.is_equipped = False
        owned.save(update_fields=["is_equipped"])

        self.assertEqual(
            get_character_battle_max_resource(self.character, "mp"),
            100,
        )


    def test_equipment_status_effect_does_not_activate_when_roll_fails(self):
        """特殊能力の抽選に外れた場合、状態異常が発生しない"""

        engine = self.engine

        with (
            patch(
                "apps.inventory.models.OwnedEquipment.objects.filter"
            ) as mock_filter,
            patch.object(
                engine,
                "roll_percent",
                return_value=False,
            ) as mock_roll,
        ):
            mock_filter.return_value.values_list.return_value = [
                "poison",
                "paralysis",
                "dex_down",
            ]

            engine.apply_equipment_status_effects()

        self.assertEqual(engine.enemy_poison_turns, 0)
        self.assertEqual(engine.enemy_paralysis_turns, 0)
        self.assertEqual(
            engine.enemy_combatant.equipment_dex_debuff_rate,
            0.0,
        )
        self.assertEqual(
            mock_roll.call_count,
            3,
        )

    # ========================================================
    # 装備特殊能力：未装備時の発動防止テスト
    # ========================================================

    def test_equipment_status_requires_equipped_item(self):
        """毒牙は所持だけでは発動せず、装備時のみ発動する"""

        from apps.inventory.models import (
            Item,
            Equipment,
            OwnedEquipment,
        )

        item = Item.objects.create(
            name="毒牙テスト剣",
            category=Item.Category.EQUIPMENT,
        )

        equipment = Equipment.objects.create(
            item=item,
            rank=Equipment.Rank.F,
            slot=Equipment.Slot.WEAPON,
            style=Equipment.Style.PHYSICAL,
            base_battle_power=10,
        )

        owned = OwnedEquipment.objects.create(
            character=self.character,
            equipment=equipment,
            battle_power=10,
            special_effect="poison",
            is_equipped=False,
        )

        engine = BattleEngine(
            self.character,
            self.enemy,
        )

        # ========================================
        # 未装備：毒牙は発動しない
        # ========================================

        with patch.object(
            engine,
            "roll_percent",
            return_value=True,
        ):
            engine.apply_equipment_status_effects()

        self.assertEqual(
            engine.enemy_poison_turns,
            0,
        )

        # ========================================
        # 装備：毒牙が発動する
        # ========================================

        owned.is_equipped = True
        owned.save(
            update_fields=["is_equipped"]
        )

        with patch.object(
            engine,
            "roll_percent",
            return_value=True,
        ):
            engine.apply_equipment_status_effects()

        self.assertEqual(
            engine.enemy_poison_turns,
            1,
        )


    # ========================================================
    # 装備特殊能力：複数敵への状態異常テスト
    # ========================================================

    def test_equipment_status_effects_are_target_specific(self):
        """装備特殊能力の状態異常は攻撃対象の敵だけに付与される"""

        enemy2 = Enemy.objects.create(
            name="特殊能力テスト敵2",
            max_hp=30,
            max_mp=0,
            strength=5,
            intelligence=3,
            dexterity=4,
            agility=4,
            vitality=4,
            luck=3,
        )

        engine = BattleEngine(
            self.character,
            [
                self.enemy,
                enemy2,
            ],
        )

        # ========================================
        # 敵1に状態異常を付与
        # ========================================

        engine.current_enemy_index = 0

        with (
            patch(
                "apps.inventory.models.OwnedEquipment.objects.filter"
            ) as mock_filter,
            patch.object(
                engine,
                "roll_percent",
                return_value=True,
            ),
        ):
            mock_filter.return_value.values_list.return_value = [
                "poison",
                "paralysis",
                "dex_down",
            ]

            engine.apply_equipment_status_effects()

        # 敵1には3種類すべて付与される
        self.assertEqual(
            engine.enemy_poison_turns,
            1,
        )

        self.assertEqual(
            engine.enemy_paralysis_turns,
            1,
        )

        self.assertEqual(
            engine.enemy_combatant.equipment_dex_debuff_rate,
            0.05,
        )

        # ========================================
        # 敵2には状態異常が付与されていない
        # ========================================

        engine.current_enemy_index = 1

        self.assertEqual(
            engine.enemy_poison_turns,
            0,
        )

        self.assertEqual(
            engine.enemy_paralysis_turns,
            0,
        )

        self.assertEqual(
            engine.enemy_combatant.equipment_dex_debuff_rate,
            0.0,
        )

        # ========================================
        # 敵1へ戻しても状態異常が保持されている
        # ========================================

        engine.current_enemy_index = 0

        self.assertEqual(
            engine.enemy_poison_turns,
            1,
        )

        self.assertEqual(
            engine.enemy_paralysis_turns,
            1,
        )

        self.assertEqual(
            engine.enemy_combatant.equipment_dex_debuff_rate,
            0.05,
        )


    def test_hit_rate(self):
        """
        命中率計算が仕様通りか確認する。

        DEX=10
        AGI=10

        60 + 39 × 10 / 20
        = 79.5
        """

        hit_rate = (
            self.engine.calculate_hit_rate(
                attacker_dex=10,
                defender_agi=10,
            )
        )

        self.assertAlmostEqual(
            hit_rate,
            79.5,
        )


    def test_critical_rate(self):
        """
        クリティカル率計算が仕様通りか確認する。

        LUK=10
        敵LUK=10

        5 + 45 × 10 / 20
        = 27.5
        """

        critical_rate = (
            self.engine.calculate_critical_rate(
                attacker_luck=10,
                defender_luck=10,
            )
        )

        self.assertAlmostEqual(
            critical_rate,
            27.5,
        )


    def test_physical_damage(self):
        """
        通常の物理ダメージ計算を確認する。

        STR=10
        敵VIT=4

        10 - (4 × 0.5)
        = 8
        """

        damage = (
            self.engine.calculate_physical_damage(
                strength=10,
                defender_vit=4,
            )
        )

        self.assertEqual(
            damage,
            8,
        )


    def test_main_attribute_is_neutral_when_all_zero(self):
        """
        全属性0なら無属性になることを確認。
        """

        self.assertEqual(
            self.character.get_main_attribute(),
            "neutral",
        )


    def test_main_attribute_is_fire(self):
        """
        炎だけ十分高い場合、
        得意属性が炎になることを確認。
        """

        self.character.fire = 10

        self.character.water = 1
        self.character.grass = 1
        self.character.rock = 1
        self.character.light = 1
        self.character.dark = 1

        self.assertEqual(
            self.character.get_main_attribute(),
            "fire",
        )

    def test_win_gives_exp(self):
        """
        戦闘に勝利した場合、
        敵に設定された範囲のEXPを取得できることを確認。
        """

        # 敵を倒した状態にして
        # 戦闘終了時の報酬処理だけ確認する
        self.engine.enemy_hp = 0

        # randintの結果を10に固定する
        # ランダムのままだとテスト結果が毎回変わるため
        with patch(
            "apps.battle.services.random.randint",
            return_value=10,
        ):
            result = self.engine.run()

        self.assertEqual(
            result["winner"],
            "player",
        )

        self.assertEqual(
            result["exp_gained"],
            10,
        )


    def test_level_up_with_100_exp(self):
        """
        EXPが100に到達したとき、
        1レベル上がることを確認。
        """

        # あと1EXPでレベルアップする状態
        self.character.exp = 99

        # 回復処理も確認するため減らしておく
        self.character.current_hp = 1
        self.character.current_mp = 1

        result = apply_exploration_exp(
            self.character,
            1,
        )

        # Lv1 → Lv2
        self.assertEqual(
            self.character.level,
            2,
        )

        # 100EXPを使ったので残り0
        self.assertEqual(
            self.character.exp,
            0,
        )

        # レベルアップ回数
        self.assertEqual(
            result["level_up_count"],
            1,
        )

        # 探索終了時に全回復する
        self.assertEqual(
            self.character.current_hp,
            self.character.max_hp,
        )

        self.assertEqual(
            self.character.current_mp,
            self.character.max_mp,
        )


    def test_multiple_level_up(self):
        """
        大量のEXPを獲得した場合、
        複数レベルアップできることを確認。

        250EXP
        ↓
        100EXP消費 → Lv2
        100EXP消費 → Lv3
        残り50EXP
        """

        result = apply_exploration_exp(
            self.character,
            250,
        )

        self.assertEqual(
            self.character.level,
            3,
        )

        self.assertEqual(
            self.character.exp,
            50,
        )

        self.assertEqual(
            result["level_up_count"],
            2,
        )

        self.assertEqual(
            result["remaining_exp"],
            50,
        )


    def test_priest_max_hp_and_mp_bonus(self):
        """
        プリーストは戦闘中、
        最大HP・MPが5%上昇することを確認。
        """

        self.character.job = "priest"

        self.character.max_hp = 100
        self.character.current_hp = 100

        self.character.max_mp = 100
        self.character.current_mp = 100

        engine = BattleEngine(
            self.character,
            self.enemy,
        )

        # 100 × 1.05 = 105
        self.assertEqual(
            engine.player_max_hp,
            105,
        )

        self.assertEqual(
            engine.player_hp,
            105,
        )

        self.assertEqual(
            engine.player_max_mp,
            105,
        )

        self.assertEqual(
            engine.player_mp,
            105,
        )


    def test_battle_engine_has_combatants(self):
        """
        BattleEngine生成時に
        プレイヤーと敵の戦闘用オブジェクトが
        正しく作られることを確認する。
        """

        self.assertEqual(
            self.engine.player_combatant.character,
            self.character,
        )

        self.assertEqual(
            self.engine.enemy_combatant.enemy,
            self.enemy,
        )

        self.assertEqual(
            self.engine.player_combatant.hp,
            self.engine.player_hp,
        )

        self.assertEqual(
            self.engine.enemy_combatant.hp,
            self.engine.enemy_hp,
        )


    def test_player_hp_is_managed_by_combatant(self):
        """
        BattleEngineのplayer_hpが
        PlayerCombatantのHPと同期していることを確認。
        """

        # BattleEngine側からHPを変更
        self.engine.player_hp -= 10

        self.assertEqual(
            self.engine.player_hp,
            20,
        )

        self.assertEqual(
            self.engine.player_combatant.hp,
            20,
        )

        # PlayerCombatant側から変更しても
        # BattleEngine側に反映される
        self.engine.player_combatant.hp = 15

        self.assertEqual(
            self.engine.player_hp,
            15,
        )


    def test_player_mp_is_managed_by_combatant(self):
        """
        BattleEngineのplayer_mpが
        PlayerCombatantのMPと同期していることを確認。
        """

        # BattleEngine側からMPを変更
        self.engine.player_mp -= 3

        self.assertEqual(
            self.engine.player_mp,
            7,
        )

        self.assertEqual(
            self.engine.player_combatant.mp,
            7,
        )

        # PlayerCombatant側から変更しても
        # BattleEngine側に反映される
        self.engine.player_combatant.mp = 5

        self.assertEqual(
            self.engine.player_mp,
            5,
        )


    def test_enemy_hp_is_managed_by_combatant(self):
        """
        BattleEngineのenemy_hpが
        EnemyCombatantのHPと同期していることを確認。
        """

        # BattleEngine側からダメージ
        self.engine.enemy_hp -= 10

        self.assertEqual(
            self.engine.enemy_hp,
            20,
        )

        self.assertEqual(
            self.engine.enemy_combatant.hp,
            20,
        )

        # EnemyCombatant側から変更しても
        # BattleEngine側へ反映される
        self.engine.enemy_combatant.hp = 5

        self.assertEqual(
            self.engine.enemy_hp,
            5,
        )


    def test_enemy_status_is_managed_by_combatant(self):
        """
        敵の状態異常が
        EnemyCombatant側で管理されることを確認。
        """

        # BattleEngine側から変更
        self.engine.enemy_sleep_turns = 2
        self.engine.enemy_poison_turns = 5
        self.engine.enemy_paralysis_turns = 3
        self.engine.enemy_dex_debuff_rate = 0.03

        # EnemyCombatant側にも反映されている
        self.assertEqual(
            self.engine.enemy_combatant.sleep_turns,
            2,
        )

        self.assertEqual(
            self.engine.enemy_combatant.poison_turns,
            5,
        )

        self.assertEqual(
            self.engine.enemy_combatant.paralysis_turns,
            3,
        )

        self.assertEqual(
            self.engine.enemy_combatant.dex_debuff_rate,
            0.03,
        )

        # EnemyCombatant側から変更しても
        # BattleEngine側から確認できる
        self.engine.enemy_combatant.poison_turns = 1

        self.assertEqual(
            self.engine.enemy_poison_turns,
            1,
        )


    def test_enemy_initiative_is_managed_by_combatant(self):
        """
        敵のイニシアチブが
        EnemyCombatant側で管理されることを確認。
        """

        # BattleEngine側から変更
        self.engine.enemy_initiative += 25

        self.assertEqual(
            self.engine.enemy_initiative,
            25,
        )

        self.assertEqual(
            self.engine.enemy_combatant.initiative,
            25,
        )

        # EnemyCombatant側から変更しても
        # BattleEngine側から確認できる
        self.engine.enemy_combatant.initiative = 80

        self.assertEqual(
            self.engine.enemy_initiative,
            80,
        )


    def test_player_initiative_is_managed_by_combatant(self):
        """
        プレイヤーのイニシアチブが
        PlayerCombatant側で管理されることを確認。
        """

        # BattleEngine側から変更
        self.engine.player_initiative += 30

        self.assertEqual(
            self.engine.player_initiative,
            30,
        )

        self.assertEqual(
            self.engine.player_combatant.initiative,
            30,
        )

        # PlayerCombatant側から変更
        self.engine.player_combatant.initiative = 75

        self.assertEqual(
            self.engine.player_initiative,
            75,
        )


    def test_enemy_combatants_are_managed_as_list(self):
        """
        敵がリストで管理され、
        現在の敵も正しく取得できることを確認。
        """

        # 現在は1体だけ
        self.assertEqual(
            len(self.engine.enemy_combatants),
            1,
        )

        # 現在の敵はリストの先頭
        self.assertEqual(
            self.engine.enemy_combatant,
            self.engine.enemy_combatants[0],
        )

        # 生存している敵は1体
        alive_enemies = (
            self.engine
            .get_alive_enemy_combatants()
        )

        self.assertEqual(
            len(alive_enemies),
            1,
        )

        # HPを0にする
        self.engine.enemy_hp = 0

        # 生存敵が0体になる
        alive_enemies = (
            self.engine
            .get_alive_enemy_combatants()
        )

        self.assertEqual(
            len(alive_enemies),
            0,
        )


    def test_select_random_alive_enemy(self):
        """
        生存している敵の中から
        ランダムでターゲットを選べることを確認。
        """

        second_enemy_data = Enemy.objects.create(
            name="2体目スライム",
            max_hp=40,
            max_mp=0,
            strength=6,
            intelligence=3,
            dexterity=5,
            agility=5,
            vitality=5,
            luck=3,
            attribute="grass",
            exp_min=7,
            exp_max=12,
        )

        second_enemy = EnemyCombatant(
            second_enemy_data
        )

        self.engine.enemy_combatants.append(
            second_enemy
        )

        # ランダム選択結果を
        # 2体目(index=1)に固定する
        with patch(
            "apps.battle.services.random.choice",
            return_value=1,
        ):
            result = (
                self.engine
                .select_random_alive_enemy()
            )

        self.assertTrue(result)

        self.assertEqual(
            self.engine.current_enemy_index,
            1,
        )

        self.assertEqual(
            self.engine.enemy.name,
            "2体目スライム",
        )

        self.assertEqual(
            self.engine.enemy_hp,
            40,
        )


    def test_battle_with_two_enemies(self):
        """
        敵が2体いる場合、
        1体倒しても戦闘が終了せず、
        全員倒すまで戦闘が続くことを確認。
        """

        second_enemy_data = Enemy.objects.create(
            name="2体目スライム",
            max_hp=1,
            max_mp=0,
            strength=1,
            intelligence=1,
            dexterity=1,
            agility=1,
            vitality=1,
            luck=1,
            attribute="grass",
            exp_min=7,
            exp_max=12,
        )

        second_enemy = EnemyCombatant(
            second_enemy_data
        )

        self.engine.enemy_combatants.append(
            second_enemy
        )

        # 1体目もすぐ倒せるようにする
        self.engine.enemy_combatants[0].hp = 1

        # プレイヤーを十分強くする
        self.character.strength = 100
        self.character.dexterity = 100
        self.character.agility = 100

        # 命中判定などを成功固定
        with patch.object(
            BattleEngine,
            "roll_percent",
            return_value=True,
        ):
            result = self.engine.run()

        self.assertEqual(
            result["winner"],
            "player",
        )

        # 2体とも倒れている
        self.assertEqual(
            len(
                self.engine
                .get_alive_enemy_combatants()
            ),
            0,
        )


    def test_battle_engine_accepts_three_enemies(self):
        """
        BattleEngineが最大3体の敵を
        受け取れることを確認。
        """

        enemy2 = Enemy.objects.create(
            name="テストゴブリン",
            max_hp=30,
            max_mp=0,
            strength=5,
            intelligence=3,
            dexterity=5,
            agility=5,
            vitality=5,
            luck=3,
            attribute="neutral",
            exp_min=7,
            exp_max=12,
        )

        enemy3 = Enemy.objects.create(
            name="テストウルフ",
            max_hp=30,
            max_mp=0,
            strength=5,
            intelligence=3,
            dexterity=5,
            agility=7,
            vitality=4,
            luck=4,
            attribute="grass",
            exp_min=7,
            exp_max=12,
        )

        engine = BattleEngine(
            self.character,
            [
                self.enemy,
                enemy2,
                enemy3,
            ],
        )

        self.assertEqual(
            len(engine.enemy_combatants),
            3,
        )

        self.assertEqual(
            engine.enemy_combatants[0].name,
            self.enemy.name,
        )

        self.assertEqual(
            engine.enemy_combatants[1].name,
            "テストゴブリン",
        )

        self.assertEqual(
            engine.enemy_combatants[2].name,
            "テストウルフ",
        )


    def test_physical_all_attack_hits_all_enemies(self):
        """
        物理全体攻撃が
        生存している敵全員に当たることを確認。
        """

        enemy2 = Enemy.objects.create(
            name="敵2",
            max_hp=30,
            max_mp=0,
            vitality=4,
            agility=4,
            luck=3,
            attribute="grass",
        )

        enemy3 = Enemy.objects.create(
            name="敵3",
            max_hp=30,
            max_mp=0,
            vitality=4,
            agility=4,
            luck=3,
            attribute="grass",
        )

        engine = BattleEngine(
            self.character,
            [
                self.enemy,
                enemy2,
                enemy3,
            ],
        )

        # 命中・クリティカル判定を成功固定
        with patch.object(
            engine,
            "roll_percent",
            return_value=True,
        ):
            engine.player_physical_skill_hit_all(
                skill_name="テスト全体攻撃",
                base_damage=10,
                attribute="neutral",
            )

        for enemy in engine.enemy_combatants:
            self.assertLess(
                enemy.hp,
                enemy.max_hp,
            )


    def test_flashbang_targets_all_enemies(self):
        """
        フラッシュバングが
        生存敵全員へ麻痺判定することを確認。
        """

        enemy2 = Enemy.objects.create(
            name="敵2",
            max_hp=30,
            max_mp=0,
        )

        enemy3 = Enemy.objects.create(
            name="敵3",
            max_hp=30,
            max_mp=0,
        )

        engine = BattleEngine(
            self.character,
            [
                self.enemy,
                enemy2,
                enemy3,
            ],
        )

        with (
            patch.object(
                engine,
                "roll_percent",
                return_value=True,
            ),
            patch(
                "apps.battle.services.random.randint",
                return_value=2,
            ),
        ):
            engine.skill_flashbang()

        for enemy in engine.enemy_combatants:
            self.assertEqual(
                enemy.paralysis_turns,
                2,
            )


    def test_mirage_makes_normal_attack_hit_all_enemies(self):
        """
        蜃気楼の次の通常攻撃が
        敵全体攻撃になることを確認する。
        """

        enemy2 = Enemy.objects.create(
            name="敵2",
            max_hp=30,
            max_mp=0,
            vitality=4,
            agility=4,
            luck=3,
        )

        enemy3 = Enemy.objects.create(
            name="敵3",
            max_hp=30,
            max_mp=0,
            vitality=4,
            agility=4,
            luck=3,
        )

        engine = BattleEngine(
            self.character,
            [
                self.enemy,
                enemy2,
                enemy3,
            ],
        )

        engine.mirage_active = True

        with patch.object(
            engine,
            "roll_percent",
            return_value=True,
        ):
            engine.player_normal_attack()

        # 全員ダメージを受けている
        for enemy in engine.enemy_combatants:

            self.assertLess(
                enemy.hp,
                enemy.max_hp,
            )

        # 1回使ったので解除される
        self.assertFalse(
            engine.mirage_active
        )


    def test_battle_starts_with_100_stamina(self):
        """
        探索戦闘はDB上のSTに関係なく
        100STから始まることを確認する。
        """

        self.character.current_stamina = 30
        self.character.save(
            update_fields=[
                "current_stamina",
            ]
        )

        engine = BattleEngine(
            self.character,
            self.enemy,
        )

        self.assertEqual(
            engine.player_stamina,
            100,
        )


    def test_stamina_reduces_battle_stats(self):
        """
        ST低下によって
        DEX・AGI・VIT・LUKが低下することを確認する。
        """

        engine = BattleEngine(
            self.character,
            self.enemy,
        )

        target_stats = (
            "dexterity",
            "agility",
            "vitality",
            "luck",
        )

        # ST100時の値
        full_stats = {
            stat: engine.get_player_stat(
                stat
            )
            for stat in target_stats
        }

        # ST50
        engine.player_combatant.stamina = 50

        for stat in target_stats:

            self.assertAlmostEqual(
                engine.get_player_stat(stat),
                full_stats[stat] * 0.75,
            )

        # ST0
        engine.player_combatant.stamina = 0

        for stat in target_stats:

            self.assertAlmostEqual(
                engine.get_player_stat(stat),
                full_stats[stat] * 0.50,
            )


    def test_player_action_consumes_stamina_without_saving_db(self):
        """
        1行動で5ST消費するが、
        CharacterのDB上のSTは変更されないことを確認。
        """

        self.character.current_stamina = 100
        self.character.save(
            update_fields=[
                "current_stamina",
            ]
        )

        engine = BattleEngine(
            self.character,
            self.enemy,
        )

        engine.finish_player_action(
            "normal"
        )

        # 戦闘中は5減る
        self.assertEqual(
            engine.player_stamina,
            95,
        )

        # DBには保存しない
        self.character.refresh_from_db()

        self.assertEqual(
            self.character.current_stamina,
            100,
        )


    def test_enemy_statuses_are_independent(self):
        """
        複数敵の状態異常が
        敵ごとに独立していることを確認する。
        """

        enemy2 = Enemy.objects.create(
            name="状態異常テスト敵2",
            max_hp=30,
            max_mp=0,
        )

        engine = BattleEngine(
            self.character,
            [
                self.enemy,
                enemy2,
            ],
        )

        # 敵1だけに状態異常を付与
        engine.current_enemy_index = 0

        engine.enemy_poison_turns = 5
        engine.enemy_sleep_turns = 3
        engine.enemy_paralysis_turns = 2

        # 敵2へ切り替える
        engine.current_enemy_index = 1

        # 敵2には影響していない
        self.assertEqual(
            engine.enemy_poison_turns,
            0,
        )

        self.assertEqual(
            engine.enemy_sleep_turns,
            0,
        )

        self.assertEqual(
            engine.enemy_paralysis_turns,
            0,
        )


    def test_sleep_only_stops_affected_enemy(self):
        """
        睡眠状態の敵だけが行動不能になり、
        他の敵は通常通り行動できることを確認する。
        """

        enemy2 = Enemy.objects.create(
            name="睡眠テスト敵2",
            max_hp=30,
            max_mp=0,
            strength=5,
            dexterity=5,
            agility=5,
        )

        engine = BattleEngine(
            self.character,
            [
                self.enemy,
                enemy2,
            ],
        )

        # 敵1だけ睡眠
        engine.current_enemy_index = 0
        engine.enemy_sleep_turns = 1

        before_hp = engine.player_hp

        # 敵1は眠っているので攻撃できない
        engine.enemy_turn()

        self.assertEqual(
            engine.player_hp,
            before_hp,
        )

        # 敵2へ変更
        engine.current_enemy_index = 1

        # 命中を確定させる
        with patch.object(
            engine,
            "roll_percent",
            return_value=True,
        ):
            engine.enemy_turn()

        # 敵2は普通に攻撃できる
        self.assertLess(
            engine.player_hp,
            before_hp,
        )


    def test_shadow_step_reflects_to_attacking_enemy(self):
        """
        複数敵戦闘でシャドウステップの反射が
        実際に攻撃してきた敵へ返ることを確認する。
        """

        enemy2 = Enemy.objects.create(
            name="反射テスト敵2",
            max_hp=30,
            max_mp=0,
            strength=5,
            dexterity=5,
            agility=5,
        )

        engine = BattleEngine(
            self.character,
            [
                self.enemy,
                enemy2,
            ],
        )

        engine.shadow_step_turns = 3

        # 敵2が攻撃する
        engine.current_enemy_index = 1

        with patch.object(
            engine,
            "roll_percent",
            return_value=True,
        ):
            engine.enemy_attack()

        # 攻撃していない敵1には反射されない
        self.assertEqual(
            engine.enemy_combatants[0].hp,
            engine.enemy_combatants[0].max_hp,
        )

        # 攻撃した敵2だけ反射ダメージ
        self.assertLess(
            engine.enemy_combatants[1].hp,
            engine.enemy_combatants[1].max_hp,
        )


    def test_counter_hits_attacking_enemy(self):
        """
        複数敵戦闘で反撃が
        実際に攻撃してきた敵へ当たることを確認する。
        """

        enemy2 = Enemy.objects.create(
            name="反撃テスト敵2",
            max_hp=30,
            max_mp=0,
            strength=5,
            dexterity=5,
            agility=5,
            vitality=5,
            luck=3,
        )

        engine = BattleEngine(
            self.character,
            [
                self.enemy,
                enemy2,
            ],
        )

        engine.counter_stance_turns = 2
        engine.counter_remaining = 3

        # 敵2が攻撃する
        engine.current_enemy_index = 1

        with patch.object(
            engine,
            "roll_percent",
            return_value=True,
        ):
            engine.enemy_attack()

        # 敵1は無傷
        self.assertEqual(
            engine.enemy_combatants[0].hp,
            engine.enemy_combatants[0].max_hp,
        )

        # 攻撃した敵2に反撃
        self.assertLess(
            engine.enemy_combatants[1].hp,
            engine.enemy_combatants[1].max_hp,
        )

        # 反撃可能回数も3 → 2
        self.assertEqual(
            engine.counter_remaining,
            2,
        )


class CombatantTests(TestCase):

    def setUp(self):

        self.user = User.objects.create_user(
            date_joined=beginner_test_now() - BeginnerTestTimedelta(days=7),
            user_id="combatant_test_user",
            email="combatant@example.com",
            password="testpass123",
        )

        self.character = Character.objects.create(
            user=self.user,
            name="戦闘テスト",
            race="human",
            job="wanderer",
        )

        self.enemy = Enemy.objects.create(
            name="戦闘用スライム",
            max_hp=30,
            max_mp=0,
            strength=5,
            intelligence=3,
            dexterity=4,
            agility=4,
            vitality=4,
            luck=3,
            attribute="grass",
            exp_min=7,
            exp_max=12,
        )


    def test_enemy_combatant(self):
        """
        敵の戦闘用オブジェクトが
        正しく作られることを確認する。
        """

        enemy = EnemyCombatant(
            self.enemy
        )

        self.assertEqual(
            enemy.hp,
            30,
        )

        self.assertTrue(
            enemy.is_alive()
        )

        enemy.take_damage(10)

        self.assertEqual(
            enemy.hp,
            20,
        )


    def test_priest_combatant_bonus(self):
        """
        プリーストのHP・MP補正を確認する。
        """

        self.character.job = "priest"

        self.character.max_hp = 100
        self.character.current_hp = 100

        self.character.max_mp = 100
        self.character.current_mp = 100

        player = PlayerCombatant(
            self.character
        )

        self.assertEqual(
            player.max_hp,
            105,
        )

        self.assertEqual(
            player.hp,
            105,
        )

        self.assertEqual(
            player.max_mp,
            105,
        )

        self.assertEqual(
            player.mp,
            105,
        )

    def test_equipment_bonus_is_added_to_battle_stat(
        self,
    ):
        """
        装備補正が戦闘ステータスへ
        加算されることを確認。
        """

        item = Item.objects.create(
            name="戦闘テスト鉄の剣",
            category=Item.Category.EQUIPMENT,
        )

        equipment = Equipment.objects.create(
            item=item,
            rank=Equipment.Rank.E,
            slot=Equipment.Slot.WEAPON,
            style=Equipment.Style.PHYSICAL,
            base_battle_power=120,

            strength_rate=60,
            intelligence_rate=0,
            dexterity_rate=20,
            agility_rate=10,
            vitality_rate=0,
            luck_rate=10,
        )

        OwnedEquipment.objects.create(
            character=self.character,
            equipment=equipment,
            battle_power=120,
            is_equipped=True,
        )

        # 元STR5
        # 装備補正+57（120 × 0.8 × 0.6 の小数部を切り捨て）
        # = 62
        #
        # テストキャラがwandererなので
        # STRには職業補正なし。

        engine = BattleEngine(
            self.character,
            self.enemy,
        )

        self.assertEqual(
            engine.get_player_stat(
                "strength"
            ),
            62,
        )


class ExplorationDropTests(TestCase):

    def setUp(self):

        self.user = User.objects.create_user(
            date_joined=beginner_test_now() - BeginnerTestTimedelta(days=7),
            user_id="drop_test_user",
            email="drop@example.com",
            password="testpass123",
        )

        self.character = (
            Character.objects.create(
                user=self.user,
                name="ドロップテスト",
            )
        )


    def prepare_beginner_drop(self, hours, equipment_drop):
        self.user.date_joined = (
            beginner_test_now()
            - BeginnerTestTimedelta(hours=hours)
        )
        self.user.save(update_fields=["date_joined"])

        FloorDropItem.objects.filter(floor=1).delete()

        item = Item.objects.create(
            name="初心者ドロップ確認用",
            category=(
                Item.Category.EQUIPMENT
                if equipment_drop
                else Item.Category.MATERIAL
            ),
        )

        if equipment_drop:
            Equipment.objects.create(
                item=item,
                rank=Equipment.Rank.E,
                slot=Equipment.Slot.WEAPON,
                style=Equipment.Style.PHYSICAL,
                base_battle_power=120,
                strength_rate=60,
                intelligence_rate=0,
                dexterity_rate=20,
                agility_rate=10,
                vitality_rate=0,
                luck_rate=10,
            )

        FloorDropItem.objects.create(
            floor=1,
            item=item,
            drop_weight=100,
        )

        return item

    def check_beginner_drop(
        self, hours, equipment_drop, roll, expected,
        guaranteed=False,
    ):
        item = self.prepare_beginner_drop(
            hours, equipment_drop
        )

        with patch(
            "apps.battle.drops.random.random",
            return_value=roll,
        ):
            result = grant_exploration_drop(
                self.character,
                1,
                guaranteed=guaranteed,
            )

        if expected is None:
            self.assertIsNone(result)
        else:
            self.assertIsNotNone(result)
            self.assertEqual(result["kind"], expected)

        self.assertEqual(
            OwnedEquipment.objects.filter(
                character=self.character,
                equipment__item=item,
            ).count(),
            int(expected == "equipment"),
        )

        self.assertEqual(
            InventoryItem.objects.filter(
                character=self.character,
                item=item,
            ).count(),
            int(expected == "item"),
        )

    def test_normal_user_has_no_bonus_drop(self):
        self.check_beginner_drop(168, True, 0.04, None)

    def test_beginner_equipment_bonus_drop(self):
        self.check_beginner_drop(
            1, True, 0.04, "equipment"
        )

    def test_beginner_material_has_no_bonus_drop(self):
        self.check_beginner_drop(1, False, 0.04, None)

    def test_beginner_normal_material_drop(self):
        self.check_beginner_drop(
            1, False, 0.01, "item"
        )

    def test_beginner_drop_rate_upper_boundary(self):
        self.check_beginner_drop(1, True, 0.05, None)

    def test_expired_beginner_drop(self):
        self.check_beginner_drop(72, True, 0.04, None)

    def test_beginner_guaranteed_drop(self):
        self.check_beginner_drop(
            1, True, 0.99, "equipment",
            guaranteed=True,
        )


    def test_no_drop_when_roll_fails(self):
        """
        1%抽選に外れた場合、
        何も獲得しない。
        """

        item = Item.objects.create(
            name="テスト素材",
            category=Item.Category.MATERIAL,
        )

        FloorDropItem.objects.create(
            floor=1,
            item=item,
            drop_weight=100,
        )

        with patch(
            "apps.battle.drops.random.random",
            return_value=0.50,
        ):

            result = (
                grant_exploration_drop(
                    self.character,
                    1,
                )
            )

        self.assertIsNone(result)

        self.assertFalse(
            InventoryItem.objects.filter(
                character=self.character,
                item=item,
            ).exists()
        )


    def test_normal_item_drop(self):
        """
        通常アイテムが当選した場合、
        InventoryItemへ追加される。
        """

        item = Item.objects.create(
            name="テスト素材",
            category=Item.Category.MATERIAL,
        )

        FloorDropItem.objects.filter(
        floor=1
        ).delete()

        FloorDropItem.objects.create(
            floor=1,
            item=item,
            drop_weight=100,
        )

        with patch(
            "apps.battle.drops.random.random",
            return_value=0.0,
        ):

            result = (
                grant_exploration_drop(
                    self.character,
                    1,
                )
            )

        inventory = (
            InventoryItem.objects.get(
                character=self.character,
                item=item,
            )
        )

        self.assertEqual(
            inventory.quantity,
            1,
        )

        self.assertEqual(
            result["kind"],
            "item",
        )


    def test_equipment_drop_creates_owned_equipment(
        self,
    ):
        """
        装備品が当選した場合、
        OwnedEquipmentを1つ生成する。
        """

        item = Item.objects.create(
            name="鉄の剣",
            category=Item.Category.EQUIPMENT,
        )

        equipment = Equipment.objects.create(
            item=item,
            rank=Equipment.Rank.E,
            slot=Equipment.Slot.WEAPON,
            style=Equipment.Style.PHYSICAL,

            base_battle_power=120,

            strength_rate=60,
            intelligence_rate=0,
            dexterity_rate=20,
            agility_rate=10,
            vitality_rate=0,
            luck_rate=10,
        )

        FloorDropItem.objects.filter(
            floor=1
        ).delete()


        FloorDropItem.objects.create(
            floor=1,
            item=item,
            drop_weight=100,
        )

        with patch(
            "apps.battle.drops.random.random",
            return_value=0.0,
        ):

            result = (
                grant_exploration_drop(
                    self.character,
                    1,
                )
            )

        owned = (
            OwnedEquipment.objects.get(
                character=self.character,
                equipment=equipment,
            )
        )

        self.assertEqual(
            owned.enhancement_level,
            0,
        )

        self.assertEqual(
            owned.battle_power,
            16,
        )
        self.assertEqual(result["battle_power"], 16)

        self.assertEqual(
            result["kind"],
            "equipment",
        )

        self.assertEqual(
            result["rank"],
            "E",
        )


# ============================================================
# 探索ボス進行テスト
# ============================================================

class ExplorationBossProgressionTests(TestCase):

    def setUp(self):
        """
        ボス探索テスト用の
        ユーザー・キャラクター・ボスを作成する。
        """

        self.user = User.objects.create_user(
            date_joined=beginner_test_now() - BeginnerTestTimedelta(days=7),
            user_id="boss_test_user",
            email="boss_test@example.com",
            password="testpass123",
        )

        self.character = Character.objects.create(
            user=self.user,
            name="ボステスト勇者",
            race="human",
            job="wanderer",
        )

        # 1階ボス
        self.boss = Enemy.objects.create(
            name="テストキングスライム",
            floor=1,
            is_boss=True,
            max_hp=150,
            max_mp=20,
            strength=10,
            intelligence=10,
            dexterity=10,
            agility=10,
            vitality=10,
            luck=10,
            attribute="grass",
            exp_min=7,
            exp_max=12,
        )

        self.client.force_login(
            self.user
        )


    def test_boss_appears_with_05_percent_roll(self):
        """
        探索200回未満でも、
        0.5%抽選に当選すれば
        ボスが出現することを確認する。
        """

        progress = FloorProgress.objects.create(
            character=self.character,
            floor=1,
            exploration_count=1,
        )

        # 0.0049 = 0.49%
        # 0.5%未満なので当選
        with patch(
            "apps.battle.progression.random.random",
            return_value=0.0049,
        ):

            result = should_encounter_boss(
                progress
            )

        self.assertTrue(
            result
        )


    def test_boss_is_guaranteed_at_200_explorations(self):
        """
        0.5%抽選に外れる値でも、
        200回探索していれば
        ボスが確定出現することを確認する。
        """

        progress = FloorProgress.objects.create(
            character=self.character,
            floor=1,
            exploration_count=200,
        )

        with patch(
            "apps.battle.progression.random.random",
            return_value=0.999,
        ):

            result = should_encounter_boss(
                progress
            )

        self.assertTrue(
            result
        )


    def test_defeated_boss_uses_same_encounter_conditions(self):
        """撃破済みでも0.5%抽選と200回保証を適用する。"""

        progress = FloorProgress.objects.create(
            character=self.character,
            floor=1,
            exploration_count=200,
            boss_defeated=True,
        )

        for count, roll, expected in [
            (1, 0.0049, True),
            (199, 0.005, False),
            (200, 0.999, True),
            (201, 0.999, True),
        ]:
            with self.subTest(count=count, roll=roll):
                progress.exploration_count = count
                with patch(
                    "apps.battle.progression.random.random",
                    return_value=roll,
                ):
                    self.assertEqual(should_encounter_boss(progress), expected)


    def test_boss_win_unlocks_next_floor(self):
        """
        ボス撃破時に
        boss_defeated=Trueとなり、
        次の階が解放されることを確認する。
        """

        progress = FloorProgress.objects.create(
            character=self.character,
            floor=1,
            exploration_count=50,
        )

        battle_result = {
            "winner": "player",
            "logs": [],
            "exp_gained": 0,
        }

        with patch(
            "apps.battle.views.should_encounter_boss",
            return_value=True,
        ), patch(
            "apps.battle.views.BattleEngine"
        ) as mock_engine, patch(
            "apps.battle.views.grant_exploration_drop",
            return_value=None,
        ):

            mock_engine.return_value.run.return_value = (
                battle_result
            )

            response = self.client.post(
                reverse(
                    "battle:battle"
                ),
                {
                    "floor": 1,
                },
            )

        self.assertEqual(
            response.status_code,
            200,
        )

        progress.refresh_from_db()

        self.assertEqual(progress.exploration_count, 0)

        self.assertTrue(
            progress.boss_defeated
        )

        self.assertEqual(
            get_max_unlocked_floor(
                self.character
            ),
            2,
        )


    def test_boss_loss_resets_exploration_count(self):
        """
        ボス戦に負けた場合、
        その階層の探索回数が
        0へ戻ることを確認する。
        """

        progress = FloorProgress.objects.create(
            character=self.character,
            floor=1,
            exploration_count=199,
        )

        battle_result = {
            "winner": "enemy",
            "logs": [],
            "exp_gained": 0,
        }

        with patch(
            "apps.battle.views.should_encounter_boss",
            return_value=True,
        ), patch(
            "apps.battle.views.BattleEngine"
        ) as mock_engine:

            mock_engine.return_value.run.return_value = (
                battle_result
            )

            response = self.client.post(
                reverse(
                    "battle:battle"
                ),
                {
                    "floor": 1,
                },
            )

        self.assertEqual(
            response.status_code,
            200,
        )

        progress.refresh_from_db()

        self.assertEqual(
            progress.exploration_count,
            0,
        )

        self.assertFalse(
            progress.boss_defeated
        )


    def test_boss_reencounter_preserves_unlock_and_restarts_count(self):
        """再戦の全勝敗で回数をリセットし、解放済み階層を維持する。"""
        progress = FloorProgress.objects.create(
            character=self.character,
            floor=1,
            exploration_count=199,
            boss_defeated=True,
        )
        other_floor = FloorProgress.objects.create(
            character=self.character,
            floor=2,
            exploration_count=37,
        )
        for winner in ["player", "enemy", "draw"]:
            with self.subTest(winner=winner):
                progress.exploration_count = 199
                progress.save(update_fields=["exploration_count"])
                Character.objects.filter(pk=self.character.pk).update(
                    exploration_cooldown_until=None,
                )
                with (
                    patch(
                        "apps.battle.progression.random.random",
                        return_value=0.999,
                    ),
                    patch("apps.battle.views.BattleEngine") as engine,
                    patch("apps.battle.views.grant_exploration_drop", return_value=None),
                ):
                    engine.return_value.run.return_value = {
                        "winner": winner, "logs": [], "exp_gained": 0,
                    }
                    response = self.client.post(reverse("battle:battle"), {"floor": 1})
                self.assertEqual(response.status_code, 200)
                self.assertTrue(response.context["boss_encounter"])
                enemies = response.context["enemies"]
                self.assertEqual(len(enemies), 1)
                self.assertTrue(enemies[0].is_boss)
                self.assertEqual(enemies[0].floor, 1)
                progress.refresh_from_db()
                self.assertEqual(progress.exploration_count, 0)
                self.assertTrue(progress.boss_defeated)
                self.assertEqual(get_max_unlocked_floor(self.character), 2)
                other_floor.refresh_from_db()
                self.assertEqual(other_floor.exploration_count, 37)

    def test_exploration_after_boss_win_returns_to_normal_roll(self):
        """200回目で勝っても、次の探索は確定ボスにならない。"""
        progress = FloorProgress.objects.create(
            character=self.character, floor=1, exploration_count=199,
        )
        with (
            patch("apps.battle.progression.random.random", return_value=0.999),
            patch("apps.battle.views.BattleEngine") as engine,
            patch("apps.battle.views.grant_exploration_drop", return_value=None),
        ):
            engine.return_value.run.return_value = {
                "winner": "player", "logs": [], "exp_gained": 0,
            }
            first = self.client.post(reverse("battle:battle"), {"floor": 1})
            self.assertTrue(first.context["boss_encounter"])
            Character.objects.filter(pk=self.character.pk).update(
                exploration_cooldown_until=None,
            )
            second = self.client.post(reverse("battle:battle"), {"floor": 1})
        self.assertEqual(second.status_code, 200)
        self.assertFalse(second.context["boss_encounter"])
        progress.refresh_from_db()
        self.assertEqual(progress.exploration_count, 1)
        self.assertTrue(progress.boss_defeated)


class ArenaVacantClaimTests(TestCase):
    """
    闘技場の空席マスター獲得テスト。
    """

    def setUp(self):
        self.user = User.objects.create_user(
            date_joined=beginner_test_now() - BeginnerTestTimedelta(days=7),
            user_id="arena_claim_user",
            email="arena_claim@example.com",
            password="testpass123",
        )

        self.other_user = User.objects.create_user(
            date_joined=beginner_test_now() - BeginnerTestTimedelta(days=7),
            user_id="arena_claim_other",
            email="arena_claim_other@example.com",
            password="testpass123",
        )

        self.character = Character.objects.create(
            user=self.user,
            name="空席挑戦者",
            max_hp=100,
            max_mp=50,
        )

        self.other = Character.objects.create(
            user=self.other_user,
            name="空席先客",
        )

        self.floor = ArenaFloor.objects.get(
            floor=1,
        )

        self.state = ArenaState.objects.create(
            character=self.character,
            floor=self.floor,
            current_hp=20,
            current_mp=10,
        )

    # ========================================
    # 空席獲得成功
    # ========================================

    def test_claim_vacant_floor(self):

        result = claim_vacant_arena_floor(
            self.character
        )

        self.assertEqual(result, "claimed")

        self.floor.refresh_from_db()
        self.state.refresh_from_db()

        self.assertEqual(
            self.floor.master,
            self.character,
        )

        self.assertEqual(
            self.state.current_hp,
            100,
        )

        self.assertEqual(
            self.state.current_mp,
            50,
        )

    # ========================================
    # 既に他プレイヤーがマスター
    # ========================================

    def test_cannot_claim_occupied_floor(self):

        self.floor.master = self.other
        self.floor.save()

        result = claim_vacant_arena_floor(
            self.character
        )

        self.assertEqual(result, "occupied")

        self.floor.refresh_from_db()
        self.state.refresh_from_db()

        self.assertEqual(
            self.floor.master,
            self.other,
        )

        self.assertEqual(
            self.state.current_hp,
            20,
        )

    # ========================================
    # 自分がマスターの場合の再取得禁止
    # ========================================

    def test_already_master_does_not_heal(self):

        claim_vacant_arena_floor(
            self.character
        )

        self.state.current_hp = 5
        self.state.current_mp = 2
        self.state.save()

        result = claim_vacant_arena_floor(
            self.character
        )

        self.state.refresh_from_db()

        self.assertEqual(
            result,
            "already_master",
        )

        self.assertEqual(
            self.state.current_hp,
            5,
        )

        self.assertEqual(
            self.state.current_mp,
            2,
        )

    # ========================================
    # 複数階のマスターになることを防止
    # ========================================

    def test_cannot_master_multiple_floors(self):

        claim_vacant_arena_floor(
            self.character
        )

        floor2 = ArenaFloor.objects.get(
            floor=2,
        )

        self.state.floor = floor2
        self.state.save(
            update_fields=["floor"]
        )

        with self.assertRaises(ValueError):
            claim_vacant_arena_floor(
                self.character
            )

        floor2.refresh_from_db()

        self.assertIsNone(
            floor2.master
        )


    def test_claim_starts_cooldown(self):
        result = claim_vacant_arena_floor(
            self.character
        )

        self.assertEqual(result, "claimed")

        self.character.refresh_from_db()

        remaining = (
            self.character.exploration_cooldown_until
            - timezone.now()
        ).total_seconds()

        self.assertGreater(remaining, 35)
        self.assertLessEqual(remaining, 40)


    def test_cannot_claim_during_cooldown(self):
        self.character.exploration_cooldown_until = (
            timezone.now() + timedelta(seconds=60)
        )
        self.character.save(
            update_fields=["exploration_cooldown_until"]
        )

        with self.assertRaisesRegex(
            ValueError,
            "クールタイム中",
        ):
            claim_vacant_arena_floor(
                self.character
            )

        self.floor.refresh_from_db()
        self.assertIsNone(self.floor.master)


    def test_reduced_claim_cooldown_is_20_seconds(self):
        self.character.exploration_cooldown_reduced_until = (
            timezone.now() + timedelta(days=1)
        )
        self.character.save(
            update_fields=["exploration_cooldown_reduced_until"]
        )

        claim_vacant_arena_floor(self.character)

        self.character.refresh_from_db()

        remaining = (
            self.character.exploration_cooldown_until
            - timezone.now()
        ).total_seconds()

        self.assertGreater(remaining, 15)
        self.assertLessEqual(remaining, 20)


class ArenaMasterChallengeTests(TestCase):

    def setUp(self):
        self.user1 = User.objects.create_user(
            date_joined=beginner_test_now() - BeginnerTestTimedelta(days=7),
            user_id="arena_master_test1",
            email="arena_master1@example.com",
            password="testpass123",
        )

        self.user2 = User.objects.create_user(
            date_joined=beginner_test_now() - BeginnerTestTimedelta(days=7),
            user_id="arena_master_test2",
            email="arena_master2@example.com",
            password="testpass123",
        )

        self.challenger = Character.objects.create(
            user=self.user1,
            name="マスター挑戦者",
            max_hp=100,
            max_mp=50,
        )

        self.defender = Character.objects.create(
            user=self.user2,
            name="マスター防衛者",
            max_hp=80,
            max_mp=30,
        )

        self.floor = ArenaFloor.objects.get(floor=1)
        self.floor.master = self.defender
        self.floor.save(update_fields=["master"])

        self.challenger_state = ArenaState.objects.create(
            character=self.challenger,
            floor=self.floor,
            current_hp=40,
            current_mp=20,
        )

        self.defender_state = ArenaState.objects.create(
            character=self.defender,
            floor=self.floor,
            current_hp=70,
            current_mp=25,
        )

    # ========================================
    # 挑戦者勝利：マスター交代
    # ========================================

    def test_challenger_win_changes_master(self):

        fake_result = {
            "winner": "challenger",
            "logs": ["挑戦者の勝利"],
            "challenger_hp": 30,
            "challenger_mp": 10,
            "defender_hp": 0,
            "defender_mp": 5,
        }

        with patch(
            "apps.battle.arena_services.ArenaBattleEngine.run",
            return_value=fake_result,
        ):
            result = challenge_arena_master(
                self.challenger
            )

        self.floor.refresh_from_db()
        self.challenger_state.refresh_from_db()
        self.defender_state.refresh_from_db()

        # 勝者がマスターになる
        self.assertEqual(
            self.floor.master,
            self.challenger,
        )

        # 挑戦者は1階を維持
        self.assertEqual(
            self.challenger_state.floor_id,
            1,
        )

        # 旧マスターは2階へ移動
        self.assertEqual(
            self.defender_state.floor_id,
            2,
        )

        # 両者の闘技場HP/MPが全回復
        self.assertEqual(
            self.challenger_state.current_hp,
            100,
        )

        self.assertEqual(
            self.challenger_state.current_mp,
            50,
        )

        self.assertEqual(
            self.defender_state.current_hp,
            80,
        )

        self.assertEqual(
            self.defender_state.current_mp,
            30,
        )

        # 勝敗結果と履歴を確認
        self.assertEqual(
            result["winner"],
            "challenger",
        )

        history = ArenaBattleHistory.objects.get(
            pk=result["history_id"],
        )

        self.assertEqual(history.result, "win")
        self.assertEqual(history.floor, 1)
        self.assertEqual(
            history.defender_hp_after,
            0,
        )


    # ========================================
    # 挑戦者敗北：2階層下へ移動
    # ========================================

    def test_challenger_loss(self):

        fake_result = {
            "winner": "defender",
            "logs": ["防衛者の勝利"],
            "challenger_hp": 0,
            "challenger_mp": 5,
            "defender_hp": 35,
            "defender_mp": 15,
        }

        with patch(
            "apps.battle.arena_services.ArenaBattleEngine.run",
            return_value=fake_result,
        ):
            result = challenge_arena_master(
                self.challenger
            )

        self.floor.refresh_from_db()
        self.challenger_state.refresh_from_db()
        self.defender_state.refresh_from_db()

        # マスターは変更されない
        self.assertEqual(
            self.floor.master,
            self.defender,
        )

        # 挑戦者は1階からかわらない。
        self.assertEqual(
            self.challenger_state.floor_id,
            1,
        )

        # 挑戦者のHP/MPは全回復
        self.assertEqual(
            self.challenger_state.current_hp,
            100,
        )
        self.assertEqual(
            self.challenger_state.current_mp,
            50,
        )

        # 防衛者は残りHP/MPを引き継ぐ
        self.assertEqual(
            self.defender_state.current_hp,
            35,
        )
        self.assertEqual(
            self.defender_state.current_mp,
            15,
        )

        self.assertEqual(result["winner"], "defender")

        history = ArenaBattleHistory.objects.get(
            pk=result["history_id"]
        )
        self.assertEqual(history.result, "loss")


    # ========================================
    # 引き分け：挑戦者は2階層下へ
    # ========================================

    def test_challenger_draw(self):

        fake_result = {
            "winner": "draw",
            "logs": ["引き分け"],
            "challenger_hp": 20,
            "challenger_mp": 10,
            "defender_hp": 40,
            "defender_mp": 20,
        }

        with patch(
            "apps.battle.arena_services.ArenaBattleEngine.run",
            return_value=fake_result,
        ):
            result = challenge_arena_master(
                self.challenger
            )

        self.floor.refresh_from_db()
        self.challenger_state.refresh_from_db()
        self.defender_state.refresh_from_db()

        # マスターを維持
        self.assertEqual(
            self.floor.master,
            self.defender,
        )

        # 挑戦者は3階へ
        self.assertEqual(
            self.challenger_state.floor_id,
            1,
        )

        # 防衛者のHP/MPは引き継ぎ
        self.assertEqual(
            self.defender_state.current_hp,
            40,
        )
        self.assertEqual(
            self.defender_state.current_mp,
            20,
        )

        self.assertEqual(result["winner"], "draw")

        history = ArenaBattleHistory.objects.get(
            pk=result["history_id"]
        )
        self.assertEqual(history.result, "draw")

    # ========================================
    # 100階：マスター交代の境界確認
    # ========================================

    def test_win_at_floor_100(self):

        floor100 = ArenaFloor.objects.get(floor=100)

        # 既存の1階マスターを解除
        self.floor.master = None
        self.floor.save(update_fields=["master"])

        # 100階にマスターを設定
        floor100.master = self.defender
        floor100.save(update_fields=["master"])

        self.challenger_state.floor = floor100
        self.challenger_state.save(
            update_fields=["floor"]
        )

        self.defender_state.floor = floor100
        self.defender_state.save(
            update_fields=["floor"]
        )

        fake_result = {
            "winner": "challenger",
            "logs": ["100階で勝利"],
            "challenger_hp": 20,
            "challenger_mp": 10,
            "defender_hp": 0,
            "defender_mp": 5,
        }

        with patch(
            "apps.battle.arena_services.ArenaBattleEngine.run",
            return_value=fake_result,
        ):
            challenge_arena_master(
                self.challenger
            )

        floor100.refresh_from_db()
        self.challenger_state.refresh_from_db()
        self.defender_state.refresh_from_db()

        # 新マスターが誕生
        self.assertEqual(
            floor100.master,
            self.challenger,
        )

        # 100階を超えない
        self.assertEqual(
            self.challenger_state.floor_id,
            100,
        )
        self.assertEqual(
            self.defender_state.floor_id,
            100,
        )

        # 旧マスターは席を失う
        self.assertFalse(
            ArenaFloor.objects.filter(
                master=self.defender
            ).exists()
        )


    def set_beginner_user(self):
        user = self.challenger.user
        user.date_joined = timezone.now() - timedelta(hours=1)
        user.save(update_fields=["date_joined"])

    def test_beginner_win_grants_double_exp(self):
        self.set_beginner_user()

        fake_result = {
            "winner": "challenger",
            "logs": ["勝利"],
            "challenger_hp": 20,
            "challenger_mp": 10,
            "defender_hp": 0,
            "defender_mp": 5,
        }

        with patch(
            "apps.battle.arena_services.ArenaBattleEngine.run",
            return_value=fake_result,
        ), patch(
            "apps.battle.arena_services.random.randint",
            return_value=13,
        ):
            result = challenge_arena_master(self.challenger)

        self.challenger.refresh_from_db()

        self.assertEqual(result["gained_exp"], 26)
        self.assertEqual(self.challenger.exp, 26)
        self.assertEqual(
            ArenaBattleHistory.objects.get(
                pk=result["history_id"]
            ).gained_exp,
            26,
        )

    def test_beginner_loss_grants_double_exp(self):
        self.set_beginner_user()

        fake_result = {
            "winner": "defender",
            "logs": ["敗北"],
            "challenger_hp": 0,
            "challenger_mp": 5,
            "defender_hp": 30,
            "defender_mp": 10,
        }

        with patch(
            "apps.battle.arena_services.ArenaBattleEngine.run",
            return_value=fake_result,
        ):
            result = challenge_arena_master(self.challenger)

        self.challenger.refresh_from_db()

        self.assertEqual(result["gained_exp"], 16)
        self.assertEqual(self.challenger.exp, 16)

    def test_beginner_draw_grants_double_exp(self):
        self.set_beginner_user()

        fake_result = {
            "winner": "draw",
            "logs": ["引き分け"],
            "challenger_hp": 20,
            "challenger_mp": 10,
            "defender_hp": 30,
            "defender_mp": 10,
        }

        with patch(
            "apps.battle.arena_services.ArenaBattleEngine.run",
            return_value=fake_result,
        ):
            result = challenge_arena_master(self.challenger)

        self.challenger.refresh_from_db()

        self.assertEqual(result["gained_exp"], 16)
        self.assertEqual(self.challenger.exp, 16)


    def test_win_grants_exp_and_starts_cooldown(self):
        fake_result = {
            "winner": "challenger",
            "logs": ["勝利"],
            "challenger_hp": 20,
            "challenger_mp": 10,
            "defender_hp": 0,
            "defender_mp": 5,
        }

        original_hp = self.challenger.current_hp
        original_mp = self.challenger.current_mp

        with patch(
            "apps.battle.arena_services.ArenaBattleEngine.run",
            return_value=fake_result,
        ), patch(
            "apps.battle.arena_services.random.randint",
            return_value=13,
        ):
            result = challenge_arena_master(
                self.challenger
            )

        self.challenger.refresh_from_db()

        self.assertEqual(result["gained_exp"], 13)
        self.assertEqual(self.challenger.exp, 13)

        # 通常HP/MPは変化しない
        self.assertEqual(
            self.challenger.current_hp,
            original_hp,
        )
        self.assertEqual(
            self.challenger.current_mp,
            original_mp,
        )

        self.assertGreater(
            self.challenger.exploration_cooldown_until,
            timezone.now(),
        )


    def test_loss_grants_eight_exp(self):
        fake_result = {
            "winner": "defender",
            "logs": ["敗北"],
            "challenger_hp": 0,
            "challenger_mp": 5,
            "defender_hp": 30,
            "defender_mp": 10,
        }

        with patch(
            "apps.battle.arena_services.ArenaBattleEngine.run",
            return_value=fake_result,
        ):
            result = challenge_arena_master(
                self.challenger
            )

        self.challenger.refresh_from_db()

        self.assertEqual(result["gained_exp"], 8)
        self.assertEqual(self.challenger.exp, 8)


    def test_draw_grants_eight_exp(self):
        fake_result = {
            "winner": "draw",
            "logs": ["引き分け"],
            "challenger_hp": 20,
            "challenger_mp": 10,
            "defender_hp": 30,
            "defender_mp": 10,
        }

        with patch(
            "apps.battle.arena_services.ArenaBattleEngine.run",
            return_value=fake_result,
        ):
            result = challenge_arena_master(
                self.challenger
            )

        self.challenger.refresh_from_db()

        self.assertEqual(result["gained_exp"], 8)
        self.assertEqual(self.challenger.exp, 8)


    def test_cannot_battle_during_cooldown(self):
        self.challenger.exploration_cooldown_until = (
            timezone.now() + timedelta(seconds=60)
        )
        self.challenger.save(
            update_fields=["exploration_cooldown_until"]
        )

        with patch(
            "apps.battle.arena_services.ArenaBattleEngine.run"
        ) as mocked_run:

            with self.assertRaisesRegex(
                ValueError,
                "クールタイム中",
            ):
                challenge_arena_master(
                    self.challenger
                )

            mocked_run.assert_not_called()

        self.assertEqual(
            ArenaBattleHistory.objects.count(),
            0,
        )


class ArenaExpGrowthTests(TestCase):

    def test_arena_exp_does_not_heal_normal_hp_mp(self):

        user = User.objects.create_user(
            date_joined=beginner_test_now() - BeginnerTestTimedelta(days=7),
            user_id="arena_exp_user",
            email="arena_exp@example.com",
            password="testpass123",
        )

        character = Character.objects.create(
            user=user,
            name="闘技場EXPテスト",
            exp=99,
            current_hp=10,
            current_mp=5,
        )

        # HP成長を5回発生させる
        with patch(
            "apps.accounts.growth.random.choices",
            side_effect=[
                ["hp"] * 5,
                ["fire", "water", "grass"],
            ],
        ):
            result = apply_character_exp(
                character,
                8,
            )

        character.refresh_from_db()

        # 99 + 8 = 107なのでレベルアップ
        self.assertEqual(character.level, 2)
        self.assertEqual(character.exp, 7)

        # 闘技場では通常HP/MPが回復しない
        self.assertEqual(character.current_hp, 10)
        self.assertEqual(character.current_mp, 5)
        # 最大HPは正常に成長している
        self.assertEqual(character.max_hp, 70)

        self.assertEqual(result["gained_exp"], 8)
        self.assertEqual(result["level_up_count"], 1)
