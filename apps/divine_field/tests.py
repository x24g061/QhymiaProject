import random
from unittest.mock import patch

from django.test import TestCase

from .engine import (
    activate_guardian_personal_skill,
    advance_battle,
    check_defeat,
    create_game,
    get_attack_target_sides,
    get_available_guardian_personal_skills,
    get_cpu_sides,
    card_can_be_used,
    finish_action,
    get_card,
    player_defend,
    pray,
    get_guardian,
    get_next_battle_side,
    play_card,
    run_cpu_turn,
    try_activate_guardian_personal_skill,
)


class GuardianPersonalSkillTests(TestCase):

    def setUp(self):
        self.state = create_game()

        # テストしやすいように固定
        self.state["phase"] = "player_turn"
        self.state["winner"] = None

        self.state["player_hp"] = 30
        self.state["cpu_hp"] = 30

        self.state["player_mp"] = 10
        self.state["cpu_mp"] = 10

        self.state["player_hand"] = []
        self.state["cpu_hand"] = []

        self.state["discard"] = []

        self.state["player_first_damage_guard"] = False
        self.state["cpu_first_damage_guard"] = False


    # =====================================================
    # イグニス
    # =====================================================

    def test_ignis_scorch_deals_2_damage(self):
        guardian = get_guardian("ignis")

        skill = next(
            skill
            for skill in guardian["personal_skills"]
            if skill["id"] == "scorch"
        )

        activate_guardian_personal_skill(
            self.state,
            "player",
            guardian,
            skill,
        )

        self.assertEqual(
            self.state["cpu_hp"],
            28,
        )


    def test_ignis_inferno_sets_next_attack_bonus(self):
        guardian = get_guardian("ignis")

        skill = next(
            skill
            for skill in guardian["personal_skills"]
            if skill["id"] == "inferno"
        )

        activate_guardian_personal_skill(
            self.state,
            "player",
            guardian,
            skill,
        )

        self.assertEqual(
            self.state["player_next_attack_bonus"],
            3,
        )


    def test_flame_chain_requires_previous_fire_card(self):
        guardian = get_guardian("ignis")

        self.state[
            "player_last_used_attribute"
        ] = "water"

        available = (
            get_available_guardian_personal_skills(
                self.state,
                "player",
                guardian,
            )
        )

        ids = [
            skill["id"]
            for skill in available
        ]

        self.assertNotIn(
            "flame_chain",
            ids,
        )

        self.state[
            "player_last_used_attribute"
        ] = "fire"

        available = (
            get_available_guardian_personal_skills(
                self.state,
                "player",
                guardian,
            )
        )

        ids = [
            skill["id"]
            for skill in available
        ]

        self.assertIn(
            "flame_chain",
            ids,
        )


    # =====================================================
    # ネレイス
    # =====================================================

    def test_nereis_tide_blessing_restores_mp(self):
        guardian = get_guardian("nereis")

        skill = next(
            skill
            for skill in guardian["personal_skills"]
            if skill["id"] == "tide_blessing"
        )

        activate_guardian_personal_skill(
            self.state,
            "player",
            guardian,
            skill,
        )

        self.assertEqual(
            self.state["player_mp"],
            12,
        )


    def test_nereis_mana_erosion_reduces_enemy_mp(self):
        guardian = get_guardian("nereis")

        skill = next(
            skill
            for skill in guardian["personal_skills"]
            if skill["id"] == "mana_erosion"
        )

        activate_guardian_personal_skill(
            self.state,
            "player",
            guardian,
            skill,
        )

        self.assertEqual(
            self.state["cpu_mp"],
            8,
        )


    def test_nereis_mana_erosion_does_not_go_below_zero(self):
        guardian = get_guardian("nereis")

        self.state["cpu_mp"] = 1

        skill = next(
            skill
            for skill in guardian["personal_skills"]
            if skill["id"] == "mana_erosion"
        )

        activate_guardian_personal_skill(
            self.state,
            "player",
            guardian,
            skill,
        )

        self.assertEqual(
            self.state["cpu_mp"],
            0,
        )


    # =====================================================
    # ユグドラ
    # =====================================================

    def test_yggdra_world_tree_drop_heals_3(self):
        guardian = get_guardian("yggdra")

        skill = next(
            skill
            for skill in guardian["personal_skills"]
            if skill["id"] == "world_tree_drop"
        )

        self.state["player_hp"] = 20

        activate_guardian_personal_skill(
            self.state,
            "player",
            guardian,
            skill,
        )

        self.assertEqual(
            self.state["player_hp"],
            23,
        )


    def test_yggdra_regeneration_sets_3_turns(self):
        guardian = get_guardian("yggdra")

        skill = next(
            skill
            for skill in guardian["personal_skills"]
            if skill["id"] == "regeneration"
        )

        activate_guardian_personal_skill(
            self.state,
            "player",
            guardian,
            skill,
        )

        self.assertEqual(
            self.state["player_regeneration_turns"],
            3,
        )


    def test_yggdra_purification_removes_poison(self):
        guardian = get_guardian("yggdra")

        self.state["player_poison_turns"] = 3

        skill = next(
            skill
            for skill in guardian["personal_skills"]
            if skill["id"] == "purification_leaf"
        )

        activate_guardian_personal_skill(
            self.state,
            "player",
            guardian,
            skill,
        )

        self.assertEqual(
            self.state["player_poison_turns"],
            0,
        )


    # =====================================================
    # ガルド
    # =====================================================

    def test_gald_stone_wall_sets_reduction(self):
        guardian = get_guardian("gald")

        skill = next(
            skill
            for skill in guardian["personal_skills"]
            if skill["id"] == "stone_wall"
        )

        activate_guardian_personal_skill(
            self.state,
            "player",
            guardian,
            skill,
        )

        self.assertEqual(
            self.state["player_next_damage_reduction"],
            3,
        )


    def test_gald_iron_wall_sets_flag(self):
        guardian = get_guardian("gald")

        skill = next(
            skill
            for skill in guardian["personal_skills"]
            if skill["id"] == "iron_wall"
        )

        activate_guardian_personal_skill(
            self.state,
            "player",
            guardian,
            skill,
        )

        self.assertTrue(
            self.state["player_iron_wall"]
        )


    def test_gald_counter_sets_counter_damage(self):
        guardian = get_guardian("gald")

        skill = next(
            skill
            for skill in guardian["personal_skills"]
            if skill["id"] == "stone_counter"
        )

        activate_guardian_personal_skill(
            self.state,
            "player",
            guardian,
            skill,
        )

        self.assertEqual(
            self.state["player_counter_damage"],
            2,
        )


    # =====================================================
    # セレスティア
    # =====================================================

    def test_celestia_holy_light_heals_3_normally(self):
        guardian = get_guardian("celestia")

        self.state["player_hp"] = 20

        skill = next(
            skill
            for skill in guardian["personal_skills"]
            if skill["id"] == "holy_light"
        )

        activate_guardian_personal_skill(
            self.state,
            "player",
            guardian,
            skill,
        )

        self.assertEqual(
            self.state["player_hp"],
            23,
        )


    def test_celestia_holy_light_heals_5_when_low_hp(self):
        guardian = get_guardian("celestia")

        self.state["player_hp"] = 10

        skill = next(
            skill
            for skill in guardian["personal_skills"]
            if skill["id"] == "holy_light"
        )

        activate_guardian_personal_skill(
            self.state,
            "player",
            guardian,
            skill,
        )

        self.assertEqual(
            self.state["player_hp"],
            15,
        )


    def test_celestia_divine_protection_sets_nullify(self):
        guardian = get_guardian("celestia")

        skill = next(
            skill
            for skill in guardian["personal_skills"]
            if skill["id"] == "divine_protection"
        )

        activate_guardian_personal_skill(
            self.state,
            "player",
            guardian,
            skill,
        )

        self.assertTrue(
            self.state["player_next_damage_nullify"]
        )


    def test_last_miracle_only_available_at_5_hp_or_less(self):
        guardian = get_guardian("celestia")

        self.state["player_hp"] = 6

        available = (
            get_available_guardian_personal_skills(
                self.state,
                "player",
                guardian,
            )
        )

        ids = [
            skill["id"]
            for skill in available
        ]

        self.assertNotIn(
            "last_miracle",
            ids,
        )

        self.state["player_hp"] = 5

        available = (
            get_available_guardian_personal_skills(
                self.state,
                "player",
                guardian,
            )
        )

        ids = [
            skill["id"]
            for skill in available
        ]

        self.assertIn(
            "last_miracle",
            ids,
        )


    # =====================================================
    # ノクス
    # =====================================================

    def test_nox_underworld_guidance_draws_card(self):
        guardian = get_guardian("nox")

        before = len(
            self.state["player_hand"]
        )

        skill = next(
            skill
            for skill in guardian["personal_skills"]
            if skill["id"] == "underworld_guidance"
        )

        activate_guardian_personal_skill(
            self.state,
            "player",
            guardian,
            skill,
        )

        after = len(
            self.state["player_hand"]
        )

        self.assertEqual(
            after,
            before + 1,
        )


    def test_death_shadow_requires_dark_card(self):
        guardian = get_guardian("nox")

        self.state[
            "player_last_used_attribute"
        ] = "fire"

        available = (
            get_available_guardian_personal_skills(
                self.state,
                "player",
                guardian,
            )
        )

        ids = [
            skill["id"]
            for skill in available
        ]

        self.assertNotIn(
            "death_shadow",
            ids,
        )

        self.state[
            "player_last_used_attribute"
        ] = "dark"

        available = (
            get_available_guardian_personal_skills(
                self.state,
                "player",
                guardian,
            )
        )

        ids = [
            skill["id"]
            for skill in available
        ]

        self.assertIn(
            "death_shadow",
            ids,
        )


    # =====================================================
    # アポカリプス
    # =====================================================

    @patch(
        "apps.divine_field.engine.random.randint",
        return_value=4,
    )
    def test_apocalypse_bell_of_end_deals_random_damage(
        self,
        mocked_randint,
    ):
        guardian = get_guardian(
            "apocalypse"
        )

        skill = next(
            skill
            for skill in guardian["personal_skills"]
            if skill["id"] == "bell_of_end"
        )

        activate_guardian_personal_skill(
            self.state,
            "player",
            guardian,
            skill,
        )

        self.assertEqual(
            self.state["cpu_hp"],
            26,
        )


    # =====================================================
    # 共通25%判定
    # =====================================================

    @patch(
        "apps.divine_field.engine.random.random",
        return_value=0.24,
    )
    @patch(
        "apps.divine_field.engine.random.choice",
    )
    def test_personal_skill_activates_under_25_percent(
        self,
        mocked_choice,
        mocked_random,
    ):
        guardian = get_guardian("ignis")

        self.state["player_guardian"] = "ignis"

        mocked_choice.return_value = (
            guardian["personal_skills"][0]
        )

        result = (
            try_activate_guardian_personal_skill(
                self.state,
                "player",
            )
        )

        self.assertTrue(result)


    @patch(
        "apps.divine_field.engine.random.random",
        return_value=0.25,
    )
    def test_personal_skill_does_not_activate_at_25_percent_or_more(
        self,
        mocked_random,
    ):
        self.state[
            "player_guardian"
        ] = "ignis"

        result = (
            try_activate_guardian_personal_skill(
                self.state,
                "player",
            )
        )

        self.assertFalse(result)

    def test_cpu_does_not_use_black_eclipse_blocked_card(self):
        self.state["phase"] = "cpu_turn"
        self.state["winner"] = None

        self.state["cpu_hand"] = [
            {
                "uid": "blocked-card",
                "card_id": "iron_sword",
            },
            {
                "uid": "normal-card",
                "card_id": "healing_potion",
            },
        ]

        self.state["cpu_blocked_card_uid"] = "blocked-card"
        self.state["cpu_blocked_card_turns"] = 1

        run_cpu_turn(
            self.state
        )

        remaining_uids = {
            entry["uid"]
            for entry in self.state["cpu_hand"]
        }

        self.assertIn(
            "blocked-card",
            remaining_uids,
        )

