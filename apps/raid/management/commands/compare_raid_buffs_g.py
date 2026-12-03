"""レイド専用バフの性能比較。隔離DB専用。"""

import ast
import csv
import uuid

from pathlib import Path
from collections import defaultdict
from unittest.mock import patch

from django.core.management.base import (
    BaseCommand,
    CommandError,
)
from django.db import connection
from django.test.utils import (
    setup_databases,
    teardown_databases,
)

from apps.battle import simulation_v2 as sim
from apps.raid import simulation as raid
from apps.raid.buffs import (
    RAID_BUFFS,
    get_raid_buff_effects,
)
from apps.raid.services import summon_raid_boss
from apps.raid.simulation_buff_g import RaidBuffGEngine


MODES = {
    "G0": (150, 100, 60),
    "G1": (150, 100, 60),
    "G2": (150, 100, 60),
    "G3": (150, 100, 60),
}

TARGETS = (200, 2000, 10000, 85000)


def adjusted_effects(buff_codes, mode):

    effects = get_raid_buff_effects(buff_codes)

    damage, defense, critical = MODES[mode]

    if "limit_break" in buff_codes:
        effects["damage_percent"] = damage

    if "abyss_eye" in buff_codes:
        effects["defense_ignore_percent"] = defense

    if "fortune" in buff_codes:
        effects["critical_rate_bonus"] = critical

    return effects


def load_shortlist(path):

    groups = defaultdict(list)

    with Path(path).open(
        encoding="utf-8-sig"
    ) as source:

        for row in csv.DictReader(source):

            stage = int(row["target_stage"])
            phase = int(row["phase"])

            if stage not in TARGETS:
                continue

            if phase not in (1, 5):
                continue

            if row["parts"] != "intact":
                continue

            buffs = tuple(
                ast.literal_eval(row["buffs"])
            )

            row["buffs"] = buffs
            row["mean_damage"] = float(
                row["mean_damage"]
            )

            groups[
                (stage, row["job"], phase)
            ].append(row)

    shortlist = {}

    for key, rows in groups.items():

        ranked = sorted(
            rows,
            key=lambda r: r["mean_damage"],
            reverse=True,
        )

        if len(ranked) != 84:
            raise CommandError(
                f"元データ条件数が不正: {key}"
            )

        selected = {
            row["buffs"] for row in ranked[:3]
        }

        # 各バフを含む最強構成を確保
        for buff in RAID_BUFFS:

            candidate = next(
                row for row in ranked
                if buff in row["buffs"]
            )

            selected.add(candidate["buffs"])

        # 限界突破を使用しない最強構成
        candidate = next(
            row for row in ranked
            if "limit_break" not in row["buffs"]
        )

        selected.add(candidate["buffs"])

        # 強化対象の2種類を含む構成を追加
        for row in ranked:

            if (
                "godspeed" in row["buffs"]
                and "fortune" in row["buffs"]
            ):

                selected.add(row["buffs"])

        shortlist[key] = sorted(selected)

    if len(shortlist) != 56:
        raise CommandError(
            "元データの育成・職業条件が不足"
        )

    return shortlist


