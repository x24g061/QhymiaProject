from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Event
from unittest.mock import patch
from uuid import uuid4

from django.db import IntegrityError, connection, connections, transaction
from django.db.migrations.executor import MigrationExecutor
from django.test import Client, TestCase, TransactionTestCase
from django.urls import reverse
from django.utils import timezone

from apps.accounts.growth import apply_character_exp
from apps.accounts.models import AdminModeAuthorizedUser, Character, User
from apps.achievements.models import Achievement, CharacterAchievement, CharacterTitle
from apps.achievements.services import unlock_and_notify
from apps.battle.models import ArenaBattleHistory, ArenaFloor, ArenaState, Enemy


def arena_opponent(character):
    user = User.objects.create_user(user_id="overflow-defender", email="defender@example.invalid")
    defender = Character.objects.create(user=user, name="防衛者")
    floor, _ = ArenaFloor.objects.update_or_create(floor=1, defaults={"master": defender})
    ArenaState.objects.create(character=defender, floor=floor)
    ArenaState.objects.create(character=character, floor=floor)


def exploration_win(exp):
    return {"winner": "player", "exp_gained": exp, "logs": []}


ARENA_LOSS = {
    "winner": "defender",
    "logs": [],
    "challenger_hp": 0,
    "challenger_mp": 1,
    "defender_hp": 8,
    "defender_mp": 1,
}


class ReincarnationExpTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user(user_id="overflow-player")
        cls.character = Character.objects.create(
            user=cls.user, name="超過EXP", gold=100, current_hp=7, current_mp=2,
        )

    def setUp(self):
        self.client.force_login(self.user)
        self.again_url = reverse("again")
        self.claim_url = reverse("claim_reincarnation_exp")

    def prepare_pending(self, *, level=1, exp=0, pending=2000, gold=100):
        self.character.level = level
        self.character.exp = exp
        self.character.pending_reincarnation_exp = pending
        self.character.reincarnation_exp_generation = uuid4()
        self.character.reincarnation_count = 1
        self.character.gold = gold
        self.character.save()
        return {"generation": str(self.character.reincarnation_exp_generation)}

    def test_level_99_rollover_and_overflow_boundaries(self):
        for initial_level, initial_exp in [(99, 99), (100, 0)]:
            for overflow in [0, 1999, 2000, 2001]:
                with self.subTest(level=initial_level, overflow=overflow):
                    self.character.level, self.character.exp = initial_level, initial_exp
                    result = apply_character_exp(self.character, overflow + (initial_level == 99))
                    self.character.refresh_from_db()
                    self.assertEqual((self.character.level, self.character.exp), (100, min(overflow, 2000)))
                    self.assertEqual(result["level_up_count"], 100 - initial_level)
                    self.assertEqual(result["remaining_exp"], self.character.exp)

    def test_exploration_and_arena_apply_beginner_multiplier_before_cap(self):
        self.character.level, self.character.exp = 100, 1990
        self.character.save()
        with (
            patch("apps.battle.views.should_encounter_boss", return_value=False),
            patch("apps.battle.views.BattleEngine.run", return_value=exploration_win(7)),
            patch("apps.battle.views.grant_exploration_drop", return_value=None),
        ):
            response = self.client.post(reverse("battle:battle"), {"floor": 1})
        self.assertEqual(response.context["exp_gained"], 14)
        self.character.refresh_from_db()
        self.assertEqual((self.character.level, self.character.exp), (100, 2000))

        self.character.exp = 1990
        self.character.exploration_cooldown_until = None
        self.character.save(update_fields=["exp", "exploration_cooldown_until"])
        arena_opponent(self.character)
        with patch("apps.battle.arena_services.ArenaBattleEngine.run", return_value=ARENA_LOSS):
            response = self.client.post(reverse("battle:arena_battle"))
        self.assertEqual(response.status_code, 302)
        self.assertEqual(ArenaBattleHistory.objects.get(challenger=self.character).gained_exp, 16)
        self.character.refresh_from_db()
        self.assertEqual((self.character.level, self.character.exp), (100, 2000))

    def test_reincarnation_saves_only_this_cycles_exp_for_free(self):
        old_form = self.prepare_pending(pending=300, gold=99)
        apply_character_exp(self.character, 11900)
        self.character.job = "wizard"
        self.character.save(update_fields=["job"])
        self.client.get(self.again_url)
        self.assertRedirects(self.client.post(self.again_url), reverse("home"))
        self.character.refresh_from_db()
        self.assertEqual((self.character.level, self.character.exp, self.character.gold), (1, 0, 99))
        self.assertEqual(self.character.pending_reincarnation_exp, 2000)
        self.assertNotEqual(str(self.character.reincarnation_exp_generation), old_form["generation"])
        self.assertEqual((self.character.reincarnation_count, self.character.job), (2, "wanderer"))
        self.assertEqual(self.character.permanent_skills.get().job, "wizard")
        state = ArenaState.objects.get(character=self.character)
        self.assertEqual((state.current_hp, state.current_mp), (self.character.max_hp, self.character.max_mp))

    def test_new_reincarnation_without_overflow_has_nothing_to_claim(self):
        self.character.level = 100
        self.character.save(update_fields=["level"])
        self.client.get(self.again_url)
        self.client.post(self.again_url)
        self.character.refresh_from_db()
        self.assertEqual((self.character.level, self.character.exp, self.character.gold), (1, 0, 100))
        self.assertEqual(self.character.pending_reincarnation_exp, 0)
        self.assertIsNone(self.character.reincarnation_exp_generation)

    def test_claim_level_1_grows_twenty_levels_without_multiplier_or_healing(self):
        form = self.prepare_pending()
        arena = ArenaState.objects.create(
            character=self.character, floor_id=1, current_hp=3, current_mp=1,
        )

        def growth_draw(population, weights, k):
            if population[0] == "hp":
                self.assertEqual(k, 5)
                return ["hp", "mp", "strength", "strength", "strength"]
            self.assertEqual(k, 3)
            return ["fire"] * k

        with patch("apps.accounts.growth.random.choices", side_effect=growth_draw) as draws:
            response = self.client.post(self.claim_url, form)
        self.assertRedirects(response, self.again_url)
        self.character.refresh_from_db()
        arena.refresh_from_db()
        self.assertEqual(draws.call_count, 40)
        self.assertEqual((self.character.level, self.character.exp, self.character.gold), (21, 0, 0))
        self.assertEqual(self.character.pending_reincarnation_exp, 0)
        self.assertIsNone(self.character.reincarnation_exp_generation)
        self.assertEqual((self.character.max_hp, self.character.max_mp, self.character.strength), (190, 70, 65))
        self.assertEqual(self.character.fire, 60)
        self.assertEqual((self.character.current_hp, self.character.current_mp), (7, 2))
        self.assertEqual((arena.current_hp, arena.current_mp, arena.floor_id), (3, 1, 1))

    def test_claim_at_level_10_checks_pre_claim_level_and_q_boundaries(self):
        for gold in [99, 100, 101]:
            with self.subTest(gold=gold):
                form = self.prepare_pending(level=10, exp=90, pending=125, gold=gold)
                response = self.client.post(self.claim_url, form, follow=True)
                self.character.refresh_from_db()
                if gold < 100:
                    self.assertContains(response, "所持Qが不足しています。")
                    self.assertEqual((self.character.level, self.character.exp, self.character.gold), (10, 90, 99))
                    self.assertEqual(self.character.pending_reincarnation_exp, 125)
                else:
                    self.assertContains(response, "125 EXPを受け取りました。")
                    self.assertEqual((self.character.level, self.character.exp, self.character.gold), (12, 15, gold - 100))
                    self.assertEqual(self.character.pending_reincarnation_exp, 0)

    def test_normal_growth_expires_on_first_crossing_even_with_multiple_levels(self):
        for level, exp, gain, expected_level in [(9, 50, 50, 10), (10, 99, 1, 11), (8, 0, 450, 12)]:
            with self.subTest(level=level):
                form = self.prepare_pending(level=level, exp=exp)
                apply_character_exp(self.character, gain)
                self.character.refresh_from_db()
                self.assertEqual(self.character.level, expected_level)
                self.assertEqual(self.character.pending_reincarnation_exp, 2000 if expected_level == 10 else 0)
                if expected_level > 10:
                    self.assertIsNone(self.character.reincarnation_exp_generation)
                    response = self.client.post(self.claim_url, form, follow=True)
                    self.assertContains(response, "Lv.10まで受け取れます")
                    self.assertEqual(Character.objects.get(pk=self.character.pk).gold, 100)

    def test_old_generation_is_rejected_even_if_reincarnation_count_is_reused(self):
        old_form = self.prepare_pending()
        apply_character_exp(self.character, 10000)
        self.character.reincarnation_count = 0
        self.character.save(update_fields=["reincarnation_count"])
        self.client.get(self.again_url)
        self.client.post(self.again_url)
        self.character.refresh_from_db()
        self.assertEqual(self.character.reincarnation_count, 1)
        response = self.client.post(self.claim_url, old_form, follow=True)
        self.assertContains(response, "受け取り画面が古くなりました")
        self.character.refresh_from_db()
        self.assertEqual((self.character.gold, self.character.pending_reincarnation_exp), (100, 100))
        self.assertEqual(self.character.exp, 0)

    def test_post_requires_login_csrf_and_the_characters_own_generation(self):
        form = self.prepare_pending(pending=1)
        self.assertEqual(self.client.get(self.claim_url).status_code, 405)
        self.assertEqual(Client().post(self.claim_url, form).status_code, 302)

        csrf_client = Client(enforce_csrf_checks=True)
        csrf_client.force_login(self.user)
        self.assertEqual(csrf_client.post(self.claim_url, form).status_code, 403)
        self.assertEqual(csrf_client.get(self.again_url).status_code, 200)
        csrf_token = csrf_client.cookies["csrftoken"].value

        other = User.objects.create_user(user_id="other-claimant", email="other@example.invalid")
        other_character = Character.objects.create(
            user=other, name="別の受け取り手", gold=100,
            pending_reincarnation_exp=50, reincarnation_exp_generation=uuid4(),
        )
        self.client.force_login(other)
        self.client.post(self.claim_url, {**form, "character_id": self.character.pk})
        other_character.refresh_from_db()
        self.character.refresh_from_db()
        self.assertEqual((other_character.gold, other_character.pending_reincarnation_exp), (100, 50))
        self.assertEqual((self.character.gold, self.character.pending_reincarnation_exp), (100, 1))

        self.assertRedirects(csrf_client.post(self.claim_url, {**form, "csrfmiddlewaretoken": csrf_token}), self.again_url)
        csrf_client.post(self.claim_url, {**form, "csrfmiddlewaretoken": csrf_token})
        self.character.refresh_from_db()
        self.assertEqual((self.character.gold, self.character.exp, self.character.pending_reincarnation_exp), (0, 1, 0))

    def test_achievement_judgment_rolls_back_with_the_claim(self):
        self.character.reincarnation_count = 1
        form = self.prepare_pending()
        before = Character.objects.filter(pk=self.character.pk).values().get()

        def fail_after_achievement(request, character):
            self.assertTrue(unlock_and_notify(request, character))
            raise RuntimeError("実績判定後のテスト用例外")

        with patch("apps.achievements.services.unlock_and_notify", side_effect=fail_after_achievement):
            with self.assertRaisesMessage(RuntimeError, "テスト用例外"):
                self.client.post(self.claim_url, form)
        self.assertEqual(Character.objects.filter(pk=self.character.pk).values().get(), before)
        self.assertFalse(CharacterAchievement.objects.filter(character=self.character).exists())

    def test_claim_evaluates_achievements_and_preserves_equipped_title(self):
        form = self.prepare_pending()
        title = Achievement.objects.get(code="level_100")
        CharacterAchievement.objects.create(character=self.character, achievement=title)
        CharacterTitle.objects.create(character=self.character, achievement=title)
        with self.captureOnCommitCallbacks(execute=True):
            self.assertRedirects(self.client.post(self.claim_url, form), self.again_url,
                                 fetch_redirect_response=False)
        self.assertEqual(CharacterTitle.objects.get(character=self.character).achievement, title)
        self.assertTrue(CharacterAchievement.objects.filter(
            character=self.character, achievement__condition_type="reincarnation",
        ).exists())
        count = CharacterAchievement.objects.filter(character=self.character).count()
        self.client.post(self.claim_url, form)
        self.assertEqual(CharacterAchievement.objects.filter(character=self.character).count(), count)

    def test_admin_level_edits_expire_pending_without_restoring_it_on_level_down(self):
        for native in [False, True]:
            with self.subTest(native=native):
                self.prepare_pending(level=10)
                if native:
                    admin = User.objects.create_superuser(
                        user_id="overflow-superuser", email="superuser@example.invalid", password="test-password",
                    )
                    self.client.force_login(admin)
                    url = reverse("admin:accounts_character_change", args=[self.character.pk])
                    form = self.client.get(url).context["adminform"].form
                    fields = {key: value for key, value in form.initial.items()
                              if key in form.fields and value is not None}
                else:
                    AdminModeAuthorizedUser.objects.create(user=self.user)
                    session = self.client.session
                    session["admin_mode"] = True
                    session.save()
                    url = reverse("admin_player_edit", args=[self.character.pk])
                    fields = {}
                self.assertEqual(self.client.post(url, {**fields, "level": 11}).status_code, 302)
                self.character.refresh_from_db()
                self.assertEqual((self.character.level, self.character.pending_reincarnation_exp), (11, 0))
                self.assertIsNone(self.character.reincarnation_exp_generation)
                self.assertEqual(self.client.post(url, {**fields, "level": 10}).status_code, 302)
                self.character.refresh_from_db()
                self.assertEqual((self.character.level, self.character.pending_reincarnation_exp), (10, 0))

    def test_home_and_again_show_the_correct_panel(self):
        home = reverse("home")
        self.assertNotContains(self.client.get(home), 'id="home-reincarnation-exp-title"')
        self.assertNotContains(self.client.get(self.again_url), 'class="again-exp-panel"')
        self.prepare_pending(level=10, pending=1234, gold=99)
        self.assertContains(self.client.get(home), "持ち越し経験値 1,234 EXP")
        response = self.client.get(self.again_url)
        self.assertContains(response, "所持Qが不足しています")
        self.assertNotContains(response, f'action="{self.claim_url}"')
        self.prepare_pending(level=10, pending=1234, gold=101)
        response = self.client.get(self.again_url)
        self.assertContains(response, "確認して受け取る")
        self.assertContains(response, f'action="{self.claim_url}"')
        self.assertContains(response, str(self.character.reincarnation_exp_generation))
        apply_character_exp(self.character, 100)
        self.assertNotContains(self.client.get(home), 'id="home-reincarnation-exp-title"')
        self.assertNotContains(self.client.get(self.again_url), 'class="again-exp-panel"')
        apply_character_exp(self.character, 9500)
        response = self.client.get(home)
        self.assertContains(response, '<progress id="home-overflow-exp" value="600" max="2000"></progress>', html=True)
        page = response.content
        self.assertLess(page.index(b'class="home-player-search"'), page.index(b'class="home-reincarnation-exp"'))
        self.assertLess(page.index(b'class="home-reincarnation-exp"'), page.index(b'class="arena-panel '))
        response = self.client.get(self.again_url)
        self.assertContains(response, "600 / 2,000 EXP")
        self.assertNotContains(response, f'action="{self.claim_url}"')