class MultiNpcBattleTests(TestCase):

    def setUp(self):
        self.state = create_game(
            npc_count=3
        )

    def test_create_three_npcs(self):
        """NPC3人戦でCPUが3体生成される"""

        self.assertEqual(
            get_cpu_sides(self.state),
            [
                "cpu",
                "cpu_2",
                "cpu_3",
            ],
        )

        for side in (
            "cpu",
            "cpu_2",
            "cpu_3",
        ):
            self.assertIn(
                f"{side}_hp",
                self.state,
            )

            self.assertIn(
                f"{side}_mp",
                self.state,
            )

            self.assertIn(
                f"{side}_hand",
                self.state,
            )

            self.assertGreater(
                self.state[f"{side}_hp"],
                0,
            )

    def test_player_can_target_all_alive_cpus(self):
        """プレイヤーは生存中の全CPUを攻撃対象にできる"""

        targets = (
            get_attack_target_sides(
                self.state,
                "player",
            )
        )

        self.assertEqual(
            set(targets),
            {
                "cpu",
                "cpu_2",
                "cpu_3",
            },
        )

    def test_cpu_can_target_player_and_other_cpus(self):
        """CPUはプレイヤーと他CPUを攻撃対象にできる"""

        targets = (
            get_attack_target_sides(
                self.state,
                "cpu_2",
            )
        )

        self.assertEqual(
            set(targets),
            {
                "player",
                "cpu",
                "cpu_3",
            },
        )

        self.assertNotIn(
            "cpu_2",
            targets,
        )

    def test_dead_cpu_is_removed_from_attack_targets(self):
        """倒されたCPUは攻撃対象から除外される"""

        self.state["cpu_2_hp"] = 0

        player_targets = (
            get_attack_target_sides(
                self.state,
                "player",
            )
        )

        cpu_targets = (
            get_attack_target_sides(
                self.state,
                "cpu",
            )
        )

        self.assertNotIn(
            "cpu_2",
            player_targets,
        )

        self.assertNotIn(
            "cpu_2",
            cpu_targets,
        )

    def test_dead_cpu_is_skipped_in_turn_order(self):
        """倒されたCPUは次の行動者にならない"""

        self.state["player_hp"] = 30
        self.state["cpu_hp"] = 30
        self.state["cpu_2_hp"] = 0
        self.state["cpu_3_hp"] = 30

        next_side = (
            get_next_battle_side(
                self.state,
                "cpu",
            )
        )

        self.assertEqual(
            next_side,
            "cpu_3",
        )

    def test_player_death_immediately_ends_npc_battle(self):
        """NPC戦ではプレイヤー死亡時点で敗北"""

        self.state["player_revive"] = False
        self.state["player_hp"] = 0

        check_defeat(
            self.state,
            "player",
        )

        self.assertEqual(
            self.state["winner"],
            "cpu",
        )

        self.assertEqual(
            self.state["phase"],
            "finished",
        )

    def test_one_cpu_death_does_not_end_battle(self):
        """CPUが1体倒れただけでは戦闘終了しない"""

        self.state["cpu_revive"] = False
        self.state["cpu_hp"] = 0

        check_defeat(
            self.state,
            "cpu",
        )

        self.assertIsNone(
            self.state["winner"]
        )

        self.assertEqual(
            self.state["cpu_hp"],
            0,
        )

        self.assertGreater(
            self.state["cpu_2_hp"],
            0,
        )

        self.assertGreater(
            self.state["cpu_3_hp"],
            0,
        )

    def test_all_cpu_death_gives_player_victory(self):
        """全CPU撃破でプレイヤー勝利"""

        for side in (
            "cpu",
            "cpu_2",
        ):
            self.state[
                f"{side}_revive"
            ] = False

            self.state[
                f"{side}_hp"
            ] = 0

            check_defeat(
                self.state,
                side,
            )

            self.assertIsNone(
                self.state["winner"]
            )

        self.state[
            "cpu_3_revive"
        ] = False

        self.state[
            "cpu_3_hp"
        ] = 0

        check_defeat(
            self.state,
            "cpu_3",
        )

        self.assertEqual(
            self.state["winner"],
            "player",
        )

        self.assertEqual(
            self.state["phase"],
            "finished",
        )

