import time
from collections import Counter
from types import SimpleNamespace

from django.db import connection
from django.test import TestCase

from apps.accounts.models import Character, User
from apps.accounts.growth import level_up_once
from apps.battle.arena_engine import ArenaBattleEngine
from apps.battle.boss_simulation import seeded_random
from apps.battle.models import Skill, SkillPreset


JOBS = {
    "grappler": "拳闘士",
    "warrior": "重戦士",
    "hunter": "狩人",
    "wizard": "ウィザード",
    "priest": "プリースト",
    "wanderer": "放浪人",
    "assassin": "暗殺者",
    "gambler": "ギャンブラー",
}

GAMBLER_TACTICS = [
    ("dice_roll", 5),
    ("coin_toss", 3),
    ("russian_roulette", 3),
    ("double_up", 3),
    ("all_in", 1),
]


def reject_writes(execute, sql, params, many, context):
    if not sql.lstrip().upper().startswith("SELECT"):
        raise AssertionError(
            f"戦闘中のDB書き込みを検出: {sql}"
        )
    return execute(sql, params, many, context)


class GamblerSimulationSmokeTests(TestCase):

    def create_character(self, job):
        user = User.objects.create_user(
            user_id=f"sim-{job}",
            email=f"{job}@simulation.invalid",
            password=None,
        )

        character = Character.objects.create(
            user=user,
            name=JOBS[job],
            job=job,
            race="human",
            level=1,
            reincarnation_count=0,
        )

        with seeded_random(20261207):
            while character.level < 100:
                level_up_once(character)

        character.current_hp = character.max_hp
        character.current_mp = character.max_mp
        character.current_stamina = character.max_stamina
        character.save()

        return character

    def set_tactics(self, character, tactics):
        character.skill_presets.all().delete()

        for slot, (code, uses) in enumerate(tactics, 1):
            skill = Skill.objects.get(
                code=code,
                job=character.job,
            )

            SkillPreset.objects.create(
                character=character,
                skill=skill,
                slot=slot,
                use_count=uses,
            )

    def run_battle(self, a, b, seed, reverse=False):
        if reverse:
            a, b = b, a

        sa = SimpleNamespace(
            current_hp=a.max_hp,
            current_mp=a.max_mp,
        )

        sb = SimpleNamespace(
            current_hp=b.max_hp,
            current_mp=b.max_mp,
        )

        with seeded_random(seed):
            with connection.execute_wrapper(reject_writes):
                engine = ArenaBattleEngine(a, b, sa, sb)
                result = engine.run()

        return result, engine

    def test_gambler_simulation(self):
        start = time.perf_counter()

        characters = {
            job: self.create_character(job)
            for job in JOBS
        }

        gambler = characters["gambler"]

        print("\n===== Lv100・回帰0回 =====")

        for job, c in characters.items():
            print(
                f"{JOBS[job]}: "
                f"HP={c.max_hp} MP={c.max_mp} "
                f"STR={c.strength} INT={c.intelligence} "
                f"DEX={c.dexterity} AGI={c.agility} "
                f"VIT={c.vitality} LUK={c.luck}"
            )

        modes = {
            "normal": [],
            "skills": GAMBLER_TACTICS,
            "no_all_in": GAMBLER_TACTICS[:-1],
            "all_in_first": [
                GAMBLER_TACTICS[-1],
                *GAMBLER_TACTICS[:-1],
            ],
        }

        total = 0

        for mode, tactics in modes.items():
            self.set_tactics(gambler, tactics)

            print(f"\n===== {mode} =====")

            overall = Counter()

            for job, opponent in characters.items():
                if job == "gambler":
                    continue

                counts = Counter()
                actions = 0
                ticks = 0
                fatal = 0
                jackpot = 0
                all_in_used = 0

                for trial in range(10):
                    reverse = trial % 2 == 1

                    result, engine = self.run_battle(
                        gambler,
                        opponent,
                        seed=20261207 + trial,
                        reverse=reverse,
                    )

                    gambler_side = (
                        "defender" if reverse
                        else "challenger"
                    )

                    actor = getattr(
                        engine,
                        gambler_side + "_actor",
                    )

                    winner = result["winner"]

                    if winner == "draw":
                        counts["draw"] += 1
                    elif winner == gambler_side:
                        counts["win"] += 1
                    else:
                        counts["loss"] += 1

                    fatal += int(
                        getattr(
                            actor,
                            "gambler_all_in_fatal",
                            False,
                        )
                    )

                    all_in_used += int(
                        getattr(
                            actor,
                            "gambler_all_in_used",
                            False,
                        )
                    )

                    jackpot += int(
                        any(
                            "JACKPOT" in log
                            for log in result["logs"]
                        )
                    )

                    actions += len(result["timeline"])
                    ticks += result["tick_count"]
                    total += 1

                overall.update(counts)

                print(
                    f"vs {JOBS[job]}: "
                    f"勝={counts['win']} "
                    f"敗={counts['loss']} "
                    f"分={counts['draw']} "
                    f"勝率={counts['win'] * 10:.1f}% "
                    f"平均行動数={actions / 10:.1f} "
                    f"平均tick={ticks / 10:.1f} "
                    f"ALL IN={all_in_used} "
                    f"即死={fatal} "
                    f"JACKPOT={jackpot}"
                )

            print(
                f"総合: 勝={overall['win']} "
                f"敗={overall['loss']} "
                f"分={overall['draw']} "
                f"勝率={overall['win'] / 70 * 100:.2f}%"
            )

        elapsed = time.perf_counter() - start

        print("\n===== SIMULATION COMPLETE =====")
        print(f"戦闘数: {total}")
        print(f"実行時間: {elapsed:.2f}秒")
        print(f"1秒あたり: {total / elapsed:.2f}戦")

        self.assertEqual(total, 280)