class ConcurrentReincarnationExpTests(TransactionTestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            user_id="concurrent-claim", date_joined=timezone.now() - timedelta(days=7),
        )
        self.generation = uuid4()
        self.character = Character.objects.create(
            user=self.user, name="並行受け取り", level=10, exp=99, gold=200,
            pending_reincarnation_exp=150, reincarnation_exp_generation=self.generation,
        )
        self.claim_url = reverse("claim_reincarnation_exp")
        self.form = {"generation": str(self.generation)}
        self.first_has_lock = Event()
        self.claim_attempts_lock = Event()

    def hold_character_lock(self):
        self.first_has_lock.set()
        if not self.claim_attempts_lock.wait(timeout=10):
            raise AssertionError("受け取りPOSTがCharacterをロックしなかった")

    def run_with_parallel_claim(self, first_url, first_form):
        clients = [Client(), Client()]
        for client in clients:
            client.force_login(self.user)

        def observe_character_lock(execute, sql, params, many, context):
            if "FOR UPDATE" in sql and '"accounts_character"' in sql:
                self.claim_attempts_lock.set()
            return execute(sql, params, many, context)

        def first_request():
            try:
                return clients[0].post(first_url, first_form).status_code
            finally:
                connections.close_all()

        def competing_claim():
            try:
                if not self.first_has_lock.wait(timeout=10):
                    raise AssertionError("先行POSTがCharacterをロックしなかった")
                with connection.execute_wrapper(observe_character_lock):
                    return clients[1].post(self.claim_url, self.form).status_code
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            first = pool.submit(first_request)
            second = pool.submit(competing_claim)
            return first.result(timeout=20), second.result(timeout=20)

    def test_two_claim_requests_charge_once(self):
        def grow(character, gained_exp):
            self.hold_character_lock()
            return apply_character_exp(character, gained_exp)

        with patch("config.views.apply_character_exp", side_effect=grow) as growth:
            self.assertEqual(self.run_with_parallel_claim(self.claim_url, self.form), (302, 302))
        self.assertEqual(growth.call_count, 1)
        self.character.refresh_from_db()
        self.assertEqual((self.character.level, self.character.exp, self.character.gold), (12, 49, 100))
        self.assertEqual(self.character.pending_reincarnation_exp, 0)

    def test_parallel_exploration_can_expire_pending_before_claim(self):
        Enemy.objects.create(name="並行探索用の敵")

        def explore():
            self.hold_character_lock()
            return exploration_win(1)

        with (
            patch("apps.battle.views.should_encounter_boss", return_value=False),
            patch("apps.battle.views.BattleEngine.run", side_effect=explore),
            patch("apps.battle.views.grant_exploration_drop", return_value=None),
        ):
            self.assertEqual(self.run_with_parallel_claim(reverse("battle:battle"), {"floor": 1}), (200, 302))
        self.character.refresh_from_db()
        self.assertEqual((self.character.level, self.character.exp, self.character.gold), (11, 0, 200))
        self.assertEqual(self.character.pending_reincarnation_exp, 0)

    def test_parallel_arena_can_expire_pending_before_claim(self):
        arena_opponent(self.character)

        def battle():
            self.hold_character_lock()
            return ARENA_LOSS

        with patch("apps.battle.arena_services.ArenaBattleEngine.run", side_effect=battle):
            self.assertEqual(self.run_with_parallel_claim(reverse("battle:arena_battle"), {}), (302, 302))
        self.character.refresh_from_db()
        self.assertEqual((self.character.level, self.character.exp, self.character.gold), (11, 7, 200))
        self.assertEqual(self.character.pending_reincarnation_exp, 0)


