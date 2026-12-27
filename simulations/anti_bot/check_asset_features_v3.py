"""Observable feature regression checks, separate from feature extraction."""
from collections import Counter
from dataclasses import replace
from math import isfinite
from random import Random
from types import SimpleNamespace

from .asset_features_v3 import ASSET_REASON_CODES, extract_asset_features
from .asset_identity_v3 import AssetIdentity, AssetType
from .asset_integration_v3 import AssetAuditSession
from .asset_fault_models_v3 import ASSET_FAULT_PROFILES
from .player_models import PlayerParameters, sample_parameters
from .player_models_v3 import PLAYER_PROFILES_V3
from .bot_models_v3 import BOT_PROFILES_V3
from .fishing_models_v3 import sample_fishing_parameters
from .independent_models_v3 import sample_independent_parameters
from .fishing_queue_v3 import FishingRequestQueue
from .simulator_v3 import simulate_day_v3, simulate_player_v3


def main():
    passed = 0
    schema = set(extract_asset_features(()))

    def ok(label):
        nonlocal passed
        passed += 1
        print(f"[PASS] {label}")

    def features(days):
        result = extract_asset_features(days)
        assert set(result) == schema
        for k, value in result.items():
            assert value is None or (
                type(value) in (int, float) and isfinite(value) and value >= 0
            ), (k, value)
            if k.endswith(("_rate", "_coverage", "_normalized_gap")):
                assert value is None or value <= 1, (k,value)
        return result

    def rejects(days):
        try:
            features(days)
        except ValueError:
            return
        raise AssertionError("Malformed audit was accepted")

    def day(number, stats):
        return SimpleNamespace(day=number, asset_statistics=stats)

    print("========== ASSET FEATURE CONTRACT ==========")
    empty = features([])
    missing = features([day(0,None)])
    assert empty["asset_audit_coverage"] is None
    assert missing["asset_audit_coverage"] == 0
    assert missing["asset_missing_days"] == 1
    for f in (empty,missing):
        assert f["asset_has_observed_operations"] == 0
        assert f["asset_integrity_violation_rate"] is None
        assert f["asset_exp_normalized_gap"] is None
    ok("empty/missing audit is not classified as zero-risk")

    audit = AssetAuditSession(Random(1))
    audit.begin_day(0, False)
    zero, _ = audit.finish_day()
    f = features([day(0,zero),day(1,None)])
    assert f["asset_audit_coverage"] == 0.5
    assert f["asset_audited_days"] == f["asset_missing_days"] == 1
    assert f["asset_active_audit_days"] == 0
    assert f["asset_integrity_violation_rate"] is None
    ok("audited no-action day distinguished from missing data")

    rejects([day(0,zero),day(0,zero)])
    rejects([day(-1,zero)])
    rejects([day(0,replace(zero,conservation_valid=False))])
    rejects([day(0,replace(zero,verified_operations=1))])
    rejects([day(0,replace(zero,reason_counts={"R99":0}))])
    rejects([day(0,replace(zero,applied_batches=True))])
    ok("malformed audit records fail explicitly")

    # A synthetic pair of opposite deviations across assets and days.
    # Both are detectable even when the sum of signed deltas is zero.
    x = AssetIdentity("one",AssetType.GOLD)
    y = AssetIdentity("two",AssetType.GOLD)
    base = replace(zero, verified_operations=1, applied_batches=1,
                   integrity_violations=1, reason_counts={"R02":1},
                   action_counts={"market":1},
                   expected_changes={x:-10,y:10},actual_changes={x:-5,y:5})
    reverse = replace(base,expected_changes={x:-10,y:10},actual_changes={x:-15,y:15})
    d = [day(1,base),day(2,reverse)]
    f = features(d)
    assert f["asset_gold_positive_gap"] == f["asset_gold_negative_gap"] == 10
    assert f["asset_gold_absolute_gap"] == 20
    assert f["asset_gold_normalized_gap"] == 0.25
    assert f["asset_r02_rate"] == f["asset_integrity_violation_rate"] == 1
    assert features(reversed(d)) == f
    ok("opposing deviations cannot cancel across identities or days")

    x2=replace(x,owner_id="renamed-a")
    y2=replace(y,owner_id="renamed-b")
    remap={x:x2,y:y2}
    def rename(s):
        return replace(s,expected_changes={remap[k]:v for k,v in s.expected_changes.items()},
                       actual_changes={remap[k]:v for k,v in s.actual_changes.items()})
    assert features([day(8,rename(base)),day(9,rename(reverse))]) == f
    ok("owner identifier and absolute day are not exported")

    one_sided = replace(base,expected_changes={},actual_changes={x:10},
                        reason_counts={"R06":1})
    f = features([day(0,one_sided)])
    assert f["asset_gold_normalized_gap"] == 1
    multi = replace(one_sided,reason_counts={"R02":1,"R06":1})
    f = features([day(0,multi)])
    assert f["asset_r02_rate"] == f["asset_r06_rate"] == 1
    assert f["asset_integrity_violation_rate"] == 1
    ok("unexpected assets and overlapping reasons handled without division by zero")

    print("\n========== ALL 36 BEHAVIOR MODELS (E00) ==========")
    normal_total = 0
    profiles = PLAYER_PROFILES_V3 + BOT_PROFILES_V3
    assert len(profiles) == 36
    for profile in profiles:
        params = sample_parameters(profile,Random(11))
        observation = simulate_day_v3(
            params,0,1800,Random(14),
            fishing_parameters=sample_fishing_parameters(profile.model_id,Random(12)),
            independent_parameters=sample_independent_parameters(profile.model_id,Random(13)),
            asset_audit=AssetAuditSession(Random(15)),
        )
        f = features([observation])
        assert f["asset_integrity_violations"] == 0
        assert f["asset_gold_absolute_gap"] == f["asset_item_absolute_gap"] == f["asset_exp_absolute_gap"] == 0
        # The minimal observable projection contains no model/evaluation fields.
        assert features([day(observation.day,observation.asset_statistics)]) == f
        normal_total += f["asset_verified_operations"]
        ok(f"{profile.model_id} | verified={f['asset_verified_operations']}")

    print("\n========== ALL 10 ASSET FAULT MODELS ==========")
    params = PlayerParameters(2,0.5,0.2,0.1,0.1,"both",(1,1,1,1))
    injected_total = detected_total = 0
    for model_id in ASSET_FAULT_PROFILES:
        a = AssetAuditSession(Random(113),model_id)
        queue = FishingRequestQueue(Random(114),retry_rate=params.retry_rate,parallel_rate=params.parallel_rate)
        days = []
        cooldown,pending = None,()
        for i in range(4):
            observation = simulate_day_v3(
                params,i,3600,Random(200+i),
                initial_cooldown_ready_at=cooldown,pending_network_events=pending,
                fishing_parameters=sample_fishing_parameters("P11",Random(112)),
                fishing_queue=queue,asset_audit=a)
            days.append(observation)
            cooldown=observation.cooldown_ready_at_end
            if cooldown is not None:
                cooldown-=86400
            pending=observation.pending_network_events
        f = features(days)
        checks = sum(d.asset_statistics.verified_operations for d in days)
        injected=sum(d.asset_fault_evaluation.injected for d in days)
        detected=sum(d.asset_fault_evaluation.detected for d in days)
        assert sum(d.asset_fault_evaluation.false_positives for d in days)==0
        assert f["asset_verified_operations"] == checks
        assert f["asset_integrity_violations"] == detected == injected
        assert f["asset_integrity_violation_rate"] == detected/checks
        for reason in ASSET_REASON_CODES:
            assert f[f"asset_{reason.lower()}_count"]==sum(
                d.asset_statistics.reason_counts.get(reason,0) for d in days)
        assert features(reversed(days)) == f
        assert features(day(d.day,d.asset_statistics) for d in days)==f
        assert features(replace(d,asset_fault_evaluation=None) for d in days)==f
        assert injected > 0 or model_id == "E00"
        injected_total+=injected
        detected_total+=detected
        ok(f"{model_id} | verified={checks} injected={injected} observed={detected}")
    by_id={p.model_id:p for p in profiles}
    a=simulate_player_v3(by_id["P02"],Random(77),days=2,include_fishing=True,
                          include_independent=True,asset_fault_model="E00")
    b=simulate_player_v3(by_id["B07"],Random(77),days=2,include_fishing=True,
                          include_independent=True,asset_fault_model="E00")
    assert a==b and features(a)==features(b)
    assert all("fault" not in k and "model_id" not in k and "balance" not in k for k in schema)
    ok("identical normal/BOT observation models and zero ground-truth leakage")

    print("\n========== SUMMARY ==========")
    print(f"Feature schema columns: {len(schema)}")
    print(f"Normal verified operations: {normal_total:,}")
    print(f"Injected/observed: {injected_total:,}/{detected_total:,}")
    print(f"Passed conditions: {passed}")
    print("ALL CHECKS PASSED")


if __name__ == "__main__":
    main()
