import csv
import os
import time

from collections import Counter
from contextlib import ExitStack
from types import SimpleNamespace
from unittest.mock import patch

from django.db import connection

from apps.battle.arena_engine import ArenaBattleEngine
from apps.battle.balance_stage5 import NATIVE
from apps.battle.boss_simulation import seeded_random
from apps.battle.engine import gambler as gambler_module
from apps.battle.engine.character_stats import (
    get_character_battle_max_resource,
)
from apps.battle.gambler_simulation_full import (
    GamblerFullSimulationTests,
    REINCARNATIONS,
    BASE_SEED,
)
from apps.battle.test_gambler_simulation_smoke import (
    JOBS,
    GAMBLER_TACTICS,
    reject_writes,
)


PROFILES = {
    "D": None,
    "D2": None,
}


DYNAMIC_POINTS = (
    (0,     0.65, 0.50, 0.30),
    (150,   0.65, 0.50, 0.30),
    (300,   1.00, 0.75, 0.50),
    (1000,  1.35, 1.00, 0.80),
    (3000,  1.25, 0.90, 0.70),
    (10000, 1.15, 0.85, 0.60),
)


DYNAMIC_POINTS_D2 = (
    (0,     0.65, 0.50, 0.30),
    (150,   0.65, 0.50, 0.30),
    (300,   1.10, 0.80, 0.55),
    (1000,  1.35, 1.00, 0.80),
    (3000,  1.15, 0.85, 0.65),
    (10000, 1.05, 0.80, 0.50),
)


def get_dynamic_ratios(luck, points=DYNAMIC_POINTS):
    luck = max(0, luck)

    for left, right in zip(
        points,
        points[1:],
    ):
        if luck <= right[0]:
            t = (
                (luck - left[0])
                / (right[0] - left[0])
            )

            return tuple(
                a + (b - a) * t
                for a, b in zip(
                    left[1:],
                    right[1:],
                )
            )

    return points[-1][1:]



