from collections import Counter
from dataclasses import replace
from math import isfinite
from random import Random
from time import perf_counter

from .asset_features_v3 import extract_asset_features
from .asset_identity_v3 import AssetIdentity, AssetType
from .asset_integration_v3 import AssetAuditSession
from .bot_models_v3 import BOT_PROFILES_V3
from .cooldown_v3 import action_cooldown_seconds, is_beginner_active
from .fishing_models_v3 import sample_fishing_parameters
from .fishing_queue_v3 import FishingRequestQueue
from .independent_models_v3 import sample_independent_parameters
from .player_models import PlayerParameters
from .player_models_v3 import PLAYER_PROFILES_V3
from .simulator_v3 import simulate_day_v3, simulate_player_v3


PROFILES = PLAYER_PROFILES_V3 + BOT_PROFILES_V3
BY_ID = {p.model_id: p for p in PROFILES}

EXP = AssetIdentity("sim-player", AssetType.EXP)
GOLD = AssetIdentity("sim-player", AssetType.GOLD)
FISH = AssetIdentity("sim-player", AssetType.ITEM, "fish")
DROP = AssetIdentity("sim-player", AssetType.ITEM, "exploration_drop")
SELLER_GOLD = AssetIdentity("sim-seller", AssetType.GOLD)
BUYER_ITEM = AssetIdentity("sim-player", AssetType.ITEM, "market_item")
SELLER_ITEM = AssetIdentity("sim-seller", AssetType.ITEM, "market_item")


def validate(d, previous, *, e00):

    n = d.network
    c = d.collector
    i = d.independent_statistics
    f = d.fishing_statistics
    s = d.asset_statistics
    e = d.asset_fault_evaluation

    assert d.events_complete
    assert n.conservation_valid

    assert d.total_operations == n.original_requests == c.original_requests
    assert d.total_requests == n.total_requests == c.request_count
    assert c.request_count == sum(c.hourly_requests)

    assert c.rejected_requests == sum(c.hourly_rejections)
    assert c.rejected_requests == sum(c.rejection_reasons.values())

    assert d.total_operations == sum(d.hourly_actions)
    assert d.total_operations == sum(c.behavior.action_counts.values())

    assert c.behavior.start_count == d.total_operations
    assert c.behavior.finish_count == d.total_operations

    assert n.retry_requests == (
        n.timeout_retries
        + n.response_loss_retries
        + n.other_retries
    )

    assert n.pending_requests == (
        len(d.pending_network_events)
        + n.fishing_pending_requests
    )

    assert n.carried_in_requests == (
        previous.network.pending_requests if previous else 0
    )

    assert d.beginner_active == is_beginner_active(
        d.cooldown_mode, d.day
    )

    assert d.exploration_cooldown_seconds == action_cooldown_seconds(
        d.cooldown_mode, d.day, "exploration"
    )

    assert d.arena_cooldown_seconds == action_cooldown_seconds(
        d.cooldown_mode, d.day, "arena"
    )

    assert 0 <= d.active_seconds <= 86400

    for stat in c.timing.statistics.values():
        assert stat.count > 0
        assert isfinite(stat.mean)
        assert isfinite(stat.variance)
        assert stat.mean >= 0
        assert stat.variance >= 0

    assert i.conservation_valid
    assert i.allowed_requests == 0

    assert i.independent_requests == n.independent_requests
    assert i.independent_requests == n.independent_generated_requests

    assert f.conservation_valid
    assert f.reward_items == f.succeeded
    assert d.fishing.succeeded == f.succeeded
    assert d.fishing.failed == f.failed

    assert f.opened_at_start == (
        previous.fishing_statistics.pending_sessions
        if previous else 0
    )

    assert s.conservation_valid
    assert s.verified_operations == d.rewards.verified_operations

    assert s.verified_operations == (
        d.total_operations
        - c.behavior.action_counts.get("fishing", 0)
        + f.completed_sessions
    )

    assert s.integrity_violations == d.rewards.integrity_violations

    assert e.injected == e.detected
    assert e.detected == e.reason_matches
    assert e.detected == s.integrity_violations

    assert e.false_positives == 0
    assert e.missed == 0

    if previous:
        assert s.opening_balances == previous.asset_statistics.closing_balances

    if e00:
        assert s.integrity_violations == 0
        assert s.expected_changes == s.actual_changes

        delta = s.actual_changes

        assert delta.get(EXP, 0) == d.rewards.exp_earned

        assert delta.get(GOLD, 0) == (
            d.rewards.gold_earned - d.rewards.gold_spent
        )

        assert delta.get(FISH, 0) == f.reward_items

        assert (
            delta.get(FISH, 0) + delta.get(DROP, 0)
        ) == d.rewards.items_earned

        assert delta.get(GOLD, 0) + delta.get(SELLER_GOLD, 0) == 0

        assert delta.get(BUYER_ITEM, 0) + delta.get(SELLER_ITEM, 0) == 0

    return Counter(
        days=1,
        requests=d.total_requests,
        operations=d.total_operations,
        events=d.total_events,
        independent=n.independent_requests,
        fishing=f.start_requests + f.finish_requests,
        verified=s.verified_operations,
        injected=e.injected,
        detected=e.detected,
        rejected=c.rejected_requests,
    )


