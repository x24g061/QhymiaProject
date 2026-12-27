import argparse
import hashlib
import json
import sqlite3
import sys
import zlib
import fcntl
import re

from contextlib import closing
from pathlib import Path
from time import perf_counter

from ..dataset_v3 import (
    PROFILES,
    player_seed,
    source_fingerprint,
)

from ..parallel_v3 import SimulationTask

from .unified_features_v3 import UnifiedFeatures

from .feature_catalog_v3 import (
    get_feature_catalog,
    validate_catalog,
)

from .unified_parallel_v3 import run_unified_parallel


SCHEMA_VERSION = 1
APPLICATION_ID = 0x51485533

ROOT = Path(__file__).resolve().parent.parent
DATASETS = ROOT / "datasets"


def encode(value):
    return json.dumps(
        value,
        sort_keys=True,
        allow_nan=False,
        separators=(",", ":"),
    )


def pack(value):
    return zlib.compress(encode(value).encode(), level=3)


def unpack(value):
    return json.loads(zlib.decompress(value))


def expanded_fingerprint():
    digest = hashlib.sha256()
    digest.update(source_fingerprint().encode())

    for path in sorted((ROOT / "temporal").glob("*.py")):
        if path.name.startswith("check_"):
            continue

        digest.update(path.name.encode())
        digest.update(hashlib.sha256(path.read_bytes()).digest())

    return digest.hexdigest()


def create_config(players_per_model, days, seed, split):
    if type(players_per_model) is not int or players_per_model < 1:
        raise ValueError("Invalid player count")

    if type(days) is not int or days < 1:
        raise ValueError("Invalid day count")

    if not isinstance(split, str) or not split:
        raise ValueError("Invalid split")

    return {
        "schema_version": SCHEMA_VERSION,
        "source_fingerprint": expanded_fingerprint(),
        "original_fingerprint": source_fingerprint(),
        "catalog_fingerprint": get_feature_catalog().fingerprint,
        "python_version": sys.version,
        "players_per_model": players_per_model,
        "days": days,
        "seed": seed,
        "split": split,
        "models": [p.model_id for p in PROFILES],
        "asset_fault_model": None,
        "include_independent": True,
        "include_fishing": True,
        "protect_fishing_start": False,
    }


def dataset_path(name):
    if not re.fullmatch(r"unified_[A-Za-z0-9_]+\.sqlite3", name):
        raise ValueError("Invalid unified dataset filename")

    DATASETS.mkdir(parents=True, exist_ok=True)

    path = DATASETS / name

    if path.is_symlink():
        raise ValueError("Symbolic link rejected")

    return path


def open_database(path, config):
    connection = sqlite3.connect(path, timeout=30)

    try:
        application_id = connection.execute(
            "PRAGMA application_id"
        ).fetchone()[0]

        tables = {
            row[0]
            for row in connection.execute(
                "SELECT name FROM sqlite_master "
                "WHERE type='table'"
            )
        }

        if tables or application_id:
            if application_id != APPLICATION_ID:
                raise ValueError("Not a unified dataset")

            row = connection.execute(
                "SELECT value FROM metadata WHERE key='config'"
            ).fetchone()

            if row is None or row[0] != encode(config):
                raise ValueError("Dataset configuration mismatch")

        connection.execute("PRAGMA foreign_keys=ON")
        connection.execute("PRAGMA journal_mode=WAL")
        connection.execute("PRAGMA synchronous=FULL")

        if not tables:
            connection.execute("BEGIN IMMEDIATE")

            connection.execute(
                f"PRAGMA application_id={APPLICATION_ID}"
            )

            connection.execute("""
                CREATE TABLE metadata (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                )
            """)

            connection.execute("""
                CREATE TABLE observations (
                    task_id INTEGER PRIMARY KEY,
                    behavior BLOB NOT NULL,
                    context BLOB NOT NULL,
                    asset BLOB NOT NULL,
                    daily BLOB NOT NULL,
                    operations INTEGER NOT NULL,
                    requests INTEGER NOT NULL,
                    events INTEGER NOT NULL
                )
            """)

            connection.execute("""
                CREATE TABLE labels (
                    task_id INTEGER PRIMARY KEY,
                    model_id TEXT NOT NULL,
                    is_bot INTEGER NOT NULL
                        CHECK(is_bot IN (0, 1)),
                    seed TEXT NOT NULL,
                    split TEXT NOT NULL,
                    FOREIGN KEY(task_id)
                        REFERENCES observations(task_id)
                )
            """)

            connection.execute(
                "INSERT INTO metadata VALUES (?, ?)",
                ("config", encode(config)),
            )

            connection.commit()

        return connection

    except BaseException:
        connection.close()
        raise


def create_tasks(config):
    for index in range(config["players_per_model"]):
        for offset, profile in enumerate(PROFILES):
            task_id = index * len(PROFILES) + offset

            yield SimulationTask(
                task_id=task_id,
                profile=profile,
                seed=player_seed(
                    config["seed"],
                    config["split"],
                    task_id,
                ),
                days=config["days"],
                asset_fault_model=None,
            )


def validate_resume(connection, tasks, config):
    expected = {task.task_id: task for task in tasks}
    completed = set()

    rows = connection.execute("""
        SELECT task_id, model_id, is_bot, seed, split
        FROM labels
    """)

    for task_id, model_id, is_bot, seed, split in rows:
        task = expected.get(task_id)

        if (
            task is None
            or model_id != task.profile.model_id
            or is_bot != int(model_id.startswith("B"))
            or seed != str(task.seed)
            or split != config["split"]
        ):
            raise ValueError("Invalid saved task metadata")

        completed.add(task_id)

    observed = {
        row[0]
        for row in connection.execute(
            "SELECT task_id FROM observations"
        )
    }

    if completed != observed:
        raise ValueError("Observation/label mismatch")

    if connection.execute("PRAGMA foreign_key_check").fetchone():
        raise ValueError("Invalid foreign keys")

    return completed


