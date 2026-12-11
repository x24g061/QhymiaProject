from fractions import Fraction
from math import ceil

from django.db import connection, transaction
from django.templatetags.static import static
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from apps.accounts.models import Character, User
from apps.battle.engine.character_stats import (
    get_character_battle_status,
    get_character_combat_stat,
)
from apps.battle.models import ArenaFloor, ArenaState
from apps.inventory.models import Equipment, Item, OwnedEquipment


class BattlePowerDisplayTests(TestCase):
    labels = ("STR", "INT", "DEX", "AGI", "VIT", "LUK")
    base_stats = {
        "strength": 101, "intelligence": 103, "dexterity": 107,
        "agility": 109, "vitality": 113, "luck": 127,
    }
    # 戦闘力109の80%を各能力に配分し、装備1部位ごとに切り捨てた値。
    gear_bonuses = (26, 17, 13, 8, 13, 8)
    job_stat = {"grappler": 0, "wizard": 1, "hunter": 2, "assassin": 3, "warrior": 4, "wanderer": 5, "gambler": 5}
    attribute_fields = ("fire", "water", "grass", "rock", "light", "dark")

    @classmethod
    def setUpTestData(cls):
        cls.player = Character.objects.create(
            user=User.objects.create_user(user_id="power-viewer", email="viewer@example.invalid"),
            name="表示確認者", race="dwarf", job="hunter", level=100,
            max_hp=101, current_hp=21, max_mp=67, current_mp=13,
            fire=19, water=17, grass=9, rock=5, light=3, dark=1, **cls.base_stats,
        )
        cls.gear = [
            Equipment.objects.create(
                item=Item.objects.create(name=f"戦闘力検証 {label}", category=Item.Category.EQUIPMENT),
                slot=slot, style=Equipment.Style.PHYSICAL, base_battle_power=109,
                strength_rate=30, intelligence_rate=20, dexterity_rate=15,
                agility_rate=10, vitality_rate=15, luck_rate=10,
            )
            for slot, label in Equipment.Slot.choices
        ]
        ArenaState.objects.create(character=cls.player, floor_id=1, current_hp=80, current_mp=57)

    def equip(self, *effects, character=None, equipped=True):
        return OwnedEquipment.objects.bulk_create([
            OwnedEquipment(
                character=character or self.player, equipment=gear, battle_power=109,
                special_effect=effect, is_equipped=equipped,
            )
            for gear, effect in zip(self.gear, effects, strict=False)
        ])

    def expected_status(self, character, effects):
        # Use exact fractions and fixed, independently calculated item bonuses.
        stats = [
            Fraction(getattr(character, field) + len(effects) * bonus)
            for field, bonus in zip(self.base_stats, self.gear_bonuses, strict=True)
        ]
        hp, mp = character.max_hp, character.max_mp
        if character.job == "priest":
            hp, mp = ceil(hp * Fraction(21, 20)), ceil(mp * Fraction(21, 20))
        else:
            stats[self.job_stat[character.job]] *= Fraction(11, 10)

        stats[3] *= Fraction(201, 200) ** effects.count("agility_up")
        stats[5] *= Fraction(101, 100) ** effects.count("luck_up")
        if character.race == "human":
            stats[5] *= Fraction(23, 20)
        if character.race == "witch":
            stats[1] *= Fraction(21, 20)

        hp = ceil(hp * Fraction(201, 200) ** effects.count("max_hp_up"))
        mp = ceil(mp * Fraction(101, 100) ** effects.count("max_mp_up"))
        attribute = max(getattr(character, field) for field in self.attribute_fields)
        return stats, hp, mp, attribute, int(sum(stats) + hp + mp + attribute)

    def assert_status(self, actual, character, effects=()):
        stats, hp, mp, attribute, power = self.expected_status(character, effects)
        self.assertEqual((actual["max_hp"], actual["max_mp"]), (hp, mp))
        self.assertEqual(actual["max_attribute"], attribute)
        self.assertEqual(actual["battle_power"], power)
        self.assertEqual([row["label"] for row in actual["stats"]], list(self.labels))
        self.assertEqual([row["base"] for row in actual["stats"]], [getattr(character, f) for f in self.base_stats])
        for row, value in zip(actual["stats"], stats, strict=True):
            self.assertAlmostEqual(row["value"], float(value), places=7)

    def assert_page_status(self, response, character, effects=()):
        self.assertEqual(response.context["character"], character)
        self.assert_status(response.context["battle_status"], character, effects)
        power = self.expected_status(character, effects)[-1]
        self.assertContains(response, "総合戦闘力")
        self.assertContains(response, f"<strong>{power}</strong>", html=True)

    def assert_stat_button(self, response, label, adjusted, base):
        self.assertContains(response, f"""
            <button type="button" class="battle-stat-value" id="battle-stat-value-{label}"
                    aria-labelledby="battle-stat-label-{label} battle-stat-value-{label}" aria-pressed="false">
                <span class="battle-stat-adjusted">{adjusted}</span>
                <span class="battle-stat-base">{base}</span>
            </button>
        """, html=True, count=1)

    def test_all_jobs_and_races_without_gear(self):
        for job, _ in Character.JOB_CHOICES:
            for race, _ in Character.RACE_CHOICES:
                with self.subTest(job=job, race=race):
                    self.player.job, self.player.race = job, race
                    self.assert_status(get_character_battle_status(self.player), self.player)

    def test_equipment_special_effects_stack_and_status_reads_equipment_once(self):
        for effect in ("", "agility_up", "max_hp_up", "max_mp_up", "luck_up"):
            for count in (1, 5):
                with self.subTest(effect=effect, count=count), transaction.atomic():
                    self.player.job, self.player.race = "priest", "human"
                    effects = (effect,) * count
                    self.equip(*effects)
                    self.equip("luck_up", "max_hp_up", equipped=False)
                    with self.assertNumQueries(1):
                        status = get_character_battle_status(self.player)
                    self.assert_status(status, self.player, effects)
                    transaction.set_rollback(True)

    def test_only_equipped_gear_counts_and_combat_only_effects_are_excluded(self):
        self.equip("agility_up", "max_hp_up", "max_mp_up", "luck_up", equipped=False)
        self.assert_status(get_character_battle_status(self.player), self.player)
        for effects in (("physical_damage", "magic_damage", "damage_reduction"), ("poison", "paralysis", "dex_down")):
            with self.subTest(effects=effects), transaction.atomic():
                self.equip(*effects)
                self.assert_status(get_character_battle_status(self.player), self.player, effects)
                transaction.set_rollback(True)

    def test_temporary_battle_changes_do_not_change_display_power(self):
        for race in ("dragonia", "elf"):
            with self.subTest(race=race):
                self.player.race = race
                status = get_character_battle_status(self.player)
                combat_stats = [
                    get_character_combat_stat(
                        self.player, field, current_hp=10, max_hp=101,
                        current_stamina=0, max_stamina=100, elf_agility_bonus=0.1,
                        fighting_spirit_turns=2, hunter_eye_turns=2, healing_shield_turns=1,
                    )
                    for field in self.base_stats
                ]
                self.assertNotEqual(combat_stats, [row["value"] for row in status["stats"]])
                self.player.current_hp = 10
                self.player.current_mp = 0
                self.player.current_stamina = 0
                self.assertEqual(get_character_battle_status(self.player), status)
                self.assert_status(status, self.player)

    def test_home_and_own_profile_refresh_after_equipment_and_job_changes(self):
        self.client.force_login(self.player.user)
        owned, = self.equip("agility_up", equipped=False)
        home, profile = reverse("home"), reverse("accounts:profile")

        self.assert_page_status(self.client.get(home), self.player)
        self.assertRedirects(self.client.post(reverse("inventory:equip_equipment", args=[owned.pk])),
                             reverse("inventory:inventory"), fetch_redirect_response=False)
        for url in (home, profile):
            response = self.client.get(url)
            self.assert_page_status(response, self.player, ("agility_up",))
            self.assert_stat_button(response, "AGI", 117, 109)
            self.assert_stat_button(response, "DEX", 132, 107)
            self.assertEqual(response.context["battle_status"]["battle_power"], 944)

        self.player.job = "assassin"
        self.player.save(update_fields=["job"])
        self.assert_page_status(self.client.get(profile), self.player, ("agility_up",))
        self.assertRedirects(self.client.post(reverse("inventory:unequip_equipment", args=[owned.pk])),
                             reverse("inventory:inventory"), fetch_redirect_response=False)
        self.assert_page_status(self.client.get(home), self.player)
        self.player.refresh_from_db()
        self.assertEqual({field: getattr(self.player, field) for field in self.base_stats}, self.base_stats)

    def test_other_profile_uses_target_equipment_race_and_job(self):
        target = Character.objects.create(
            user=User.objects.create_user(user_id="power-target", email="target@example.invalid"),
            name="装備確認の対象", job="priest", race="witch", max_hp=301,
            current_hp=77, max_mp=117, current_mp=43, **self.base_stats,
        )
        effects = ("max_hp_up", "max_mp_up", "luck_up")
        self.equip(*effects, character=target)
        self.client.force_login(self.player.user)
        response = self.client.get(reverse("player_detail", args=[target.pk]))
        self.assert_page_status(response, target, effects)
        self.assertContains(response, "<strong>77 / 301</strong>", html=True)
        self.assertContains(response, "<strong>43 / 117</strong>", html=True)
        self.assert_stat_button(response, "最大HP", 319, 301)
        self.assert_stat_button(response, "最大MP", 125, 117)
        self.assertNotEqual(response.context["battle_status"], get_character_battle_status(self.player))

    def test_display_truncation_keeps_unrounded_stats_for_power(self):
        self.player.job, self.player.race, self.player.luck = "assassin", "human", 283
        self.player.save(update_fields=["job", "race", "luck"])
        self.equip("luck_up")
        self.client.force_login(self.player.user)

        response = self.client.get(reverse("accounts:profile"))
        self.assert_page_status(response, self.player, ("luck_up",))
        self.assert_stat_button(response, "AGI", 128, 109)
        self.assert_stat_button(response, "LUK", 337, 283)
        status = response.context["battle_status"]
        self.assertEqual(status["battle_power"], 1146)
        self.assertEqual(sum(int(row["value"]) for row in status["stats"]) + 101 + 67 + 19, 1145)

    def test_three_pages_render_one_control_group_for_all_eight_stats(self):
        self.client.force_login(self.player.user)
        self.player.job = "priest"
        self.player.save(update_fields=["job"])
        effects = ("max_hp_up", "max_mp_up", "agility_up")
        self.equip(*effects)
        viewer = User.objects.create_user(user_id="another-viewer", email="another-viewer@example.invalid")
        stats, hp, mp, _, _ = self.expected_status(self.player, effects)
        labels = ("最大HP", "最大MP", *self.labels)
        adjusted = (hp, mp, *(int(value) for value in stats))
        base = (self.player.max_hp, self.player.max_mp, *self.base_stats.values())

        for user, url in (
            (self.player.user, reverse("home")),
            (self.player.user, reverse("accounts:profile")),
            (viewer, reverse("player_detail", args=[self.player.pk])),
        ):
            with self.subTest(url=url):
                self.client.force_login(user)
                response = self.client.get(url)
                self.assert_page_status(response, self.player, effects)
                self.assertContains(response, 'data-battle-stat-mode="adjusted"', count=1)
                self.assertContains(response, 'class="battle-stat-value"', count=8)
                self.assertContains(response, f'src="{static("js/battle-stat-values.js")}"', count=1)
                self.assertNotContains(response, "<small>基礎", html=False)
                self.assertContains(response, "<strong>21 / 101</strong>", html=True)
                self.assertContains(response, "<strong>13 / 67</strong>", html=True)
                for label, value, base_value in zip(labels, adjusted, base, strict=True):
                    self.assert_stat_button(response, label, value, base_value)

    def test_tie_adds_maximum_once_and_preserves_both_attribute_rules(self):
        self.client.force_login(self.player.user)
        self.player.water = self.player.fire
        self.player.save(update_fields=["water"])
        home = self.client.get(reverse("home"))
        public = self.client.get(reverse("player_detail", args=[self.player.pk]))
        self.assertEqual(home.context["main_attribute_key"], "neutral")
        self.assertIsNone(public.context["main_attribute_value"])
        for response in (home, public):
            self.assert_page_status(response, self.player)
            self.assertEqual(response.context["battle_status"]["max_attribute"], 19)

        Character.objects.filter(pk=self.player.pk).update(fire=20, grass=19, rock=19, light=19, dark=19)
        self.assertEqual(self.client.get(reverse("home")).context["main_attribute_key"], "fire")
        self.assertIsNone(self.client.get(reverse("player_detail", args=[self.player.pk])).context["main_attribute_value"])

    def test_high_level_high_reincarnation_and_actual_reincarnation(self):
        self.client.force_login(self.player.user)
        self.player.reincarnation_count = 500
        self.player.max_hp, self.player.max_mp = 500_101, 200_067
        self.player.strength, self.player.agility = 104_023, 260_109
        self.player.fire = 100_019
        self.player.save()
        effects = ("agility_up", "agility_up", "max_hp_up", "max_mp_up", "luck_up")
        self.equip(*effects)
        self.assert_page_status(self.client.get(reverse("home")), self.player, effects)

        bonus = dict.fromkeys(("max_hp", "max_mp", *self.base_stats, *self.attribute_fields), 0)
        bonus.update(max_hp=3, max_mp=7, strength=53_822, fire=18)
        session = self.client.session
        session["reincarnation_bonus_points"] = bonus
        session["reincarnation_preview_version"] = ["growth-v2", self.player.pk, 500, 0]
        session.save()
        self.assertRedirects(self.client.post(reverse("again")), reverse("home"), fetch_redirect_response=False)
        self.player.refresh_from_db()
        self.assertEqual((self.player.level, self.player.reincarnation_count, self.player.job), (1, 501, "wanderer"))
        self.assertEqual((self.player.max_hp, self.player.max_mp, self.player.strength), (45, 24, 53_827))
        for url in (reverse("home"), reverse("accounts:profile")):
            self.assert_page_status(self.client.get(url), self.player, effects)

    def test_home_arena_pairs_use_each_players_battle_cap_without_saving(self):
        self.client.force_login(self.player.user)
        self.equip("max_hp_up", "max_mp_up")
        self.player.arena_state.current_hp = 900
        self.player.arena_state.save(update_fields=["current_hp"])
        for floor in (2, 3):
            master = Character.objects.create(
                user=User.objects.create_user(user_id=f"power-master-{floor}", email=f"master-{floor}@example.invalid"),
                name=f"戦闘力マスター{floor}", job="priest", max_hp=101, max_mp=67,
            )
            ArenaState.objects.create(character=master, floor_id=floor, current_hp=102, current_mp=70)
            ArenaFloor.objects.filter(pk=floor).update(master=master)
            self.equip("max_hp_up", character=master)

        with CaptureQueriesContext(connection) as queries:
            response = self.client.get(reverse("home"))
        equipment_queries = [q for q in queries if 'FROM "inventory_ownedequipment"' in q["sql"]]
        # 実績判定の最高強化値集計と戦闘用装備取得を分ける。
        achievement_queries = [
            q for q in equipment_queries
            if "MAX(" in q["sql"].upper()
            and '"enhancement_level"' in q["sql"]
        ]
        battle_equipment_queries = [
            q for q in equipment_queries
            if q not in achievement_queries
        ]

        self.assertEqual(len(achievement_queries), 1)
        self.assertEqual(len(battle_equipment_queries), 2)
        self.assertContains(response, "あなたの闘技場HP：102 / 102")
        self.assertContains(response, "・MP：57 / 68")
        self.assertContains(response, 'data-max="108"', count=2)
        self.assertContains(response, 'data-max="71"', count=2)
        self.player.refresh_from_db()
        self.assertEqual((self.player.current_hp, self.player.current_mp), (21, 13))
        self.assertEqual((self.player.arena_state.current_hp, self.player.arena_state.current_mp), (900, 57))

    def test_character_not_created_and_public_target_not_found(self):
        self.client.force_login(User.objects.create_user(user_id="power-empty", email="empty@example.invalid"))
        self.assertRedirects(self.client.get(reverse("home")), reverse("accounts:character_create"),
                             fetch_redirect_response=False)
        profile = self.client.get(reverse("accounts:profile"))
        self.assertContains(profile, "キャラクターが作成されていません。")
        self.assertNotContains(profile, "総合戦闘力")
        self.assertEqual(self.client.get(reverse("player_detail", args=[self.player.pk + 10000])).status_code, 404)
