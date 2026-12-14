"""ギャンブラーのレイドバフ全84構成比較。"""

import csv
import time
from collections import defaultdict
from itertools import combinations
from pathlib import Path
from statistics import mean, median, pstdev

from django.db import connection

from apps.battle import gambler_pve_simulation as pve
from apps.battle.engine.character_stats import (
    GAMBLER_EQUIPMENT_LUCK_CONVERSION_PERCENT,
)

from .buffs import RAID_BUFFS
from .services import summon_raid_boss
from .gambler_raid_simulation import (
    GamblerRaidSimulationTests,
    choose_buffs,
)


class GamblerRaidR3BTests(GamblerRaidSimulationTests):

    def test_gambler_simulation(self):
        self.assertTrue(
            str(connection.settings_dict["NAME"])
            .startswith("test_")
        )

        self.assertEqual(connection.vendor, "postgresql")

        self.assertEqual(
            GAMBLER_EQUIPMENT_LUCK_CONVERSION_PERCENT,
            0.25,
        )

        output = Path(
            "local_simulation/gambler/2026-12-10/"
            "csv/gambler_raid_r3b_buffs.csv"
        )

        output.parent.mkdir(
            parents=True,
            exist_ok=True,
        )

        self.assertFalse(output.exists())

        start = time.perf_counter()

        buff_sets = [
            ("abyss_eye", "limit_break", "life_cycle"),
            ("abyss_eye", "limit_break", "soul_echo"),
            ("abyss_eye", "limit_break", "immortal_body"),
            ("immortal_body", "limit_break", "soul_echo"),
            ("immortal_body", "life_cycle", "limit_break"),
        ]

        self.assertEqual(len(RAID_BUFFS), 9)
        self.assertEqual(len(buff_sets), 5)

        baseline = frozenset(
            choose_buffs("gambler")
        )

        character = self.create_character("gambler")

        self.set_tactics(
            character,
            pve.GAMBLER_TACTICS,
        )

        session = summon_raid_boss(
            user=character.user,
            max_hp=10**12,
            is_test=True,
        )

        self.assertEqual(session.max_hp, 10**12)
        self.assertEqual(session.current_hp, 10**12)

        gears = pve.GEAR_PROFILES
        self.assertEqual(len(gears), 5)

        rows = []
        groups = defaultdict(list)

        print("\n========== RAID R3B ==========")
        print("バフ構成数:", len(buff_sets))
        print("予定戦闘数: 2500")
        print("N2-F / LUK変換率0.25%")
        print("追加HP補正なし")

        for r in (0, 10, 100, 500, 1000):
            self.equip_profile(
                character, None, 0, "none"
            )

            self.create_profile(
                character,
                r,
                pve.BASE_SEED + r * 100,
            )

            for gear_name, rank, level, mode in gears:
                self.equip_profile(
                    character, rank, level, mode
                )

                for trial in range(20):
                    seed = (
                        pve.BASE_SEED
                        + r * 1000000
                        + 10000 + trial
                    )

                    for buffs in buff_sets:
                        # 基準構成はR2と同じ順番で実行
                        if frozenset(buffs) == baseline:
                            buffs = choose_buffs("gambler")

                        measured = self.measure_raid(
                            character,
                            session,
                            buffs,
                            seed,
                        )

                        buff_key = "|".join(sorted(buffs))

                        row = {
                            "reincarnations": r,
                            "growth_profile": 0,
                            "equipment_profile": gear_name,
                            "job": "gambler",
                            "trial": trial,
                            "seed": seed,
                            "buffs": buff_key,
                            "is_baseline": int(
                                frozenset(buffs) == baseline
                            ),
                            **measured,
                        }

                        rows.append(row)

                        groups[
                            (r, gear_name, buff_key)
                        ].append(row)

                        if len(rows) % 100 == 0:
                            print(
                                f"[{len(rows):04d}/2500] "
                                f"r={r} gear={gear_name} "
                                f"trial={trial}",
                                flush=True,
                            )

        self.assertEqual(len(rows), 2500)
        self.assertEqual(len(groups), 125)

        for runs in groups.values():
            self.assertEqual(len(runs), 20)

        session.refresh_from_db()
        self.assertEqual(session.current_hp, 10**12)

        self.assertEqual(
            sum(r["is_baseline"] for r in rows),
            500,
        )

        with output.open(
            "x",
            encoding="utf-8-sig",
            newline="",
        ) as f:
            writer = csv.DictWriter(
                f,
                fieldnames=list(rows[0]),
                lineterminator="\n",
            )
            writer.writeheader()
            writer.writerows(rows)

        def report(label, runs):
            damages = [r["damage"] for r in runs]

            print(
                f"{label}: "
                f"n={len(runs)} "
                f"mean={mean(damages):,.1f} "
                f"median={median(damages):,.1f} "
                f"max={max(damages):,} "
                f"SD={pstdev(damages):,.1f} "
                f"survival={mean(r['survived'] for r in runs)*100:.1f}% "
                f"actions={mean(r['player_actions'] for r in runs):.2f} "
                f"fatal={sum(r['fatal'] for r in runs)} "
                f"jackpot={sum(r['jackpot'] for r in runs)}"
            )

        print("\n========== CONDITION RANKING ==========")

        for r in (0, 10, 100, 500, 1000):
            for gear_name, *_ in gears:
                print(f"\n--- r={r} gear={gear_name} ---")

                candidates = [
                    (key[2], runs)
                    for key, runs in groups.items()
                    if key[:2] == (r, gear_name)
                ]

                candidates.sort(
                    key=lambda item: mean(
                        x["damage"] for x in item[1]
                    ),
                    reverse=True,
                )

                for rank, (name, runs) in enumerate(
                    candidates[:10], 1
                ):
                    report(f"{rank}. {name}", runs)

                baseline_key = "|".join(sorted(baseline))

                report(
                    "BASELINE",
                    groups[(r, gear_name, baseline_key)],
                )

        overall = defaultdict(list)

        for row in rows:
            overall[row["buffs"]].append(row)

        ranked = sorted(
            overall.items(),
            key=lambda item: mean(
                r["damage"] for r in item[1]
            ),
            reverse=True,
        )

        print("\n========== OVERALL TOP 5 ==========")

        for rank, (name, runs) in enumerate(ranked[:10], 1):
            report(f"{rank}. {name}", runs)

        print("\n========== COMPLETE ==========")
        print("戦闘数:", len(rows))
        print("バフ構成数:", len(buff_sets))
        print("条件別グループ数:", len(groups))
        print(
            "ダメージ上限到達:",
            sum(r["damage"] == 10**12 for r in rows),
        )
        print("戦闘中のDB更新なし: OK")
        print("レイドHPのDB保持: OK")
        print("N2-F補正確認: OK")
        print(
            "実行時間:",
            round(time.perf_counter() - start, 2),
            "秒",
        )
        print("CSV:", output.resolve())