class ReincarnationExpMigrationTests(TransactionTestCase):
    def test_forward_back_and_reapply_preserve_values_except_trimmed_exp(self):
        previous = [("accounts", "0025_user_signup_bonus_pending")]
        current = [("accounts", "0026_reincarnation_exp_inheritance")]
        executor = MigrationExecutor(connection)
        executor.migrate(previous)
        try:
            state = executor.loader.project_state(previous).apps
            old_user = state.get_model("accounts", "User")
            old_character = state.get_model("accounts", "Character")
            before = []
            for index, (level, exp) in enumerate([(100, 1999), (100, 2000), (100, 2001), (99, 2500)]):
                row = old_character.objects.create(
                    user=old_user.objects.create(user_id=f"cap-{index}", email=f"cap{index}@example.invalid"),
                    name=f"移行確認{index}", level=level, exp=exp, gold=17, reincarnation_count=2,
                )
                expected = old_character.objects.filter(pk=row.pk).values().get()
                expected["exp"] = min(exp, 2000) if level == 100 else exp
                before.append(expected)

            executor = MigrationExecutor(connection)
            executor.migrate(current)
            for expected in before:
                after = Character.objects.filter(pk=expected["id"]).values().get()
                self.assertEqual(after.pop("pending_reincarnation_exp"), 0)
                self.assertIsNone(after.pop("reincarnation_exp_generation"))
                self.assertEqual(after, expected)
            target = Character.objects.get(pk=before[0]["id"])
            for level, pending in [(1, -1), (1, 2001), (11, 1)]:
                with self.subTest(level=level, pending=pending):
                    with self.assertRaises(IntegrityError), transaction.atomic():
                        Character.objects.filter(pk=target.pk).update(level=level, pending_reincarnation_exp=pending)
            target.level = 1
            target.pending_reincarnation_exp = 2000
            target.reincarnation_exp_generation = uuid4()
            target.save(update_fields=["level", "pending_reincarnation_exp", "reincarnation_exp_generation"])

            executor = MigrationExecutor(connection)
            executor.migrate(previous)
            self.assertEqual(old_character.objects.get(pk=before[2]["id"]).exp, 2000)
            executor = MigrationExecutor(connection)
            executor.migrate(current)
            target.refresh_from_db()
            self.assertEqual(target.pending_reincarnation_exp, 0)
            self.assertIsNone(target.reincarnation_exp_generation)
        finally:
            executor = MigrationExecutor(connection)
            executor.migrate(executor.loader.graph.leaf_nodes())
