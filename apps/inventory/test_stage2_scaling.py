"""ランク別の強化境界と、属性成長が実ダメージへ反映される経路。"""
from fractions import Fraction
from math import floor
from unittest.mock import patch
from django.test import SimpleTestCase, TestCase
from apps.accounts.models import User, Character
from apps.accounts.growth import apply_attribute_growth
from apps.inventory.models import Equipment, OwnedEquipment
from apps.inventory.enhancement import calculate_equipment_battle_power
from apps.battle.models import Enemy
from apps.battle.services import BattleEngine

EXPECTED = {
    "F": [12, 21, 38, 69, 125, 226, 408, 734, 1322, 2380, 4284, 7712, 13881, 20050,
          26219, 32388, 38557, 44726, 50895, 57064, 63233, 248303, 556753, 6108853],
    "E": [16, 28, 51, 93, 167, 302, 544, 979, 1763, 3173, 5712, 10282, 18509, 26736,
          34963, 43190, 51417, 59644, 67871, 76098, 84325, 331135, 742485, 8146785],
    "D": [26, 46, 84, 151, 272, 491, 884, 1591, 2865, 5157, 9283, 16709, 30077, 43445,
          56813, 70181, 83549, 96917, 110285, 123653, 137021, 538061, 1206461, 13237661],
    "C": [36, 64, 116, 209, 377, 680, 1224, 2203, 3967, 7140, 12853, 23136, 41645, 60154,
          78663, 97172, 115681, 134190, 152699, 171208, 189717, 744987, 1670437, 18328537],
    "B": [46, 82, 149, 268, 482, 869, 1564, 2816, 5069, 9124, 16424, 29563, 53214, 76865,
          100516, 124167, 147818, 171469, 195120, 218771, 242422, 951952, 2134502, 23420402],
    "A": [56, 106, 202, 384, 729, 1386, 2634, 5005, 9510, 18070, 34333, 65234, 123945, 182656,
          241367, 300078, 358789, 417500, 476211, 534922, 593633, 2354963, 5290513, 58130413],
    "S": [86, 167, 327, 637, 1243, 2424, 4728, 9220, 17979, 35059, 68366, 133315, 259964, 386613,
          513262, 639911, 766560, 893209, 1019858, 1146507, 1273156, 5072626, 11405076, 125389176],
}


class EnhancementBoundaryTests(SimpleTestCase):
    def assert_rank_thresholds_and_bonuses(self, rank):
        levels = (*range(21), 50, 100, 1000)
        powers = EXPECTED[rank]
        master = Equipment(
            rank=rank, base_battle_power=powers[0], strength_rate=55, dexterity_rate=20,
            agility_rate=10, vitality_rate=10, luck_rate=5,
        )
        previous = 0
        for level, expected in zip(levels, powers, strict=True):
            with self.subTest(level=level):
                power = calculate_equipment_battle_power(rank, level)
                self.assertEqual(power, expected)
                self.assertGreater(power, previous)
                previous = power
                owned = OwnedEquipment(equipment=master, battle_power=power, enhancement_level=level)
                self.assertEqual(owned.get_stat_bonus("strength"), floor(expected * Fraction(11, 25)))
                self.assertEqual(owned.get_stat_bonus("dexterity"), floor(expected * Fraction(4, 25)))
                self.assertEqual(owned.get_stat_bonus("intelligence"), 0)


for _rank in EXPECTED:
    def test(self, rank=_rank):
        self.assert_rank_thresholds_and_bonuses(rank)

    setattr(EnhancementBoundaryTests, f"test_rank_{_rank}_thresholds_and_bonuses", test)



class AttributeCombatIntegrationTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        user=User.objects.create_user(user_id="stage2-attribute",email="attribute@example.com",password=None)
        cls.character=Character.objects.create(user=user,name="属性成長")
        cls.enemy=Enemy.objects.create(name="属性対象",floor=1,max_hp=100000,
            intelligence=20,vitality=20,attribute="neutral")


def attribute(self,field):
    for name in ("fire","water","grass","rock","light","dark"):
        setattr(self.character,name,3)
    setattr(self.character,field,5)
    # 最高値=平均×1.5という境界では得意属性にならない。
    self.assertEqual(self.character.get_main_attribute(),"neutral")
    apply_attribute_growth(self.character,field)
    self.assertEqual(getattr(self.character,field),6)
    self.assertEqual(self.character.get_main_attribute(),field)
    # 6属性それぞれで相性が等倍の有属性を選び、得意属性補正だけを検証する。
    elemental_target = "water" if field == "dark" else "light"
    for target_attribute, physical, magic in (
        (elemental_target, 1138, 1143),
        ("neutral", 990, 994),
    ):
        self.enemy.attribute = target_attribute
        for kind, expected in (("physical", physical), ("magic", magic)):
            with self.subTest(kind=kind, target_attribute=target_attribute):
                engine = BattleEngine(self.character, self.enemy)
                before = engine.enemy_hp
                # 命中のみ成功、物理クリティカルは失敗。計算式と装備・種族処理は実処理。
                rolls = [True, False] if kind == "physical" else [True]
                with patch.object(engine, "roll_percent", side_effect=rolls):
                    hit = getattr(engine, f"player_{kind}_skill_hit")(
                        skill_name="属性検証", base_damage=1000, attribute=field,
                    )
                self.assertTrue(hit)
                self.assertEqual(before - engine.enemy_hp, expected)


for _field in ("fire","water","grass","rock","light","dark"):
    def test(self,field=_field): attribute(self,field)
    setattr(AttributeCombatIntegrationTests,"test_"+_field+"_growth_reaches_damage_calculation",test)
