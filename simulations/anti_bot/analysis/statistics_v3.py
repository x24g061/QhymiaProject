from __future__ import annotations

import argparse
import json
import sqlite3
from pathlib import Path

import numpy as np
import pandas as pd


EXPECTED_MODELS = {
    **{f"P{i:02d}": 0 for i in range(1, 21)},
    **{f"B{i:02d}": 1 for i in range(1, 17)},
}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def load_dataset(path):
    path = Path(path).resolve()

    require(path.is_file(), "Dataset not found")

    with sqlite3.connect(
        path.as_uri() + "?mode=ro",
        uri=True,
    ) as db:

        require(
            db.execute("PRAGMA integrity_check").fetchone()[0]
            == "ok",
            "Database integrity error",
        )

        require(
            not db.execute("PRAGMA foreign_key_check").fetchall(),
            "Foreign key error",
        )

        config = json.loads(
            db.execute(
                "SELECT value FROM metadata WHERE key='config'"
            ).fetchone()[0]
        )

        rows = db.execute("""
            SELECT
                o.task_id,
                o.behavior,
                o.context,
                o.operations,
                o.requests,
                o.events,
                l.model_id,
                l.is_bot,
                l.seed,
                l.split
            FROM observations o
            JOIN labels l ON o.task_id = l.task_id
            ORDER BY o.task_id
        """).fetchall()

        observation_count = db.execute(
            "SELECT COUNT(*) FROM observations"
        ).fetchone()[0]

        label_count = db.execute(
            "SELECT COUNT(*) FROM labels"
        ).fetchone()[0]

    require(config["split"] == "development", "Wrong split")
    require(config["days"] == 7, "Wrong observation period")
    require(config["schema_version"] == 1, "Wrong schema")
    require(config["players_per_model"] == 500, "Wrong model size")
    require(len(rows) == observation_count == label_count == 18000,
            "Record count mismatch")

    records = []
    behavior_keys = None
    context_keys = None

    for row in rows:
        task_id, behavior, context, ops, req, events, model, bot, seed, split = row

        behavior = json.loads(behavior)
        context = json.loads(context)

        require(model in EXPECTED_MODELS, "Unknown model")
        require(bot == EXPECTED_MODELS[model], "Label mismatch")
        require(split == "development", "Split mismatch")
        require(len(behavior) == 57, "Behavior schema mismatch")
        require(len(context) == 32, "Context schema mismatch")

        if behavior_keys is None:
            behavior_keys = sorted(behavior)
            context_keys = sorted(context)

        require(sorted(behavior) == behavior_keys,
                "Inconsistent behavior keys")
        require(sorted(context) == context_keys,
                "Inconsistent context keys")

        for values in (behavior, context):
            for key, value in values.items():
                if value is not None:
                    require(
                        type(value) in (int, float)
                        and np.isfinite(value)
                        and value >= 0,
                        f"Invalid feature: {key}",
                    )

        require(0 <= ops <= req <= events, "Invalid event counts")
        require(context["days"] == 7, "Invalid observation days")
        require(context["total_operations"] == ops,
                "Operation count mismatch")
        require(context["total_requests"] == req,
                "Request count mismatch")

        record = {
            "task_id": task_id,
            "model_id": model,
            "is_bot": bot,
            "seed": seed,
            "operations": ops,
            "requests": req,
            "events": events,
        }

        record.update({
            f"behavior__{key}": value
            for key, value in behavior.items()
        })

        record.update({
            f"context__{key}": value
            for key, value in context.items()
        })

        records.append(record)

    frame = pd.DataFrame(records)

    require(frame["task_id"].is_unique, "Duplicate task IDs")
    require(frame["seed"].is_unique, "Duplicate seeds")

    counts = frame.groupby("model_id").size().to_dict()

    require(
        counts == {model: 500 for model in EXPECTED_MODELS},
        "Model balance mismatch",
    )

    features = (
        [f"behavior__{key}" for key in behavior_keys]
        + [f"context__{key}" for key in context_keys]
    )

    for feature in features:
        frame[feature] = pd.to_numeric(
            frame[feature],
            errors="raise",
        ).astype(float)

    return frame, features, config


