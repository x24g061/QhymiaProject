"""実レイドエンジンを隔離DBで測定する。"""

from collections import defaultdict
from pathlib import Path

import csv
import hashlib
import json
import time
import uuid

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
from apps.battle.management.commands.simulate_boss_v2 import (
    fingerprint as battle_fingerprint,
)

from apps.raid import simulation as raid
from apps.raid.services import summon_raid_boss


def fingerprint():

    digest = hashlib.sha256()

    digest.update(
        battle_fingerprint().encode()
    )

    for path in sorted(
        (sim.ROOT / "apps/raid").rglob("*.py")
    ):

        digest.update(
            str(path.relative_to(sim.ROOT)).encode()
        )

        digest.update(path.read_bytes())

    return digest.hexdigest()


class Command(BaseCommand):

    help = "専用テストDBでレイド戦闘を測定する"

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
            "--targets",
            nargs="+",
            type=int,
            default=list(raid.POWER_TARGETS),
        )

        parser.add_argument(
            "--jobs",
            nargs="+",
            choices=list(sim.TACTICS),
        )

        parser.add_argument(
            "--phases",
            nargs="+",
            type=int,
            choices=[1, 2, 3, 4, 5],
            default=[1, 2, 3, 4, 5],
        )

        parser.add_argument(
            "--parts",
            nargs="+",
            choices=list(raid.PART_PATTERNS),
            default=["intact"],
        )

        parser.add_argument(
            "--tactic",
            choices=list("ABCD"),
            default="B",
        )

        parser.add_argument(
            "--trials",
            type=int,
            default=5,
        )

        parser.add_argument(
            "--seed-base",
            type=int,
            default=20261202,
        )

        parser.add_argument(
            "--max-battles",
            type=int,
            default=20000,
        )

        parser.add_argument(
            "--smoke",
            action="store_true",
        )

        parser.add_argument(
            "--plan",
            action="store_true",
        )

        parser.add_argument(
            "--resume",
            action="store_true",
        )


    def handle(self, *args, **options):

        if not options["isolated_test_db"]:

            raise CommandError(
                "--isolated-test-db が必須です"
            )

        if connection.vendor != "postgresql":

            raise CommandError(
                "PostgreSQL専用です"
            )

        trials = options["trials"]

        if not 1 <= trials <= 100000:

            raise CommandError(
                "試行回数が範囲外です"
            )

        profiles = list(
            raid.select_profiles(
                sorted(set(options["targets"])),
                options["jobs"],
            )
        )

        buffs = raid.buff_combinations()

        if options["smoke"]:

            buffs = [
                (
                    "war_god",
                    "abyss_eye",
                    "limit_break",
                ),
                (
                    "magic_god",
                    "godspeed",
                    "immortal_body",
                ),
            ]

        conditions = [
            (phase, pattern)
            for phase in sorted(set(options["phases"]))
            for pattern in sorted(set(options["parts"]))
            if raid.valid_condition(phase, pattern)
        ]

        total = (
            len(profiles)
            * len(buffs)
            * len(conditions)
            * trials
        )

        if not total:
            raise CommandError("測定対象がありません")

        self.stdout.write(
            f"profiles={len(profiles)} "
            f"buffs={len(buffs)} "
            f"conditions={len(conditions)} "
            f"battles={total}"
        )

        if options["plan"]:
            return

        if total > options["max_battles"]:

            raise CommandError(
                "max-battlesを超過しました"
            )

        output = Path(options["output"])

        output.mkdir(
            parents=True,
            exist_ok=True,
        )

        manifest = output / "manifest.json"
        journal = output / "runs.jsonl"

        config = {
            "schema": 1,
            "fingerprint": fingerprint(),
            "engine": "RaidBattleEngine",
            "profiles": profiles,
            "buffs": buffs,
            "conditions": conditions,
            "tactic": options["tactic"],
            "trials": trials,
            "seed_base": options["seed_base"],
        }

        config = json.loads(
            json.dumps(config, ensure_ascii=False)
        )

        completed = []

        if manifest.exists():

            if not options["resume"]:

                raise CommandError(
                    "既存結果は上書きしません"
                )

            if json.loads(manifest.read_text()) != config:

                raise CommandError(
                    "測定条件・ソースが異なります"
                )

            if journal.exists():

                completed = [
                    json.loads(line)
                    for line in journal.read_text().splitlines()
                ]

        else:

            if journal.exists():

                raise CommandError(
                    "manifestのない測定結果があります"
                )

            manifest.write_text(
                json.dumps(
                    config,
                    ensure_ascii=False,
                    indent=2,
                )
            )

        keys = {
            (row["case"], row["seed"])
            for row in completed
        }

        if len(keys) != len(completed):

            raise CommandError(
                "測定結果が重複しています"
            )

        name = (
            "test_qhymia_simv2_"
            + uuid.uuid4().hex
        )

        previous_test_name = (
            connection.settings_dict["TEST"]
            .get("NAME")
        )

        old_config = None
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

            connection.settings_dict["TEST"]["NAME"] = name

            old_config = setup_databases(
                verbosity=0,
                interactive=False,
                aliases={"default"},
            )

            with (
                sim.authorized_database(name),
                journal.open("a") as destination,
            ):

                sim.require_isolation()

                session = summon_raid_boss(
                    user=None,
                    is_test=True,
                )

                for index, row in enumerate(profiles):

                    character = sim.prepare_profile(
                        row,
                        options["tactic"],
                    )

                    for phase, pattern in conditions:

                        raid.prepare_session(
                            session,
                            phase,
                            pattern,
                        )

                        for selected in buffs:

                            case = (
                                f"{row['target_stage']}:"
                                f"{row['profile_id']}:"
                                f"{phase}:{pattern}:"
                                + "+".join(selected)
                            )

                            for trial in range(trials):

                                seed = (
                                    options["seed_base"]
                                    + trial
                                )

                                if (case, seed) in keys:
                                    continue

                                result = raid.measure(
                                    character,
                                    session,
                                    selected,
                                    seed,
                                )

                                result.update(
                                    case=case,
                                    target_stage=row["target_stage"],
                                    profile_id=row["profile_id"],
                                    power=row["power"],
                                    job=row["job"],
                                    race=row["race"],
                                    reincarnations=row["reincarnations"],
                                    level=row["level"],
                                    parts=pattern,
                                    buffs=list(selected),
                                )

                                destination.write(
                                    json.dumps(
                                        result,
                                        ensure_ascii=False,
                                    ) + "\n"
                                )

                                destination.flush()

                                completed.append(result)
                                keys.add((case, seed))

                    self.stdout.write(
                        f"{index+1}/{len(profiles)} "
                        f"profiles; "
                        f"{len(completed)}/{total} battles; "
                        f"{time.perf_counter()-started:.1f}s"
                    )

                    self.stdout.flush()

        finally:

            try:

                if old_config is not None:

                    teardown_databases(
                        old_config,
                        verbosity=0,
                    )

            finally:

                connection.settings_dict["TEST"]["NAME"] = (
                    previous_test_name
                )

        if len(completed) != total:

            raise CommandError(
                "測定件数が一致しません"
            )

        groups = defaultdict(list)

        for result in completed:

            groups[result["case"]].append(result)

        summaries = []

        for case, runs in groups.items():

            info = {
                key: runs[0][key]
                for key in (
                    "case",
                    "target_stage",
                    "profile_id",
                    "power",
                    "job",
                    "race",
                    "reincarnations",
                    "level",
                    "phase",
                    "parts",
                    "buffs",
                )
            }

            summaries.append(
                info | raid.summarize(runs)
            )

        (output / "summary.json").write_text(
            json.dumps(
                summaries,
                ensure_ascii=False,
                indent=2,
            )
        )

        with (output / "summary.csv").open(
            "w",
            newline="",
            encoding="utf-8-sig",
        ) as target:

            writer = csv.DictWriter(
                target,
                fieldnames=list(summaries[0]),
            )

            writer.writeheader()
            writer.writerows(summaries)

        self.stdout.write(
            self.style.SUCCESS(
                f"SIMULATION COMPLETE: "
                f"{len(completed)} battles"
            )
        )

        self.stdout.write(
            f"output={output}"
        )
