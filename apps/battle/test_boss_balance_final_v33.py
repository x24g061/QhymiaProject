"""依頼CSV、正式マイグレーション、探索の戦闘入口を照合する。"""
import csv
from importlib import import_module
from pathlib import Path
from unittest.mock import patch

from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.db.migrations.recorder import MigrationRecorder
from django.test import TestCase
from django.urls import reverse

from apps.accounts.models import Character, User
from apps.battle.models import Enemy, FloorDropItem, FloorProgress, Skill, SkillPreset
from apps.battle.progression import BOSS_GUARANTEE_COUNT
from apps.battle.services import BattleEngine


V1 = "0017_boss_balance_v1"
SKILL_DESCRIPTIONS = "0018_update_skill_descriptions"
V33 = "0019_boss_balance_final_v33"
COMPLETE_SKILL_DESCRIPTIONS = "0020_complete_skill_descriptions"
STAGE2_SKILL_DESCRIPTIONS = "0021_stage2_skill_descriptions"
MONSTER_BOOK = "0022_monsterbookentry"
COMPLETE_PLAYER_DESCRIPTIONS = {
    "frost_armor": "一定期間、受ける魔法ダメージを軽減する。水属性が有利な魔法に対しては、さらに軽減効果が高まる。",
    "purification": "自身に付与された弱体効果をランダムに一つ解除し、次に受ける弱体効果を無効化する。",
    "resurrection": "自身に復活効果を付与し、戦闘不能時に一定量のHPで復活する。一度の戦闘で発動を試みられるのは一回のみ。",
    "surprise_attack": "一定確率で強力な物理攻撃を行う。失敗すると自身がダメージを受け、戦闘不能になると攻撃を終了する。",
}
STAGE2_PLAYER_DESCRIPTIONS = {
    "solid_stance": "一定期間、自身が受ける物理ダメージを軽減する。",
    "one_hit_kill": "強力な物理攻撃を行うが、次の行動を反動で休む。他の行動不能効果と反動は同時に消化される。",
    "stealth": "戦闘終了まで自身の回避率を上昇させる。効果中はシャドウステップが確実に発動する。",
    "poison_dagger": "物理攻撃を行い、命中した敵のDEXを一定期間低下させる。さらに一定確率で毒を付与する。",
    "principle_of_freedom": (
        "戦術に登録することで、自身の行動終了ごとにSTR・INT・DEX・AGI・VIT・LUKが上昇する。"
        "効果には上限があり、重複しない。"
    ),
}
CSV_PATH = Path(__file__).resolve().parents[2] / "docs/変更詳細/boss_balance_final/boss_final_v33.csv"
STAT_COLUMNS = {
    "HP": "max_hp", "MP": "max_mp", "STR": "strength", "INT": "intelligence",
    "DEX": "dexterity", "AGI": "agility", "VIT": "vitality", "LUK": "luck",
    "ST": "max_stamina",
}


def read_official_catalog():
    with CSV_PATH.open(encoding="utf-8", newline="") as source:
        return {
            int(row["階層"]): {
                "name": row["ボス"], "attribute": row["属性"],
                **{field: int(row[column]) for column, field in STAT_COLUMNS.items()},
                "skill_codes": [row[f"スキル{slot}"] for slot in range(1, 6) if row[f"スキル{slot}"]],
            }
            for row in csv.DictReader(source)
        }


