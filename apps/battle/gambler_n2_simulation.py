"""複数成長パターンによるギャンブラー最終候補検証。"""

import csv
import os

from fractions import Fraction
from pathlib import Path
from unittest.mock import patch

from django.db import transaction

from apps.battle import gambler_g1_simulation as g1
from apps.battle.engine import character_stats
from apps.battle.engine.gambler_balance import GamblerRatios
from apps.battle.gambler_equipment_balance import D3_PROFILES
from apps.battle.gambler_simulation_full import BASE_SEED


BALANCE_PROFILES = (
    ("D", 0.80),
    ("E", 0.90),
    ("F", 1.00),
)

CONVERSION_PERCENT = Fraction(1, 4)


class GamblerN2SimulationTests(
    g1.GamblerG1SimulationTests
):

    hp_percent = 0
    growth_profile = 0

    def create_profile(
        self, character, reincarnations, seed
    ):
        return super().create_profile(
            character,
            reincarnations,
            seed + self.growth_profile,
        )

    def run_battle(
        self, a, b, seed, reverse=False
    ):
        return super().run_battle(
            a,
            b,
            seed=seed + self.growth_profile * 10000,
            reverse=reverse,
        )

    def test_gambler_simulation(self):

        smoke = os.environ.get("GAMBLER_SMOKE") == "1"
        suffix = "_smoke" if smoke else ""

        profile_count = 2 if smoke else 5

        source = Path(
            f"gambler_g1_base{suffix}.csv"
        )

        output_dir = Path(
            "local_simulation/gambler/2026-12-08/csv"
        )

        output_dir.mkdir(
            parents=True,
            exist_ok=True,
        )

        original_data = (
            source.read_bytes()
            if source.exists()
            else None
        )

        self.hp_percent = 0
        grand_total = 0

        try:

            for label, attack in BALANCE_PROFILES:

                plan = f"N2-{label}"

                ratios = GamblerRatios(
                    attack,
                    1.25,
                    1.25,
                )

                all_rows = []

                for profile in range(profile_count):

                    self.growth_profile = profile

                    print(
                        f"\\n===== {plan} =====",
                        flush=True,
                    )

                    print(
                        f"成長パターン: "
                        f"{profile + 1}/{profile_count}",
                        flush=True,
                    )

                    with transaction.atomic():

                        with patch.object(
                            character_stats,
                            "GAMBLER_EQUIPMENT_LUCK_CONVERSION_PERCENT",
                            CONVERSION_PERCENT,
                        ), patch.dict(
                            D3_PROFILES,
                            {plan: ratios},
                        ), patch.object(
                            g1,
                            "DIAGNOSIS_PLANS",
                            (plan,),
                        ):

                            g1.GamblerG1BaseTests.test_gambler_simulation(
                                self
                            )

                        transaction.set_rollback(True)

                    with source.open(
                        encoding="utf-8-sig"
                    ) as stream:

                        rows = list(csv.DictReader(stream))

                    for row in rows:

                        r = int(row["reincarnations"])

                        row["growth_profile"] = profile

                        row["growth_seed"] = (
                            BASE_SEED
                            + r * 100
                            + profile
                        )

                        row["battle_seed_offset"] = (
                            profile * 10000
                        )

                        row["conversion_percent"] = "0.25"

                        all_rows.append(row)

                    trials = sum(
                        int(row["trials"])
                        for row in rows
                    )

                    self.assertEqual(
                        trials,
                        140 if smoke else 3500,
                    )

                    grand_total += trials

                    print(
                        f"累計: {grand_total}戦",
                        flush=True,
                    )

                destination = output_dir / (
                    f"gambler_n2_{label}{suffix}.csv"
                )

                with destination.open(
                    "w",
                    encoding="utf-8-sig",
                    newline="",
                ) as stream:

                    writer = csv.DictWriter(
                        stream,
                        fieldnames=list(all_rows[0]),
                    )

                    writer.writeheader()
                    writer.writerows(all_rows)

                total = sum(
                    int(row["trials"])
                    for row in all_rows
                )

                wins = sum(
                    int(row["wins"])
                    for row in all_rows
                )

                losses = sum(
                    int(row["losses"])
                    for row in all_rows
                )

                draws = sum(
                    int(row["draws"])
                    for row in all_rows
                )

                self.assertEqual(
                    total,
                    profile_count * (
                        140 if smoke else 3500
                    ),
                )

                self.assertEqual(
                    total,
                    wins + losses + draws,
                )

                print(f"\\n===== {plan} COMPLETE =====")
                print(f"戦闘数: {total}")
                print(f"勝利: {wins}")
                print(f"敗北: {losses}")
                print(f"引分: {draws}")
                print(f"勝率: {wins / total * 100:.2f}%")
                print(f"保存完了: {destination}")

            self.assertEqual(
                grand_total,
                840 if smoke else 52500,
            )

        finally:

            self.growth_profile = 0
            self.hp_percent = 0

            if original_data is not None:
                source.write_bytes(original_data)

            elif source.exists():
                source.unlink()

        print("\\n===== N2 ALL COMPLETE =====")
        print(f"総戦闘数: {grand_total}")
        print(f"成長パターン数: {profile_count}")
        print("LUK変換率: 0.25%")
        print("行動速度補正: 1.25")
        print("防御補正: 1.25")
        print("HP加算: なし")
        print("本番コード: 変更なし")
