"""N2-Fの本番実装と従来検証結果の再現性確認。"""

import csv
import os

from pathlib import Path
from unittest.mock import patch

from django.db import transaction

from apps.battle import gambler_g1_simulation as g1
from apps.battle.engine import character_stats
from apps.battle.engine.gambler_balance import (
    GamblerRatios,
    GAMBLER_EQUIPMENT_RATIOS,
)
from apps.battle.gambler_equipment_balance import D3_PROFILES
from apps.battle.gambler_n2_simulation import (
    GamblerN2SimulationTests,
)
from apps.battle.gambler_simulation_full import BASE_SEED


class GamblerN2ReproductionTests(GamblerN2SimulationTests):

    production_mode = False

    def run_battle(self, a, b, seed, reverse=False):

        # HP補正の差し替えも行わず、
        # 通常の戦闘実行処理を直接使用する。
        return g1.GamblerG1BaseTests.run_battle(
            self,
            a,
            b,
            seed=seed + self.growth_profile * 10000,
            reverse=reverse,
        )

    def test_gambler_simulation(self):

        smoke = os.environ.get("GAMBLER_SMOKE") == "1"
        suffix = "_smoke" if smoke else ""
        profile_count = 2 if smoke else 5
        expected = 280 if smoke else 17500

        output_dir = Path(
            "local_simulation/gambler/2026-12-08/csv"
        )

        reference = output_dir / (
            f"gambler_n2_F{suffix}.csv"
        )

        self.assertTrue(
            reference.exists(),
            f"比較元CSVがありません: {reference}",
        )

        with reference.open(
            encoding="utf-8-sig"
        ) as stream:
            reference_rows = list(csv.DictReader(stream))

        source = Path(
            f"gambler_g1_base{suffix}.csv"
        )

        original_data = (
            source.read_bytes()
            if source.exists()
            else None
        )

        self.assertEqual(
            character_stats.GAMBLER_EQUIPMENT_LUCK_CONVERSION_PERCENT,
            0.25,
        )

        ratios = GamblerRatios(1.00, 1.25, 1.25)

        self.assertEqual(
            GAMBLER_EQUIPMENT_RATIOS,
            ratios,
        )

        results = {}

        try:

            production_only = (
                os.environ.get(
                    "GAMBLER_PRODUCTION_ONLY"
                ) == "1"
            )

            modes = (
                ("production",)
                if production_only
                else ("legacy", "production")
            )

            for mode in modes:

                self.production_mode = (
                    mode == "production"
                )

                all_rows = []

                for profile in range(profile_count):

                    self.growth_profile = profile

                    print(
                        f"\n===== {mode}: "
                        f"profile {profile + 1}/{profile_count} =====",
                        flush=True,
                    )

                    with transaction.atomic():

                        with patch.dict(
                            D3_PROFILES,
                            {"N2-F": ratios},
                        ), patch.object(
                            g1,
                            "DIAGNOSIS_PLANS",
                            ("N2-F",),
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

                        row["growth_profile"] = str(profile)
                        row["growth_seed"] = str(
                            BASE_SEED + r * 100 + profile
                        )
                        row["battle_seed_offset"] = str(
                            profile * 10000
                        )
                        row["conversion_percent"] = "0.25"

                        all_rows.append(row)

                total = sum(
                    int(row["trials"])
                    for row in all_rows
                )

                self.assertEqual(total, expected)

                destination = output_dir / (
                    f"gambler_n2_reproduction_{mode}{suffix}.csv"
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

                results[mode] = all_rows

                print(f"\n保存完了: {destination}")
                print(f"戦闘数: {total}")

            self.assertEqual(
                sum(int(r["trials"]) for r in reference_rows),
                expected,
            )

            def row_key(row):
                return (
                    row["growth_profile"],
                    row["reincarnations"],
                    row["equipment_profile"],
                    row["opponent"],
                )

            def indexed(rows):
                result = {
                    row_key(row): row
                    for row in rows
                }
                self.assertEqual(len(result), len(rows))
                return result

            baseline = indexed(reference_rows)

            fields = (
                "plan",
                "trials",
                "wins",
                "losses",
                "draws",
                "win_rate",
                "character_luck",
                "equipment_luck",
                "attack_ratio",
                "initiative_ratio",
                "defense_ratio",
                "first_action_decisions",
                "average_actions",
                "average_ticks",
                "all_in_used",
                "fatal",
                "jackpot",
                "growth_seed",
                "battle_seed_offset",
                "conversion_percent",
            )

            float_fields = {
                "win_rate",
                "character_luck",
                "equipment_luck",
                "attack_ratio",
                "initiative_ratio",
                "defense_ratio",
                "average_actions",
                "average_ticks",
                "conversion_percent",
            }

            for mode, rows in results.items():

                actual = indexed(rows)

                self.assertEqual(
                    set(baseline),
                    set(actual),
                )

                differences = []

                for key, old in baseline.items():

                    new = actual[key]

                    for field in fields:

                        if field in float_fields:
                            matched = abs(
                                float(old[field])
                                - float(new[field])
                            ) <= 1e-9
                        else:
                            matched = (
                                old[field] == new[field]
                            )

                        if not matched:
                            differences.append(
                                (key, field, old[field], new[field])
                            )

                print(f"\n===== {mode} COMPARISON =====")
                print(f"比較行数: {len(baseline)}")
                print(f"比較戦闘数: {expected}")
                print(f"不一致項目数: {len(differences)}")

                for difference in differences[:30]:
                    print(difference)

                self.assertFalse(
                    differences,
                    f"{mode}: 保存済み結果と不一致",
                )

            print("\n===== REPRODUCTION COMPLETE =====")
            if "legacy" in results:
                print("従来検証モード: 一致")
            else:
                print("従来検証モード: 実行省略")
            print("本番モード: 一致")
            print(
                f"新規実行戦闘数: "
                f"{expected * len(results)}"
            )
            print("HP加算: なし")
            print("LUK変換率: 0.25%")
            print("保存済み比較元CSV: 変更なし")

        finally:

            self.production_mode = False
            self.growth_profile = 0

            if original_data is not None:
                source.write_bytes(original_data)

            elif source.exists():
                source.unlink()
