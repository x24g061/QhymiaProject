"""レイド攻略ルートの比較測定。"""

import csv
import json
import time
import uuid

from pathlib import Path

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
from apps.raid import simulation_strategy as strategy

from apps.raid.services import summon_raid_boss

from apps.raid.management.commands.simulate_raid import (
    fingerprint,
)


class Command(BaseCommand):

    help = "レイド攻略ルートを比較する"

    requires_system_checks = []

    def add_arguments(self, parser):

        parser.add_argument(
            "--isolated-test-db",
            action="store_true",
        )

        parser.add_argument(
            "--output",
            required=True,
        )

        parser.add_argument(
            "--populations",
            nargs="+",
            choices=list(strategy.POPULATIONS),
            default=list(strategy.POPULATIONS),
        )

        parser.add_argument(
            "--routes",
            nargs="+",
            choices=list(strategy.ROUTES),
            default=list(strategy.ROUTES),
        )

        parser.add_argument(
            "--trials",
            type=int,
            default=3,
        )

        parser.add_argument(
            "--max-attempts",
            type=int,
            default=30000,
        )

        parser.add_argument(
            "--boss-hp",
            type=int,
            default=10_000_000_000,
        )

        parser.add_argument(
            "--seed-base",
            type=int,
            default=20261300,
        )

        parser.add_argument(
            "--plan",
            action="store_true",
        )

    def handle(self, *args, **options):

        if not options["isolated_test_db"]:
            raise CommandError(
                "隔離DB指定が必須です"
            )

        if connection.vendor != "postgresql":
            raise CommandError("PostgreSQL専用です")

        trials = options["trials"]
        maximum = options["max_attempts"]
        boss_hp = options["boss_hp"]

        if not 1 <= trials <= 100:
            raise CommandError("試行数が不正です")

        if not 1 <= maximum <= 100000:
            raise CommandError("挑戦回数上限が不正です")

        if not 100 <= boss_hp <= 10**15:
            raise CommandError("ボスHPが不正です")

        populations = list(dict.fromkeys(
            options["populations"]
        ))

        routes = list(dict.fromkeys(
            options["routes"]
        ))

        total = (
            len(populations)
            * len(routes)
            * trials
        )

        print(
            f"populations={len(populations)} "
            f"routes={len(routes)} "
            f"campaigns={total} "
            f"boss_hp={boss_hp:,} "
            f"max_battles={total * maximum:,}",
            flush=True,
        )

        if options["plan"]:
            return

        output = Path(options["output"])

        if output.exists():
            raise CommandError(
                "既存結果は上書きしません"
            )

        output.mkdir(
            parents=True,
            exist_ok=False,
        )

        manifest = {
            "fingerprint": fingerprint(),
            "populations": populations,
            "routes": routes,
            "trials": trials,
            "max_attempts": maximum,
            "boss_hp": boss_hp,
            "seed_base": options["seed_base"],
            "tactic": "B",
        }

        (output / "manifest.json").write_text(
            json.dumps(
                manifest,
                ensure_ascii=False,
                indent=2,
            )
        )

        name = (
            "test_qhymia_simv2_"
            + uuid.uuid4().hex
        )

        previous = connection.settings_dict[
            "TEST"
        ].get("NAME")

        old_config = None
        completed = []
        started = time.perf_counter()

        try:

            with connection._nodb_cursor() as cursor:

                cursor.execute(
                    "SELECT 1 FROM pg_database "
                    "WHERE datname = %s",
                    [name],
                )

                if cursor.fetchone():
                    raise CommandError(
                        "専用DB名が衝突しました"
                    )

            connection.settings_dict[
                "TEST"
            ]["NAME"] = name

            old_config = setup_databases(
                verbosity=0,
                interactive=False,
                aliases={"default"},
            )

            with (
                sim.authorized_database(name),
                (output / "campaigns.jsonl").open("x")
                as journal,
            ):

                sim.require_isolation()

                for population in populations:

                    profiles = list(
                        raid.select_profiles(
                            strategy.POPULATIONS[
                                population
                            ]
                        )
                    )

                    for route in routes:

                        for trial in range(trials):

                            session = summon_raid_boss(
                                user=None,
                                max_hp=boss_hp,
                                is_test=True,
                            )

                            players = []

                            for row in profiles:

                                character = strategy.create_player(
                                    row, "B"
                                )

                                players.append(
                                    (row, character)
                                )

                            result = strategy.run_campaign(
                                session,
                                players,
                                route,
                                options["seed_base"]
                                + trial * 100000,
                                maximum,
                            )

                            result["population"] = population
                            result["trial"] = trial

                            journal.write(
                                json.dumps(
                                    result,
                                    ensure_ascii=False,
                                ) + "\n"
                            )

                            journal.flush()

                            completed.append(result)

                            print(
                                f"{len(completed)}/{total} "
                                f"{population}/{route} "
                                f"attempts={result['attempts']} "
                                f"defeated={result['defeated']} "
                                f"remaining={result['remaining_hp']:,} "
                                f"{time.perf_counter()-started:.1f}s",
                                flush=True,
                            )

                            # 上限到達で討伐できなかった
                            # セッションも次の測定前に終了。
                            if not result["defeated"]:

                                from django.utils import timezone

                                session.status = (
                                    session.Status.CANCELLED
                                )

                                session.ended_at = timezone.now()

                                session.save(
                                    update_fields=[
                                        "status",
                                        "ended_at",
                                    ]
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

        if len(completed) != total:
            raise CommandError(
                "測定件数が一致しません"
            )

        with (output / "summary.csv").open(
            "x",
            newline="",
            encoding="utf-8-sig",
        ) as destination:

            writer = csv.DictWriter(
                destination,
                fieldnames=list(completed[0]),
            )

            writer.writeheader()
            writer.writerows(completed)

        print(
            "STRATEGY SIMULATION COMPLETE:",
            len(completed),
            "campaigns;",
            sum(r["attempts"] for r in completed),
            "battles",
        )
