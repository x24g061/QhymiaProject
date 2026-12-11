"""ギャンブラーのレイド性能検証。隔離テストDB専用。"""

import csv
import time
from collections import defaultdict
from pathlib import Path
from statistics import mean, median, pstdev

from django.db import connection

from apps.battle import gambler_pve_simulation as pve
from apps.battle import simulation_v2 as sim
from apps.battle.boss_simulation import seeded_random
from apps.battle.engine.character_stats import (
    GAMBLER_EQUIPMENT_LUCK_CONVERSION_PERCENT,
)
from apps.battle.engine.gambler_balance import (
    get_character_gambler_ratios,
)

from .engine import RaidBattleEngine
from .services import summon_raid_boss


def choose_buffs(job):
    if job == "gambler":
        return (
            "abyss_eye",
            "life_cycle",
            "limit_break",
        )

    attack = (
        "magic_god"
        if job in ("wizard", "priest")
        else "war_god"
    )

    return (
        attack,
        "godspeed",
        "limit_break",
    )


class GamblerRaidR2Tests(
    pve.GamblerPvESimulationTests
):

    def measure_raid(
        self, character, session, buffs, seed
    ):
        character.refresh_from_db()

        with seeded_random(seed):
            with connection.execute_wrapper(
                sim.reject_writes
            ):
                engine = RaidBattleEngine(
                    character,
                    session,
                    buffs,
                )

                self.assertEqual(
                    engine.player_hp,
                    engine.player_max_hp,
                )

                self.assertEqual(
                    engine.player_mp,
                    engine.player_max_mp,
                )

                if character.job == "gambler":
                    self.assertEqual(
                        engine.gambler_ratios,
                        get_character_gambler_ratios(
                            character
                        ),
                    )

                result = engine.run()

        self.assertEqual(result["phase"], 1)

        self.assertGreaterEqual(
            result["damage"], 0
        )

        self.assertLessEqual(
            result["damage"],
            session.current_hp,
        )

        self.assertEqual(
            session.current_hp - result["damage"],
            result["enemy_hp"],
        )

        self.assertLessEqual(
            result["player_actions"], 30
        )

        self.assertEqual(
            result["player_actions"],
            result["completed_actions"]
            + result["skipped_actions"],
        )

        used = int(bool(getattr(
            engine,
            "gambler_all_in_used",
            False,
        )))

        fatal = int(bool(getattr(
            engine,
            "gambler_all_in_fatal",
            False,
        )))

        jackpot = int(any(
            "JACKPOT" in str(log)
            for log in result["logs"]
        ))

        if fatal:
            self.assertEqual(used, 1)
            self.assertEqual(result["player_hp"], 0)

        if character.job != "gambler":
            self.assertEqual(used, 0)
            self.assertEqual(fatal, 0)

        return {
            "damage": result["damage"],
            "result": result["result"],
            "phase": result["phase"],
            "player_hp": result["player_hp"],
            "player_max_hp": result["player_max_hp"],
            "player_hp_percent": (
                result["player_hp"]
                / result["player_max_hp"] * 100
            ),
            "player_mp": result["player_mp"],
            "player_actions": result["player_actions"],
            "completed_actions": result["completed_actions"],
            "skipped_actions": result["skipped_actions"],
            "enemy_actions": result["enemy_actions"],
            "survived": int(result["player_hp"] > 0),
            "reached_30": int(
                result["player_actions"] == 30
            ),
            "all_in_used": used,
            "fatal": fatal,
            "jackpot": jackpot,
        }

    def test_gambler_simulation(self):
        self.assertTrue(
            str(connection.settings_dict["NAME"])
            .startswith("test_"),
            "テスト専用DB以外での実行は禁止",
        )

        self.assertEqual(
            connection.vendor,
            "postgresql",
        )

        self.assertEqual(
            GAMBLER_EQUIPMENT_LUCK_CONVERSION_PERCENT,
            0.25,
        )

        output = Path(
            "local_simulation/gambler/2026-12-10/"
            "csv/gambler_raid_r2_jobs.csv"
        )

        output.parent.mkdir(
            parents=True,
            exist_ok=True,
        )

        self.assertFalse(
            output.exists(),
            "既存CSVの上書きは禁止",
        )

        start = time.perf_counter()

        characters = {
            job: self.create_character(job)
            for job in pve.JOBS
        }

        self.assertEqual(len(characters), 8)

        for job, character in characters.items():
            self.set_tactics(
                character,
                pve.GAMBLER_TACTICS
                if job == "gambler"
                else pve.NATIVE[job]["B"],
            )

        session = summon_raid_boss(
            user=characters["gambler"].user,
            max_hp=10**12,
            is_test=True,
        )

        self.assertEqual(session.max_hp, 10**12)
        self.assertEqual(session.current_hp, 10**12)

        initial_hp = session.current_hp

        gears = pve.GEAR_PROFILES
        self.assertEqual(len(gears), 5)

        rows = []
        groups = defaultdict(list)

        print("\n========== RAID R2 ==========")
        print("予定戦闘数: 2000")
        print("ボスHP:", session.max_hp)
        print("N2-F / LUK変換率0.25%")
        print("本番RaidBattleEngine使用")
        print("追加HP補正なし")

        for r in (0, 10, 100, 500, 1000):
            growth_seed = pve.BASE_SEED + r * 100

            for character in characters.values():
                self.equip_profile(
                    character, None, 0, "none"
                )

                self.create_profile(
                    character, r, growth_seed
                )

            for gear_name, rank, level, mode in gears:
                for character in characters.values():
                    self.equip_profile(
                        character, rank, level, mode
                    )

                for trial in range(10):
                    seed = pve.BASE_SEED + r * 1000000 + trial

                    for job, character in characters.items():
                        buffs = choose_buffs(job)

                        measured = self.measure_raid(
                            character,
                            session,
                            buffs,
                            seed,
                        )

                        row = {
                            "reincarnations": r,
                            "growth_profile": 0,
                            "equipment_profile": gear_name,
                            "job": job,
                            "trial": trial,
                            "seed": seed,
                            "buffs": "|".join(buffs),
                            **measured,
                        }

                        rows.append(row)
                        groups[job].append(row)

                        print(
                            f"[{len(rows):04d}/2000] "
                            f"r={r} gear={gear_name} "
                            f"job={job} "
                            f"damage={row['damage']:,} "
                            f"actions={row['player_actions']} "
                            f"HP={row['player_hp_percent']:.2f}% "
                            f"ALL_IN={row['all_in_used']} "
                            f"fatal={row['fatal']} "
                            f"jackpot={row['jackpot']}",
                            flush=True,
                        )

        self.assertEqual(len(rows), 2000)

        session.refresh_from_db()

        self.assertEqual(
            session.current_hp,
            initial_hp,
        )

        with output.open(
            "x",
            encoding="utf-8-sig",
            newline="",
        ) as stream:
            writer = csv.DictWriter(
                stream,
                fieldnames=list(rows[0]),
                lineterminator="\n",
            )

            writer.writeheader()
            writer.writerows(rows)

        print("\n========== JOB SUMMARY ==========")

        for job, runs in groups.items():
            damages = [r["damage"] for r in runs]

            print(
                f"{job}: "
                f"n={len(runs)} "
                f"mean={mean(damages):,.2f} "
                f"median={median(damages):,.2f} "
                f"min={min(damages):,} "
                f"max={max(damages):,} "
                f"SD={pstdev(damages):,.2f} "
                f"survival={mean(r['survived'] for r in runs)*100:.2f}% "
                f"actions={mean(r['player_actions'] for r in runs):.2f} "
                f"ALL_IN={sum(r['all_in_used'] for r in runs)} "
                f"fatal={sum(r['fatal'] for r in runs)} "
                f"jackpot={sum(r['jackpot'] for r in runs)}"
            )

        capped = sum(
            r["damage"] == initial_hp
            for r in rows
        )

        print("\n========== COMPLETE ==========")
        print("戦闘数:", len(rows))
        print("ダメージ上限到達:", capped)
        print("戦闘中のDB更新なし: OK")
        print("レイドHPのDB保持: OK")
        print("N2-F補正確認: OK")
        print(
            "実行時間:",
            round(time.perf_counter() - start, 2),
            "秒",
        )
        print("CSV:", output.resolve())
