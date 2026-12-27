"""Deterministic V3 asset boundary regression checks (simulation only)."""
from dataclasses import replace
from random import Random
from unittest.mock import patch

from .asset_identity_v3 import AssetIdentity, AssetType, OperationIdentity, TransactionIdentity
from .asset_integration_v3 import AssetAuditSession
from .asset_integrity_v3 import AssetIntegrityValidator
from .asset_ledger_v3 import AssetLedger
from .reward_policy_v3 import RewardDecision, expected_rewards
from .observation_v3 import ActionEvent, ActionResult, EventType, SessionObservation
from .cooldown_v3 import is_beginner_active
from .fishing_models_v3 import FishingAttemptPlan, FishingFinishPlan, sample_fishing_parameters
from .fishing_queue_v3 import FishingRequestQueue
from .network_config_v3 import NetworkTimingConfig
from .player_models import PlayerParameters
from .simulator_v3 import simulate_day_v3


def main():
    cases = 0
    p = "sim-player"
    seller = "sim-seller"
    exp = AssetIdentity(p, AssetType.EXP)
    fish = AssetIdentity(p, AssetType.ITEM, "fish")
    gold = AssetIdentity(p, AssetType.GOLD)
    sgold = AssetIdentity(seller, AssetType.GOLD)
    item = AssetIdentity(p, AssetType.ITEM, "market_item")
    sitem = AssetIdentity(seller, AssetType.ITEM, "market_item")

    def passed(label):
        nonlocal cases
        cases += 1
        print(f"[PASS] {label}")

    def reject(fn, *args, **kwargs):
        try:
            fn(*args, **kwargs)
        except (ValueError, RuntimeError):
            return
        raise AssertionError(f"Expected rejection: {fn.__name__}")

    def event(action, operation_id, result=ActionResult.SUCCESS, **kwargs):
        return ActionEvent(1.0, action, operation_id, EventType.FINISH, result=result, **kwargs)

    def verify_day(audit):
        stats, evaluation = audit.finish_day()
        assert stats.conservation_valid
        assert evaluation.missed == 0
        return stats, evaluation

    print("========== ASSET DAY BOUNDARIES ==========")
    audit = AssetAuditSession(Random(11))
    decision = RewardDecision(base_exp=12)
    for invalid_day in (-1, 0.0, True):
        reject(audit.begin_day, invalid_day, False)
        assert audit.day is None and not audit.active
    passed("invalid first day rejected without state change")
    audit.begin_day(2, is_beginner_active("beginner", 2))
    reject(audit.begin_day, 2, True)
    e = event("exploration", 1, exp_reward=24)
    assert audit.settle(e, decision, 2).valid
    before = audit.ledger.snapshot()
    reject(audit.settle, e, decision, 2)
    assert audit.ledger.snapshot() == before
    passed("same-day duplicate registration cannot add EXP")

    failure = event("exploration", 2, ActionResult.FAILURE)
    for d in (3, -1, 2.0, True):
        reject(audit.settle, failure, RewardDecision(), d)
        assert audit.ledger.snapshot() == before and not audit.validator.pending
    passed("future/invalid origin rejected even for zero-reward operation")
    assert audit.settle(failure, RewardDecision(), 2).valid
    reject(audit.settle, failure, RewardDecision(), 2)
    passed("zero-reward operation also has exactly one identity")

    d2, ev2 = verify_day(audit)
    assert d2.verified_operations == 2 and ev2.false_positives == 0
    assert d2.actual_changes == {exp: 24}
    reject(audit.finish_day)
    reject(audit.settle, e, decision, 2)
    for d in (1, 2, 4, 3.0):
        reject(audit.begin_day, d, False)
        assert audit.day == 2 and not audit.active
    passed("audit lifecycle requires consecutive integer days")

    audit.begin_day(3, is_beginner_active("beginner", 3))
    # Same local operation ID on a new day must be a different operation.
    e3 = replace(e, exp_reward=12)
    assert audit.settle(e3, decision, 3).valid
    before = audit.ledger.snapshot()
    reject(audit.settle, e3, decision, 2)
    assert audit.ledger.snapshot() == before
    d3, ev3 = verify_day(audit)
    assert d3.opening_balances == d2.closing_balances
    assert d3.actual_changes == {exp: 12} and ev3.false_positives == 0
    assert d3.closing_balances[exp] == 36
    passed("day 2/3 beginner expiry, reused local ID, old-day replay and balance carry")
    audit.begin_day(4, False)
    d4, ev4 = verify_day(audit)
    assert d4.opening_balances == d4.closing_balances == d3.closing_balances
    assert d4.verified_operations == d4.integrity_violations == 0
    assert d4.actual_changes == d4.expected_changes == {}
    passed("empty audit day preserves balances")

    print("\n========== TRANSACTION BOUNDARIES ==========")
    op = OperationIdentity(p, 2, "market", 1)
    rows = expected_rewards(op, 2, ActionResult.SUCCESS, RewardDecision(market_price=35), True, seller)
    initial = {gold: 100, sgold: 0, sitem: 10}
    ledger = AssetLedger(initial)
    validator = AssetIntegrityValidator(ledger)
    validator.register(op, rows)
    assert validator.verify(op, rows).valid
    settled = ledger.snapshot()
    assert settled[gold] == 65 and settled[sgold] == 35
    assert settled[item] == 1 and settled[sitem] == 9
    replay = tuple(replace(m, settlement_day=3) for m in rows)
    result = validator.verify(op, replay)
    assert not result.valid and "R04" in result.reasons and "R10" in result.reasons
    assert not result.applied and ledger.snapshot() == settled
    assert ledger.conservation_valid
    passed("same transaction IDs replayed next day are detected and rejected")

    # Mix a fresh row and a duplicated row: neither may be applied.
    fresh = replace(rows[3], transaction=TransactionIdentity(op, 100), settlement_day=3)
    reject(ledger.apply_batch, (fresh, replay[0]))
    assert ledger.snapshot() == settled and ledger.conservation_valid
    passed("market batch rollback on duplicate transaction, including fresh rows")

    # Injected faults are observed rather than always blocked. A new transaction
    # index is not the same transaction ID, so the validator must flag it.
    v = AssetIntegrityValidator(AssetLedger(initial))
    v.register(op, rows)
    result = v.verify(op, (*rows, fresh))
    assert not result.valid and "R04" in result.reasons
    assert result.applied and v.ledger.balance(item) == 2
    assert v.ledger.conservation_valid
    passed("duplicate reward with new transaction index detected in monitor mode")

    v = AssetIntegrityValidator(AssetLedger(initial))
    v.register(op, rows)
    result = v.verify(op, replay, apply=False)
    assert not result.valid and "R11" in result.reasons
    assert v.ledger.snapshot() == initial
    passed("incorrect settlement day detected independently of operation origin")

    print("\n========== FISHING DAY BOUNDARIES ==========")
    timing = NetworkTimingConfig(retry_delay=(2,2), parallel_delay=(3,3),
                                 timeout_fraction=0, response_loss_fraction=1)
    fp = sample_fishing_parameters("P11", Random(12))

    def fishing_case(label, start, plan, *, retry, protect, expected):
        pms = PlayerParameters(1, 0, 0, retry, retry, "normal", (0,0,100,0))
        queue = FishingRequestQueue(Random(13), retry_rate=retry, parallel_rate=retry,
                                   protect_start=protect, config=timing)
        a = AssetAuditSession(Random(14))
        # Exactly one local fishing attempt with fixed timing.
        with patch("simulations.anti_bot.event_engine_v3.generate_sessions",
                   return_value=(SessionObservation(start,start+plan.duration,0),)), patch(
                   "simulations.anti_bot.event_engine_v3.generate_fishing_attempt", return_value=plan):
            d0 = simulate_day_v3(pms, 0, int(plan.duration), Random(15),
                                 fishing_parameters=fp, fishing_queue=queue, asset_audit=a)
        d1 = simulate_day_v3(pms, 1, 0, Random(16), fishing_parameters=fp,
                             fishing_queue=queue, asset_audit=a)
        assert queue.conservation_valid and queue.queue.pending_count == 0
        assert d0.total_operations == 1 and d1.total_operations == 0
        for d in (d0,d1):
            s, ev = d.asset_statistics, d.asset_fault_evaluation
            assert d.network.conservation_valid and s.conservation_valid
            assert s.integrity_violations == ev.false_positives == 0
            assert s.actual_changes == s.expected_changes
            assert s.actual_changes.get(fish,0) == d.fishing_statistics.reward_items
            assert d.rewards.items_earned == d.fishing_statistics.reward_items
        actual = tuple(d.asset_statistics.actual_changes.get(fish,0) for d in (d0,d1))
        assert actual == expected, (label, actual, expected)
        assert d1.asset_statistics.opening_balances == d0.asset_statistics.closing_balances
        assert d1.asset_statistics.closing_balances.get(fish,0) == sum(expected)
        assert d1.asset_statistics.cross_day_operations == int(
            d1.fishing_statistics.completed_sessions)
        if retry:
            assert queue.retry_requests > 0 and queue.parallel_requests > 0
            assert queue.rejected_requests > 0
        passed(f"{label} | day0={actual[0]} day1={actual[1]} | rejected={queue.rejected_requests}")

    plan = FishingAttemptPlan(10.0,(FishingFinishPlan(10.0,True),))
    fishing_case("FINISH at 23:59:59, replay next day", 86389.0, plan,
                 retry=1, protect=True, expected=(1,0))
    fishing_case("FINISH at exactly 00:00:00 with retries", 86390.0, plan,
                 retry=1, protect=True, expected=(0,1))
    fishing_case("unprotected duplicate START supersedes original without reward",
                 86390.0, plan, retry=1, protect=False, expected=(0,0))
    failure_plan = FishingAttemptPlan(10.0,(FishingFinishPlan(10.0,False),))
    fishing_case("failed fishing at midnight yields no item", 86390.0, failure_plan,
                 retry=1, protect=True, expected=(0,0))
    duplicate_plan = FishingAttemptPlan(10.0,(FishingFinishPlan(10.0,True),FishingFinishPlan(10.0,True)))
    fishing_case("two original FINISH requests at midnight yield one item", 86390.0, duplicate_plan,
                 retry=0, protect=True, expected=(0,1))

    print("\n========== SUMMARY ==========")
    print(f"Passed conditions: {cases}")
    print("ALL CHECKS PASSED")


if __name__ == "__main__":
    main()
