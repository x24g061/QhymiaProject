from math import ceil, inf, nextafter
from unittest.mock import patch

from django.test import TestCase

from apps.accounts.models import Character, User
from apps.battle.arena_engine import ArenaBattleEngine
from apps.battle.models import ArenaState, Enemy, Skill, SkillPreset
from apps.battle.services import BattleEngine
from apps.inventory.models import Equipment, Item, OwnedEquipment


class EquipmentSpecialEffectCombatTests(TestCase):
    routes = ("exploration", "arena_challenger", "arena_defender", "boss")
    equipped_counts = (None, 0, 1, 5)
    max_hp, max_mp = 20_003, 12_007
    stats = {
        "strength": 4401, "vitality": 800, "intelligence": 6005,
        "dexterity": 1000, "agility": 1001, "luck": 901,
    }
    # 防御を差し引いた、属性・クリティカル補正なしのダメージ。
    normal_damage = 4001  # 4401 - 800 × 0.5
    fire_damage = 7206  # 6005 × 1.5 - 6005 × 0.3（威力乱数1.0）
    status_effects = (
        ("poison", "poison_turns", 0.5, 1),
        ("paralysis", "paralysis_turns", 0.5, 1),
        ("dex_down", "equipment_dex_debuff_rate", 5, 0.05),
    )

    @classmethod
    def setUpTestData(cls):
        cls.player, cls.rival = [
            Character.objects.create(
                user=User.objects.create_user(
                    user_id=f"equipment-v2-{index}", email=f"equipment-v2-{index}@example.invalid",
                ),
                name=name,
                race="dwarf", job="hunter", max_hp=cls.max_hp, current_hp=cls.max_hp,
                max_mp=cls.max_mp, current_mp=cls.max_mp, **cls.stats,
            )
            for index, name in enumerate(("装備効果の使用者", "闘技場の相手"))
        ]
        # 戦闘力1では装備本体の能力加算が0になるため、特殊能力の倍率を比較できる。
        cls.gear = [
            Equipment.objects.create(
                item=Item.objects.create(name=label, category=Item.Category.EQUIPMENT),
                slot=slot, rank=Equipment.Rank.F, style=Equipment.Style.PHYSICAL,
                base_battle_power=1, strength_rate=100,
            )
            for slot, label in Equipment.Slot.choices
        ]
        cls.fire = Skill.objects.get(code="fire")

    def set_effect(self, effect, equipped_count, *, battle_power=1):
        self.player.owned_equipments.all().delete()
        if equipped_count is not None:
            OwnedEquipment.objects.bulk_create([
                OwnedEquipment(
                    character=self.player, equipment=gear, battle_power=battle_power,
                    special_effect=effect, is_equipped=index < equipped_count,
                )
                for index, gear in enumerate(self.gear)
            ])

    def set_fire_preset(self, character):
        character.permanent_skills.add(self.fire)
        SkillPreset.objects.create(character=character, skill=self.fire, slot=1, use_count=1)

    def make_battle(self, route, boss_uses_fire=False):
        if route.startswith("arena"):
            states = [ArenaState(current_hp=self.max_hp, current_mp=self.max_mp) for _ in range(2)]
            if route == "arena_challenger":
                arena = ArenaBattleEngine(self.player, self.rival, *states)
                return arena.challenger_actor, arena.challenger_turn, arena.defender_turn
            arena = ArenaBattleEngine(self.rival, self.player, *states)
            return arena.defender_actor, arena.defender_turn, arena.challenger_turn

        enemy = Enemy(
            name="装備特殊能力の標的", floor=1, attribute="neutral", is_boss=route == "boss",
            max_hp=self.max_hp, max_mp=self.max_mp, max_stamina=100, **self.stats,
            skill_codes=["fire"] if boss_uses_fire else [],
        )
        battle = BattleEngine(self.player, enemy)

        def player_turn():
            action = battle.player_turn()
            battle.finish_player_action(action)
            return action

        return battle, player_turn, battle.enemy_turn

    def test_equipment_body_bonuses_reach_stats_and_damage_in_all_routes(self):
        Equipment.objects.filter(pk__in=[gear.pk for gear in self.gear]).update(
            strength_rate=30, intelligence_rate=20, dexterity_rate=15,
            agility_rate=10, vitality_rate=15, luck_rate=10,
        )
        # 戦闘力109の1部位分を個別に切り捨てた値。
        bonuses = dict(strength=26, intelligence=17, dexterity=13, agility=8, vitality=13, luck=8)
        for route in self.routes:
            for count in self.equipped_counts:
                with self.subTest(route=route, equipped=count):
                    self.set_effect("agility_up", count, battle_power=109)
                    actor, attack, _ = self.make_battle(route)
                    pieces = count or 0
                    for stat, bonus in bonuses.items():
                        expected = self.stats[stat] + pieces * bonus
                        if stat == "dexterity":
                            expected *= 1.1
                        if stat == "agility":
                            expected *= 1.005 ** pieces
                        self.assertAlmostEqual(actor.get_player_stat(stat), expected)
                    self.assertEqual(actor.player_max_hp, self.max_hp)
                    self.assertEqual(actor.player_max_mp, self.max_mp)

                    before = actor.enemy_hp
                    with patch("random.uniform", side_effect=[0, 100]):
                        self.assertEqual(attack(), "normal")
                    self.assertEqual(before - actor.enemy_hp, 4001 + 26 * pieces)

    def test_physical_damage_from_equipped_pieces_in_all_routes(self):
        for route in self.routes:
            for count in self.equipped_counts:
                with self.subTest(route=route, equipped=count):
                    self.set_effect("physical_damage", count)
                    actor, attack, _ = self.make_battle(route)
                    before = actor.enemy_hp
                    with patch("random.uniform", side_effect=[0, 100]):
                        self.assertEqual(attack(), "normal")
                    self.assertEqual(before - actor.enemy_hp, int(self.normal_damage * 1.005 ** (count or 0)))

    def test_magic_damage_from_equipped_pieces_in_all_routes(self):
        self.set_fire_preset(self.player)
        for route in self.routes:
            for count in self.equipped_counts:
                with self.subTest(route=route, equipped=count):
                    self.set_effect("magic_damage", count)
                    actor, attack, _ = self.make_battle(route)
                    before = actor.enemy_hp
                    with patch("random.uniform", side_effect=[0, 1.0, 0]):
                        self.assertEqual(attack(), "fire")
                    self.assertEqual(before - actor.enemy_hp, int(self.fire_damage * 1.005 ** (count or 0)))

    def test_damage_reduction_from_equipped_pieces_in_all_routes(self):
        for route in self.routes:
            for count in self.equipped_counts:
                with self.subTest(route=route, equipped=count):
                    self.set_effect("damage_reduction", count)
                    actor, _, counterparty_turn = self.make_battle(route)
                    before = actor.player_hp
                    with patch("random.uniform", side_effect=[0, 100]):
                        counterparty_turn()
                    self.assertEqual(before - actor.player_hp, int(self.normal_damage * 0.99 ** (count or 0)))

    def test_damage_reduction_also_applies_to_arena_and_boss_spells(self):
        self.set_fire_preset(self.rival)
        self.set_effect("damage_reduction", 5)
        for route in ("arena_challenger", "arena_defender", "boss"):
            with self.subTest(route=route):
                actor, _, counterparty_turn = self.make_battle(route, boss_uses_fire=route == "boss")
                before = actor.player_hp
                with patch("random.uniform", side_effect=[0, 1.0, 0]):
                    counterparty_turn()
                self.assertEqual(before - actor.player_hp, int(self.fire_damage * 0.99 ** 5))

    def test_agi_luk_hp_mp_from_equipped_pieces_in_all_routes(self):
        cases = (("agility_up", 0, 1.005), ("luck_up", 1, 1.01),
                 ("max_hp_up", 2, 1.005), ("max_mp_up", 3, 1.01))
        for route in self.routes:
            for effect, index, multiplier in cases:
                for count in self.equipped_counts:
                    with self.subTest(route=route, effect=effect, equipped=count):
                        self.set_effect(effect, count)
                        actor, _, _ = self.make_battle(route)
                        expected = [self.stats["agility"], self.stats["luck"], self.max_hp, self.max_mp]
                        expected[index] *= multiplier ** (count or 0)
                        self.assertAlmostEqual(actor.get_player_stat("agility"), expected[0])
                        self.assertAlmostEqual(actor.get_player_stat("luck"), expected[1])
                        self.assertEqual(actor.player_combatant.max_hp, ceil(expected[2]))
                        self.assertEqual(actor.player_combatant.max_mp, ceil(expected[3]))

    def test_hit_status_threshold_and_one_action_duration_in_all_routes(self):
        for route in self.routes:
            for effect, field, threshold, value in self.status_effects:
                for count in (1, 5):
                    self.set_effect(effect, count)
                    for roll in (nextafter(threshold, 0), threshold, nextafter(threshold, inf)):
                        with self.subTest(route=route, effect=effect, equipped=count, roll=roll):
                            actor, attack, target_turn = self.make_battle(route)
                            target, dex_before = actor.enemy_combatant, actor.get_enemy_stat("dexterity")
                            with patch("random.uniform", side_effect=[0, 100, roll]) as random_draw:
                                self.assertEqual(attack(), "normal")
                            self.assertEqual(random_draw.call_count, 3)
                            self.assertEqual(getattr(target, field), value if roll < threshold else 0)
                            if roll < threshold:
                                self.assert_status_expires(actor, target_turn, effect, field, dex_before)

    def assert_status_expires(self, actor, target_turn, effect, field, dex_before):
        target = actor.enemy_combatant
        before = target.hp
        if effect == "dex_down":
            self.assertAlmostEqual(actor.get_enemy_stat("dexterity"), dex_before * 0.95)
            # 行動不能でも1行動を消化し、STを使わずに元のDEXへ戻る。
            target.sleep_turns = 1
        with patch("random.uniform", return_value=0 if effect == "paralysis" else 100):
            target_turn()
        self.assertEqual(getattr(target, field), 0)
        if effect == "poison":
            self.assertEqual(before - target.hp, self.max_hp // 10)
        elif effect == "paralysis":
            self.assertIn("麻痺していて行動できない", actor.logs[-1])
        else:
            self.assertAlmostEqual(actor.get_enemy_stat("dexterity"), dex_before)

    def test_no_status_draw_without_equipping_or_landing_a_hit(self):
        for route in self.routes:
            for effect, field, _, _ in self.status_effects:
                for count, rolls in ((None, [0, 100]), (0, [0, 100]), (5, [100])):
                    with self.subTest(route=route, effect=effect, equipped=count):
                        self.set_effect(effect, count)
                        actor, attack, _ = self.make_battle(route)
                        with patch("random.uniform", side_effect=rolls) as random_draw:
                            self.assertEqual(attack(), "normal")
                        self.assertEqual(random_draw.call_count, len(rolls))
                        self.assertEqual(getattr(actor.enemy_combatant, field), 0)
