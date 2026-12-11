import csv
import os
import random
import time
from pathlib import Path

from django.db import connection

from apps.battle.models import Enemy
from apps.battle.services import BattleEngine
from apps.battle.balance_stage5 import NATIVE
from apps.battle.boss_simulation import seeded_random
from apps.battle.engine.character_stats import (
    GAMBLER_EQUIPMENT_LUCK_CONVERSION_PERCENT,
)
from apps.battle.engine.gambler_balance import (
    get_character_gambler_ratios,
)
from apps.battle.gambler_equipment_simulation import (
    GamblerEquipmentSimulationTests,
)
from apps.battle.gambler_simulation_full import BASE_SEED
from apps.battle.test_gambler_simulation_smoke import (
    JOBS,
    GAMBLER_TACTICS,
)


GEAR_PROFILES = (
    ("none", None, 0, "none"),
    ("F0", "F", 0, "specialized"),
    ("C6", "C", 6, "specialized"),
    ("S12", "S", 12, "specialized"),
    ("S42", "S", 42, "specialized"),
)


class GamblerPvESimulationTests(
    GamblerEquipmentSimulationTests
):

    def test_gambler_simulation(self):

        self.assertTrue(
            str(connection.settings_dict["NAME"])
            .startswith("test_"),
            "テスト専用DB以外での実行は禁止",
        )

        self.assertEqual(
            GAMBLER_EQUIPMENT_LUCK_CONVERSION_PERCENT,
            0.25,
        )

        smoke = os.environ.get("GAMBLER_SMOKE", "1") == "1"

        reincarnations = (
            (0, 1000) if smoke
            else (0, 10, 100, 500, 1000)
        )

        gears = (
            (GEAR_PROFILES[0], GEAR_PROFILES[-1])
            if smoke else GEAR_PROFILES
        )

        floors = (
            (1, 7, 12) if smoke
            else tuple(range(1, 13))
        )

        profiles = int(os.environ.get(
            "GAMBLER_PVE_PROFILES",
            "1" if smoke else "5",
        ))
        trials = int(os.environ.get(
            "GAMBLER_PVE_TRIALS",
            "2" if smoke else "10",
        ))

        self.assertTrue(1 <= profiles <= 10)
        self.assertTrue(1 <= trials <= 100)

        encounters = ("normal1", "normal2", "normal3", "boss")

        characters = {
            job: self.create_character(job)
            for job in JOBS
        }

        self.assertEqual(len(characters), 8)

        for job, character in characters.items():
            self.set_tactics(
                character,
                GAMBLER_TACTICS
                if job == "gambler"
                else NATIVE[job]["B"],
            )

        output_dir = Path(
            "local_simulation/gambler/2026-12-09/csv"
        )
        output_dir.mkdir(parents=True, exist_ok=True)

        output = output_dir / (
            "gambler_pve_smoke.csv"
            if smoke else "gambler_pve_full.csv"
        )

        fields = [
            "reincarnations",
            "growth_profile",
            "equipment_profile",
            "job",
            "floor",
            "encounter",
            "trial",
            "seed",
            "enemies",
            "winner",
            "enemy_hp_removed",
            "enemy_hp_removed_percent",
            "player_hp",
            "player_hp_percent",
            "player_mp",
            "player_mp_percent",
            "player_stamina",
            "player_actions",
            "enemy_actions",
            "total_actions",
            "all_in_used",
            "fatal",
            "jackpot",
            "self_damage",
            "simultaneous_death",
            "attack_ratio",
            "initiative_ratio",
            "defense_ratio",
        ]

        resume = os.environ.get("GAMBLER_PVE_RESUME") == "1"
        completed = set()
        key_fields = (
            "reincarnations", "growth_profile",
            "equipment_profile", "job",
            "floor", "encounter", "trial",
        )

        if resume:
            self.assertFalse(smoke)
            self.assertEqual(profiles, 5)
            self.assertEqual(trials, 10)

            original = output_dir / "gambler_pve_full.csv"
            self.assertTrue(original.is_file())

            with original.open(
                encoding="utf-8-sig", newline=""
            ) as existing:
                for row in csv.DictReader(existing):
                    key = tuple(row[k] for k in key_fields)
                    self.assertNotIn(key, completed)
                    completed.add(key)

            self.assertEqual(len(completed), 444480)

            output = output_dir / "gambler_pve_resume.csv"
            self.assertFalse(
                output.exists(),
                "再開CSVが既に存在します。上書き禁止",
            )

        total = 0
        start = time.perf_counter()
        remaining = 35520 if resume else (
            len(reincarnations) * profiles * len(gears)
            * len(floors) * len(encounters)
            * trials * len(characters)
        )

        print(f"再開モード: {resume}", flush=True)
        print(f"保存済み: {len(completed)}戦", flush=True)
        print(f"今回の予定: {remaining}戦", flush=True)

        def reject_writes(
            execute, sql, params, many, context
        ):
            if not sql.lstrip().upper().startswith("SELECT"):
                raise AssertionError(
                    f"戦闘中のDB更新を検出: {sql}"
                )
            return execute(sql, params, many, context)

        with output.open(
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

            for r in reincarnations:
                if resume and r != 1000:
                    continue

                for profile in range(profiles):
                    if resume and profile < 3:
                        continue

                    growth_seed = BASE_SEED + r * 100 + profile

                    for job, character in characters.items():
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

                        for floor in floors:

                            if (
                                resume
                                and profile == 3
                                and gear_name == "none"
                                and floor <= 9
                            ):
                                continue

                            candidates = list(
                                Enemy.objects.filter(
                                    floor=floor,
                                    is_boss=False,
                                ).order_by("id")
                            )

                            boss = Enemy.objects.filter(
                                floor=floor,
                                is_boss=True,
                            ).order_by("id").first()

                            self.assertEqual(len(candidates), 3)
                            self.assertIsNotNone(boss)

                            for encounter_index, encounter in enumerate(
                                encounters
                            ):
                                for trial in range(trials):

                                    seed = (
                                        BASE_SEED
                                        + r * 1000000
                                        + profile * 100000
                                        + floor * 1000
                                        + encounter_index * 100
                                        + trial
                                    )

                                    if encounter == "boss":
                                        enemies = [boss]
                                    else:
                                        count = int(encounter[-1])
                                        enemies = random.Random(
                                            seed
                                        ).sample(candidates, count)

                                    for job, character in characters.items():

                                        key = tuple(map(str, (
                                            r, profile, gear_name,
                                            job, floor, encounter, trial,
                                        )))

                                        if key in completed:
                                            continue

                                        with seeded_random(seed):
                                            with connection.execute_wrapper(
                                                reject_writes
                                            ):
                                                engine = BattleEngine(
                                                    character,
                                                    enemies,
                                                    floor=floor,
                                                )

                                                player = engine.player_combatant

                                                self.assertEqual(
                                                    player.hp,
                                                    player.max_hp,
                                                )
                                                self.assertEqual(
                                                    player.mp,
                                                    player.max_mp,
                                                )

                                                if job == "gambler":
                                                    self.assertEqual(
                                                        engine.gambler_ratios,
                                                        get_character_gambler_ratios(
                                                            character
                                                        ),
                                                    )

                                                initial_enemy_hp = sum(
                                                    e.hp
                                                    for e in engine.enemy_combatants
                                                )

                                                result = engine.run()

                                        remaining_enemy_hp = sum(
                                            max(0, e.hp)
                                            for e in engine.enemy_combatants
                                        )

                                        removed = (
                                            initial_enemy_hp
                                            - remaining_enemy_hp
                                        )

                                        timeline = result["timeline"]
                                        logs = result["logs"]

                                        ratios = getattr(
                                            engine,
                                            "gambler_ratios",
                                            None,
                                        )

                                        self.assertIn(
                                            result["winner"],
                                            ("player", "enemy", "draw"),
                                        )

                                        writer.writerow({
                                            "reincarnations": r,
                                            "growth_profile": profile,
                                            "equipment_profile": gear_name,
                                            "job": job,
                                            "floor": floor,
                                            "encounter": encounter,
                                            "trial": trial,
                                            "seed": seed,
                                            "enemies": "|".join(
                                                e.name for e in enemies
                                            ),
                                            "winner": result["winner"],
                                            "enemy_hp_removed": removed,
                                            "enemy_hp_removed_percent": (
                                                removed * 100 / initial_enemy_hp
                                            ),
                                            "player_hp": player.hp,
                                            "player_hp_percent": (
                                                player.hp * 100 / player.max_hp
                                            ),
                                            "player_mp": player.mp,
                                            "player_mp_percent": (
                                                player.mp * 100 / player.max_mp
                                                if player.max_mp else 0
                                            ),
                                            "player_stamina": getattr(
                                                player, "stamina", ""
                                            ),
                                            "player_actions": sum(
                                                t["side"] == "player"
                                                for t in timeline
                                            ),
                                            "enemy_actions": sum(
                                                t["side"] == "enemy"
                                                for t in timeline
                                            ),
                                            "total_actions": len(timeline),
                                            "all_in_used": int(getattr(
                                                engine,
                                                "gambler_all_in_used",
                                                False,
                                            )),
                                            "fatal": int(getattr(
                                                engine,
                                                "gambler_all_in_fatal",
                                                False,
                                            )),
                                            "jackpot": int(any(
                                                "JACKPOT" in log
                                                for log in logs
                                            )),
                                            "self_damage": int(any(
                                                "自傷ダメージ" in log
                                                for log in logs
                                            )),
                                            "simultaneous_death": int(
                                                player.hp <= 0
                                                and remaining_enemy_hp == 0
                                            ),
                                            "attack_ratio": (
                                                ratios.attack if ratios else ""
                                            ),
                                            "initiative_ratio": (
                                                ratios.initiative if ratios else ""
                                            ),
                                            "defense_ratio": (
                                                ratios.defense if ratios else ""
                                            ),
                                        })

                                        total += 1

                            stream.flush()

                            print(
                                f"回帰={r} 育成={profile} "
                                f"装備={gear_name} 階層={floor} "
                                f"累計={total}/{remaining}戦 "
                                f"進捗={total/remaining*100:.2f}% "
                                f"残り約={(time.perf_counter()-start)/max(1,total)*(remaining-total)/60:.1f}分 "
                                f"経過={time.perf_counter()-start:.2f}秒",
                                flush=True,
                            )

        expected = (
            len(reincarnations)
            * profiles
            * len(gears)
            * len(floors)
            * len(encounters)
            * trials
            * len(characters)
        )

        self.assertEqual(
            total + len(completed), expected
        )
        self.assertEqual(total, remaining)

        print("\n===== COMPLETE =====")
        print(f"戦闘数: {total}")
        print(f"実行時間: {time.perf_counter()-start:.2f}秒")
        print(f"CSV: {output.resolve()}")
        print("N2-F正式補正を使用: OK")
        print("LUK変換率0.25%: OK")
        print("HP追加補正なし")
        print("戦闘中のDB更新なし: OK")
