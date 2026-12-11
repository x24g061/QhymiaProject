import csv
import os
import random
import time
from pathlib import Path
from collections import Counter, defaultdict

from django.db import connection

from apps.battle.models import Enemy
from apps.battle.services import BattleEngine
from apps.battle.boss_simulation import seeded_random
from apps.battle.gambler_simulation_full import BASE_SEED
from apps.battle.gambler_pve_simulation import (
    GamblerPvESimulationTests,
    GEAR_PROFILES,
    GAMBLER_TACTICS,
)
from apps.battle.engine.character_stats import (
    GAMBLER_EQUIPMENT_LUCK_CONVERSION_PERCENT,
)
from apps.battle.engine.gambler_balance import (
    get_character_gambler_ratios,
)


class GamblerPvETacticsTests(GamblerPvESimulationTests):

    def test_gambler_simulation(self):
        self.assertTrue(
            str(connection.settings_dict["NAME"])
            .startswith("test_")
        )

        self.assertEqual(
            GAMBLER_EQUIPMENT_LUCK_CONVERSION_PERCENT,
            0.25,
        )

        smoke = os.environ.get(
            "GAMBLER_SMOKE", "1"
        ) == "1"

        reincarnations = (
            (0, 1000) if smoke
            else (0, 10, 100, 500, 1000)
        )

        gears = (
            (GEAR_PROFILES[0], GEAR_PROFILES[-1])
            if smoke else GEAR_PROFILES
        )

        floors = (1,) if smoke else (1, 6, 9, 12)
        profiles = 1 if smoke else 2
        trials = 1 if smoke else 5

        encounters = (
            "normal1", "normal2", "normal3", "boss"
        )

        self.assertEqual(
            GAMBLER_TACTICS[-1][0], "all_in"
        )

        tactics = {
            "A": GAMBLER_TACTICS,
            "B": GAMBLER_TACTICS[:-1],
        }

        expected = (
            len(reincarnations)
            * len(gears)
            * len(floors)
            * profiles
            * trials
            * len(encounters)
            * len(tactics)
        )

        self.assertEqual(
            expected, 32 if smoke else 8000
        )

        print(f"スモークモード: {smoke}", flush=True)
        print(f"予定戦闘数: {expected}", flush=True)

        character = self.create_character("gambler")

        output_dir = Path(
            "local_simulation/gambler/2026-12-10/csv"
        )
        output_dir.mkdir(parents=True, exist_ok=True)

        output = output_dir / (
            "gambler_pve_tactics_smoke.csv"
            if smoke else "gambler_pve_tactics_full.csv"
        )

        self.assertFalse(
            output.exists(),
            f"既存CSVの上書きは禁止: {output}",
        )

        fields = [
            "reincarnations",
            "growth_profile",
            "equipment_profile",
            "floor",
            "encounter",
            "trial",
            "seed",
            "tactics",
            "winner",
            "all_in_used",
            "fatal",
            "jackpot",
            "self_damage",
            "player_hp_percent",
            "player_mp_percent",
            "player_actions",
            "enemy_actions",
            "enemy_hp_removed_percent",
        ]

        def reject_writes(
            execute, sql, params, many, context
        ):
            if not sql.lstrip().upper().startswith("SELECT"):
                raise AssertionError(
                    f"戦闘中のDB更新: {sql}"
                )

            return execute(
                sql, params, many, context
            )

        stats = defaultdict(Counter)
        paired = Counter()
        total = 0
        start = time.perf_counter()

        with output.open(
            "x", encoding="utf-8-sig", newline=""
        ) as stream:

            writer = csv.DictWriter(
                stream,
                fieldnames=fields,
                lineterminator="\n",
            )
            writer.writeheader()

            for r in reincarnations:
                for profile in range(profiles):

                    self.equip_profile(
                        character, None, 0, "none"
                    )

                    self.create_profile(
                        character,
                        r,
                        BASE_SEED + r * 100 + profile,
                    )

                    for gear_name, rank, level, mode in gears:

                        self.equip_profile(
                            character, rank, level, mode
                        )

                        for floor in floors:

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

                            for ei, encounter in enumerate(encounters):
                                for trial in range(trials):

                                    seed = (
                                        BASE_SEED
                                        + r * 1000000
                                        + profile * 100000
                                        + floor * 1000
                                        + ei * 100
                                        + trial
                                    )

                                    enemies = (
                                        [boss]
                                        if encounter == "boss"
                                        else random.Random(seed).sample(
                                            candidates,
                                            int(encounter[-1]),
                                        )
                                    )

                                    outcomes = {}

                                    for label, preset in tactics.items():

                                        self.set_tactics(
                                            character, preset
                                        )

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
                                                    player.hp, player.max_hp
                                                )
                                                self.assertEqual(
                                                    player.mp, player.max_mp
                                                )
                                                self.assertEqual(
                                                    engine.gambler_ratios,
                                                    get_character_gambler_ratios(
                                                        character
                                                    ),
                                                )

                                                initial_hp = sum(
                                                    e.hp
                                                    for e in engine.enemy_combatants
                                                )

                                                result = engine.run()

                                        winner = result["winner"]
                                        self.assertIn(
                                            winner,
                                            ("player", "enemy", "draw"),
                                        )

                                        used = int(getattr(
                                            engine,
                                            "gambler_all_in_used",
                                            False,
                                        ))

                                        fatal = int(getattr(
                                            engine,
                                            "gambler_all_in_fatal",
                                            False,
                                        ))

                                        jackpot = int(any(
                                            "JACKPOT" in log
                                            for log in result["logs"]
                                        ))

                                        self_damage = int(any(
                                            "自傷ダメージ" in log
                                            for log in result["logs"]
                                        ))

                                        if label == "B":
                                            self.assertEqual(used, 0)
                                            self.assertEqual(fatal, 0)

                                        remaining_hp = sum(
                                            max(0, e.hp)
                                            for e in engine.enemy_combatants
                                        )

                                        row = {
                                            "reincarnations": r,
                                            "growth_profile": profile,
                                            "equipment_profile": gear_name,
                                            "floor": floor,
                                            "encounter": encounter,
                                            "trial": trial,
                                            "seed": seed,
                                            "tactics": label,
                                            "winner": winner,
                                            "all_in_used": used,
                                            "fatal": fatal,
                                            "jackpot": jackpot,
                                            "self_damage": self_damage,
                                            "player_hp_percent":
                                                player.hp * 100 / player.max_hp,
                                            "player_mp_percent":
                                                player.mp * 100 / player.max_mp
                                                if player.max_mp else 0,
                                            "player_actions": sum(
                                                t["side"] == "player"
                                                for t in result["timeline"]
                                            ),
                                            "enemy_actions": sum(
                                                t["side"] == "enemy"
                                                for t in result["timeline"]
                                            ),
                                            "enemy_hp_removed_percent":
                                                (initial_hp - remaining_hp)
                                                * 100 / initial_hp,
                                        }

                                        writer.writerow(row)

                                        groups = (
                                            ("all", label),
                                            ("encounter", encounter, label),
                                            ("gear", gear_name, label),
                                            ("reincarnation", r, label),
                                            ("floor", floor, label),
                                            ("matrix", r, gear_name, label),
                                        )

                                        for key in groups:
                                            s = stats[key]
                                            s["total"] += 1
                                            s[winner] += 1

                                            for field in (
                                                "all_in_used",
                                                "fatal",
                                                "jackpot",
                                                "self_damage",
                                                "player_actions",
                                                "enemy_actions",
                                                "player_hp_percent",
                                                "player_mp_percent",
                                                "enemy_hp_removed_percent",
                                            ):
                                                s[field] += row[field]

                                        outcomes[label] = winner
                                        total += 1

                                    paired[
                                        outcomes["A"],
                                        outcomes["B"],
                                    ] += 1

                            stream.flush()

                            elapsed = time.perf_counter() - start
                            eta = elapsed / total * (expected - total)

                            print(
                                f"回帰={r} 育成={profile} "
                                f"装備={gear_name} 階層={floor} "
                                f"進捗={total}/{expected} "
                                f"({total/expected*100:.2f}%) "
                                f"残り約={eta/60:.1f}分",
                                flush=True,
                            )

        self.assertEqual(total, expected)
        self.assertEqual(sum(paired.values()), expected // 2)

        def report(group):
            a = stats[group + ("A",)]
            b = stats[group + ("B",)]

            self.assertEqual(a["total"], b["total"])

            wa = a["player"] * 100 / a["total"]
            wb = b["player"] * 100 / b["total"]

            print(
                f"{group}: "
                f"A={wa:.2f}% "
                f"B={wb:.2f}% "
                f"差={wb-wa:+.2f}pt "
                f"各{a['total']}戦"
            )

            for label, s in (("A", a), ("B", b)):
                print(
                    f"  {label}: "
                    f"勝={s['player']} "
                    f"敗={s['enemy']} "
                    f"分={s['draw']} "
                    f"ALL_IN={s['all_in_used']} "
                    f"即死={s['fatal']} "
                    f"JACKPOT={s['jackpot']} "
                    f"自傷={s['self_damage']} "
                    f"平均行動={s['player_actions']/s['total']:.2f} "
                    f"平均HP={s['player_hp_percent']/s['total']:.2f}% "
                    f"平均MP={s['player_mp_percent']/s['total']:.2f}%"
                )

        print("\n========== OVERALL ==========")
        report(("all",))

        print("\n========== DETAILS ==========")
        for key in stats:
            if key[0] != "all" and key[-1] == "A":
                report(key[:-1])

        print("\n========== PAIRED RESULTS ==========")
        for key, count in sorted(paired.items()):
            print(f"A={key[0]} B={key[1]}: {count}")

        print("\n========== COMPLETE ==========")
        print(f"戦闘数: {total}")
        print(f"実行時間: {time.perf_counter()-start:.2f}秒")
        print(f"CSV: {output.resolve()}")
        print("オールイン除外確認: OK")
        print("戦闘中のDB更新なし: OK")
