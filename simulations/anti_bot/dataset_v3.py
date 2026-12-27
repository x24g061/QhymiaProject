import argparse
import hashlib
import json
import sqlite3
import sys

from concurrent.futures import (
    ProcessPoolExecutor,
    wait,
    FIRST_COMPLETED,
)
from multiprocessing import get_context
from pathlib import Path
from time import perf_counter

from .player_models_v3 import PLAYER_PROFILES_V3
from .bot_models_v3 import BOT_PROFILES_V3
from .parallel_v3 import SimulationTask, simulate_task


PROFILES = (
    tuple(PLAYER_PROFILES_V3)
    + tuple(BOT_PROFILES_V3)
)

SCHEMA_VERSION = 1


def encode(value):
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        allow_nan=False,
        separators=(",", ":"),
    )


def source_fingerprint():
    digest = hashlib.sha256()
    root = Path(__file__).resolve().parent

    for path in sorted(root.glob("*.py")):
        digest.update(path.name.encode())
        digest.update(path.read_bytes())

    return digest.hexdigest()


def player_seed(base_seed, split, task_id):
    raw = f"{base_seed}:{split}:{task_id}".encode()

    return int.from_bytes(
        hashlib.sha256(raw).digest()[:8],
        "big",
    )


def create_config(
    players_per_model,
    days,
    seed,
    split,
):
    return {
        "schema_version": SCHEMA_VERSION,
        "source_fingerprint": source_fingerprint(),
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


def open_database(path, config):
    path = Path(path)
    path.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    connection = sqlite3.connect(
        path,
        timeout=30,
    )

    try:
        connection.execute(
            "PRAGMA journal_mode=WAL"
        )

        connection.execute(
            "PRAGMA synchronous=FULL"
        )

        connection.execute(
            "PRAGMA foreign_keys=ON"
        )

        connection.executescript("""
            CREATE TABLE IF NOT EXISTS metadata (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS observations (
                task_id INTEGER PRIMARY KEY,
                behavior TEXT NOT NULL,
                context TEXT NOT NULL,
                operations INTEGER NOT NULL,
                requests INTEGER NOT NULL,
                events INTEGER NOT NULL
            );

            CREATE TABLE IF NOT EXISTS labels (
                task_id INTEGER PRIMARY KEY,
                model_id TEXT NOT NULL,
                is_bot INTEGER NOT NULL
                    CHECK (is_bot IN (0, 1)),
                seed TEXT NOT NULL,
                split TEXT NOT NULL,
                FOREIGN KEY (task_id)
                    REFERENCES observations(task_id)
            );
        """)

        expected = encode(config)

        existing = connection.execute(
            "SELECT value FROM metadata "
            "WHERE key='config'"
        ).fetchone()

        if existing is None:
            connection.execute(
                "INSERT INTO metadata VALUES (?, ?)",
                ("config", expected),
            )

            connection.commit()

        elif existing[0] != expected:
            raise ValueError(
                "Dataset configuration mismatch. "
                "Use the original settings or "
                "a new database file."
            )

        return connection

    except BaseException:
        connection.close()
        raise


def create_tasks(config):
    count = config["players_per_model"]

    # モデルを交互に処理する。
    for player_index in range(count):

        for model_index, profile in enumerate(PROFILES):

            task_id = (
                player_index * len(PROFILES)
                + model_index
            )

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


def pending_tasks(connection, config):
    for task in create_tasks(config):

        existing = connection.execute(
            "SELECT 1 FROM observations "
            "WHERE task_id=?",
            (task.task_id,),
        ).fetchone()

        if existing is None:
            yield task


def bounded_parallel(
    tasks,
    workers=4,
    max_pending=16,
):
    if workers < 1:
        raise ValueError("Invalid workers")

    if max_pending < workers:
        raise ValueError(
            "max_pending must be >= workers"
        )

    tasks = iter(tasks)

    if workers == 1:
        for task in tasks:
            yield simulate_task(task)
        return

    executor = ProcessPoolExecutor(
        max_workers=workers,
        mp_context=get_context("spawn"),
    )

    futures = set()

    def submit_next():
        try:
            task = next(tasks)
        except StopIteration:
            return False

        futures.add(
            executor.submit(
                simulate_task,
                task,
            )
        )

        return True

    try:
        for _ in range(max_pending):
            if not submit_next():
                break

        while futures:
            completed, _ = wait(
                futures,
                return_when=FIRST_COMPLETED,
            )

            for future in completed:
                futures.remove(future)

                yield future.result()

                submit_next()

    finally:
        for future in futures:
            future.cancel()

        executor.shutdown(
            wait=True,
            cancel_futures=True,
        )


def save_result(connection, result, config):
    if len(result["behavior"]) != 57:
        raise ValueError(
            "Behavior schema mismatch"
        )

    if len(result["context"]) != 32:
        raise ValueError(
            "Context schema mismatch"
        )

    if len(result["daily"]) != config["days"]:
        raise ValueError(
            "Observation days mismatch"
        )

    if not all(
        day[-1] for day in result["daily"]
    ):
        raise ValueError(
            "Incomplete simulation"
        )

    if result["asset"]["asset_audit_coverage"] != 0:
        raise ValueError(
            "Unexpected asset audit"
        )

    task_id = result["task_id"]
    model_id = result["model_id"]

    expected_model = PROFILES[
        task_id % len(PROFILES)
    ].model_id

    if model_id != expected_model:
        raise ValueError("Model mismatch")

    expected_seed = player_seed(
        config["seed"],
        config["split"],
        task_id,
    )

    if result["seed"] != expected_seed:
        raise ValueError("Seed mismatch")

    with connection:
        connection.execute("""
            INSERT INTO observations
            VALUES (?, ?, ?, ?, ?, ?)
        """, (
            task_id,
            encode(result["behavior"]),
            encode(result["context"]),
            result["operations"],
            result["requests"],
            result["events"],
        ))

        connection.execute("""
            INSERT INTO labels
            VALUES (?, ?, ?, ?, ?)
        """, (
            task_id,
            model_id,
            int(model_id.startswith("B")),
            str(result["seed"]),
            config["split"],
        ))


def format_time(seconds):
    seconds = max(0, int(seconds))

    hours, remainder = divmod(seconds, 3600)
    minutes, seconds = divmod(remainder, 60)

    return f"{hours:02d}:{minutes:02d}:{seconds:02d}"


def generate_dataset(
    path,
    config,
    workers=4,
    max_pending=16,
    stop_after=None,
):
    connection = open_database(path, config)

    total = (
        len(PROFILES)
        * config["players_per_model"]
    )

    try:
        initial = connection.execute(
            "SELECT COUNT(*) FROM observations"
        ).fetchone()[0]

        print(f"Database: {path}")
        print(f"Total players: {total:,}")
        print(f"Already completed: {initial:,}")
        print(f"Workers: {workers}")
        print(f"Pending limit: {max_pending}")

        if initial == total:
            print("DATASET ALREADY COMPLETE")
            return initial

        started = perf_counter()
        completed = initial

        stream = bounded_parallel(
            pending_tasks(connection, config),
            workers=workers,
            max_pending=max_pending,
        )

        try:
            for result, elapsed in stream:

                save_result(
                    connection,
                    result,
                    config,
                )

                completed += 1
                processed = completed - initial

                duration = perf_counter() - started

                speed = processed / max(
                    duration,
                    0.001,
                )

                remaining = (
                    total - completed
                ) / speed

                if (
                    processed % 10 == 0
                    or completed == total
                ):
                    print(
                        f"{completed:,}/{total:,} "
                        f"({completed / total:.2%}) "
                        f"speed={speed:.2f}/s "
                        f"ETA={format_time(remaining)}",
                        flush=True,
                    )

                if (
                    stop_after is not None
                    and processed >= stop_after
                ):
                    print("CONTROLLED STOP")
                    break

        except KeyboardInterrupt:
            print(
                "\nInterrupted. "
                "Saved results are preserved."
            )

        finally:
            stream.close()

        connection.execute(
            "PRAGMA wal_checkpoint(TRUNCATE)"
        )

        if completed == total:
            print("DATASET COMPLETE")
        else:
            print(
                f"DATASET PAUSED: "
                f"{completed:,}/{total:,}"
            )

        return completed

    finally:
        connection.close()


def main():
    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--output",
        required=True,
    )

    parser.add_argument(
        "--players-per-model",
        type=int,
        default=500,
    )

    parser.add_argument(
        "--days",
        type=int,
        default=7,
    )

    parser.add_argument(
        "--workers",
        type=int,
        default=4,
    )

    parser.add_argument(
        "--max-pending",
        type=int,
        default=16,
    )

    parser.add_argument(
        "--seed",
        type=int,
        default=20261217,
    )

    parser.add_argument(
        "--split",
        choices=(
            "development",
            "calibration",
            "evaluation",
        ),
        default="development",
    )

    parser.add_argument(
        "--stop-after",
        type=int,
    )

    args = parser.parse_args()

    if args.players_per_model < 1 or args.days < 1:
        parser.error(
            "Players and days must be positive"
        )

    if args.workers < 1:
        parser.error("Workers must be positive")

    if args.max_pending < args.workers:
        parser.error(
            "max-pending must be >= workers"
        )

    if (
        args.stop_after is not None
        and args.stop_after < 1
    ):
        parser.error(
            "stop-after must be positive"
        )

    config = create_config(
        args.players_per_model,
        args.days,
        args.seed,
        args.split,
    )

    generate_dataset(
        args.output,
        config,
        workers=args.workers,
        max_pending=args.max_pending,
        stop_after=args.stop_after,
    )


if __name__ == "__main__":
    main()
