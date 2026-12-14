from unittest.mock import call, patch

from django.template.loader import render_to_string
from django.test import TestCase

from apps.accounts.models import Character, User
from apps.battle.arena_engine import ArenaBattleEngine
from apps.battle.boss_simulation import seeded_random
from apps.battle.engine.calculations import ATTRIBUTE_MULTIPLIERS
from apps.battle.models import ArenaState, Enemy, Skill, SkillPreset
from apps.battle.services import BattleEngine
from apps.battle.timeline import prepare_timeline
from apps.inventory.models import Equipment, Item, OwnedEquipment


STATS = ("strength", "intelligence", "dexterity", "agility", "vitality", "luck")
ROUTES = ("exploration", "arena_challenger", "arena_defender", "boss")
TIMERS = {
    "fighting_spirit": 3, "steel_body": 1, "solid_stance": 1, "counter_stance": 2,
    "hunter_eye": 3, "hide": 3, "frost_armor": 5, "healing_shield": 3,
    "walker": 3, "shadow_step": 3,
}


class SkillCompletionStage2Tests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.characters = [
            Character.objects.create(
                user=User.objects.create_user(user_id=f"stage2-final-{i}", email=f"stage2-final-{i}@example.invalid"),
                name=f"戦術検証{i}", race="human", job="wanderer",
                max_hp=10_000, current_hp=7_500, max_mp=1_000, current_mp=1_000,
                max_stamina=100, **dict.fromkeys(STATS, 100),
            )
            for i in (1, 2)
        ]

    def battle(self, code, route="exploration", *, extra=(), count=1, boss=None):
        challenger, defender = self.characters
        for character in self.characters:
            SkillPreset.objects.filter(character=character).delete()
            character.job = "wanderer"
        if route != "boss" and code:
            character = defender if route == "arena_defender" else challenger
            for slot, skill_code in enumerate((code, *extra), 1):
                skill = Skill.objects.get(code=skill_code)
                character.permanent_skills.add(skill)
                SkillPreset.objects.create(character=character, skill=skill, slot=slot, use_count=2)
        if route.startswith("arena"):
            states = [ArenaState(current_hp=7_500, current_mp=1_000) for _ in self.characters]
            arena = ArenaBattleEngine(challenger, defender, *states)
            if route == "arena_defender":
                return arena.defender_actor, arena.defender_turn, arena.challenger_turn, arena
            return arena.challenger_actor, arena.challenger_turn, arena.defender_turn, arena
        enemies = [Enemy(
            name=f"標的{i}", floor=1, attribute="grass",
            is_boss=route == "boss", skill_codes=[code] if route == "boss" else [],
            max_hp=10_000, max_mp=1_000, max_stamina=100, **dict.fromkeys(STATS, 100),
        ) for i in range(count)]
        battle = BattleEngine(challenger, boss or enemies, floor=boss.floor if boss else 1)

        def player_action():
            action = battle.player_turn()
            battle.finish_player_action(action)
            return action

        if route == "boss":
            return battle.enemy_combatant.skill_actor, battle.enemy_turn, player_action, battle
        return battle, player_action, battle.enemy_turn, battle

    def equip(self, effect):
        item = Item.objects.create(name=effect, category=Item.Category.EQUIPMENT)
        equipment = Equipment.objects.create(
            item=item, slot=Equipment.Slot.WEAPON, rank=Equipment.Rank.F,
            style=Equipment.Style.PHYSICAL, base_battle_power=10,
        )
        return OwnedEquipment.objects.create(
            character=self.characters[0], equipment=equipment, battle_power=10,
            special_effect=effect, is_equipped=True,
        )

    def test_solid_stance_physical_only_and_stacks_with_steel_body(self):
        titan = Enemy.objects.get(floor=8, is_boss=True)
        for route in ROUTES:
            with self.subTest(route=route):
                actor, action, _, battle = self.battle("solid_stance", route, boss=titan if route == "boss" else None)
                if route == "boss":
                    actor.preset_index = 4
                    self.assertEqual(actor.presets[4].skill.code, "solid_stance")
                mp = actor.player_mp
                with patch.object(actor, "roll_percent", return_value=True):
                    action()
                self.assertEqual((mp - actor.player_mp, actor.solid_stance_turns), (16, 1))
                actor.steel_body_turns = 1
                if route == "exploration":
                    with patch.object(battle, "roll_percent", side_effect=[True, False]):
                        before = actor.player_hp
                        raw = actor.calculate_physical_damage(
                            strength=actor.enemy.strength, defender_vit=actor.get_player_stat("vitality"),
                        )
                        battle.enemy_turn()
                    self.assertEqual(before - actor.player_hp, int(raw * 0.60 * 0.80))
                else:
                    source = actor.get_target_skill_actor()
                    self.assertEqual(source.deal_target_damage(100), 48)
                    self.assertEqual(source.deal_target_damage(100, magic=True), 100)
                actor.finish_player_action("skip")
                self.assertEqual((actor.solid_stance_turns, actor.steel_body_turns), (0, 0))

    def test_recoil_and_status_share_one_action_in_all_routes(self):
        abyss = Enemy.objects.get(floor=10, is_boss=True)
        for route in ROUTES:
            for stopper in ("sleep_turns", "paralysis_turns", None):
                with self.subTest(route=route, stopper=stopper):
                    actor, action, _, battle = self.battle("one_hit_kill", route, boss=abyss if route == "boss" else None)
                    if route == "boss":
                        actor.preset_index = 4
                        self.assertEqual(actor.presets[4].skill.code, "one_hit_kill")
                        actor.enemy_combatant.hp = actor.enemy_combatant.max_hp = 100_000
                    with patch.object(actor, "roll_percent", side_effect=[True, True, False]):
                        action()
                    self.assertTrue(actor.skip_next_player_action)
                    combatant = actor.player_combatant
                    combatant.poison_turns = 2
                    if stopper:
                        setattr(combatant, stopper, 1)
                    before = (actor.player_hp, actor.player_mp, actor.player_stamina,
                              dict(actor.remaining_uses), actor.preset_index)
                    status_actor = battle if route == "boss" else actor
                    with patch.object(status_actor, "roll_percent", return_value=True) as roll:
                        action()
                    self.assertEqual(roll.call_args_list, [call(50)] if stopper == "paralysis_turns" else [])
                    self.assertEqual(actor.player_hp, before[0] - combatant.max_hp // 10)
                    self.assertEqual(combatant.poison_turns, 1)
                    self.assertEqual((actor.player_mp, actor.player_stamina, actor.remaining_uses, actor.preset_index),
                                     before[1:])
                    self.assertFalse(actor.skip_next_player_action)
                    self.assertIn("反動で行動できない", actor.logs[-1])
                    if stopper:
                        self.assertEqual(getattr(combatant, stopper), 0)
                        self.assertIn("行動できない", actor.logs[-2])
                    with patch.object(actor, "execute_player_skill") as execute, patch.object(
                            actor, "roll_percent", return_value=True):
                        action()
                    execute.assert_called_once()

    def test_stealth_persists_and_respects_hide_and_guaranteed_attacks(self):
        actor, action, _, arena = self.battle("stealth", "arena_defender", extra=("hide", "shadow_step"))
        source = arena.challenger_actor
        with patch.object(actor, "roll_percent", return_value=True):
            action()
            action()
        self.assertEqual([source.adjust_target_hit_rate(rate) for rate in (60, 80, 100)], [50, 62, 80])
        for _ in range(6):
            actor.finish_player_action("skip")
        self.assertEqual(actor.hide_turns, 0)
        self.assertTrue(actor.stealth_active)
        self.assertEqual(source.adjust_target_hit_rate(80), 70)
        with patch("apps.battle.engine.calculations.random.uniform", return_value=100) as uniform:
            self.assertEqual(action(), "shadow_step")
        uniform.assert_called_once_with(0, 100)
        with patch.object(source, "roll_percent", return_value=False) as roll:
            before = actor.player_hp
            source.skill_rapid_shot()
        self.assertLess(actor.player_hp, before)
        roll.assert_called_once()  # 会心だけを抽選する。
        fresh, *_ = self.battle(None, "arena_defender")
        self.assertFalse(fresh.stealth_active)

    def test_poison_dagger_activation_hit_survival_and_sixty_percent(self):
        branches = {
            "activation_failed": ([False, False], 0, 0),
            "missed": ([True, False], 0, 0),
            "target_died": ([True, True, False], 0, 0),
            "poison_failed": ([True, True, False, False], 0, 5),
            "poison_applied": ([True, True, False, True], 5, 5),
        }
        for route in ROUTES:
            for branch, (rolls, poison, dex) in branches.items():
                with self.subTest(route=route, branch=branch):
                    actor, action, target_turn, _ = self.battle("poison_dagger", route)
                    before = actor.player_mp
                    if branch == "target_died":
                        actor.enemy_hp = 1
                    with patch.object(actor, "roll_percent", side_effect=rolls) as roll:
                        action()
                    target = actor.enemy_combatant
                    self.assertEqual((target.poison_turns, target.dex_debuff_turns), (poison, dex))
                    self.assertEqual(roll.call_count, len(rolls))
                    self.assertEqual(roll.call_args_list[0], call(80))
                    self.assertEqual(actor.player_mp, before - (0 if branch == "activation_failed" else 14))
                    if branch == "target_died":
                        self.assertEqual(target.hp, 0)
                    if not dex:
                        self.assertNotIn(call(60), roll.call_args_list)
                        continue
                    self.assertEqual(roll.call_args_list[-1], call(60))
                    self.assertTrue(any(("毒状態になった" if poison else "毒は") in log for log in actor.logs))
                    for ticks_left in (4, 3, 2, 1, 0):
                        hp = target.hp
                        target.sleep_turns = 1
                        target_turn()
                        self.assertEqual(hp - target.hp, target.max_hp // 10 if poison else 0)
                        self.assertEqual(target.dex_debuff_turns, ticks_left)
                        self.assertEqual(target.poison_turns, ticks_left if poison else 0)
                        self.assertEqual(target.dex_debuff_rate, 0.03 if ticks_left else 0)

    def test_poison_dagger_refresh_and_purification(self):
        actor, action, target_turn, arena = self.battle("poison_dagger", "arena_challenger")
        target = arena.defender_actor
        base_dex = target.get_player_stat("dexterity")
        for _ in range(2):
            with patch.object(actor, "roll_percent", side_effect=[True, True, False, False]):
                action()
            target.player_combatant.equipment_dex_debuff_rate = 0.05
            self.assertAlmostEqual(target.get_player_stat("dexterity"), base_dex * 0.92)
            self.assertEqual(target.player_combatant.dex_debuff_turns, 5)
            target.player_combatant.sleep_turns = 1
            target_turn()
            self.assertEqual(target.player_combatant.dex_debuff_turns, 4)
            self.assertEqual(target.player_combatant.equipment_dex_debuff_rate, 0)
        target.skill_purification()
        self.assertEqual(target.player_combatant.dex_debuff_turns, 0)
        self.assertEqual(target.get_player_stat("dexterity"), base_dex)
        with patch.object(actor, "roll_percent", side_effect=[True, False, True]):
            actor.skill_poison_dagger()
        self.assertEqual(target.player_combatant.dex_debuff_turns, 0)
        self.assertEqual(target.player_combatant.poison_turns, 5)
        self.assertFalse(target.purification_guard)

    def test_dex_debuffs_stack_and_expire_independently_in_all_routes(self):
        gear = self.equip("dex_down")
        boss = Enemy.objects.get(floor=10, is_boss=True)
        for route in ROUTES:
            with self.subTest(route=route):
                gear.character = self.characters[1] if route == "arena_defender" else self.characters[0]
                gear.save(update_fields=["character"])
                # 装備はプレイヤーが発動するため、ボス経路ではボスを対象にする。
                actor, _, target_turn, _ = self.battle(
                    "poison_dagger", "exploration" if route == "boss" else route,
                    boss=boss if route == "boss" else None,
                )
                target = actor.enemy_combatant
                base_dex = actor.get_enemy_stat("dexterity")
                with patch.object(actor, "roll_percent", return_value=True) as roll:
                    actor.apply_equipment_status_effects()
                    actor.apply_equipment_status_effects()
                self.assertEqual(roll.call_args_list, [call(5), call(5)])
                self.assertAlmostEqual(actor.get_enemy_stat("dexterity"), base_dex * 0.95)
                for _ in range(2):
                    with patch.object(actor, "roll_percent", side_effect=[True, False, False, False]):
                        actor.skill_poison_dagger()
                    self.assertEqual((target.dex_debuff_turns, target.dex_debuff_rate), (5, 0.03))

                self.assertAlmostEqual(actor.get_enemy_stat("dexterity"), base_dex * 0.92)
                for remaining in (4, 3, 2, 1, 0):
                    target.sleep_turns = 1
                    target_turn()
                    self.assertEqual(target.dex_debuff_turns, remaining)
                    self.assertEqual(target.equipment_dex_debuff_rate, 0)
                    self.assertAlmostEqual(actor.get_enemy_stat("dexterity"), base_dex * (0.97 if remaining else 1))

    def test_purification_removes_and_blocks_each_dex_debuff_separately(self):
        self.equip("dex_down")
        source, _, _, arena = self.battle("poison_dagger", "arena_challenger")
        target = arena.defender_actor
        combatant = target.player_combatant
        base_dex = target.get_player_stat("dexterity")
        for removed, remaining in (("dex_debuff_rate", 0.95), ("equipment_dex_debuff_rate", 0.97)):
            with self.subTest(removed=removed):
                combatant.dex_debuff_rate, combatant.dex_debuff_turns = 0.03, 5
                combatant.equipment_dex_debuff_rate = 0.05
                with patch("apps.battle.engine.state.random.choice", return_value=removed):
                    target.skill_purification()
                self.assertAlmostEqual(target.get_player_stat("dexterity"), base_dex * remaining)
                if removed == "dex_debuff_rate":
                    with patch.object(source, "roll_percent", side_effect=[True, False, False, False]):
                        source.skill_poison_dagger()
                    self.assertEqual(combatant.dex_debuff_turns, 0)
                else:
                    with patch.object(source, "roll_percent", return_value=True):
                        source.apply_equipment_status_effects()
                self.assertFalse(target.purification_guard)
                self.assertAlmostEqual(target.get_player_stat("dexterity"), base_dex * remaining)

    def test_dex_debuff_still_applies_during_the_fifth_action(self):
        actor, action, target_turn, arena = self.battle("poison_dagger", "arena_challenger")
        target = arena.defender_actor
        base_dex = target.get_player_stat("dexterity")
        with patch.object(actor, "roll_percent", side_effect=[True, True, False, False]):
            action()
        for _ in range(4):
            target.player_combatant.sleep_turns = 1
            self.assertEqual(target_turn(), "skip")

        def check_dex_during_attack():
            self.assertEqual(target.player_combatant.dex_debuff_turns, 1)
            self.assertAlmostEqual(target.get_player_stat("dexterity"), base_dex * 0.97)

        with patch.object(target, "player_normal_attack", side_effect=check_dex_during_attack) as attack:
            self.assertEqual(target_turn(), "normal")
        attack.assert_called_once()
        self.assertEqual(target.player_combatant.dex_debuff_turns, 0)
        self.assertAlmostEqual(target.get_player_stat("dexterity"), base_dex * 0.975)

    def test_poison_dagger_with_actual_randomness_and_rendered_timeline(self):
        for route in ROUTES:
            with self.subTest(route=route):
                for seed in range(12):
                    actor, _, _, battle = self.battle("poison_dagger", route)
                    with seeded_random(seed):
                        if route.startswith("arena"):
                            result = battle.run(max_ticks=9)
                        else:
                            result = battle.run()
                    affected = "player" if route in ("arena_defender", "boss") else "opponents"
                    snapshots = [
                        (turn, turn[affected] if affected == "player" else turn[affected][0])
                        for turn in result["timeline"]
                    ]
                    applications = [i for i, (turn, status) in enumerate(snapshots)
                                    if any("毒状態になった" in log for log in turn["logs"])
                                    and "毒 残り5行動" in status["conditions"]]
                    if applications:
                        break
                self.assertTrue(applications)
                first = applications[0]
                self.assertIn("DEX低下 残り5行動", snapshots[first][1]["conditions"])
                tick, status = next((turn, status) for turn, status in snapshots[first + 1:]
                                    if any("毒で" in log for log in turn["logs"]))
                self.assertIn("毒 残り4行動", status["conditions"])
                self.assertTrue(any(f"毒で{status['max_hp'] // 10}ダメージ" in log for log in tick["logs"]))
                html = render_to_string("components/battle_turn_timeline.html", {
                    "timeline": prepare_timeline([snapshots[first][0], tick]),
                    "character": self.characters[0], "is_arena": route.startswith("arena"),
                })
                self.assertIn("毒 残り5行動", html)
                self.assertIn("毒 残り4行動", html)
                self.assertIn("毒状態になった", html)
                self.assertIn("毒で", html)

    def test_freedom_affects_only_six_stats_with_no_double_stack_and_counts_skips(self):
        actor, action, _, _ = self.battle("principle_of_freedom", extra=("principle_of_freedom",))
        base = [actor.get_player_stat(stat) for stat in STATS]
        resources = actor.player_max_hp, actor.player_max_mp, actor.player_stamina, actor.player_mp
        attribute = actor.get_player_main_attribute()
        unaffected = [actor.get_player_stat(stat) for stat in ("max_hp", "max_mp", "fire", "max_stamina")]
        for count in range(1, 8):
            actor.player_combatant.sleep_turns = 1
            self.assertEqual(action(), "skip")
            for stat, value in zip(STATS, base):
                self.assertAlmostEqual(actor.get_player_stat(stat), value * (1 + min(count, 5) * 0.02))
            self.assertEqual((actor.player_max_hp, actor.player_max_mp, actor.player_stamina,
                              actor.player_mp), resources)
            self.assertEqual(actor.get_player_main_attribute(), attribute)
            self.assertEqual([actor.get_player_stat(stat) for stat in ("max_hp", "max_mp", "fire", "max_stamina")],
                             unaffected)
            self.assertEqual(actor.remaining_uses, {})
        self.assertEqual(list(actor.character.skill_presets.values_list("use_count", flat=True)), [2, 2])

    def test_rapid_barrage_one_ten_and_mixed_hits(self):
        for hit_count, hits in ((1, [True]), (10, [True] * 10), (3, [True, False, True])):
            with self.subTest(hit_count=hit_count, hits=hits):
                actor, action, *_ = self.battle("rapid_barrage")
                actor.enemy.vitality = 0
                before = (actor.enemy_hp, actor.player_mp)
                rolls = [True]  # 基本発動率
                for hit in hits:
                    rolls.extend([True, False] if hit else [False])
                per_hit = int(actor.get_player_stat("strength") * 0.50 * 1.20)
                with patch.object(actor, "roll_percent", side_effect=rolls) as roll, patch(
                        "apps.battle.engine.skills.grappler.random.randint", return_value=hit_count) as randint:
                    self.assertEqual(action(), "rapid_barrage")
                randint.assert_called_once_with(1, 10)
                self.assertEqual(roll.call_count, len(rolls))
                self.assertEqual(before[0] - actor.enemy_hp, per_hit * sum(hits))
                self.assertEqual(before[1] - actor.player_mp, actor.presets[0].skill.mp_cost)
                self.assertEqual(list(actor.remaining_uses.values()), [1])

    def test_rapid_barrage_stops_when_defender_or_attacker_dies(self):
        for attacker_dies in (False, True):
            with self.subTest(attacker_dies=attacker_dies):
                actor, action, _, arena = self.battle("rapid_barrage", "arena_challenger")
                if attacker_dies:
                    actor.player_hp = 1
                    arena.defender_actor.shadow_step_turns = 3
                else:
                    actor.enemy_hp = 1
                with patch.object(actor, "roll_percent", side_effect=[True, True, False]), patch(
                        "apps.battle.engine.skills.grappler.random.randint", return_value=10), patch.object(
                        actor, "player_physical_skill_hit", wraps=actor.player_physical_skill_hit) as hit:
                    self.assertEqual(action(), "rapid_barrage")
                hit.assert_called_once()
                self.assertEqual(actor.player_hp if attacker_dies else actor.enemy_hp, 0)
                self.assertEqual(list(actor.remaining_uses.values()), [1])
                self.assertEqual(actor.player_mp, 1_000 - actor.presets[0].skill.mp_cost)

    def test_rapid_barrage_mirage_attacks_all_targets_with_a_single_budget(self):
        actor, action, *_ = self.battle("mirage", extra=("rapid_barrage",), count=3)
        with patch.object(actor, "roll_percent", return_value=True):
            self.assertEqual(action(), "mirage")
        mp = actor.player_mp
        skill = actor.presets[1]
        with patch.object(actor, "roll_percent", side_effect=[True] + [True, False] * 6), patch(
                "apps.battle.engine.skills.grappler.random.randint", side_effect=[1, 2, 3]):
            self.assertEqual(action(), "rapid_barrage")
        damage = [target.max_hp - target.hp for target in actor.enemy_combatants]
        self.assertGreater(damage[0], 0)
        self.assertEqual(damage, [damage[0] * n for n in (1, 2, 3)])
        self.assertFalse(actor.mirage_active)
        self.assertEqual(mp - actor.player_mp, skill.skill.mp_cost)
        self.assertEqual(actor.remaining_uses[skill.pk], 1)

    def test_fire_damage_endpoints_matchups_favored_affinity_magic_defense_and_mage_equipment(self):
        owned = self.equip("magic_damage")
        for uniform, attribute, fire_affinity, magical_defense, equipped, expected in (
            (0.75, "rock", 0, 0, False, 112),
            (1.0, "rock", 0, 0, False, 150),
            (1.0, "grass", 0, 0, False, 180),
            (1.0, "water", 0, 0, False, 120),
            (1.0, "rock", 100, 0, False, 172),
            (1.0, "rock", 0, 100, False, 120),
            (1.0, "rock", 0, 0, True, 150),  # 150 × 1.005 を切り捨て
            (1.0, "neutral", 100, 0, False, 150),
        ):
            with self.subTest(uniform=uniform, attribute=attribute, fire_affinity=fire_affinity,
                              magical_defense=magical_defense, equipped=equipped):
                OwnedEquipment.objects.filter(pk=owned.pk).update(is_equipped=equipped)
                actor, action, *_ = self.battle("fire")
                actor.character.fire = fire_affinity
                actor.enemy.attribute = attribute
                actor.enemy.intelligence = magical_defense
                with patch.object(actor, "get_player_stat", wraps=actor.get_player_stat) as stat, patch.object(
                        actor, "roll_percent", return_value=True), patch(
                        "apps.battle.engine.skills.wizard.random.uniform", return_value=uniform) as rng:
                    self.assertEqual(action(), "fire")
                self.assertIn(call("intelligence"), stat.call_args_list)
                rng.assert_called_once_with(0.75, 1.0)
                self.assertEqual(actor.enemy_combatant.max_hp - actor.enemy_hp, expected)

    def test_fire_respects_frost_armor_after_magic_defense(self):
        actor, action, _, arena = self.battle("fire", "arena_challenger")
        target = arena.defender_actor
        target.skill_frost_armor()
        before = target.player_hp
        with patch.object(actor, "roll_percent", return_value=True), patch(
                "apps.battle.engine.skills.wizard.random.uniform", return_value=1):
            self.assertEqual(action(), "fire")
        self.assertEqual(before - target.player_hp, 72)  # (150 - 100 × 0.3) × 0.60

    def test_neutral_attack_kinds_and_counter_preserve_other_damage_modifiers(self):
        actor, _, _, arena = self.battle(None, "arena_challenger")
        target = arena.defender_actor
        target.character.light = 100
        before = actor.enemy_hp
        with patch.object(actor, "roll_percent", side_effect=[True, False]):
            actor.player_normal_attack()
        self.assertEqual(before - actor.enemy_hp, 50)
        before = actor.enemy_hp
        with patch.object(actor, "roll_percent", side_effect=[True, False]):
            actor.player_physical_skill_hit("無属性物理", 200, "neutral")
        self.assertEqual(before - actor.enemy_hp, 150)
        before = actor.enemy_hp
        with patch.object(actor, "roll_percent", return_value=True):
            actor.player_magic_skill_hit("無属性魔法", 200, "none")
        self.assertEqual(before - actor.enemy_hp, 170)
        target.counter_stance_turns = target.counter_remaining = 1
        target.character.light = 0
        before = actor.player_hp
        with patch.object(target, "roll_percent", side_effect=[True, False]):
            actor.deal_target_damage(100)
        self.assertEqual(before - actor.player_hp, 80)
        target.character.light = 100
        before = actor.player_hp
        with patch.object(target, "roll_percent", side_effect=[True, False]), patch(
                "apps.battle.engine.skills.wanderer.random.uniform", return_value=1):
            target.skill_strike_core()
        self.assertEqual(before - actor.player_hp, 201)  # 100 + (100 × 1.10 × 1.15) × 1.2 - 50

    def test_paralysis_retains_longest_duration_across_skills_equipment_and_guard(self):
        self.equip("paralysis")
        actor, _, _, arena = self.battle(None, "arena_challenger")
        target = arena.defender_actor
        with patch.object(actor, "roll_percent", return_value=True):
            actor.skill_judgement()
            self.assertEqual(target.player_combatant.paralysis_turns, 5)
            with patch("apps.battle.engine.skills.assassin.random.randint", return_value=1):
                actor.skill_flashbang()
            self.assertEqual(target.player_combatant.paralysis_turns, 5)
            actor.apply_equipment_status_effects()
            self.assertEqual(target.player_combatant.paralysis_turns, 5)
            target.player_combatant.paralysis_turns = 2
            target.purification_guard = True
            # 装備は外し、浄化をジャッジメント自体の付与に消費する。
            OwnedEquipment.objects.all().update(is_equipped=False)
            actor.skill_judgement()
            self.assertEqual(target.player_combatant.paralysis_turns, 2)
            self.assertFalse(target.purification_guard)
            actor.skill_judgement()
            self.assertEqual(target.player_combatant.paralysis_turns, 5)

    def test_reflection_death_or_defender_death_preserves_counter_budget(self):
        for route in ("exploration", "arena_defender", "boss"):
            for attacker_dies in (True, False):
                with self.subTest(route=route, attacker_dies=attacker_dies):
                    actor, _, _, battle = self.battle("mirage" if route == "boss" else None, route)
                    source = actor.get_target_skill_actor()
                    actor.counter_stance_turns = 2
                    actor.counter_remaining = 3
                    actor.shadow_step_turns = 3
                    if attacker_dies:
                        actor.enemy_hp = 1
                    else:
                        actor.player_hp = 1
                    with patch.object(actor, "player_physical_skill_hit") as counter:
                        if route == "exploration":
                            with patch.object(battle, "roll_percent", side_effect=[True, False]):
                                battle.enemy_turn()
                        else:
                            source.deal_target_damage(100)
                    counter.assert_not_called()
                    self.assertEqual(actor.counter_remaining, 3)
                    self.assertEqual(actor.enemy_hp if attacker_dies else actor.player_hp, 0)
                    self.assertTrue(any("反射ダメージ" in log for log in battle.logs))

    def measure_skill(self, skill, route):
        """保存した戦術または検証用ボス枠を、各経路の行動処理で実行する。"""
        code = skill.code
        actor, action, target_turn, battle = self.battle(code, route, count=3 if route == "exploration" else 1)
        if route == "boss":
            # 回復量を比較できるよう、検証用ボスにも他経路と同じ不足HPを作る。
            actor.player_hp = 7_500
        mp, hp = actor.player_mp, actor.player_hp
        uses = dict(actor.remaining_uses)
        target_hp = [combatant.hp for combatant in actor.enemy_combatants]
        stats = {stat: actor.get_player_stat(stat) for stat in STATS}
        vit = actor.get_enemy_stat("vitality")
        intelligence = actor.get_enemy_stat("intelligence")
        attribute = actor.enemy.attribute
        strength, magic, luck = stats["strength"], stats["intelligence"], stats["luck"]
        physical = {
            "double_punch": [strength * 2] * 2, "shock_wave": [strength * 1.5],
            "rapid_barrage": [strength * 0.5] * 10, "true_fist": [strength * 2 + luck * 1.5],
            "flare_blade": [strength * 2.2], "one_hit_kill": [strength * 4],
            "rapid_shot": [strength * 1.5], "sleep_arrow": [strength * 1.8],
            "poison_arrow": [strength * 1.5], "strike_core": [(strength + luck * 1.2) * 0.75],
            "surprise_attack": [strength * 4.5], "poison_dagger": [strength * 1.2],
        }
        spells = {
            "stella": [magic * 0.7] * 5, "fire": [magic * 1.5 * 0.875],
            "megido": [magic * 1.1 * 0.75], "explosion": [magic * 2.5 * 0.75],
            "judgement": [magic * 2 * 0.875], "anti_jail": [magic * 1.8, magic * 2.2],
        }

        def roll(rate):
            # この能力値で会心率は35未満。発動と命中、追加効果は成功側を選ぶ。
            return rate >= 35

        with patch.object(actor, "roll_percent", side_effect=roll), patch(
                "random.uniform", side_effect=lambda low, high: (low + high) / 2), patch(
                "random.randint", side_effect=lambda low, high: high):
            result = action()
        if route != "boss":
            self.assertEqual(result, "normal" if skill.is_passive else code)
        evidence = {
            "mp_spent": mp - actor.player_mp,
            "uses_spent": sum(uses.values()) - sum(actor.remaining_uses.values()),
            "target_hp_loss": [hp_before - target.hp for hp_before, target in zip(target_hp, actor.enemy_combatants)],
        }
        self.assertEqual(evidence["mp_spent"], skill.mp_cost)
        self.assertEqual(evidence["uses_spent"], 0 if skill.is_passive else 1)
        skill_log = f"「{skill.name}」を発動"
        if not skill.is_passive:
            self.assertTrue(any(skill_log in line for line in actor.logs))

        if code in physical or code in spells:
            base_damage = physical.get(code) or spells[code]
            defense = vit * 0.5 if code in physical else intelligence * 0.3
            if code == "megido":
                defense = 0
            matchup = ATTRIBUTE_MULTIPLIERS[skill.attribute][attribute]
            favored = (skill.attribute != "neutral" and attribute != "neutral"
                       and skill.attribute == actor.get_player_main_attribute())
            expected = sum(int(max(1, damage - defense) * matchup * (1.15 if favored else 1)) for damage in base_damage)
            is_area = code in ("shock_wave", "flare_blade", "explosion")
            self.assertEqual(evidence["target_hp_loss"], [expected if is_area or i == 0 else 0 for i in range(len(target_hp))])
        if code in ("short_rest", "healing_shield"):
            healed = actor.player_hp - hp
            self.assertEqual(healed, int(strength * 0.5 if code == "short_rest" else stats["vitality"]))
            evidence["hp_restored"] = healed
        if code in TIMERS:
            timer = f"{code}_turns"
            self.assertEqual(getattr(actor, timer), TIMERS[code])
            evidence["duration"] = TIMERS[code]
            ratios = {
                "fighting_spirit": {"strength": 1.10},
                "hunter_eye": {"dexterity": 1.10, "luck": 1.05},
                "hide": {"agility": 0.90},
                "walker": {"agility": 0.70, "strength": 1.20, "dexterity": 1.05},
                "healing_shield": {"vitality": 1.20},
            }.get(code, {})
            for stat, ratio in ratios.items():
                fatigue = 0.975 if stat in STATS[2:] else 1.0
                self.assertAlmostEqual(actor.get_player_stat(stat), stats[stat] * ratio * fatigue)
            if ratios:
                evidence["stat_multipliers_before_fatigue"] = ratios
            target_actor = actor.get_target_skill_actor()
            if target_actor is not None and code in ("steel_body", "solid_stance", "frost_armor", "shadow_step", "counter_stance"):
                target_before = target_actor.player_hp
                with patch.object(actor, "roll_percent", side_effect=roll):
                    physical_loss = target_actor.deal_target_damage(100)
                self.assertEqual(physical_loss, {"steel_body": 60, "solid_stance": 80}.get(code, 100))
                evidence["physical_damage_from_100"] = physical_loss
                if code == "shadow_step":
                    self.assertEqual(target_before - target_actor.player_hp, 40)
                    evidence["reflected"] = 40
                if code == "counter_stance":
                    self.assertGreater(target_before - target_actor.player_hp, 0)
                    self.assertEqual(actor.counter_remaining, 2)
                    evidence["counter_damage"] = target_before - target_actor.player_hp
                if code in ("steel_body", "solid_stance", "frost_armor"):
                    magic_loss = target_actor.deal_target_damage(100, magic=True)
                    self.assertEqual(magic_loss, 70 if code == "frost_armor" else 100)
                    evidence["magic_damage_from_100"] = magic_loss
            if route == "exploration" and code in (
                "steel_body", "solid_stance", "frost_armor", "shadow_step", "counter_stance",
            ):
                player_before, enemy_before = actor.player_hp, actor.enemy_hp
                raw = actor.calculate_physical_damage(
                    strength=actor.enemy.strength, defender_vit=actor.get_player_stat("vitality"),
                )
                with patch.object(actor, "roll_percent", side_effect=roll):
                    target_turn()
                actual = player_before - actor.player_hp
                self.assertEqual(actual, int(raw * {"steel_body": 0.60, "solid_stance": 0.80}.get(code, 1)))
                evidence["physical_damage_from_mob"] = [raw, actual]
                if code == "shadow_step":
                    reflected = enemy_before - actor.enemy_hp
                    self.assertEqual(reflected, max(1, int(actual * 0.40)))
                    evidence["reflected"] = reflected
                if code == "counter_stance":
                    counter_damage = enemy_before - actor.enemy_hp
                    self.assertGreater(counter_damage, 0)
                    self.assertEqual(actor.counter_remaining, 2)
                    evidence["counter_damage"] = counter_damage
            for _ in range(TIMERS[code]):
                actor.finish_player_action("skip")
            self.assertEqual(getattr(actor, timer), 0)
        statuses = {
            "sleep_arrow": ("sleep_turns", 3), "poison_arrow": ("poison_turns", 5),
            "poison_dagger": ("poison_turns", 5), "judgement": ("paralysis_turns", 5),
            "flashbang": ("paralysis_turns", 3),
        }
        if code in statuses:
            field, ttl = statuses[code]
            relevant = actor.enemy_combatants if code == "flashbang" else [actor.enemy_combatant]
            self.assertEqual([getattr(target, field) for target in relevant], [ttl] * len(relevant))
            target = actor.enemy_combatant
            target_before = target.hp
            if field == "poison_turns":
                target.sleep_turns = 1  # 毒と通常行動のHP差を分ける。
            status_actor = actor.get_target_skill_actor() or battle
            with patch.object(status_actor, "roll_percent", return_value=True):
                target_turn()
            self.assertEqual(getattr(target, field), ttl - 1)
            self.assertEqual(target_before - target.hp, target.max_hp // 10 if field == "poison_turns" else 0)
            evidence.update(status=field, duration=ttl, first_tick_hp_loss=target_before - target.hp)
            if code == "poison_dagger":
                self.assertEqual((target.dex_debuff_rate, target.dex_debuff_turns), (0.03, 4))
                evidence["dex_debuff_turns_after_target_action"] = 4
        if code == "one_hit_kill":
            self.assertTrue(actor.skip_next_player_action)
            actor.player_combatant.sleep_turns = 1
            remaining = dict(actor.remaining_uses)
            action()
            self.assertFalse(actor.skip_next_player_action)
            self.assertEqual(actor.remaining_uses, remaining)
            evidence["recoil_consumed_during_sleep"] = True
        if code == "mirage":
            self.assertTrue(actor.mirage_active)
            actor.remaining_uses[actor.presets[0].id] = 0
            with patch.object(actor, "roll_percent", side_effect=roll):
                action()
            follow_up = [before - target.hp for before, target in zip(target_hp, actor.enemy_combatants)]
            self.assertTrue(all(damage > 0 for damage in follow_up))
            self.assertFalse(actor.mirage_active)
            evidence["follow_up_target_hp_loss"] = follow_up
        if code == "stealth":
            for _ in range(6):
                actor.finish_player_action("skip")
            self.assertTrue(actor.stealth_active)
            evidence["active_after_six_actions"] = True
        if code == "purification":
            self.assertTrue(actor.purification_guard)
            actor.player_combatant.poison_turns = 3
            actor.skill_purification()
            self.assertEqual(actor.player_combatant.poison_turns, 0)
            source = actor.get_target_skill_actor()
            if source:
                source.apply_target_debuff("poison_turns", 5, "再付与")
                self.assertFalse(actor.purification_guard)
                self.assertEqual(actor.player_combatant.poison_turns, 0)
                evidence["blocked_reapplication"] = True
            evidence["removed_existing_poison"] = True
        if code == "resurrection":
            self.assertTrue(actor.resurrection_used)
            self.assertTrue(actor.player_combatant.resurrection_active)
            actor.player_hp = 1
            actor.player_combatant.poison_turns = 1
            action()
            self.assertEqual(actor.player_hp, actor.player_max_hp // 10)
            mp = actor.player_mp
            with patch.object(actor, "roll_percent", side_effect=roll):
                action()
            self.assertEqual(actor.player_mp, mp)
            self.assertTrue(any("すでにリザレク" in line for line in actor.logs))
            evidence["revived_hp"] = actor.player_max_hp // 10
        if code == "principle_of_freedom":
            self.assertAlmostEqual(actor.get_player_stat("strength"), strength * 1.02)
            for _ in range(6):
                actor.finish_player_action("skip")
            self.assertAlmostEqual(actor.get_player_stat("intelligence"), magic * 1.10)
            evidence["freedom_bonus"] = [0.02, actor.freedom_bonus]
        return evidence

    def test_all_35_skills_in_all_four_routes_with_effects(self):
        skills = list(
            Skill.objects.exclude(job="gambler").order_by("id")
        )
        self.assertEqual(len(skills), 35)

        self.assertEqual(
            Skill.objects.filter(job="gambler").count(),
            5,
        )
        self.assertEqual(Skill.objects.count(), 40)
        for skill in skills:
            for route in ROUTES:
                with self.subTest(skill=skill.code, route=route):
                    self.measure_skill(skill, route)
