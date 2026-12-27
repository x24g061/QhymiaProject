from dataclasses import dataclass
from collections import Counter


@dataclass(frozen=True, slots=True)
class RewardAmount:
    exp: int = 0
    gold: int = 0
    items: int = 0


@dataclass(frozen=True, slots=True)
class IntegrityResult:
    operation_id: int
    valid: bool
    reasons: tuple[str, ...]


class RewardIntegrityValidator:

    def __init__(self):
        self.pending = {}
        self.closed = set()

        self.verified_operations = 0
        self.integrity_violations = 0

        self.reason_counts = Counter()

    def register(self, operation_id, expected):

        if (
            operation_id in self.pending
            or operation_id in self.closed
        ):
            raise ValueError(
                "duplicate operation registration"
            )

        self.pending[operation_id] = expected

    def record_result(self, operation_id, reasons):

        reasons = tuple(dict.fromkeys(reasons))

        self.verified_operations += 1

        if reasons:
            self.integrity_violations += 1
            self.reason_counts.update(reasons)

        return IntegrityResult(
            operation_id=operation_id,
            valid=not reasons,
            reasons=reasons,
        )

    def verify(self, operation_id, actual):

        if operation_id in self.closed:
            return self.record_result(
                operation_id,
                ("R04",),
            )

        if operation_id not in self.pending:
            return self.record_result(
                operation_id,
                ("R06",),
            )

        expected = self.pending.pop(operation_id)
        self.closed.add(operation_id)

        reasons = []

        if actual.exp > expected.exp:
            reasons.append("R01")

        if actual.gold > expected.gold:
            if expected.gold < 0:
                reasons.append("R07")
            else:
                reasons.append("R02")

        if actual.items > expected.items:
            reasons.append("R03")

        if (
            actual.exp < expected.exp
            or actual.items < expected.items
        ):
            reasons.append("R05")

        if actual.gold < expected.gold:
            if actual.gold < 0:
                reasons.append("R07")
            else:
                reasons.append("R05")

        return self.record_result(
            operation_id,
            reasons,
        )

    def finalize(self):

        results = []

        for operation_id in tuple(self.pending):

            expected = self.pending.pop(operation_id)

            self.closed.add(operation_id)

            reasons = (
                ("R05",)
                if expected != RewardAmount()
                else ()
            )

            results.append(
                self.record_result(
                    operation_id,
                    reasons,
                )
            )

        return tuple(results)
