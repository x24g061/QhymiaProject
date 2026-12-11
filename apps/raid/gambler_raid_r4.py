"""レイドにおけるオールイン有無の比較検証。"""

import csv
import time
from collections import defaultdict, Counter
from pathlib import Path
from statistics import mean, median, pstdev

from django.db import connection

from apps.battle import gambler_pve_simulation as pve
from apps.battle.engine.character_stats import (
    GAMBLER_EQUIPMENT_LUCK_CONVERSION_PERCENT,
)

from .services import summon_raid_boss
from .gambler_raid_simulation import (
    GamblerRaidSimulationTests,
    choose_buffs,
)


def select_buffs(r, gear):
    if gear in ("none", "F0", "C6"):
        if r <= 10:
            return (
                "immortal_body",
                "limit_break",
                "soul_echo",
            )

        if r == 100:
            return (
                "immortal_body",
                "life_cycle",
                "limit_break",
            )

    return choose_buffs("gambler")


class GamblerRaidR4Tests(GamblerRaidSimulationTests):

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
            "csv/gambler_raid_r4_tactics.csv"
        )

        output.parent.mkdir(
            parents=True,
            exist_ok=True,
        )

        self.assertFalse(output.exists())

        start = time.perf_counter()

        tactics_a = list(pve.GAMBLER_TACTICS)

        tactics_b = [
            x for x in tactics_a
            if x[0] != "all_in"
        ]

        self.assertEqual(len(tactics_a), 5)
        self.assertEqual(len(tactics_b), 4)

        character = self.create_character("gambler")

        session = summon_raid_boss(
            user=character.user,
            max_hp=10**12,
            is_test=True,
        )

        self.assertEqual(session.max_hp, 10**12)
        self.assertEqual(session.current_hp, 10**12)

        rows = []
        groups = defaultdict(list)
        paired = Counter()

        print("\n========== RAID R4 ==========")
        print("A: ALL_INあり")
        print("B: ALL_INなし")
        print("予定戦闘数: 1000")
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

            for gear_name, rank, level, mode in pve.GEAR_PROFILES:

                self.equip_profile(
                    character, rank, level, mode
                )

                buffs = select_buffs(r, gear_name)

                for trial in range(20):

                    seed = (
                        pve.BASE_SEED
                        + r * 1000000
                        + 20000
                        + trial
                    )

                    pair = {}

                    for code, tactics in (
                        ("A", tactics_a),
                        ("B", tactics_b),
                    ):

                        self.set_tactics(
                            character, tactics
                        )

                        measured = self.measure_raid(
                            character,
                            session,
                            buffs,
                            seed,
                        )

                        if code == "B":
                            self.assertEqual(
                                measured["all_in_used"], 0
                            )
                            self.assertEqual(
                                measured["fatal"], 0
                            )
                            self.assertEqual(
                                measured["jackpot"], 0
                            )

                        row = {
                            "reincarnations": r,
                            "growth_profile": 0,
                            "equipment_profile": gear_name,
                            "job": "gambler",
                            "trial": trial,
                            "seed": seed,
                            "buffs": "|".join(sorted(buffs)),
                            "tactics": code,
                            **measured,
                        }

                        rows.append(row)
                        groups[r, gear_name, code].append(row)
                        pair[code] = row

                    a = pair["A"]["damage"]
                    b = pair["B"]["damage"]

                    outcome = (
                        "B_WIN" if b > a
                        else "A_WIN" if a > b
                        else "TIE"
                    )

                    paired[outcome] += 1

                    if len(rows) % 40 == 0:
                        print(
                            f"[{len(rows)}/1000] "
                            f"r={r} gear={gear_name}",
                            flush=True,
                        )

        self.assertEqual(len(rows), 1000)
        self.assertEqual(len(groups), 50)
        self.assertEqual(sum(paired.values()), 500)

        for runs in groups.values():
            self.assertEqual(len(runs), 20)

        session.refresh_from_db()
        self.assertEqual(session.current_hp, 10**12)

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
            damages = [x["damage"] for x in runs]

            print(
                f"{label}: "
                f"n={len(runs)} "
                f"mean={mean(damages):,.2f} "
                f"median={median(damages):,.2f} "
                f"max={max(damages):,} "
                f"SD={pstdev(damages):,.2f} "
                f"survival={mean(x['survived'] for x in runs)*100:.2f}% "
                f"actions={mean(x['player_actions'] for x in runs):.2f} "
                f"30actions={mean(x['reached_30'] for x in runs)*100:.2f}% "
                f"ALL_IN={sum(x['all_in_used'] for x in runs)} "
                f"fatal={sum(x['fatal'] for x in runs)} "
                f"jackpot={sum(x['jackpot'] for x in runs)}"
            )

        print("\n========== CONDITION SUMMARY ==========")

        ratios = []

        for r in (0, 10, 100, 500, 1000):
            for gear_name, *_ in pve.GEAR_PROFILES:

                print(f"\n--- r={r} gear={gear_name} ---")

                a = groups[r, gear_name, "A"]
                b = groups[r, gear_name, "B"]

                report("A", a)
                report("B", b)

                ad = mean(x["damage"] for x in a)
                bd = mean(x["damage"] for x in b)

                if ad > 0:
                    ratio = bd / ad * 100
                    ratios.append(ratio)
                    print(f"B/A: {ratio:.4f}%")
                else:
                    print("B/A: N/A")

        print("\n========== OVERALL ==========")

        for code in ("A", "B"):
            report(
                code,
                [x for x in rows if x["tactics"] == code],
            )

        if ratios:
            print(
                "equal_condition_ratio:",
                f"{mean(ratios):.4f}%",
                f"(valid={len(ratios)}/25)",
            )

        print("paired:", dict(paired))

        print("\n========== COMPLETE ==========")
        print("戦闘数:", len(rows))
        print("条件別グループ数:", len(groups))
        print(
            "ダメージ上限到達:",
            sum(x["damage"] == 10**12 for x in rows),
        )
        print("戦術BのALL_IN発動なし: OK")
        print("戦闘中のDB更新なし: OK")
        print("レイドHPのDB保持: OK")
        print("N2-F補正確認: OK")
        print(
            "実行時間:",
            round(time.perf_counter() - start, 2),
            "秒",
        )
        print("CSV:", output.resolve())