class MultiNpcBattleSimulationTests(TestCase):

    BATTLE_COUNT = 100
    MAX_STEPS = 1000

    def play_player_turn(self, state):
        """
        テスト用の簡易プレイヤーAI。

        使用可能カードを順番に探し、
        攻撃カードなら生存CPUを狙う。
        使用できるカードがなければ祈る。
        """

        hand = list(
            state["player_hand"]
        )

        for entry in hand:

            if entry["uid"] == state.get("player_blocked_card_uid"):
                continue

            card = get_card(
                entry["card_id"]
            )

            if not card:
                continue

            if not card_can_be_used(
                state,
                "player",
                card,
            ):
                continue

            if card.get("attack"):

                targets = (
                    get_attack_target_sides(
                        state,
                        "player",
                    )
                )

                if not targets:
                    return False

                target_id = random.choice(
                    targets
                )

                return play_card(
                    state,
                    "player",
                    entry["uid"],
                    target_id=target_id,
                )

            return play_card(
                state,
                "player",
                entry["uid"],
            )

        result = pray(
            state,
            "player",
        )

        if not result:
            finish_action(
                state,
                "player",
            )
            return True

        return result

    def run_one_battle(
        self,
        battle_number,
    ):
        """
        NPC3人戦を1試合、
        勝敗決定まで完全自動進行する。
        """

        state = create_game(
            npc_count=3
        )

        steps = 0
        cpu_vs_cpu_attacks = 0

        while (
            not state["winner"]
            and
            steps < self.MAX_STEPS
        ):

            steps += 1

            phase = state["phase"]

            # ---------------------------------
            # プレイヤーターン
            # ---------------------------------

            if phase == "player_turn":

                result = (
                    self.play_player_turn(
                        state
                    )
                )

                self.assertTrue(
                    result,
                    (
                        f"Battle {battle_number}: "
                        "プレイヤーが行動不能になりました。"
                        f" phase={state['phase']}"
                    ),
                )

                continue

            # ---------------------------------
            # プレイヤー防御
            # ---------------------------------

            if phase == "player_defense":

                result = player_defend(
                    state,
                    [],
                )

                self.assertTrue(
                    result,
                    (
                        f"Battle {battle_number}: "
                        "player_defend() が失敗しました。"
                    ),
                )

                continue

            # ---------------------------------
            # CPU同士の攻撃を記録
            # ---------------------------------

            if phase == "cpu_action":

                attack = state.get(
                    "pending_attack"
                )

                if attack:

                    attacker = attack.get(
                        "attacker"
                    )

                    defender = attack.get(
                        "defender"
                    )

                    if (
                        attacker
                        in get_cpu_sides(state)
                        and
                        defender
                        in get_cpu_sides(state)
                        and
                        attacker != defender
                    ):
                        cpu_vs_cpu_attacks += 1

            # ---------------------------------
            # その他の自動フェーズ
            # ---------------------------------

            advanced = advance_battle(
                state
            )

            self.assertTrue(
                advanced,
                (
                    f"Battle {battle_number}: "
                    "戦闘進行が停止しました。"
                    f" phase={phase}, "
                    f"winner={state['winner']}"
                ),
            )

        # ---------------------------------
        # 無限戦闘検出
        # ---------------------------------

        self.assertLess(
            steps,
            self.MAX_STEPS,
            (
                f"Battle {battle_number}: "
                f"{self.MAX_STEPS}ステップ以内に"
                "戦闘が終了しませんでした。"
            ),
        )

        # ---------------------------------
        # 勝敗確認
        # ---------------------------------

        self.assertIsNotNone(
            state["winner"],
            (
                f"Battle {battle_number}: "
                "winnerが決定していません。"
            ),
        )

        self.assertIn(
            state["winner"],
            (
                "player",
                "cpu",
                "draw",
            ),
            (
                f"Battle {battle_number}: "
                "不正なwinnerです。"
                f" winner={state['winner']}"
            ),
        )

        # ---------------------------------
        # HP異常確認
        # ---------------------------------

        for side in (
            "player",
            *get_cpu_sides(state),
        ):

            hp = state.get(
                f"{side}_hp"
            )

            self.assertIsNotNone(
                hp,
                (
                    f"Battle {battle_number}: "
                    f"{side}_hp が存在しません。"
                ),
            )

            self.assertGreaterEqual(
                hp,
                0,
                (
                    f"Battle {battle_number}: "
                    f"{side} のHPが負数です。"
                    f" hp={hp}"
                ),
            )

        return {
            "winner": state["winner"],
            "steps": steps,
            "cpu_vs_cpu_attacks":
                cpu_vs_cpu_attacks,
        }

    def test_three_npc_battle_100_simulations(
        self,
    ):
        """
        NPC3人戦を100試合自動実行し、
        戦闘が正常終了することを確認する。
        """

        # テスト結果を毎回同じにする
        random.seed(12345)

        player_wins = 0
        cpu_wins = 0
        draws = 0

        cpu_vs_cpu_attacks = 0

        max_steps = 0
        total_steps = 0

        for battle_number in range(
            1,
            self.BATTLE_COUNT + 1,
        ):

            result = self.run_one_battle(
                battle_number
            )

            winner = result[
                "winner"
            ]

            if winner == "player":
                player_wins += 1

            elif winner == "cpu":
                cpu_wins += 1

            elif winner == "draw":
                draws += 1

            cpu_vs_cpu_attacks += (
                result[
                    "cpu_vs_cpu_attacks"
                ]
            )

            steps = result["steps"]

            total_steps += steps

            max_steps = max(
                max_steps,
                steps,
            )

        # ---------------------------------
        # 全100試合終了確認
        # ---------------------------------

        total_finished = (
            player_wins
            + cpu_wins
            + draws
        )

        self.assertEqual(
            total_finished,
            self.BATTLE_COUNT,
        )

        # ---------------------------------
        # CPU同士が実際に戦ったか
        # ---------------------------------

        self.assertGreater(
            cpu_vs_cpu_attacks,
            0,
            (
                "100試合実行しましたが、"
                "CPU同士の攻撃が"
                "一度も発生していません。"
            ),
        )

        average_steps = (
            total_steps
            / self.BATTLE_COUNT
        )

        print()
        print(
            "================================"
        )
        print(
            " 神域戦 NPC3人 自動検証結果"
        )
        print(
            "================================"
        )
        print(
            f"試合数: {self.BATTLE_COUNT}"
        )
        print(
            f"プレイヤー勝利: {player_wins}"
        )
        print(
            f"プレイヤー敗北: {cpu_wins}"
        )
        print(
            f"引き分け: {draws}"
        )
        print(
            "CPU同士の攻撃回数: "
            f"{cpu_vs_cpu_attacks}"
        )
        print(
            "平均ステップ数: "
            f"{average_steps:.2f}"
        )
        print(
            f"最大ステップ数: {max_steps}"
        )
        print(
            "================================"
        )