class Command(BaseCommand):

    requires_system_checks = []

    def add_arguments(self, parser):

        parser.add_argument(
            "--isolated-test-db",
            action="store_true",
        )

        parser.add_argument(
            "--source",
            required=True,
        )

        parser.add_argument(
            "--output",
            required=True,
        )

        parser.add_argument(
            "--trials",
            type=int,
            default=10,
        )

        parser.add_argument(
            "--plan",
            action="store_true",
        )

    def handle(self, *args, **options):

        raise CommandError(
            "旧バランス比較コマンドは停止されています。"
            "現在の正式エンジンでは過去の比較条件を"
            "正確に再現できません。"
            "simulate_raid または "
            "simulate_raid_strategy を使用してください。"
        )


        if not options["isolated_test_db"]:
            raise CommandError(
                "隔離DB指定が必須です"
            )

        if connection.vendor != "postgresql":
            raise CommandError(
                "PostgreSQL専用です"
            )

        trials = options["trials"]

        if not 1 <= trials <= 100:
            raise CommandError(
                "試行回数は1～100"
            )

        shortlist = load_shortlist(
            options["source"]
        )

        profiles = list(
            raid.select_profiles(TARGETS)
        )

        total = (
            sum(
                len(v)
                for v in shortlist.values()
            )
            * len(MODES)
            * trials
        )

        print(
            f"profiles={len(profiles)} "
            f"modes={len(MODES)} "
            f"battles={total}",
            flush=True,
        )

        if options["plan"]:
            return

        output = Path(options["output"])

        if output.exists():
            raise CommandError(
                "既存結果は上書きしません"
            )

        name = (
            "test_qhymia_simv2_"
            + uuid.uuid4().hex
        )

        previous = connection.settings_dict[
            "TEST"
        ].get("NAME")

        old_config = None
        completed = 0

        try:

            with connection._nodb_cursor() as cursor:

                cursor.execute(
                    "SELECT 1 FROM pg_database "
                    "WHERE datname = %s",
                    [name],
                )

                if cursor.fetchone():
                    raise CommandError(
                        "DB名が衝突しました"
                    )

            connection.settings_dict[
                "TEST"
            ]["NAME"] = name

            old_config = setup_databases(
                verbosity=0,
                interactive=False,
                aliases={"default"},
            )

            with sim.authorized_database(name):

                session = summon_raid_boss(
                    user=None,
                    is_test=True,
                )

                with output.open(
                    "x",
                    newline="",
                    encoding="utf-8-sig",
                ) as destination:

                    writer = None

                    for index, row in enumerate(profiles):

                        character = sim.prepare_profile(
                            row, "B"
                        )

                        for phase in (1, 5):

                            raid.prepare_session(
                                session,
                                phase,
                                "intact",
                            )

                            key = (
                                row["target_stage"],
                                row["job"],
                                phase,
                            )

                            for buffs in shortlist[key]:

                                for mode in MODES:

                                    engine_class = type(
                                        f"RaidEngine{mode}",
                                        (RaidBuffGEngine,),
                                        {"MODE": mode},
                                    )

                                    with patch.object(
                                        raid,
                                        "RaidBattleEngine",
                                        engine_class,
                                    ), patch(
                                        "apps.raid.engine."
                                        "get_raid_buff_effects",
                                        side_effect=lambda codes: (
                                            adjusted_effects(
                                                codes, mode
                                            )
                                        ),
                                    ):

                                        runs = [
                                            raid.measure(
                                                character,
                                                session,
                                                buffs,
                                                20261220 + trial,
                                            )
                                            for trial in range(trials)
                                        ]

                                    result = {
                                        "target_stage": row["target_stage"],
                                        "profile_id": row["profile_id"],
                                        "power": row["power"],
                                        "job": row["job"],
                                        "race": row["race"],
                                        "phase": phase,
                                        "buffs": "+".join(buffs),
                                        "mode": mode,
                                        **raid.summarize(runs),
                                    }

                                    if writer is None:

                                        writer = csv.DictWriter(
                                            destination,
                                            fieldnames=list(result),
                                        )

                                        writer.writeheader()

                                    writer.writerow(result)
                                    destination.flush()

                                    completed += len(runs)

                        print(
                            f"{index+1}/{len(profiles)} "
                            f"profiles; "
                            f"{completed}/{total} battles",
                            flush=True,
                        )

        finally:

            try:

                if old_config is not None:

                    teardown_databases(
                        old_config,
                        verbosity=0,
                    )

            finally:

                connection.settings_dict[
                    "TEST"
                ]["NAME"] = previous

        if completed != total:
            raise CommandError(
                "測定件数が一致しません"
            )

        print(
            "SIMULATION COMPLETE:",
            completed,
            "battles",
        )