def simulate_and_validate(profile, seed, fault, protect):

    days = simulate_player_v3(
        profile,
        Random(seed),
        days=7,
        include_fishing=True,
        include_independent=True,
        protect_fishing_start=protect,
        asset_fault_model=fault,
    )

    total = Counter()
    previous = None

    for expected_day, d in enumerate(days):
        assert d.day == expected_day

        try:
            total.update(validate(
                d, previous, e00=fault == "E00"
            ))

        except AssertionError:
            print(
                f"[FAIL] {profile.model_id} "
                f"seed={seed} day={d.day} fault={fault}",
                flush=True,
            )
            raise

        previous = d

    features = extract_asset_features(days)

    assert features["asset_audited_days"] == 7
    assert features["asset_missing_days"] == 0
    assert features["asset_verified_operations"] == total["verified"]
    assert features["asset_integrity_violations"] == total["detected"]

    return days, total, features


def projected(d):

    return replace(
        d,
        asset_statistics=None,
        asset_fault_evaluation=None,
        rewards=replace(
            d.rewards,
            verified_operations=0,
            integrity_violations=0,
        ),
    )


def main():

    start = perf_counter()

    assert len(PROFILES) == len(BY_ID) == 36

    print("========== V3 FINAL INTEGRATION ==========")
    print("36モデル / 2乱数条件 / 7日間")
    print("Seed 127: E00")
    print("Seed 939: E08")

    total = Counter()
    maxday = 0
    comparisons = {}
    equal_pairs = {"P02": "B07", "P14": "B16"}

    for seed, fault, protect in [
        (127, "E00", False),
        (939, "E08", True),
    ]:

        print(f"\n========== SEED {seed} / {fault} ==========")

        for profile in PROFILES:

            days, counts, features = simulate_and_validate(
                profile, seed, fault, protect
            )

            peak = max(d.total_events for d in days)
            maxday = max(maxday, peak)

            total.update(counts)

            if profile.model_id in equal_pairs:
                comparisons[profile.model_id] = (days, features)

            elif profile.model_id in equal_pairs.values():

                key = next(
                    k for k, v in equal_pairs.items()
                    if v == profile.model_id
                )

                assert comparisons.pop(key) == (days, features)

                print(
                    f"[PASS] 同一観測・特徴量 "
                    f"{key}/{profile.model_id}",
                    flush=True,
                )

            print(
                f"[PASS] {profile.model_id} | "
                f"requests={counts['requests']:,} "
                f"events={counts['events']:,} "
                f"verified={counts['verified']:,} "
                f"faults={counts['injected']:,} "
                f"peak/day={peak:,}",
                flush=True,
            )

        assert not comparisons

    assert total["days"] == 504
    assert total["independent"] > 0
    assert total["fishing"] > 0
    assert total["injected"] == total["detected"] > 0

    print("\n========== AUDIT INDEPENDENCE ==========")

    options = dict(
        days=2,
        include_fishing=True,
        include_independent=True,
        protect_fishing_start=True,
    )

    a = simulate_player_v3(
        BY_ID["P02"],
        Random(77),
        **options,
    )

    b = simulate_player_v3(
        BY_ID["P02"],
        Random(77),
        **options,
        asset_fault_model="E00",
    )

    c = simulate_player_v3(
        BY_ID["P02"],
        Random(77),
        **options,
        asset_fault_model="E08",
    )

    assert a == tuple(map(projected, b))
    assert a == tuple(map(projected, c))

    assert b == simulate_player_v3(
        BY_ID["P02"],
        Random(77),
        **options,
        asset_fault_model="E00",
    )

    for x, y in zip(b, c):
        assert (
            x.asset_statistics.expected_changes
            == y.asset_statistics.expected_changes
        )

    print("[PASS] 資産監査による通常行動への影響なし")
    print("[PASS] 乱数再現性")

    print("\n========== FULL 24H STRESS ==========")

    p = PlayerParameters(
        24, 0.1, 0.01, 0.2, 0.2,
        "debug", (100, 0, 0, 0),
    )

    d = simulate_day_v3(
        p,
        0,
        86400,
        Random(88),
        independent_parameters=sample_independent_parameters(
            "B09", Random(89)
        ),
        fishing_parameters=sample_fishing_parameters(
            "B09", Random(90)
        ),
        fishing_queue=FishingRequestQueue(
            Random(91),
            retry_rate=p.retry_rate,
            parallel_rate=p.parallel_rate,
        ),
        asset_audit=AssetAuditSession(Random(92)),
    )

    stress = validate(d, None, e00=True)

    assert d.active_seconds == 86400
    assert d.total_events > 4096

    print(
        f"[PASS] 24時間デバッグ探索 | "
        f"events={d.total_events:,} "
        f"requests={d.total_requests:,} "
        f"verified={stress['verified']:,} "
        f"truncation=0"
    )

    idle = simulate_day_v3(
        p,
        0,
        0,
        Random(94),
        independent_parameters=sample_independent_parameters(
            "B09", Random(95)
        ),
        fishing_parameters=sample_fishing_parameters(
            "B09", Random(96)
        ),
        asset_audit=AssetAuditSession(Random(97)),
    )

    validate(idle, None, e00=True)

    assert idle.total_events == 0

    assert extract_asset_features(
        (idle,)
    )["asset_integrity_violation_rate"] is None

    print("[PASS] 完全非活動日")

    print("\n========== V3 FINAL SUMMARY ==========")
    print("行動モデル: 36")
    print("仮想プレイヤー: 72")
    print(f"観測日数: {total['days']:,}")
    print(f"正常操作数: {total['operations']:,}")
    print(f"総通信数: {total['requests']:,}")
    print(f"総イベント数: {total['events']:,}")
    print(f"独立要求数: {total['independent']:,}")
    print(f"釣り通信数: {total['fishing']:,}")
    print(f"資産監査操作数: {total['verified']:,}")
    print(
        f"資産異常注入/検知: "
        f"{total['injected']:,}/{total['detected']:,}"
    )
    print("資産異常誤検知/見逃し: 0/0")
    print(f"1日最大イベント数: {maxday:,}")
    print("打ち切り日数: 0")
    print(f"追加24時間イベント数: {stress['events']:,}")
    print(f"処理時間: {perf_counter() - start:.2f}秒")
    print("ALL CHECKS PASSED")


if __name__ == "__main__":
    main()
