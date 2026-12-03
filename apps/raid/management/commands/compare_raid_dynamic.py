"""育成連動型補正の隔離DB比較測定。"""

import uuid
import csv

from pathlib import Path
from statistics import mean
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

from apps.raid.engine import RaidBattleEngine

from apps.raid.simulation_dynamic import (
    DynamicRaidEngine,
)

from apps.raid.services import summon_raid_boss


BUFFS = {
    "physical": (
        "war_god",
        "abyss_eye",
        "limit_break",
    ),
    "magic": (
        "magic_god",
        "abyss_eye",
        "limit_break",
    ),
    "balanced": (
        "war_god",
        "immortal_body",
        "limit_break",
    ),
    "speed": (
        "war_god",
        "godspeed",
        "limit_break",
    ),
    "defense": (
        "immortal_body",
        "life_cycle",
        "soul_echo",
    ),
}

MODES = ("D", "E1", "E2", "E3")


class Command(BaseCommand):

    requires_system_checks = []

    def add_arguments(self, parser):

        parser.add_argument(
            "--isolated-test-db",
            action="store_true",
        )

        parser.add_argument(
            "--trials",
            type=int,
            default=5,
        )

        parser.add_argument(
            "--output",
            required=True,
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
            raise CommandError("隔離DB指定が必須です")

        if connection.vendor != "postgresql":
            raise CommandError("PostgreSQL専用です")

        trials = options["trials"]

        if not 1 <= trials <= 30:
            raise CommandError("試行回数は1～30")

        output = Path(options["output"])

        if output.exists():
            raise CommandError("既存出力は上書きしません")

        profiles = list(raid.select_profiles())

        total = (
            len(profiles)
            * 2
            * len(BUFFS)
            * len(MODES)
            * trials
        )

        print(
            "profiles=", len(profiles),
            "battles=", total,
            flush=True,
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
                    raise CommandError("DB名が衝突しました")

            connection.settings_dict["TEST"]["NAME"] = name

            old_config = setup_databases(
                verbosity=0,
                interactive=False,
                aliases={"default"},
            )

            with sim.authorized_database(name):

                sim.require_isolation()

                session = summon_raid_boss(
                    user=None,
                    max_hp=100_000_000_000,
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
                                session, phase, "intact"
                            )

                            for label, buffs in BUFFS.items():

                                for mode in MODES:

                                    if mode == "D":
                                        engine_class = RaidBattleEngine
                                    else:
                                        engine_class = type(
                                            f"RaidEngine{mode}",
                                            (DynamicRaidEngine,),
                                            {"MODE": mode},
                                        )

                                    with patch.object(
                                        raid,
                                        "RaidBattleEngine",
                                        engine_class,
                                    ):

                                        runs = [
                                            raid.measure(
                                                character,
                                                session,
                                                buffs,
                                                20261202 + trial,
                                            )
                                            for trial in range(trials)
                                        ]

                                    summary = raid.summarize(
                                        runs
                                    )

                                    result = {
                                        "target_stage": row["target_stage"],
                                        "profile_id": row["profile_id"],
                                        "power": row["power"],
                                        "job": row["job"],
                                        "race": row["race"],
                                        "reincarnations": row["reincarnations"],
                                        "phase": phase,
                                        "buff": label,
                                        "mode": mode,
                                        **summary,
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
                            f"{index+1}/{len(profiles)} profiles; "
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
            raise CommandError("測定件数が不一致です")

        print(
            "SIMULATION COMPLETE:",
            completed,
            "battles",
        )