class GamblerBalanceDynamicTests(
    GamblerFullSimulationTests
):

    def run_battle(self, a, b, seed, reverse=False):
        if reverse:
            a, b = b, a

        def make_state(character):
            return SimpleNamespace(
                current_hp=get_character_battle_max_resource(
                    character, "hp"
                ),
                current_mp=get_character_battle_max_resource(
                    character, "mp"
                ),
            )

        with seeded_random(seed):
            with connection.execute_wrapper(reject_writes):
                engine = ArenaBattleEngine(
                    a, b,
                    make_state(a),
                    make_state(b),
                )
                result = engine.run()

        return result, engine

    def test_gambler_simulation(self):
        self.assertTrue(
            str(connection.settings_dict["NAME"])
            .startswith("test_")
        )

        smoke = os.environ.get("GAMBLER_SMOKE") == "1"

        growth_profiles = 1 if smoke else 5
        trials = 2 if smoke else 20

        reincarnations_list = (
            (0, 1000) if smoke else REINCARNATIONS
        )

        output = (
            "gambler_d2_smoke.csv"
            if smoke else
            "gambler_balance_d2.csv"
        )

        characters = {
            job: self.create_character(job)
            for job in JOBS
        }

        gambler = characters["gambler"]

        self.set_tactics(gambler, GAMBLER_TACTICS)

        for job, character in characters.items():
            if job != "gambler":
                self.set_tactics(
                    character,
                    NATIVE[job]["B"],
                )

        fields = [
            "reincarnations",
            "growth_profile",
            "plan",
            "opponent",
            "attack_ratio",
            "initiative_ratio",
            "defense_ratio",
            "trials",
            "wins",
            "losses",
            "draws",
            "win_rate",
            "average_actions",
            "average_ticks",
            "all_in_used",
            "fatal",
            "jackpot",
        ]

        total = 0
        start = time.perf_counter()

        with open(
            output, "w",
            encoding="utf-8-sig",
            newline="",
        ) as stream:

            writer = csv.DictWriter(
                stream,
                fieldnames=fields,
            )
            writer.writeheader()

            for r in reincarnations_list:

                summaries = {
                    plan: Counter()
                    for plan in PROFILES
                }

                print(
                    f"\n===== 回帰{r}回 =====",
                    flush=True,
                )

                for profile in range(growth_profiles):

                    growth_seed = (
                        BASE_SEED + r * 100 + profile
                    )

                    for character in characters.values():
                        self.create_profile(
                            character,
                            r,
                            growth_seed,
                        )

                    for plan, ratios in PROFILES.items():

                        if plan in ("D", "D2"):
                            from apps.battle.engine.character_stats import (
                                get_character_base_combat_stat,
                            )

                            luck = get_character_base_combat_stat(
                                gambler, "luck"
                            )

                            attack, initiative, defense = (
                                get_dynamic_ratios(
                                    luck,
                                    DYNAMIC_POINTS_D2
                                    if plan == "D2"
                                    else DYNAMIC_POINTS,
                                )
                            )
                        else:
                            attack, initiative, defense = ratios

                        with ExitStack() as stack:

                            from apps.battle.engine.gambler_balance import (
                                GamblerRatios,
                            )

                            stack.enter_context(
                                patch(
                                    "apps.battle.engine.gambler_balance.get_character_gambler_ratios",
                                    return_value=GamblerRatios(
                                        attack,
                                        initiative,
                                        defense,
                                    ),
                                )
                            )

                            overrides = {
                                "GAMBLER_ATTACK_RATIO": attack,
                                "GAMBLER_INITIATIVE_RATIO": initiative,
                                "GAMBLER_PHYSICAL_DEFENSE_RATIO": defense,
                                "GAMBLER_MAGIC_DEFENSE_RATIO": defense,
                            }

                            for name, value in overrides.items():
                                stack.enter_context(
                                    patch.object(
                                        gambler_module,
                                        name,
                                        value,
                                    )
                                )

                            for job_index, (job, opponent) in enumerate(
                                characters.items()
                            ):
                                if job == "gambler":
                                    continue

                                counts = Counter()
                                actions = ticks = 0
                                all_in = fatal = jackpot = 0

                                for trial in range(trials):

                                    reverse = trial % 2 == 1

                                    seed = (
                                        BASE_SEED
                                        + r * 1000000
                                        + profile * 10000
                                        + job_index * 100
                                        + trial
                                    )

                                    result, engine = self.run_battle(
                                        gambler,
                                        opponent,
                                        seed=seed,
                                        reverse=reverse,
                                    )

                                    side = (
                                        "defender" if reverse
                                        else "challenger"
                                    )

                                    actor = getattr(
                                        engine,
                                        side + "_actor",
                                    )

                                    winner = result["winner"]

                                    if winner == "draw":
                                        counts["draw"] += 1
                                    elif winner == side:
                                        counts["win"] += 1
                                    else:
                                        counts["loss"] += 1

                                    all_in += int(getattr(
                                        actor,
                                        "gambler_all_in_used",
                                        False,
                                    ))

                                    fatal += int(getattr(
                                        actor,
                                        "gambler_all_in_fatal",
                                        False,
                                    ))

                                    jackpot += int(any(
                                        "JACKPOT" in log
                                        for log in result["logs"]
                                    ))

                                    actions += len(result["timeline"])
                                    ticks += result["tick_count"]
                                    total += 1

                                summaries[plan].update(counts)

                                writer.writerow({
                                    "reincarnations": r,
                                    "growth_profile": profile,
                                    "plan": plan,
                                    "opponent": job,
                                    "attack_ratio": attack,
                                    "initiative_ratio": initiative,
                                    "defense_ratio": defense,
                                    "trials": trials,
                                    "wins": counts["win"],
                                    "losses": counts["loss"],
                                    "draws": counts["draw"],
                                    "win_rate": round(
                                        counts["win"] / trials * 100,
                                        2,
                                    ),
                                    "average_actions": actions / trials,
                                    "average_ticks": ticks / trials,
                                    "all_in_used": all_in,
                                    "fatal": fatal,
                                    "jackpot": jackpot,
                                })

                    stream.flush()

                    print(
                        f"育成パターン "
                        f"{profile + 1}/{growth_profiles} "
                        f"累計 {total}戦 "
                        f"経過 {time.perf_counter()-start:.1f}秒",
                        flush=True,
                    )

                for plan, counts in summaries.items():
                    n = sum(counts.values())

                    print(
                        f"{plan}: "
                        f"勝={counts['win']} "
                        f"敗={counts['loss']} "
                        f"分={counts['draw']} "
                        f"勝率={counts['win']/n*100:.2f}%",
                        flush=True,
                    )

        expected = (
            len(reincarnations_list)
            * growth_profiles
            * len(PROFILES)
            * 7
            * trials
        )

        self.assertEqual(total, expected)

        self.assertEqual(
            gambler_module.GAMBLER_ATTACK_RATIO, 1.0
        )
        self.assertEqual(
            gambler_module.GAMBLER_INITIATIVE_RATIO, 0.5
        )
        self.assertEqual(
            gambler_module.GAMBLER_PHYSICAL_DEFENSE_RATIO, 0.3
        )
        self.assertEqual(
            gambler_module.GAMBLER_MAGIC_DEFENSE_RATIO, 0.3
        )

        print("\n===== COMPLETE =====")
        print(f"戦闘数: {total}")
        print(f"実行時間: {time.perf_counter()-start:.2f}秒")
        print(f"CSV: {output}")
        print("現行補正倍率への復元確認: OK")