class TurnLimitAndHandExchangeTests(TestCase):

    def test_turn_limit_is_fixed_for_all_npc_counts(self):
        from .engine import get_turn_limit

        for count in (1, 2, 3):
            with self.subTest(npc_count=count):
                state = create_game(npc_count=count)
                self.assertEqual(get_turn_limit(state), 150)

    def test_battle_continues_at_149_turns(self):
        from unittest.mock import patch

        state = create_game(npc_count=3)
        state["turn_number"] = 149

        with patch(
            "apps.divine_field.engine.try_activate_guardian_personal_skill"
        ):
            finish_action(state, "player")

        self.assertIsNone(state["winner"])
        self.assertEqual(state["phase"], "turn_result")

    def test_highest_hp_wins_at_150_turns(self):
        from unittest.mock import patch

        for highest, expected in (
            ("player", "player"),
            ("cpu", "cpu"),
            ("cpu_2", "cpu"),
            ("cpu_3", "cpu"),
        ):
            with self.subTest(highest=highest):
                state = create_game(npc_count=3)
                state["turn_number"] = 150

                for side in ("player", "cpu", "cpu_2", "cpu_3"):
                    state[f"{side}_hp"] = 20

                state[f"{highest}_hp"] = 80

                with patch(
                    "apps.divine_field.engine.try_activate_guardian_personal_skill"
                ):
                    finish_action(state, "player")

                self.assertEqual(state["winner"], expected)
                self.assertEqual(state["phase"], "finished")

    def test_equal_highest_hp_is_draw_regardless_of_mp(self):
        from .engine import finish_by_turn_limit

        state = create_game(npc_count=3)

        state.update(
            player_hp=60,
            cpu_hp=20,
            cpu_2_hp=60,
            cpu_3_hp=0,
            player_mp=100,
            cpu_2_mp=0,
        )

        finish_by_turn_limit(state)

        self.assertEqual(state["winner"], "draw")

    def test_full_hand_exchange_preserves_guardian_relic(self):
        from unittest.mock import patch
        from .engine import _hand_card

        for side in ("player", "cpu", "cpu_2", "cpu_3"):
            with self.subTest(side=side):
                state = create_game(npc_count=3)
                state["turn_side"] = side
                state["phase"] = (
                    "player_turn" if side == "player"
                    else "cpu_turn"
                )

                relic = _hand_card("guardian_relic")
                state[f"{side}_hand"] = [
                    relic,
                    *[_hand_card("wood_shield") for _ in range(9)],
                ]

                state["discard"] = []

                with patch(
                    "apps.divine_field.engine.try_activate_guardian_personal_skill"
                ):
                    self.assertTrue(pray(state, side))

                self.assertEqual(len(state[f"{side}_hand"]), 10)
                self.assertIn(relic, state[f"{side}_hand"])
                self.assertEqual(state["discard"], ["wood_shield"])

    def test_all_guardian_relics_are_not_discarded(self):
        from unittest.mock import patch
        from .engine import _hand_card

        state = create_game(npc_count=3)
        state["turn_side"] = "player"
        state["phase"] = "player_turn"
        state["player_hand"] = [
            _hand_card("guardian_relic") for _ in range(10)
        ]

        before = list(state["player_hand"])
        discard_before = list(state["discard"])

        with patch(
            "apps.divine_field.engine.try_activate_guardian_personal_skill"
        ):
            self.assertTrue(pray(state, "player"))

        self.assertEqual(state["player_hand"], before)
        self.assertEqual(state["discard"], discard_before)
        self.assertEqual(state["phase"], "turn_result")
