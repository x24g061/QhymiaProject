from django.test import TestCase

from apps.accounts.models import Character, User
from apps.battle.models import Skill
from apps.battle.skill_access import (
    available_skills,
    inherit_skill,
)


class GamblerSkillAccessTests(TestCase):

    def setUp(self):
        self.user = User.objects.create_user(
            user_id="gambler_test",
            password="test-password",
        )

        self.character = Character.objects.create(
            user=self.user,
            name="継承テスト",
            job="gambler",
        )

        self.gambler_skills = Skill.objects.filter(
            job="gambler"
        )

        self.fire = Skill.objects.get(code="fire")
        self.all_in = Skill.objects.get(code="all_in")

    def test_gambler_has_five_skills(self):
        skills = available_skills(self.character)

        self.assertEqual(skills.count(), 5)
        self.assertFalse(
            skills.exclude(job="gambler").exists()
        )

    def test_gambler_cannot_use_inherited_fire(self):
        self.character.permanent_skills.add(self.fire)

        self.assertFalse(
            available_skills(self.character)
            .filter(pk=self.fire.pk).exists()
        )

    def test_other_jobs_cannot_use_all_in(self):
        self.character.permanent_skills.add(self.all_in)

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
                self.character.job = job

                self.assertFalse(
                    available_skills(self.character)
                    .filter(job="gambler").exists()
                )

    def test_existing_job_inheritance_preserved(self):
        self.character.job = "warrior"
        self.character.permanent_skills.add(self.fire)

        self.assertTrue(
            available_skills(self.character)
            .filter(pk=self.fire.pk).exists()
        )

    def test_inherit_gambler_skill(self):
        skill = inherit_skill(
            self.character, "gambler"
        )

        self.assertIsNotNone(skill)
        self.assertEqual(skill.job, "gambler")

        self.assertTrue(
            self.character.permanent_skills
            .filter(pk=skill.pk).exists()
        )

    def test_inherit_existing_job_skill(self):
        skill = inherit_skill(
            self.character, "wizard"
        )

        self.assertIsNotNone(skill)
        self.assertEqual(skill.job, "wizard")

        self.assertFalse(
            available_skills(self.character)
            .filter(pk=skill.pk).exists()
        )

    def test_permanent_skills_preserved(self):
        self.character.permanent_skills.add(
            self.fire, self.all_in
        )

        for job in ("warrior", "gambler", "wizard"):
            self.character.job = job
            self.character.save(update_fields=["job"])

            list(available_skills(self.character))

            self.assertEqual(
                self.character.permanent_skills.count(),
                2,
            )

    def test_returning_to_gambler_restores_access(self):
        self.character.permanent_skills.add(self.all_in)

        self.character.job = "warrior"

        self.assertFalse(
            available_skills(self.character)
            .filter(pk=self.all_in.pk).exists()
        )

        self.character.job = "gambler"

        self.assertTrue(
            available_skills(self.character)
            .filter(pk=self.all_in.pk).exists()
        )

    def test_returning_to_existing_job_restores_access(self):
        self.character.permanent_skills.add(self.fire)

        self.assertFalse(
            available_skills(self.character)
            .filter(pk=self.fire.pk).exists()
        )

        self.character.job = "warrior"

        self.assertTrue(
            available_skills(self.character)
            .filter(pk=self.fire.pk).exists()
        )
