"""既存7職業の高強化装備環境における戦闘診断。"""

import csv
import os
import time

from collections import Counter
from itertools import combinations
from unittest.mock import patch

from django.db import connection

from apps.battle.arena_engine import ArenaBattleEngine
from apps.battle.balance_stage5 import NATIVE

from apps.battle.gambler_equipment_simulation import (
    GamblerEquipmentSimulationTests,
    EQUIPMENT_PROFILES,
)

from apps.battle.gambler_simulation_full import (
    REINCARNATIONS,
    BASE_SEED,
)

from apps.battle.test_gambler_simulation_smoke import JOBS
from apps.inventory.models import OwnedEquipment


class GamblerD8BaselineTests(
    GamblerEquipmentSimulationTests
):

    def test_gambler_simulation(self):

        self.assertTrue(
            str(connection.settings_dict["NAME"])
            .startswith("test_"),
            "テスト専用DB以外での実行は禁止",
        )

        smoke = os.environ.get("GAMBLER_SMOKE") == "1"

        trials = 2 if smoke else 20

        reincarnations_list = (
            (0, 1000) if smoke else REINCARNATIONS
        )

        equipment_profiles = [
            p for p in EQUIPMENT_PROFILES
            if p[0] in (
                "none",
                "F0_specialized",
                "C6_specialized",
            )
        ]

        output = (
            "gambler_d8_baseline_smoke.csv"
            if smoke else
            "gambler_d8_baseline.csv"
        )

        characters = {
            job: self.create_character(job)
            for job in JOBS
            if job != "gambler"
        }

        self.assertEqual(len(characters), 7)

        for job, character in characters.items():
            self.set_tactics(
                character,
                NATIVE[job]["B"],
            )

        pairs = list(combinations(characters, 2))

        self.assertEqual(len(pairs), 21)

        fields = [
            "reincarnations",
            "equipment_profile",
            "job_a",
            "job_b",
            "trials",
            "a_wins",
            "b_wins",
            "draws",
            "a_win_rate",
            "a_first",
            "b_first",
            "first_wins",
            "first_action_decisions",
            "no_action_losses",
            "average_actions",
            "average_ticks",
        ]

        total = 0
        overall = Counter()
        start = time.perf_counter()

        with open(
            output,
            "w",
            encoding="utf-8-sig",
            newline="",
        ) as stream:

            writer = csv.DictWriter(
                stream,
                fieldnames=fields,
                lineterminator="\n",
            )

            writer.writeheader()

            for r in reincarnations_list:

                growth_seed = BASE_SEED + r * 100

                for character in characters.values():

                    OwnedEquipment.objects.filter(
                        character=character
                    ).delete()

                    self.create_profile(
                        character,
                        r,
                        growth_seed,
                    )

                print(
                    f"\n===== 回帰{r}回 =====",
                    flush=True,
                )

                for name, rank, level, mode in (
                    equipment_profiles
                ):

                    for character in characters.values():
                        self.equip_profile(
                            character,
                            rank,
                            level,
                            mode,
                        )

                    summary = Counter()

                    for pair_index, (job_a, job_b) in (
                        enumerate(pairs)
                    ):

                        a = characters[job_a]
                        b = characters[job_b]

                        counts = Counter()

                        for trial in range(trials):

                            reverse = trial % 2 == 1

                            seed = (
                                BASE_SEED
                                + r * 1000000
                                + pair_index * 100
                                + trial
                            )

                            actions = []

                            original = (
                                ArenaBattleEngine.take_turn
                            )

                            def observed_turn(
                                arena, combatant
                            ):
                                job = combatant.character.job

                                code = original(
                                    arena, combatant
                                )

                                actions.append((job, code))

                                return code

                            with patch.object(
                                ArenaBattleEngine,
                                "take_turn",
                                observed_turn,
                            ):
                                result, engine = (
                                    self.run_battle(
                                        a,
                                        b,
                                        seed=seed,
                                        reverse=reverse,
                                    )
                                )

                            side_jobs = {
                                "challenger": (
                                    job_b if reverse else job_a
                                ),
                                "defender": (
                                    job_a if reverse else job_b
                                ),
                            }

                            winner = side_jobs.get(
                                result["winner"]
                            )

                            counts["trials"] += 1

                            if winner == job_a:
                                counts["a_wins"] += 1
                            elif winner == job_b:
                                counts["b_wins"] += 1
                            else:
                                counts["draws"] += 1

                            self.assertEqual(
                                len(actions),
                                len(result["timeline"]),
                            )

                            if actions:

                                first = actions[0][0]

                                if first == job_a:
                                    counts["a_first"] += 1
                                else:
                                    counts["b_first"] += 1

                                if winner == first:
                                    counts["first_wins"] += 1

                                if (
                                    len(actions) == 1
                                    and winner is not None
                                ):
                                    counts[
                                        "first_action_decisions"
                                    ] += 1

                            if winner is not None:

                                loser = (
                                    job_b
                                    if winner == job_a
                                    else job_a
                                )

                                if not any(
                                    job == loser
                                    for job, code in actions
                                ):
                                    counts[
                                        "no_action_losses"
                                    ] += 1

                            counts["actions"] += len(actions)

                            counts["ticks"] += (
                                result["tick_count"]
                            )

                            total += 1

                        summary.update(counts)
                        overall.update(counts)

                        writer.writerow({
                            "reincarnations": r,
                            "equipment_profile": name,
                            "job_a": job_a,
                            "job_b": job_b,
                            "trials": trials,
                            "a_wins": counts["a_wins"],
                            "b_wins": counts["b_wins"],
                            "draws": counts["draws"],
                            "a_win_rate": round(
                                counts["a_wins"]
                                / trials * 100, 2
                            ),
                            "a_first": counts["a_first"],
                            "b_first": counts["b_first"],
                            "first_wins": counts["first_wins"],
                            "first_action_decisions": counts[
                                "first_action_decisions"
                            ],
                            "no_action_losses": counts[
                                "no_action_losses"
                            ],
                            "average_actions": (
                                counts["actions"] / trials
                            ),
                            "average_ticks": (
                                counts["ticks"] / trials
                            ),
                        })

                    stream.flush()

                    n = summary["trials"]

                    print(
                        f"{name}: "
                        f"平均行動数="
                        f"{summary['actions']/n:.2f} "
                        f"先手勝利率="
                        f"{summary['first_wins']/n*100:.2f}% "
                        f"初回決着率="
                        f"{summary['first_action_decisions']/n*100:.2f}% "
                        f"| 累計 {total}戦",
                        flush=True,
                    )

        expected = (
            len(reincarnations_list)
            * len(equipment_profiles)
            * len(pairs)
            * trials
        )

        self.assertEqual(total, expected)

        self.assertEqual(
            overall["a_wins"]
            + overall["b_wins"]
            + overall["draws"],
            total,
        )

        print("\n===== OVERALL =====")
        print(f"戦闘数: {total}")
        print(f"平均行動数: {overall['actions']/total:.2f}")
        print(f"平均tick: {overall['ticks']/total:.2f}")
        print(
            f"先手勝利率: "
            f"{overall['first_wins']/total*100:.2f}%"
        )
        print(
            f"初回行動決着率: "
            f"{overall['first_action_decisions']/total*100:.2f}%"
        )
        print(
            f"行動前敗北率: "
            f"{overall['no_action_losses']/total*100:.2f}%"
        )
        print(f"引き分け: {overall['draws']}")
        print(f"実行時間: {time.perf_counter()-start:.2f}秒")
        print(f"CSV: {output}")
