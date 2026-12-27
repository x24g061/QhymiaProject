from dataclasses import replace
from random import Random
from math import isclose

from .features_a9 import extract_a9_features
from .player_models import sample_parameters
from .player_models_v3 import PLAYER_PROFILES_V3
from .bot_models_v3 import BOT_PROFILES_V3
from .fishing_models_v3 import sample_fishing_parameters
from .independent_models_v3 import sample_independent_parameters
from .fishing_queue_v3 import FishingRequestQueue
from .asset_integration_v3 import AssetAuditSession
from .simulator_v3 import simulate_day_v3


def simulate(profile, fault=None):

    p = sample_parameters(profile, Random(31))
    fp = sample_fishing_parameters(profile.model_id, Random(32))
    ip = sample_independent_parameters(profile.model_id, Random(33))

    q = FishingRequestQueue(
        Random(34),
        retry_rate=p.retry_rate,
        parallel_rate=p.parallel_rate,
    )

    audit = (
        AssetAuditSession(Random(35), fault)
        if fault is not None else None
    )

    observations = []
    cooldown, pending = None, ()

    for day, active in enumerate((1800, 900)):

        d = simulate_day_v3(
            p,
            day,
            active,
            Random(36+day),
            initial_cooldown_ready_at=cooldown,
            pending_network_events=pending,
            independent_parameters=ip,
            fishing_parameters=fp,
            fishing_queue=q,
            asset_audit=audit,
        )

        observations.append(d)

        cooldown = d.cooldown_ready_at_end

        if cooldown is not None:
            cooldown -= 86400

        pending = d.pending_network_events

    return tuple(observations)


def main():

    print("========== A9 FEATURES INITIAL CHECK ==========")

    profiles = PLAYER_PROFILES_V3 + BOT_PROFILES_V3

    assert len(profiles) == 36

    by_id = {p.model_id:p for p in profiles}

    empty = extract_a9_features(())

    schema = tuple(
        set(getattr(empty,k))
        for k in ("behavior", "context", "asset")
    )

    assert all(v is None for v in empty.behavior.values())

    print("[PASS] 空データ処理")

    results = {}

    for profile in profiles:

        obs = simulate(profile, "E00")
        f = extract_a9_features(obs)

        assert tuple(
            set(getattr(f,k))
            for k in ("behavior", "context", "asset")
        ) == schema

        assert f.context["total_requests"] == sum(
            d.total_requests for d in obs
        )

        assert f.asset["asset_integrity_violations"] == 0

        shares = [
            f.behavior[f"{a}_share"]
            for a in (
                "exploration",
                "arena",
                "fishing",
                "market",
            )
        ]

        if f.context["total_operations"]:
            assert isclose(sum(shares), 1.0)

        assert all(
            v is None or 0 <= v <= 1
            for k,v in f.behavior.items()
            if k.endswith(("_fraction","_share"))
        )

        results[profile.model_id] = f

        print(
            f"[PASS] {profile.model_id} | "
            f"{profile.name} | "
            f"requests={f.context['total_requests']:,}"
        )

    assert results["P02"] == results["B07"]
    assert results["P14"] == results["B16"]

    print("[PASS] 人間模倣モデル比較")

    normal = simulate(by_id["P02"], "E00")
    faulty = simulate(by_id["P02"], "E04")
    off = simulate(by_id["P02"])

    a,b,c = map(
        extract_a9_features,
        (normal,faulty,off)
    )

    assert a.behavior == b.behavior == c.behavior
    assert a.context == b.context == c.context
    assert b.asset["asset_integrity_violations"] > 0
    assert c.asset["asset_audit_coverage"] == 0

    print("[PASS] 資産監査と行動特徴量の分離")

    masked = tuple(
        replace(
            d,
            asset_fault_evaluation=None,
            planned_active_seconds=0,
        )
        for d in faulty
    )

    assert extract_a9_features(masked) == b

    print("[PASS] 正解ラベル・内部予定時間の排除")

    partial = extract_a9_features((
        normal[0],
        replace(
            normal[1],
            fishing_statistics=None,
            independent_statistics=None,
        ),
    ))

    assert partial.context["fishing_observed_days"] == 1
    assert partial.context["independent_observed_days"] == 1

    assert all(
        v is None
        for k,v in partial.behavior.items()
        if k.startswith(("J","independent_"))
    )

    print("[PASS] 欠損データ処理")

    for invalid in (
        (normal[0], normal[0]),
        (replace(normal[0], events_complete=False),),
    ):
        try:
            extract_a9_features(invalid)

        except ValueError:
            pass

        else:
            raise AssertionError("Invalid window accepted")

    print("[PASS] 不正な観測期間の拒否")

    print("\n========== SUMMARY ==========")
    print(f"行動特徴量: {len(schema[0])}")
    print(f"文脈情報: {len(schema[1])}")
    print(f"独立資産監査項目: {len(schema[2])}")
    print(f"総項目数: {sum(map(len,schema))}")
    print("ALL CHECKS PASSED")


if __name__ == "__main__":
    main()
