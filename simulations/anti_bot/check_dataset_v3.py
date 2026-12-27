import json
import sqlite3

from pathlib import Path
from tempfile import TemporaryDirectory

from .dataset_v3 import (
    PROFILES,
    create_config,
    create_tasks,
    generate_dataset,
    open_database,
)


def read_rows(path):
    with sqlite3.connect(path) as connection:

        observations = connection.execute(
            "SELECT * FROM observations "
            "ORDER BY task_id"
        ).fetchall()

        labels = connection.execute(
            "SELECT * FROM labels "
            "ORDER BY task_id"
        ).fetchall()

        integrity = connection.execute(
            "PRAGMA integrity_check"
        ).fetchone()[0]

        assert integrity == "ok"

        assert not connection.execute(
            "PRAGMA foreign_key_check"
        ).fetchall()

    return observations, labels


def main():
    print("V3 DATASET GENERATION CHECK")

    config = create_config(
        players_per_model=1,
        days=1,
        seed=20261217,
        split="development",
    )

    total = len(PROFILES)

    with TemporaryDirectory() as directory:

        root = Path(directory)

        resumed = root / "resumed.sqlite3"
        reference = root / "reference.sqlite3"

        print("\n=== CONTROLLED INTERRUPTION ===")

        count = generate_dataset(
            resumed,
            config,
            workers=4,
            max_pending=8,
            stop_after=10,
        )

        assert count == 10

        before_obs, before_labels = read_rows(
            resumed
        )

        assert len(before_obs) == 10
        assert len(before_labels) == 10

        print("[PASS] Saved exactly 10 players")

        print("\n=== RESUME ===")

        count = generate_dataset(
            resumed,
            config,
            workers=4,
            max_pending=8,
        )

        assert count == total

        after_obs, after_labels = read_rows(
            resumed
        )

        assert len(after_obs) == total
        assert len(after_labels) == total

        after_map = {
            row[0]: row for row in after_obs
        }

        for row in before_obs:
            assert after_map[row[0]] == row

        label_map = {
            row[0]: row for row in after_labels
        }

        for row in before_labels:
            assert label_map[row[0]] == row

        print("[PASS] Saved records unchanged")
        print("[PASS] No duplicate records")

        print("\n=== SERIAL REFERENCE ===")

        generate_dataset(
            reference,
            config,
            workers=1,
            max_pending=1,
        )

        ref_obs, ref_labels = read_rows(
            reference
        )

        assert after_obs == ref_obs
        assert after_labels == ref_labels

        print("[PASS] Resume equals serial run")

        print("\n=== SCHEMA VALIDATION ===")

        for row in after_obs:

            behavior = json.loads(row[1])
            context = json.loads(row[2])

            assert len(behavior) == 57
            assert len(context) == 32

            for features in (behavior, context):

                assert not {
                    "model_id",
                    "is_bot",
                    "seed",
                    "split",
                    "task_id",
                }.intersection(features)

        print("[PASS] Feature and label separation")

        normal = sum(
            row[2] == 0 for row in after_labels
        )

        bots = sum(
            row[2] == 1 for row in after_labels
        )

        assert normal == 20
        assert bots == 16

        print("[PASS] Model balance")

        print("\n=== CONFIGURATION PROTECTION ===")

        for key, value in (
            ("days", 2),
            ("seed", 999),
            ("split", "evaluation"),
            ("players_per_model", 2),
            ("source_fingerprint", "changed"),
        ):

            changed = dict(config)
            changed[key] = value

            try:
                connection = open_database(
                    resumed,
                    changed,
                )

            except ValueError:
                print(
                    f"[PASS] Rejected changed {key}"
                )

            else:
                connection.close()

                raise AssertionError(
                    f"Accepted changed {key}"
                )

        print("\n=== SPLIT SEED CHECK ===")

        development = {
            task.seed
            for task in create_tasks(config)
        }

        evaluation = dict(config)
        evaluation["split"] = "evaluation"

        evaluation_seeds = {
            task.seed
            for task in create_tasks(evaluation)
        }

        assert len(development) == total
        assert len(evaluation_seeds) == total

        assert development.isdisjoint(
            evaluation_seeds
        )

        print("[PASS] Independent split seeds")

        print("\n=== COMPLETED DATASET CHECK ===")

        assert generate_dataset(
            resumed,
            config,
            workers=4,
            max_pending=8,
        ) == total

        assert read_rows(resumed) == (
            after_obs,
            after_labels,
        )

        print("[PASS] Completed dataset unchanged")

        print("\n=== FINAL SUMMARY ===")
        print(f"Players: {total}")
        print(f"Normal: {normal}")
        print(f"Bots: {bots}")
        print("Behavior features: 57")
        print("Context features: 32")
        print("Resume consistency: PASS")
        print("Database integrity: PASS")
        print("ALL CHECKS PASSED")


if __name__ == "__main__":
    main()
