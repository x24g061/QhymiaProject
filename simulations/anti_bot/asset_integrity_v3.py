from dataclasses import dataclass
from collections import Counter

from .asset_identity_v3 import AssetType, OperationIdentity
from .asset_ledger_v3 import AssetMutation, AssetLedger


@dataclass(frozen=True, slots=True)
class AssetIntegrityResult:
    operation: OperationIdentity
    reasons: tuple[str, ...]
    applied: bool
    expected_count: int
    actual_count: int

    @property
    def valid(self):
        return not self.reasons


class AssetIntegrityValidator:

    def __init__(self, ledger: AssetLedger):
        self.ledger = ledger
        self.pending = {}
        self.closed = set()

        self.verified_operations = 0
        self.integrity_violations = 0
        self.reason_counts = Counter()

    def register(self, operation, expected):
        expected = tuple(expected)

        if not isinstance(operation, OperationIdentity):
            raise ValueError("Invalid operation")

        if operation in self.pending or operation in self.closed:
            raise ValueError("Duplicate operation registration")

        if any(
            not isinstance(m, AssetMutation)
            or m.transaction.operation != operation
            for m in expected
        ):
            raise ValueError("Invalid expected mutation")

        ids = [m.transaction for m in expected]

        if len(ids) != len(set(ids)):
            raise ValueError("Duplicate expected transaction")

        self.pending[operation] = expected

    @staticmethod
    def compare_amount(expected, actual, asset_type, reasons):
        if expected == actual:
            return

        if expected < 0:
            reasons.add("R07")
            return

        if actual < expected:
            reasons.add("R05")
            return

        if asset_type == AssetType.EXP:
            reasons.add("R01")
        elif asset_type == AssetType.GOLD:
            reasons.add("R02")
        elif asset_type == AssetType.ITEM:
            reasons.add("R03")

    def verify(self, operation, actual, *, apply=True):
        actual = tuple(actual)
        reasons = set()

        if not isinstance(operation, OperationIdentity):
            raise ValueError("Invalid operation")

        if not all(isinstance(m, AssetMutation) for m in actual):
            raise ValueError("Invalid actual mutation")

        registered = operation in self.pending

        if operation in self.closed:
            reasons.add("R04")
        elif not registered:
            reasons.add("R06")

        expected = self.pending.pop(operation, ())

        expected_map = {
            m.transaction: m for m in expected
        }

        seen = set()
        expected_totals = Counter()
        actual_totals = Counter()

        for mutation in expected:
            expected_totals[mutation.asset] += mutation.delta

        for mutation in actual:
            tx = mutation.transaction

            if tx in seen:
                reasons.add("R04")

            seen.add(tx)

            if tx.operation != operation:
                if tx.operation in self.closed:
                    reasons.add("R04")
                else:
                    reasons.add("R06")
                continue

            actual_totals[mutation.asset] += mutation.delta

            reference = expected_map.get(tx)

            if reference is None:
                if any(
                    m.asset == mutation.asset
                    and m.delta == mutation.delta
                    for m in expected
                ):
                    reasons.add("R04")
                else:
                    reasons.add("R06")
                continue

            if reference.asset.owner_id != mutation.asset.owner_id:
                reasons.add("R09")

            if (
                reference.asset.asset_type != mutation.asset.asset_type
                or reference.asset.asset_id != mutation.asset.asset_id
            ):
                reasons.add("R08")

            if reference.settlement_day != mutation.settlement_day:
                reasons.add("R11")

            self.compare_amount(
                reference.delta,
                mutation.delta,
                reference.asset.asset_type,
                reasons,
            )

        if registered:
            for tx, reference in expected_map.items():
                if tx not in seen:
                    reasons.add(
                        "R07" if reference.delta < 0 else "R05"
                    )

            for asset in expected_totals.keys() | actual_totals.keys():
                self.compare_amount(
                    expected_totals[asset],
                    actual_totals[asset],
                    asset.asset_type,
                    reasons,
                )

        applied = False

        if apply:
            try:
                self.ledger.apply_batch(actual)
                applied = True
            except ValueError:
                reasons.add("R10")

        if registered:
            self.closed.add(operation)

        self.verified_operations += 1

        if reasons:
            self.integrity_violations += 1
            self.reason_counts.update(reasons)

        return AssetIntegrityResult(
            operation=operation,
            reasons=tuple(sorted(reasons)),
            applied=applied,
            expected_count=len(expected),
            actual_count=len(actual),
        )
