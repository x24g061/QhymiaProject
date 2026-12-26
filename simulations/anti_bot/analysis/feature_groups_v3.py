from __future__ import annotations

import argparse

from .statistics_v3 import load_dataset, require


FEATURE_GROUPS = {
    "G01": (
        "conflict_rejections_fraction",
        "cooldown_rejections_fraction",
        "duplicate_rejections_fraction",
        "independent_conflict_rejections_fraction",
        "independent_cooldown_rejections_fraction",
        "independent_independent_requests_fraction",
        "independent_max_burst_size",
        "independent_max_cooldown_streak",
        "independent_max_requests_per_second",
    ),

    "G02": (
        "independent_interval_mean",
        "independent_interval_cv",
    ),

    "G03": tuple(
        f"t{metric}_exploration_{stat}"
        for metric in ("01", "03", "04", "06")
        for stat in ("mean", "cv")
    ),

    "G04": tuple(
        f"t{metric}_arena_{stat}"
        for metric in ("01", "03", "04", "06")
        for stat in ("mean", "cv")
    ),

    "G05": (
        *tuple(f"J{i:02d}" for i in range(1, 13)),
        "fishing_rejections_fraction",
        "t03_fishing_mean",
        "t03_fishing_cv",
        "t04_fishing_mean",
        "t04_fishing_cv",
    ),

    "G06": (
        "t03_market_mean",
        "t03_market_cv",
        "t04_market_mean",
        "t04_market_cv",
    ),

    "G07": (
        "occupied_hour_fraction",
        "peak_daily_occupied_hours",
        "operations_per_occupied_hour",
    ),

    "G08": (
        "exploration_share",
        "arena_share",
        "fishing_share",
        "market_share",
        "same_action_transition_fraction",
    ),

    "G09": (
        "independent_near_cooldown_fraction",
    ),
}


GROUP_NAMES = {
    "G01": "Communication anomalies",
    "G02": "Communication regularity",
    "G03": "Exploration",
    "G04": "Arena",
    "G05": "Fishing",
    "G06": "Market",
    "G07": "Activity volume",
    "G08": "Action composition",
    "G09": "Near cooldown behavior",
}


CONTEXT_ONLY_GROUPS = frozenset({
    "G08",
})


REDUNDANCY_CLUSTERS = (
    (
        "J01",
        "fishing_share",
    ),
    (
        "J02",
        "t03_fishing_mean",
    ),
    (
        "J10",
        "t03_fishing_cv",
    ),
    (
        "conflict_rejections_fraction",
        "independent_conflict_rejections_fraction",
    ),
    (
        "cooldown_rejections_fraction",
        "independent_cooldown_rejections_fraction",
        "independent_independent_requests_fraction",
    ),
    (
        "independent_max_burst_size",
        "independent_max_cooldown_streak",
    ),
    (
        "occupied_hour_fraction",
        "peak_daily_occupied_hours",
    ),
)


FEATURE_TO_GROUP = {
    feature: group
    for group, features in FEATURE_GROUPS.items()
    for feature in features
}


def validate_groups(features):
    assigned = [
        feature
        for group in FEATURE_GROUPS.values()
        for feature in group
    ]

    require(
        len(assigned) == 57,
        "Invalid feature count",
    )

    require(
        len(set(assigned)) == len(assigned),
        "Duplicate feature assignment",
    )

    require(
        set(assigned) == set(features),
        "Feature schema mismatch: "
        f"missing={set(features) - set(assigned)}, "
        f"unexpected={set(assigned) - set(features)}",
    )

    require(
        set(FEATURE_GROUPS) == set(GROUP_NAMES),
        "Group name mismatch",
    )

    require(
        CONTEXT_ONLY_GROUPS <= set(FEATURE_GROUPS),
        "Invalid context group",
    )

    clustered = [
        feature
        for cluster in REDUNDANCY_CLUSTERS
        for feature in cluster
    ]

    require(
        len(clustered) == len(set(clustered)),
        "Overlapping redundancy clusters",
    )

    require(
        set(clustered) <= set(assigned),
        "Unknown clustered feature",
    )

    require(
        all(
            len(cluster) >= 2
            for cluster in REDUNDANCY_CLUSTERS
        ),
        "Invalid redundancy cluster",
    )


def main():
    parser = argparse.ArgumentParser()

    parser.add_argument("--dataset", required=True)

    args = parser.parse_args()

    frame, features, _ = load_dataset(args.dataset)

    behavior = [
        feature.removeprefix("behavior__")
        for feature in features
        if feature.startswith("behavior__")
    ]

    validate_groups(behavior)

    print("========== FEATURE GROUPS ==========")

    for group, members in FEATURE_GROUPS.items():
        print(
            f"\n{group}: {GROUP_NAMES[group]}"
            f" ({len(members)} features)"
        )

        for feature in members:
            column = frame[f"behavior__{feature}"]

            coverage = column.notna().mean()

            print(
                f"  {feature}: "
                f"coverage={coverage:.4%}"
            )

    print("\n========== REDUNDANCY CLUSTERS ==========")

    for index, cluster in enumerate(
        REDUNDANCY_CLUSTERS, 1
    ):
        print(f"R{index:02d}: {', '.join(cluster)}")

    print("\n========== VALIDATION ==========")
    print("[PASS] All 57 features assigned")
    print("[PASS] No duplicate assignments")
    print("[PASS] Dataset schema matched")
    print("[PASS] Redundancy clusters validated")
    print("[PASS] Context-only groups validated")

    print("\n========== FINAL SUMMARY ==========")
    print(f"Players: {len(frame):,}")
    print(f"Features: {len(behavior)}")
    print(f"Groups: {len(FEATURE_GROUPS)}")
    print(f"Redundancy clusters: {len(REDUNDANCY_CLUSTERS)}")
    print("Removed features: 0")
    print("ALL FEATURE GROUP CHECKS PASSED")


if __name__ == "__main__":
    main()
