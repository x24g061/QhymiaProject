import csv
import time
from collections import Counter
from pathlib import Path

from django.db import connection

from apps.accounts.models import Character
from apps.accounts.growth import level_up_once
from apps.battle.balance_stage5 import NATIVE
from apps.battle.boss_simulation import seeded_random
from apps.battle.test_gambler_simulation_smoke import (
    GamblerSimulationSmokeTests,
    GAMBLER_TACTICS,
    JOBS,
)
from config.views import (
    generate_reincarnation_bonus,
    calculate_reincarnation_stats,
)


REINCARNATIONS = (0, 10, 100, 500, 1000)
TRIALS = 100
GROWTH_PROFILES = 5
BASE_SEED = 20261207

MODES = {
    "normal": [],
    "skills": GAMBLER_TACTICS,
    "no_all_in": GAMBLER_TACTICS[:-1],
    "all_in_first": [
        GAMBLER_TACTICS[-1],
        *GAMBLER_TACTICS[:-1],
    ],
}


class GamblerFullSimulationTests(
    GamblerSimulationSmokeTests
):

    def create_profile(
        self, character, reincarnations, seed
    ):
        previous = Character(
            reincarnation_count=reincarnations - 1,
            legacy_reincarnation_points=0,
        )

        with seeded_random(seed):
            if reincarnations > 0:
                points = generate_reincarnation_bonus(
                    previous
                )
            else:
                points = {
                    field: 0
                    for field in (
                        "max_hp", "max_mp",
                        "strength", "intelligence",
                        "dexterity", "agility",
                        "vitality", "luck",
                        "fire", "water", "grass",
                        "rock", "light", "dark",
                    )
                }

            stats = calculate_reincarnation_stats(points)

            for field, value in stats.items():
                setattr(character, field, value)

            character.level = 1
            character.exp = 0
            character.reincarnation_count = reincarnations

            while character.level < 100:
                level_up_once(character)

        character.current_hp = character.max_hp
        character.current_mp = character.max_mp
        character.current_stamina = character.max_stamina
        character.save()

    def test_gambler_simulation(self):
        db_name = str(connection.settings_dict["NAME"])

        self.assertTrue(
            db_name.startswith("test_"),
            "テスト専用DB以外での実行は禁止",
        )

        start = time.perf_counter()

        characters = {
            job: self.create_character(job)
            for job in JOBS
        }

        gambler = characters["gambler"]

        output = Path("gambler_full_simulation.csv")

        fields = [
            "reincarnations",
            "profile",
            "mode",
            "opponent",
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
            "gambler_luck",
            "gambler_hp",
            "opponent_hp",
        ]

        total = 0
        summaries = {}

        with output.open(
            "w", encoding="utf-8-sig", newline=""
        ) as stream:

            writer = csv.DictWriter(
                stream, fieldnames=fields
            )
            writer.writeheader()

            for reincarnations in REINCARNATIONS:

                print(
                    f"\n===== 回帰{reincarnations}回 =====",
                    flush=True,
                )

                for profile in range(GROWTH_PROFILES):

                    growth_seed = (
                        BASE_SEED
                        + reincarnations * 100
                        + profile
                    )

                    for character in characters.values():
                        self.create_profile(
                            character,
                            reincarnations,
                            growth_seed,
                        )

                    for mode_index, (mode, tactics) in enumerate(
                        MODES.items()
                    ):
                        self.set_tactics(gambler, tactics)

                        for job_index, (job, opponent) in enumerate(
                            characters.items()
                        ):
                            if job == "gambler":
                                continue

                            opponent_tactics = (
                                [] if mode == "normal"
                                else NATIVE[job]["B"]
                            )

                            self.set_tactics(
                                opponent,
                                opponent_tactics,
                            )

                            counts = Counter()
                            actions = ticks = 0
                            fatal = jackpot = all_in = 0

                            trials = TRIALS // GROWTH_PROFILES

                            for trial in range(trials):

                                reverse = trial % 2 == 1

                                seed = (
                                    BASE_SEED
                                    + reincarnations * 1000000
                                    + profile * 10000
                                    + mode_index * 1000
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
                                    engine, side + "_actor"
                                )

                                winner = result["winner"]

                                if winner == "draw":
                                    counts["draw"] += 1
                                elif winner == side:
                                    counts["win"] += 1
                                else:
                                    counts["loss"] += 1

                                fatal += int(getattr(
                                    actor,
                                    "gambler_all_in_fatal",
                                    False,
                                ))

                                all_in += int(getattr(
                                    actor,
                                    "gambler_all_in_used",
                                    False,
                                ))

                                jackpot += int(any(
                                    "JACKPOT" in log
                                    for log in result["logs"]
                                ))

                                actions += len(result["timeline"])
                                ticks += result["tick_count"]
                                total += 1

                            writer.writerow({
                                "reincarnations": reincarnations,
                                "profile": profile,
                                "mode": mode,
                                "opponent": job,
                                "trials": trials,
                                "wins": counts["win"],
                                "losses": counts["loss"],
                                "draws": counts["draw"],
                                "win_rate": round(
                                    counts["win"] / trials * 100, 2
                                ),
                                "average_actions": actions / trials,
                                "average_ticks": ticks / trials,
                                "all_in_used": all_in,
                                "fatal": fatal,
                                "jackpot": jackpot,
                                "gambler_luck": gambler.luck,
                                "gambler_hp": gambler.max_hp,
                                "opponent_hp": opponent.max_hp,
                            })

                            key = (reincarnations, mode)

                            summaries.setdefault(
                                key, Counter()
                            ).update(counts)

                    stream.flush()

                    print(
                        f"育成パターン {profile + 1}/"
                        f"{GROWTH_PROFILES} 完了 "
                        f"累計 {total}戦 "
                        f"経過 {time.perf_counter()-start:.1f}秒",
                        flush=True,
                    )

                for mode in MODES:
                    counts = summaries[(reincarnations, mode)]
                    n = sum(counts.values())

                    print(
                        f"{mode}: "
                        f"勝={counts['win']} "
                        f"敗={counts['loss']} "
                        f"分={counts['draw']} "
                        f"勝率={counts['win']/n*100:.2f}%",
                        flush=True,
                    )

        elapsed = time.perf_counter() - start

        print("\n===== COMPLETE =====")
        print(f"戦闘数: {total}")
        print(f"実行時間: {elapsed:.2f}秒")
        print(f"CSV: {output.resolve()}")

        self.assertEqual(
            total,
            len(REINCARNATIONS) * len(MODES) * 7 * TRIALS,
        )
