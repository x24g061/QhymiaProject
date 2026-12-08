from unittest.mock import patch

from django.test import TestCase

from .engine import (
    activate_guardian_personal_skill,
    create_game,
    get_available_guardian_personal_skills,
    get_guardian,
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