def save_result(connection, result, task, config):
    metadata = result["metadata"]
    features = result["features"]
    daily = result["daily"]

    expected = {
        "task_id": task.task_id,
        "model_id": task.profile.model_id,
        "seed": task.seed,
        "days": task.days,
        "asset_fault_model": task.asset_fault_model,
    }

    if metadata != expected:
        raise ValueError("Task metadata mismatch")

    catalog = validate_catalog(features)

    if result["catalog_fingerprint"] != catalog.fingerprint:
        raise ValueError("Catalog fingerprint mismatch")

    if catalog.fingerprint != config["catalog_fingerprint"]:
        raise ValueError("Configuration catalog mismatch")

    if len(daily) != task.days or not all(row[-1] for row in daily):
        raise ValueError("Incomplete observations")

    for index, name in enumerate(
        ("operations", "requests", "events")
    ):
        if result[name] != sum(row[index] for row in daily):
            raise ValueError(f"Invalid total: {name}")

    # Both inserts commit together or roll back together.
    with connection:
        connection.execute("""
            INSERT INTO observations
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            task.task_id,
            pack(features.behavior),
            pack(features.context),
            pack(features.asset),
            pack(daily),
            result["operations"],
            result["requests"],
            result["events"],
        ))

        connection.execute("""
            INSERT INTO labels VALUES (?, ?, ?, ?, ?)
        """, (
            task.task_id,
            task.profile.model_id,
            int(task.profile.model_id.startswith("B")),
            str(task.seed),
            config["split"],
        ))


def read_records(path):
    uri = path.resolve().as_uri() + "?mode=ro"

    with closing(sqlite3.connect(uri, uri=True)) as connection:

        cursor = connection.execute("""
            SELECT
                o.task_id,
                o.behavior,
                o.context,
                o.asset,
                o.daily,
                o.operations,
                o.requests,
                o.events,
                l.model_id,
                l.is_bot,
                l.seed,
                l.split
            FROM observations o
            JOIN labels l USING(task_id)
            ORDER BY o.task_id
        """)

        for row in cursor:
            features = UnifiedFeatures(
                behavior=unpack(row[1]),
                context=unpack(row[2]),
                asset=unpack(row[3]),
            )

            validate_catalog(features)

            yield {
                "features": features,
                "daily": unpack(row[4]),
                "operations": row[5],
                "requests": row[6],
                "events": row[7],
                "metadata": {
                    "task_id": row[0],
                    "model_id": row[8],
                    "is_bot": row[9],
                    "seed": int(row[10]),
                    "split": row[11],
                },
            }


def generate_dataset(path, config, workers, limit_new=None):
    if type(workers) is not int or workers < 1:
        raise ValueError("Invalid worker count")

    if limit_new is not None and limit_new < 1:
        raise ValueError("Invalid limit")

    tasks = tuple(create_tasks(config))
    expected = {task.task_id: task for task in tasks}

    # Prevent concurrent writers to the same dataset.
    lock_path = path.with_suffix(".lock")

    with lock_path.open("a") as lock:
        fcntl.flock(
            lock.fileno(),
            fcntl.LOCK_EX | fcntl.LOCK_NB,
        )

        with closing(open_database(path, config)) as connection:
            completed = validate_resume(
                connection, tasks, config
            )

            pending = [
                task for task in tasks
                if task.task_id not in completed
            ]

            if limit_new is not None:
                pending = pending[:limit_new]

            initial = len(completed)
            total = len(tasks)
            count = initial
            started = perf_counter()

            print(f"Database: {path}")
            print(f"Already saved: {initial}/{total}")
            print(f"Pending this run: {len(pending)}")
            print(f"Workers: {workers}")

            stream = run_unified_parallel(
                pending, workers=workers
            )

            try:
                for result, elapsed in stream:
                    task_id = result["metadata"]["task_id"]

                    save_result(
                        connection,
                        result,
                        expected[task_id],
                        config,
                    )

                    count += 1

                    duration = perf_counter() - started

                    speed = (count - initial) / max(
                        duration, 0.001
                    )

                    eta = (total - count) / speed

                    if count % 5 == 0 or count == total:
                        print(
                            f"{count}/{total} "
                            f"({count / total:.1%}) "
                            f"{speed:.2f} players/s "
                            f"ETA={eta / 60:.1f}min"
                        )

            finally:
                stream.close()

            print(f"Saved players: {count}/{total}")
            print(
                f"Elapsed: {perf_counter() - started:.2f}s"
            )

            return count


def main():
    parser = argparse.ArgumentParser()

    parser.add_argument("--name", required=True)
    parser.add_argument("--players-per-model", type=int, required=True)
    parser.add_argument("--days", type=int, default=14)
    parser.add_argument("--seed", type=int, default=20261226)
    parser.add_argument("--split", default="pilot")
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--limit-new", type=int)

    args = parser.parse_args()

    config = create_config(
        args.players_per_model,
        args.days,
        args.seed,
        args.split,
    )

    generate_dataset(
        dataset_path(args.name),
        config,
        args.workers,
        args.limit_new,
    )


if __name__ == "__main__":
    main()
