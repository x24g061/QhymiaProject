import sqlite3

from collections import Counter
from contextlib import closing
from time import perf_counter

from ..dataset_v3 import PROFILES, source_fingerprint

from .feature_catalog_v3 import model_inputs

from .unified_dataset_v3 import (
    create_config,
    dataset_path,
    generate_dataset,
    open_database,
    read_records,
)


EXPECTED_FINGERPRINT = (
    "076ce4c85f203da2d435f2d1076cc86e"
    "8029e387732eb755d44673165afc8e9e"
)


def require(condition, name):
    if not condition:
        raise AssertionError(name)

    print(f"[PASS] {name}")


def read_only(path):
    return sqlite3.connect(
        path.resolve().as_uri() + "?mode=ro",
        uri=True,
    )


def snapshot(path):
    with closing(read_only(path)) as connection:
        return tuple(connection.execute("""
            SELECT * FROM observations
            ORDER BY task_id
        """))


def main():
    started = perf_counter()

    path = dataset_path(
        "unified_pilot_36_14d_v3.sqlite3"
    )

    config = create_config(
        players_per_model=1,
        days=14,
        seed=20261226,
        split="pilot",
    )

    total = len(PROFILES)

    print("========== PARTIAL SAVE ==========")

    partial = generate_dataset(
        path, config, workers=2, limit_new=4
    )

    require(
        4 <= partial <= total,
        "Partial dataset saved",
    )

    original_rows = snapshot(path)

    print("\n========== CONFIG PROTECTION ==========")

    bad_config = dict(config)
    bad_config["days"] = 7

    try:
        with closing(open_database(path, bad_config)):
            pass
    except ValueError:
        print("[PASS] Incompatible resume rejected")
    else:
        raise AssertionError("Configuration mismatch accepted")

    require(
        snapshot(path) == original_rows,
        "Rejected configuration changed no rows",
    )

    print("\n========== RESUME AND PILOT ==========")

    completed = generate_dataset(
        path, config, workers=4
    )

    require(
        completed == total,
        "All behavior models completed",
    )

    full_rows = snapshot(path)

    completed_ids = {
        row[0]: row for row in full_rows
    }

    require(
        all(
            completed_ids[row[0]] == row
            for row in original_rows
        ),
        "Previously saved rows unchanged",
    )

    print("\n========== COMPLETED RESUME ==========")

    require(
        generate_dataset(path, config, workers=2) == total,
        "Completed dataset requires no new simulations",
    )

    require(
        snapshot(path) == full_rows,
        "No duplicate or overwritten observations",
    )

    print("\n========== READ AND VERIFY ==========")

    models = Counter()
    events = operations = requests = observation_days = 0

    for row in read_records(path):
        features = row["features"]

        require(
            len(features.flatten()) == 1850,
            f'{row["metadata"]["model_id"]}: feature schema',
        )

        if len(model_inputs(features)) != 1342:
            raise AssertionError("Invalid model input count")

        if len(row["daily"]) != 14:
            raise AssertionError("Invalid observation days")

        if not all(day[-1] for day in row["daily"]):
            raise AssertionError("Incomplete observation")

        for index, name in enumerate(
            ("operations", "requests", "events")
        ):
            if row[name] != sum(
                day[index] for day in row["daily"]
            ):
                raise AssertionError("Observation total mismatch")

        models[row["metadata"]["model_id"]] += 1
        events += row["events"]
        operations += row["operations"]
        requests += row["requests"]
        observation_days += len(row["daily"])

    require(
        models == Counter(p.model_id for p in PROFILES),
        "All 36 models represented exactly once",
    )

    require(
        observation_days == 504,
        "All observation days preserved",
    )

    with closing(read_only(path)) as connection:

        require(
            connection.execute(
                "PRAGMA integrity_check"
            ).fetchone()[0] == "ok",
            "SQLite integrity",
        )

        require(
            not connection.execute(
                "PRAGMA foreign_key_check"
            ).fetchall(),
            "SQLite foreign keys",
        )

        columns = {
            row[1] for row in connection.execute(
                "PRAGMA table_info(observations)"
            )
        }

        require(
            not columns.intersection({
                "label", "is_bot", "model_id", "seed", "split"
            }),
            "Labels isolated from observation storage",
        )

    require(
        source_fingerprint() == EXPECTED_FINGERPRINT,
        "Original simulation source unchanged",
    )

    print("\n========== FINAL SUMMARY ==========")
    print("Models:", len(models))
    print("Players:", sum(models.values()))
    print("Observation days:", observation_days)
    print(f"Operations: {operations:,}")
    print(f"Requests: {requests:,}")
    print(f"Events: {events:,}")
    print("Features per player: 1850")
    print("Model inputs per player: 1342")
    print(f"Database size: {path.stat().st_size / 1024**2:.2f} MiB")
    print(f"Elapsed: {perf_counter() - started:.2f}s")
    print("ALL DATASET AND PILOT CHECKS PASSED")


if __name__ == "__main__":
    main()
