from collections import Counter
from dataclasses import dataclass

from .asset_identity_v3 import AssetIdentity, AssetType, OperationIdentity
from .asset_ledger_v3 import AssetLedger
from .asset_integrity_v3 import AssetIntegrityValidator
from .asset_fault_models_v3 import ASSET_FAULT_PROFILES, inject_fault
from .reward_policy_v3 import RewardDecision, expected_rewards, actual_rewards
from .observation_v3 import ActionEvent, ActionResult, EventType


RESERVED_OPERATION_BASE = 1 << 62


@dataclass(frozen=True, slots=True)
class AssetDayStatistics:
    verified_operations: int
    integrity_violations: int
    applied_batches: int
    rejected_batches: int
    cross_day_operations: int
    reason_counts: dict
    action_counts: dict
    opening_balances: dict
    closing_balances: dict
    expected_changes: dict
    actual_changes: dict
    conservation_valid: bool


@dataclass(frozen=True, slots=True)
class AssetFaultEvaluation:
    injected: int
    detected: int
    missed: int
    false_positives: int
    reason_matches: int


class AssetAuditSession:

    def __init__(self, rng, model_id="E00", player_id="sim-player"):
        self.player_id = player_id
        self.seller_id = "sim-seller"
        if player_id == self.seller_id:
            raise ValueError("Reserved seller identity")

        self.profile = ASSET_FAULT_PROFILES[model_id]
        self.rng = rng

        # シミュレーション上の資金・在庫。ゲームの初期値ではない。
        self.ledger = AssetLedger({
            AssetIdentity(player_id, AssetType.GOLD): 100_000_000,
            AssetIdentity(self.seller_id, AssetType.GOLD): 0,
            AssetIdentity(self.seller_id, AssetType.ITEM, "market_item"): 10_000_000,
        })
        self.validator = AssetIntegrityValidator(self.ledger)
        self.day = None
        self.active = False

    def begin_day(self, day, beginner):
        if type(day) is not int or day < 0:
            raise ValueError("Invalid audit day")
        if self.active or (self.day is not None and day != self.day + 1):
            raise ValueError("Invalid audit day")
        self.day = day
        self.beginner = beginner
        self.active = True
        self.opening = self.ledger.snapshot()
        self.expected = Counter()
        self.actual = Counter()
        self.counts = Counter()
        self.reasons = Counter()
        self.actions = Counter()

    def settle(self, event, decision, origin_day):
        if not self.active:
            raise RuntimeError("Audit day not open")
        if type(origin_day) is not int or not 0 <= origin_day <= self.day:
            raise ValueError("Invalid operation origin day")
        if not 0 < event.operation_id < RESERVED_OPERATION_BASE:
            raise ValueError("Invalid original operation ID")

        operation = OperationIdentity(
            self.player_id, origin_day, event.action, event.operation_id,
        )

        expected = expected_rewards(
            operation, self.day, event.result, decision,
            self.beginner, self.seller_id,
        )
        baseline = actual_rewards(
            operation, self.day, event, self.seller_id,
        )

        self.validator.register(operation, expected)

        generated = inject_fault(
            self.profile, baseline, self.rng,
            reserved_operation_id=RESERVED_OPERATION_BASE + event.operation_id,
        )

        result = self.validator.verify(operation, generated.actual)

        self.counts["verified"] += 1
        self.counts["violations"] += int(not result.valid)
        self.counts["applied"] += int(result.applied)
        self.counts["rejected"] += int(not result.applied)
        self.counts["cross_day"] += int(origin_day < self.day)
        self.reasons.update(result.reasons)
        self.actions[event.action] += 1

        for mutation in expected:
            self.expected[mutation.asset] += mutation.delta

        if result.applied:
            for mutation in generated.actual:
                self.actual[mutation.asset] += mutation.delta

        # 検証用正解ラベル。検知器への入力には使用しない。
        if generated.injected:
            self.counts["injected"] += 1
            self.counts["detected"] += int(not result.valid)
            self.counts["missed"] += int(result.valid)
            self.counts["reason_matches"] += int(
                generated.fault_type.value in result.reasons
            )
        else:
            self.counts["fp"] += int(not result.valid)

        return result

    def consume_outcome(self, event, decision):
        if event.event_type != EventType.FINISH:
            raise ValueError("Expected completed operation")
        return self.settle(event, decision, self.day)

    def consume_fishing(self, queued, result):
        # 実際に受理された終了要求だけがここに届く。
        event = ActionEvent(
            timestamp=result.request.timestamp,
            action="fishing",
            operation_id=queued.identity.operation_id,
            event_type=EventType.FINISH,
            result=(
                ActionResult.SUCCESS if result.reason == "success"
                else ActionResult.FAILURE
            ),
            item_reward_count=result.reward_items,
        )
        return self.settle(event, RewardDecision(), queued.identity.origin_day)

    def finish_day(self):
        if not self.active:
            raise RuntimeError("Audit day not open")

        closing = self.ledger.snapshot()
        assets = self.opening.keys() | closing.keys() | self.actual.keys()
        valid = (
            self.ledger.conservation_valid
            and not self.validator.pending
            and all(
                self.opening.get(asset, 0) + self.actual[asset]
                == closing.get(asset, 0)
                for asset in assets
            )
            and self.counts["verified"]
            == self.counts["applied"] + self.counts["rejected"]
            and self.counts["injected"]
            == self.counts["detected"] + self.counts["missed"]
        )
        if not valid:
            raise RuntimeError("Asset audit conservation failed")

        stats = AssetDayStatistics(
            self.counts["verified"],
            self.counts["violations"],
            self.counts["applied"],
            self.counts["rejected"],
            self.counts["cross_day"],
            dict(self.reasons),
            dict(self.actions),
            self.opening,
            closing,
            dict(self.expected),
            dict(self.actual),
            valid,
        )
        evaluation = AssetFaultEvaluation(
            self.counts["injected"],
            self.counts["detected"],
            self.counts["missed"],
            self.counts["fp"],
            self.counts["reason_matches"],
        )
        self.active = False
        return stats, evaluation
