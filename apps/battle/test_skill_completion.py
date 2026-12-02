from unittest.mock import call, patch

from django.test import TestCase

from apps.accounts.models import Character, User
from apps.battle.models import Enemy, Skill, SkillPreset
from apps.battle.services import BattleEngine
from apps.inventory.models import Equipment, Item, OwnedEquipment


class SkillCompletionTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.character = Character.objects.create(
            user=User.objects.create_user(user_id="skill-completion", password=None),
            name="スキル効果検証", job="wanderer", race="human",
            max_hp=1000, current_hp=1000, max_mp=1000, current_mp=1000,
            strength=100, intelligence=100, dexterity=100, agility=100, vitality=100, luck=100,
        )
        cls.enemy = Enemy.objects.create(
            name="スキル受け役", floor=1, max_hp=1000, max_mp=1000,
            strength=100, intelligence=100, vitality=60,
        )

    def exploration(self, *codes, enemies=None):
        SkillPreset.objects.filter(character=self.character).delete()
        for slot, code in enumerate(codes, 1):
            skill = Skill.objects.get(code=code)
            self.character.permanent_skills.add(skill)
            SkillPreset.objects.create(character=self.character, skill=skill, slot=slot, use_count=2)
        return BattleEngine(self.character, enemies or self.enemy)

    def equip(self, slot, effect):
        equipment = Equipment.objects.create(
            item=Item.objects.create(name=effect, category=Item.Category.EQUIPMENT),
            rank=Equipment.Rank.F, slot=slot, style=Equipment.Style.PHYSICAL, base_battle_power=10,
        )
        OwnedEquipment.objects.create(
            character=self.character, equipment=equipment, battle_power=10, special_effect=effect,
            is_equipped=True,
        )

    def test_frost_armor_uses_incoming_magic_element_until_fifth_action_ends(self):
        self.enemy.is_boss = True
        self.enemy.attribute = "light"
        battle = self.exploration("frost_armor")
        boss = battle.enemy_combatant.skill_actor
        with patch.object(battle, "roll_percent", return_value=True):
            action = battle.player_turn()
        battle.finish_player_action(action)
        self.assertEqual(battle.frost_armor_turns, 5)

        with patch.object(boss, "roll_percent", return_value=True):
            for attribute, expected in (("fire", 60), ("water", 70), ("grass", 70), ("neutral", 70)):
                with self.subTest(attribute=attribute):
                    before = battle.player_hp
                    boss.player_magic_skill_hit("魔法検証", 130, attribute)
                    self.assertEqual(before - battle.player_hp, expected)
            with patch("apps.battle.engine.skills.wizard.random.uniform", return_value=1.0):
                before = battle.player_hp
                boss.skill_megido()
                self.assertEqual(before - battle.player_hp, 77)

            self.assertEqual(boss.deal_target_damage(100, attribute="fire"), 100)
            for _ in range(4):
                battle.finish_player_action("skip")
            self.assertEqual(boss.deal_target_damage(90, magic=True), 63)
            battle.finish_player_action("skip")
            self.assertEqual(boss.deal_target_damage(90, magic=True), 90)

    def test_purification_can_remove_each_external_debuff_and_keeps_self_effects(self):
        effects = {
            "poison_turns": 5, "sleep_turns": 3, "paralysis_turns": 5,
            "dex_debuff_rate": 0.03, "equipment_dex_debuff_rate": 0.05,
        }
        battle = self.exploration()
        combatant = battle.player_combatant
        battle.walker_turns = battle.hide_turns = 3
        battle.skip_next_player_action = True
        for selected in effects:
            with self.subTest(selected=selected):
                for field, value in effects.items():
                    setattr(combatant, field, value)
                with patch("apps.battle.engine.state.random.choice", return_value=selected) as choose:
                    battle.skill_purification()
                self.assertCountEqual(choose.call_args.args[0], effects)
                for field, value in effects.items():
                    self.assertEqual(getattr(combatant, field), 0 if field == selected else value)
                self.assertTrue(battle.purification_guard)
                self.assertEqual((battle.walker_turns, battle.hide_turns), (3, 3))
                self.assertTrue(battle.skip_next_player_action)

    def test_equipment_procs_each_consume_at_most_one_purification_guard(self):
        self.equip(Equipment.Slot.WEAPON, "poison")
        self.equip(Equipment.Slot.ARMOR, "paralysis")
        self.equip(Equipment.Slot.ACCESSORY, "dex_down")
        self.enemy.is_boss = True
        battle = self.exploration()
        combatant = battle.enemy_combatant
        boss = combatant.skill_actor
        for blocked, flags in (
            ("poison_turns", (True, True, True)),
            ("paralysis_turns", (False, True, True)),
            ("equipment_dex_debuff_rate", (False, False, True)),
        ):
            with self.subTest(blocked=blocked):
                fields = ("poison_turns", "paralysis_turns", "equipment_dex_debuff_rate")
                for field in fields:
                    setattr(combatant, field, 0)
                boss.skill_purification()
                boss.skill_purification()
                with patch.object(battle, "roll_percent", side_effect=flags) as roll:
                    battle.apply_equipment_status_effects()
                self.assertEqual(roll.call_args_list, [call(0.5), call(0.5), call(5)])
                self.assertEqual(getattr(combatant, blocked), 0)
                self.assertFalse(boss.purification_guard)
                with patch.object(battle, "roll_percent", return_value=True):
                    battle.apply_equipment_status_effects()
                self.assertEqual((combatant.poison_turns, combatant.paralysis_turns,
                                  combatant.equipment_dex_debuff_rate), (1, 1, 0.05))

    def test_resurrection_attempt_and_budget_are_shared_across_slots(self):
        for activated in (False, True):
            with self.subTest(activated=activated):
                battle = self.exploration("resurrection", "resurrection", "walker")
                first, second, third = battle.presets
                cost = first.skill.mp_cost
                battle.player_mp = cost - 1
                with patch.object(battle, "player_normal_attack"), patch.object(
                    battle, "roll_percent", return_value=activated,
                ) as roll:
                    self.assertEqual(battle.player_turn(), "normal")
                    roll.assert_not_called()
                    self.assertFalse(battle.resurrection_used)

                    battle.player_mp = 100
                    self.assertEqual(battle.player_turn(), "resurrection" if activated else "normal")
                    roll.assert_called_once_with(80)
                    self.assertTrue(battle.resurrection_used)
                    self.assertEqual(battle.player_combatant.resurrection_active, activated)
                    self.assertEqual(battle.remaining_uses[first.pk], 1 if activated else 2)
                    self.assertEqual(battle.player_mp, 100 - cost if activated else 100)
                    before = battle.player_mp
                    for _ in range(1 if activated else 2):
                        self.assertEqual(battle.player_turn(), "normal")
                        self.assertIn("すでにリザレク", battle.logs[-1])
                    self.assertEqual(battle.player_mp, before)
                    self.assertEqual(battle.remaining_uses[second.pk], 2)
                    self.assertEqual(battle.get_next_preset(), third)
                    roll.assert_called_once_with(80)

    def test_resurrection_triggers_on_normal_enemy_damage_and_is_consumed(self):
        battle = self.exploration("resurrection")
        with patch.object(battle, "roll_percent", return_value=True):
            battle.finish_player_action(battle.player_turn())
            battle.player_hp = 1
            battle.player_combatant.dex_debuff_rate = 0.03
            before = (battle.player_mp, battle.player_stamina)
            battle.enemy_turn()
            self.assertEqual(battle.player_hp, battle.player_max_hp // 10)
            self.assertFalse(battle.player_combatant.resurrection_active)
            self.assertEqual((battle.player_mp, battle.player_stamina), before)
            self.assertEqual(battle.player_combatant.dex_debuff_rate, 0.03)
            battle.player_hp = 1
            battle.enemy_turn()
        self.assertLessEqual(battle.player_hp, 0)
        self.assertEqual(sum("復活した！" in log for log in battle.logs), 1)

    def test_boss_revives_after_lethal_poison_without_taking_action(self):
        self.enemy.is_boss = True
        self.enemy.max_hp = 7
        self.enemy.skill_codes = ["resurrection"]
        battle = self.exploration()
        boss = battle.enemy_combatant.skill_actor
        with patch.object(boss, "roll_percent", return_value=True):
            battle.enemy_turn()
        boss.player_hp = 1
        boss.player_combatant.poison_turns = 3
        boss.player_combatant.sleep_turns = 2
        with patch.object(boss, "player_turn") as act:
            battle.enemy_turn()
        act.assert_not_called()
        self.assertEqual(boss.player_hp, 1)
        self.assertEqual(boss.player_combatant.poison_turns, 2)
        self.assertEqual(boss.player_combatant.sleep_turns, 2)
        self.assertFalse(boss.player_combatant.resurrection_active)

    def test_mirage_surprise_rolls_per_target_but_spends_once(self):
        battle = self.exploration("mirage", "surprise_attack", enemies=[self.enemy] * 3)
        with patch.object(battle, "roll_percent", return_value=True):
            battle.finish_player_action(battle.player_turn())
        preset = battle.presets[1]
        mp = battle.player_mp
        with patch.object(battle, "roll_percent", side_effect=[True, False, True, True, False, False]) as roll:
            self.assertEqual(battle.player_turn(), "surprise_attack")
        self.assertEqual([args[0] for args, _ in roll.call_args_list].count(40), 3)
        self.assertEqual(battle.player_hp, 810)
        self.assertEqual(battle.enemy_combatants[0].hp, 1000)
        self.assertLess(battle.enemy_combatants[1].hp, 1000)
        self.assertEqual(battle.enemy_combatants[2].hp, 1000)
        self.assertEqual(battle.player_mp, mp - preset.skill.mp_cost)
        self.assertEqual(battle.remaining_uses[preset.pk], 1)

    def test_lethal_surprise_stops_remaining_targets_with_or_without_resurrection(self):
        for revive in (False, True):
            with self.subTest(revive=revive):
                battle = self.exploration("mirage", "surprise_attack", enemies=[self.enemy] * 3)
                with patch.object(battle, "roll_percent", return_value=True):
                    battle.finish_player_action(battle.player_turn())
                if revive:
                    battle.skill_resurrection()
                battle.player_hp = 1
                battle.current_enemy_index = 2
                with patch.object(battle, "roll_percent", side_effect=[True, False]) as roll:
                    action = battle.player_turn()
                self.assertEqual(roll.call_args_list, [call(80), call(40)])
                self.assertEqual(battle.current_enemy_index, 2)
                self.assertEqual(battle.player_hp, 0)
                battle.finish_player_action(action)
                self.assertEqual(battle.player_hp, 100 if revive else 0)
                self.assertEqual([enemy.hp for enemy in battle.enemy_combatants], [1000] * 3)

    def test_strike_core_uses_race_equipment_and_sleep_with_original_base_damage(self):
        self.character.race = "demonia"
        self.equip(Equipment.Slot.WEAPON, "physical_damage")
        self.equip(Equipment.Slot.ARMOR, "poison")
        self.enemy.attribute = "dark"
        battle = self.exploration("strike_core")
        battle.enemy_sleep_turns = 3
        base = (battle.get_player_stat("strength") + battle.get_player_stat("luck") * 1.2) * 0.75
        expected = int((base - battle.get_enemy_stat("vitality") * 0.5) * 1.20 * 1.20 * 1.10 * 1.005)
        with patch.object(battle, "roll_percent", side_effect=[True, True, False, True]):
            with patch("apps.battle.engine.skills.wanderer.random.uniform", return_value=0.75) as uniform:
                self.assertEqual(battle.player_turn(), "strike_core")
        uniform.assert_called_once_with(0.5, 1.0)
        self.assertEqual(1000 - battle.enemy_hp, expected)
        self.assertEqual(battle.enemy_sleep_turns, 0)
        self.assertEqual(battle.enemy_poison_turns, 1)