def summarize(series):
    valid = series.dropna()
    count = len(valid)
    total = len(series)

    result = {
        "total": total,
        "valid": count,
        "missing": total - count,
        "missing_rate": (total - count) / total if total else None,
        "zero_count": int((valid == 0).sum()),
        "unique_values": int(valid.nunique()),
    }

    quantiles = {
        "p01": 0.01,
        "p05": 0.05,
        "p25": 0.25,
        "median": 0.50,
        "p75": 0.75,
        "p95": 0.95,
        "p99": 0.99,
        "p999": 0.999,
    }

    if count:
        result.update({
            "mean": float(valid.mean()),
            "std": float(valid.std(ddof=0)),
            "min": float(valid.min()),
            "max": float(valid.max()),
        })

        result.update({
            name: float(valid.quantile(q))
            for name, q in quantiles.items()
        })
    else:
        result.update({
            name: None
            for name in (
                "mean", "std", "min", "max", *quantiles
            )
        })

    return result


def build_statistics(frame, features):
    groups = [
        ("all", frame),
        ("normal", frame[frame["is_bot"] == 0]),
        ("bot", frame[frame["is_bot"] == 1]),
    ]

    groups.extend(
        (model, frame[frame["model_id"] == model])
        for model in sorted(EXPECTED_MODELS)
    )

    records = []

    for group_name, group in groups:
        for feature in features:
            category, name = feature.split("__", 1)

            records.append({
                "group": group_name,
                "category": category,
                "feature": name,
                **summarize(group[feature]),
            })

        print(f"[PASS] Statistics: {group_name} ({len(group):,})")

    return pd.DataFrame(records)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--dataset", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()

    output = Path(args.output)
    output.mkdir(parents=True, exist_ok=True)

    print("========== DATASET VALIDATION ==========")

    frame, features, config = load_dataset(args.dataset)

    print("[PASS] Database integrity")
    print("[PASS] Feature schema")
    print("[PASS] Model labels")
    print("[PASS] Model balance")
    print("[PASS] Unique task IDs and seeds")
    print("[PASS] Finite feature values")
    print("[PASS] Operation and request counts")

    print("\n========== BASIC STATISTICS ==========")

    stats = build_statistics(frame, features)

    require(len(stats) == 39 * 89, "Statistics count mismatch")

    require(
        (stats["valid"] + stats["missing"] == stats["total"]).all(),
        "Missing count mismatch",
    )

    stats.to_csv(
        output / "feature_statistics.csv",
        index=False,
    )

    missing = stats[
        (stats["group"] == "all")
        & (stats["category"] == "behavior")
    ].sort_values("missing_rate", ascending=False)

    missing.to_csv(
        output / "behavior_missing_rates.csv",
        index=False,
    )

    model_summary = frame.groupby(
        ["model_id", "is_bot"]
    ).agg(
        players=("task_id", "size"),
        operations=("operations", "sum"),
        requests=("requests", "sum"),
        events=("events", "sum"),
    ).reset_index()

    model_summary.to_csv(
        output / "model_summary.csv",
        index=False,
    )

    print("\n========== MISSING RATE TOP 15 ==========")

    print(
        missing[
            ["feature", "valid", "missing", "missing_rate"]
        ].head(15).to_string(index=False)
    )

    print("\n========== MODEL SUMMARY ==========")
    print(model_summary.to_string(index=False))

    print("\n========== FINAL SUMMARY ==========")
    print(f"Players: {len(frame):,}")
    print(f"Normal: {(frame['is_bot'] == 0).sum():,}")
    print(f"Bots: {(frame['is_bot'] == 1).sum():,}")
    print("Behavior features: 57")
    print("Context features: 32")
    print(f"Feature slots: {len(frame) * len(features):,}")
    print(f"Statistics groups: {stats['group'].nunique()}")
    print(f"Statistics rows: {len(stats):,}")
    print(f"Operations: {frame['operations'].sum():,}")
    print(f"Requests: {frame['requests'].sum():,}")
    print(f"Events: {frame['events'].sum():,}")
    print(f"Output: {output}")
    print("ALL STATISTICS CHECKS PASSED")


if __name__ == "__main__":
    main()
