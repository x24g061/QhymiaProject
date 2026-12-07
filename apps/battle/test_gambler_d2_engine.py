from django.test import TestCase
from django.urls import reverse

from apps.accounts.models import Character, User
from apps.battle.arena_engine import ArenaBattleEngine
from apps.battle.engine.character_stats import (
    get_character_base_combat_stat,
)
from apps.battle.engine.gambler_balance import get_gambler_ratios
from apps.battle.models import ArenaState, Enemy
from apps.battle.services import BattleEngine
from apps.inventory.models import Equipment, OwnedEquipment
from apps.raid.engine import RaidBattleEngine
from apps.raid.services import summon_raid_boss


class GamblerD2EngineTests(TestCase):

    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user(
            user_id="d2-gambler",
            email="d2-gambler@example.invalid",
        )

        cls.player = Character.objects.create(
            user=cls.user,
            name="D2検証",
            race="human",
            job="gambler",
            luck=800,
        )

        cls.rival = Character.objects.create(
            user=User.objects.create_user(
                user_id="d2-rival",
                email="d2-rival@example.invalid",
            ),
            name="D2対戦相手",
            race="human",
            job="warrior",
            luck=5000,
        )

    def expected_ratios(self, character):
        luck = get_character_base_combat_stat(
            character, "luck"
        )
        return get_gambler_ratios(luck)

    def make_battle(self, character=None, is_boss=False):
        return BattleEngine(
            character or self.player,
            Enemy(
                name="D2検証用の敵",
                is_boss=is_boss,
            ),
        )

    def make_arena(self, reverse=False):
        a, b = self.player, self.rival

        if reverse:
            a, b = b, a

        return ArenaBattleEngine(
            a,
            b,
            ArenaState(current_hp=5, current_mp=5),
            ArenaState(current_hp=5, current_mp=5),
        )

    def make_raid(self):
        return RaidBattleEngine(
            self.player,
            summon_raid_boss(user=self.user),
            ["war_god", "abyss_eye", "limit_break"],
        )

    def assert_actor_ratios(self, actor, character):
        expected = self.expected_ratios(character)

        self.assertIsNotNone(actor.gambler_ratios)
        self.assertEqual(actor.gambler_ratios, expected)
        self.assertEqual(
            actor.get_active_gambler_ratios(),
            expected,
        )

        luck = actor.get_player_stat("luck")

        self.assertAlmostEqual(
            actor.get_effective_initiative_stat(),
            luck * expected.initiative,
        )

        for stat in ("vitality", "intelligence"):
            self.assertAlmostEqual(
                actor.get_effective_defense_stat(stat),
                luck * expected.defense,
            )

    def test_exploration_initialization(self):
        engine = self.make_battle()
        self.assert_actor_ratios(engine, self.player)

    def test_boss_initialization(self):
        engine = self.make_battle(is_boss=True)
        self.assert_actor_ratios(engine, self.player)

    def test_arena_challenger(self):
        engine = self.make_arena()

        self.assert_actor_ratios(
            engine.challenger_actor, self.player
        )

        self.assertAlmostEqual(
            engine.get_effective_initiative_stat(
                self.player,
                engine.challenger_combatant,
            ),
            engine.challenger_actor
            .get_effective_initiative_stat(),
        )

    def test_arena_defender(self):
        engine = self.make_arena(reverse=True)

        self.assert_actor_ratios(
            engine.defender_actor, self.player
        )

        self.assertAlmostEqual(
            engine.get_effective_initiative_stat(
                self.player,
                engine.defender_combatant,
            ),
            engine.defender_actor
            .get_effective_initiative_stat(),
        )

    def test_gambler_vs_gambler_independent_ratios(self):
        self.rival.job = "gambler"
        self.rival.save(update_fields=["job"])

        engine = self.make_arena()

        self.assert_actor_ratios(
            engine.challenger_actor, self.player
        )

        self.assert_actor_ratios(
            engine.defender_actor, self.rival
        )

        self.assertNotEqual(
            engine.challenger_actor.gambler_ratios,
            engine.defender_actor.gambler_ratios,
        )

    def test_raid_initialization(self):
        engine = self.make_raid()
        self.assert_actor_ratios(engine, self.player)

    def test_raid_luck_is_not_boosted_by_default(self):
        engine = self.make_raid()

        base_luck = get_character_base_combat_stat(
            self.player, "luck"
        )

        self.assertAlmostEqual(
            engine.get_player_base_stat("luck"),
            base_luck,
        )

        self.assertEqual(
            engine.gambler_ratios,
            get_gambler_ratios(base_luck),
        )

    def test_raid_boost_does_not_select_ratios(self):
        from unittest.mock import patch
        from apps.raid.balance import RAID_BASE_STAT_PERCENT

        base_luck = get_character_base_combat_stat(
            self.player, "luck"
        )

        with patch.dict(
            RAID_BASE_STAT_PERCENT,
            {"luck": 1000},
        ):
            engine = self.make_raid()

            raid_luck = engine.get_player_base_stat("luck")

            self.assertGreater(raid_luck, base_luck)

            self.assertEqual(
                engine.gambler_ratios,
                get_gambler_ratios(base_luck),
            )

            self.assertNotEqual(
                engine.gambler_ratios,
                get_gambler_ratios(raid_luck),
            )

            self.assert_actor_ratios(
                engine, self.player
            )

        self.assertEqual(
            RAID_BASE_STAT_PERCENT["luck"],
            100,
        )

    def test_equipment_changes_ratios(self):
        before = self.make_battle().gambler_ratios

        equipment = Equipment.objects.get(
            item__name="欠けた鉄剣"
        )

        owned = OwnedEquipment.objects.create(
            character=self.player,
            equipment=equipment,
            enhancement_level=13,
            battle_power=20050,
            special_effect="luck_up",
        )

        self.client.force_login(self.user)

        response = self.client.post(
            reverse(
                "inventory:equip_equipment",
                args=[owned.pk],
            )
        )

        self.assertEqual(response.status_code, 302)

        self.player.refresh_from_db()

        engine = self.make_battle()

        self.assert_actor_ratios(engine, self.player)

        self.assertNotEqual(
            engine.gambler_ratios,
            before,
        )

    def test_ratios_stay_fixed_until_next_battle(self):
        engine = self.make_battle()
        before = engine.gambler_ratios

        self.player.luck = 5000
        self.player.save(update_fields=["luck"])

        self.assertEqual(
            engine.get_active_gambler_ratios(),
            before,
        )

        next_engine = self.make_battle()

        self.assert_actor_ratios(
            next_engine, self.player
        )

        self.assertNotEqual(
            next_engine.gambler_ratios,
            before,
        )

    def test_existing_seven_jobs_have_no_d2(self):
        jobs = (
            "grappler",
            "warrior",
            "hunter",
            "wizard",
            "priest",
            "wanderer",
            "assassin",
        )

        for job in jobs:
            with self.subTest(job=job):
                self.player.job = job
                self.player.save(update_fields=["job"])

                engine = self.make_battle()

                self.assertIsNone(
                    engine.gambler_ratios
                )

                self.assertEqual(
                    engine.get_effective_initiative_stat(),
                    engine.get_player_stat("agility"),
                )

                for stat in ("vitality", "intelligence"):
                    self.assertEqual(
                        engine.get_effective_defense_stat(stat),
                        engine.get_player_stat(stat),
                    )