class BossFinalMigrationTests(TestCase):
    def test_fresh_database_has_all_twelve_official_bosses(self):
        official = read_official_catalog()
        self.assertEqual(list(official), list(range(1, 13)))
        self.assertEqual(Enemy.objects.filter(is_boss=True).count(), 12)
        self.assertEqual(Enemy.objects.filter(is_boss=False).count(), 36)
        original = import_module(f"apps.battle.migrations.{SKILL_DESCRIPTIONS}").SKILL_DESCRIPTIONS
        descriptions = original | COMPLETE_PLAYER_DESCRIPTIONS | STAGE2_PLAYER_DESCRIPTIONS
        self.assertEqual(len(descriptions), 35)

        gambler_skills = import_module(
            "apps.battle.migrations.0024_add_gambler_skills"
        ).SKILLS

        gambler_descriptions = {
            row[0]: row[5]
            for row in gambler_skills
        }

        self.assertEqual(len(gambler_descriptions), 5)

        self.assertEqual(
            dict(Skill.objects.values_list("code", "description")),
            descriptions | gambler_descriptions,
        )
        for floor, values in official.items():
            with self.subTest(floor=floor):
                actual = Enemy.objects.filter(is_boss=True, floor=floor).values(*values).get()
                self.assertEqual(actual, values)

    def test_existing_database_upgrade_reverse_and_reapply(self):
        previous = import_module(f"apps.battle.migrations.{V1}").BOSSES
        official = read_official_catalog()
        recorder = MigrationRecorder(connection)
        latest = set(recorder.applied_migrations()) - {
            ("battle", COMPLETE_SKILL_DESCRIPTIONS),
            ("battle", STAGE2_SKILL_DESCRIPTIONS),
            ("battle", MONSTER_BOOK),
            ("battle", "0023_alter_skill_job"),
            ("battle", "0024_add_gambler_skills"),
        }
        boss_migration = ("battle", V33)
        self.assertIn(boss_migration, latest)
        self.assertIn(("battle", SKILL_DESCRIPTIONS), latest)
        before_boss_migration = latest - {boss_migration}
        MigrationExecutor(connection).migrate([("battle", SKILL_DESCRIPTIONS)])
        self.assertEqual(set(recorder.applied_migrations()), before_boss_migration)
        for floor, row in previous.items():
            self.assertEqual(Enemy.objects.filter(is_boss=True, floor=floor).values(*row).get(), row)

        # 旧正式値からの個別編集、指定外の項目、対象外ボスを含む既存DBを再現する。
        Enemy.objects.filter(is_boss=True, floor=7).update(
            max_hp=12345, attribute="light", skill_codes=["fire"], level=77, exp_min=33, exp_max=44,
        )
        Enemy.objects.create(floor=13, name="対象外のボス", is_boss=True, max_hp=999)
        user = User.objects.create_user(user_id="boss-migration", email="boss-migration@example.invalid")
        character = Character.objects.create(user=user, name="移行確認")
        skill = Skill.objects.get(code="stella")
        character.permanent_skills.add(skill)
        SkillPreset.objects.create(character=character, skill=skill, slot=1, use_count=13)
        FloorProgress.objects.create(character=character, floor=7, exploration_count=123, boss_defeated=True)

        models = (Skill, SkillPreset, Character.permanent_skills.through, Character, FloorProgress, FloorDropItem)
        related = {model: list(model.objects.order_by("pk").values()) for model in models}
        self.assertEqual(len(related[Skill]), 35)
        before = list(Enemy.objects.order_by("pk").values())
        expected_final = [row | official.get(row["floor"], {}) if row["is_boss"] else row for row in before]
        expected_previous = [row | previous.get(row["floor"], {}) if row["is_boss"] else row for row in before]

        for target, expected in [(V33, expected_final), (SKILL_DESCRIPTIONS, expected_previous), (V33, expected_final)]:
            with self.subTest(target=target):
                MigrationExecutor(connection).migrate([("battle", target)])
                self.assertEqual(
                    set(recorder.applied_migrations()), latest if target == V33 else before_boss_migration,
                )
                # 全フィールド比較でID、通常敵、EXP、0017の復元情報も確認する。
                self.assertEqual(list(Enemy.objects.order_by("pk").values()), expected)
                for model, rows in related.items():
                    self.assertEqual(list(model.objects.order_by("pk").values()), rows, model.__name__)

        updated = import_module(f"apps.battle.migrations.{COMPLETE_SKILL_DESCRIPTIONS}").DESCRIPTIONS
        for code, (previous_description, _) in updated.items():
            self.assertEqual(Skill.objects.get(code=code).description, previous_description)
        MigrationExecutor(connection).migrate([("battle", COMPLETE_SKILL_DESCRIPTIONS)])
        self.assertEqual(set(recorder.applied_migrations()), latest | {("battle", COMPLETE_SKILL_DESCRIPTIONS)})
        self.assertEqual(list(Enemy.objects.order_by("pk").values()), expected_final)
        expected_skills = [
            row | {"description": COMPLETE_PLAYER_DESCRIPTIONS.get(row["code"], row["description"])}
            for row in related[Skill]
        ]
        self.assertEqual(list(Skill.objects.order_by("pk").values()), expected_skills)
        self.assertEqual(list(SkillPreset.objects.order_by("pk").values()), related[SkillPreset])

    def test_descriptions_apply_reverse_and_reapply_preserving_saved_skills(self):
        base = ("battle", V33)
        complete = ("battle", COMPLETE_SKILL_DESCRIPTIONS)
        stage2 = ("battle", STAGE2_SKILL_DESCRIPTIONS)
        MigrationExecutor(connection).migrate([base])
        recorder = MigrationRecorder(connection)
        applied = set(recorder.applied_migrations())
        self.assertIn(base, applied)
        self.assertTrue(applied.isdisjoint({complete, stage2}))
        original = import_module(f"apps.battle.migrations.{SKILL_DESCRIPTIONS}").SKILL_DESCRIPTIONS
        self.assertEqual(dict(Skill.objects.values_list("code", "description")), original)

        for stage, descriptions in enumerate((COMPLETE_PLAYER_DESCRIPTIONS, STAGE2_PLAYER_DESCRIPTIONS), 1):
            user_id = f"skill-migration-{stage}"
            user = User.objects.create_user(user_id=user_id, email=f"{user_id}@example.invalid")
            character = Character.objects.create(user=user, name=f"戦術の移行確認{stage}", job="wanderer")
            for slot, skill in enumerate(Skill.objects.filter(code__in=descriptions).order_by("code"), 1):
                character.permanent_skills.add(skill)
                SkillPreset.objects.create(character=character, skill=skill, slot=slot, use_count=slot + 2)
            self.assertEqual(set(character.permanent_skills.values_list("code", flat=True)), set(descriptions))

        models = (Skill, SkillPreset, Character.permanent_skills.through, Character, Enemy, FloorDropItem)
        before = {model: list(model.objects.order_by("pk").values()) for model in models}
        self.assertEqual(len(before[Skill]), 35)
        self.assertEqual(len(before[SkillPreset]), 9)
        expected_steps = {
            base: (applied, original),
            complete: (applied | {complete}, original | COMPLETE_PLAYER_DESCRIPTIONS),
            stage2: (applied | {complete, stage2}, original | COMPLETE_PLAYER_DESCRIPTIONS | STAGE2_PLAYER_DESCRIPTIONS),
        }
        for target in (complete, stage2, complete, base, complete, stage2):
            with self.subTest(target=target):
                MigrationExecutor(connection).migrate([target])
                expected_history, descriptions = expected_steps[target]
                self.assertEqual(set(recorder.applied_migrations()), expected_history)
                for model, rows in before.items():
                    expected = rows
                    if model is Skill:
                        expected = [row | {"description": descriptions[row["code"]]} for row in rows]
                    self.assertEqual(list(model.objects.order_by("pk").values()), expected, model.__name__)

    def assert_upgrade_rejected(self, message):
        before = list(Enemy.objects.order_by("pk").values())
        with self.assertRaisesMessage(RuntimeError, message):
            MigrationExecutor(connection).migrate([("battle", V33)])
        self.assertEqual(list(Enemy.objects.order_by("pk").values()), before)
        self.assertNotIn(("battle", V33), MigrationRecorder(connection).applied_migrations())

    def test_upgrade_rejects_missing_boss_before_any_update(self):
        state = MigrationExecutor(connection).migrate(
            [("battle", SKILL_DESCRIPTIONS)]
        )
        historical_enemy = state.apps.get_model("battle", "Enemy")
        historical_enemy.objects.filter(is_boss=True, floor=12).delete()
        self.assert_upgrade_rejected("12階のボスが登録されていません")

    def test_upgrade_rejects_duplicate_floor_even_with_different_name(self):
        MigrationExecutor(connection).migrate([("battle", SKILL_DESCRIPTIONS)])
        Enemy.objects.create(floor=12, name="別名のボス", is_boss=True)
        self.assert_upgrade_rejected("12階のボスが複数登録されています")

    def test_upgrade_rejects_unexpected_boss_identity(self):
        MigrationExecutor(connection).migrate([("battle", SKILL_DESCRIPTIONS)])
        Enemy.objects.filter(is_boss=True, floor=12).update(name="別名のボス")
        self.assert_upgrade_rejected("12階のボス名が正式カタログと一致しません")

    def test_upgrade_rejects_missing_skill_before_any_update(self):
        MigrationExecutor(connection).migrate([("battle", SKILL_DESCRIPTIONS)])
        Skill.objects.filter(code="poison_arrow").delete()
        self.assert_upgrade_rejected("正式ボスのスキルが未登録です: poison_arrow")


class BossFinalExplorationTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user(user_id="boss-final", email="boss-final@example.invalid")
        cls.character = Character.objects.create(user=cls.user, name="正式ボス探索確認")
        cls.official = read_official_catalog()

    def assert_initial_state(self, engine, floor):
        expected = self.official[floor]
        combatant = engine.enemy_combatant
        self.assertEqual((combatant.enemy.floor, combatant.name), (floor, expected["name"]))
        self.assertTrue(combatant.enemy.is_boss)
        for attr in ("hp", "mp", "stamina"):
            field = f"max_{attr}"
            self.assertEqual(getattr(combatant, field), expected[field])
            self.assertEqual(getattr(combatant, attr), expected[field])
        self.assertEqual(combatant.enemy.attribute, expected["attribute"])
        actor = combatant.skill_actor
        for field in ("strength", "intelligence", "dexterity", "agility", "vitality", "luck"):
            self.assertEqual(actor.get_player_base_stat(field), expected[field])
            self.assertEqual(engine.get_enemy_stat(field), expected[field])
        codes = expected["skill_codes"]
        master = Skill.objects.in_bulk(codes, field_name="code") if codes else {}
        self.assertEqual(
            [(preset.slot, preset.skill, preset.use_count) for preset in actor.presets],
            [(slot, master[code], 99) for slot, code in enumerate(codes, 1)],
        )
        self.assertEqual(actor.remaining_uses, {
            slot: 99 for slot, code in enumerate(codes, 1) if not master[code].is_passive
        })

    def test_all_twelve_bosses_initialize_with_official_stats_and_slots(self):
        for floor in self.official:
            with self.subTest(floor=floor):
                boss = Enemy.objects.get(is_boss=True, floor=floor)
                self.assert_initial_state(BattleEngine(self.character, boss, floor=floor), floor)

    def test_passive_in_final_slot_activates_without_spending_uses(self):
        boss = Enemy.objects.get(is_boss=True, floor=12)
        engine = BattleEngine(self.character, boss, floor=12)
        actor = engine.enemy_combatant.skill_actor
        actor.preset_index = 4
        self.assertEqual(actor.presets[4].skill.code, "principle_of_freedom")
        self.assertTrue(actor.presets[4].skill.is_passive)
        engine.enemy_turn()
        self.assertNotIn(5, actor.remaining_uses)
        self.assertAlmostEqual(actor.freedom_bonus, 0.02)

    def assert_exploration_runs(self, floor):
        FloorProgress.objects.bulk_create([
            FloorProgress(character=self.character, floor=prior, boss_defeated=True)
            for prior in range(1, floor)
        ])
        progress = FloorProgress.objects.create(
            character=self.character, floor=floor, exploration_count=BOSS_GUARANTEE_COUNT - 1,
        )
        self.client.force_login(self.user)
        run_battle = BattleEngine.run

        def inspect_and_run(engine):
            self.assertEqual(len(engine.enemy_combatants), 1)
            self.assert_initial_state(engine, floor)
            return run_battle(engine)

        with patch.object(BattleEngine, "run", autospec=True, side_effect=inspect_and_run) as run:
            response = self.client.post(reverse("battle:battle"), {"floor": floor})
        run.assert_called_once()
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context["boss_encounter"])
        self.assertEqual(response.context["enemy"], Enemy.objects.get(is_boss=True, floor=floor))
        result = response.context["battle_result"]
        self.assertIn(result["winner"], ("player", "enemy"))
        self.assertTrue(any(turn["side"] == "enemy" for turn in result["timeline"]))
        progress.refresh_from_db()
        self.assertEqual(progress.exploration_count, 0)

    def test_exploration_runs_a_boss_with_normal_attacks_only(self):
        self.assert_exploration_runs(floor=2)

    def test_exploration_runs_a_boss_with_ordered_skills(self):
        self.assert_exploration_runs(floor=7)
