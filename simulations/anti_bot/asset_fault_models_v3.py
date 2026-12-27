from dataclasses import dataclass, replace
from enum import Enum
from random import Random

from .asset_identity_v3 import (
    AssetType,
    TransactionIdentity,
)

from .asset_ledger_v3 import AssetMutation


class FaultType(str, Enum):
    NONE = "none"
    EXP_EXCESS = "R01"
    GOLD_EXCESS = "R02"
    ITEM_EXCESS = "R03"
    DUPLICATE = "R04"
    MISSING = "R05"
    UNREGISTERED = "R06"
    COST_MISMATCH = "R07"


@dataclass(frozen=True, slots=True)
class AssetFaultProfile:
    model_id: str
    name: str
    probability: float
    fault_types: tuple[FaultType, ...]

    def __post_init__(self):
        if not 0 <= self.probability <= 1:
            raise ValueError("Invalid probability")

        if not self.fault_types:
            raise ValueError("Fault types required")

        if not all(
            isinstance(fault, FaultType)
            for fault in self.fault_types
        ):
            raise ValueError("Invalid fault type")


ALL_FAULTS = tuple(
    fault for fault in FaultType
    if fault != FaultType.NONE
)


ASSET_FAULT_PROFILES = {
    "E00": AssetFaultProfile(
        "E00", "Normal", 0.0, (FaultType.NONE,)
    ),
    "E01": AssetFaultProfile(
        "E01", "EXP excess", 1.0, (FaultType.EXP_EXCESS,)
    ),
    "E02": AssetFaultProfile(
        "E02", "GOLD excess", 1.0, (FaultType.GOLD_EXCESS,)
    ),
    "E03": AssetFaultProfile(
        "E03", "Item excess", 1.0, (FaultType.ITEM_EXCESS,)
    ),
    "E04": AssetFaultProfile(
        "E04", "Duplicate reward", 1.0, (FaultType.DUPLICATE,)
    ),
    "E05": AssetFaultProfile(
        "E05", "Missing reward", 1.0, (FaultType.MISSING,)
    ),
    "E06": AssetFaultProfile(
        "E06", "Unregistered reward", 1.0,
        (FaultType.UNREGISTERED,)
    ),
    "E07": AssetFaultProfile(
        "E07", "Cost mismatch", 1.0,
        (FaultType.COST_MISMATCH,)
    ),
    "E08": AssetFaultProfile(
        "E08", "Composite fault", 0.30, ALL_FAULTS
    ),
    "E09": AssetFaultProfile(
        "E09", "Rare fault", 0.001, ALL_FAULTS
    ),
}


@dataclass(frozen=True, slots=True)
class FaultResult:
    model_id: str
    fault_type: FaultType
    expected: tuple[AssetMutation, ...]
    actual: tuple[AssetMutation, ...]

    @property
    def injected(self):
        return self.fault_type != FaultType.NONE


def applicable(mutation, fault):
    asset_type = mutation.asset.asset_type
    delta = mutation.delta

    if fault == FaultType.EXP_EXCESS:
        return asset_type == AssetType.EXP and delta > 0

    if fault == FaultType.GOLD_EXCESS:
        return asset_type == AssetType.GOLD and delta > 0

    if fault == FaultType.ITEM_EXCESS:
        return asset_type == AssetType.ITEM and delta > 0

    if fault in (
        FaultType.DUPLICATE,
        FaultType.MISSING,
        FaultType.UNREGISTERED,
    ):
        return delta > 0

    if fault == FaultType.COST_MISMATCH:
        return asset_type == AssetType.GOLD and delta < 0

    return False


def inject_fault(
    profile: AssetFaultProfile,
    mutations,
    rng: Random,
    *,
    reserved_operation_id=None,
):
    expected = tuple(mutations)

    normal = FaultResult(
        profile.model_id,
        FaultType.NONE,
        expected,
        expected,
    )

    if not expected or profile.probability == 0:
        return normal

    if not all(
        isinstance(mutation, AssetMutation)
        for mutation in expected
    ):
        raise ValueError("Invalid mutation")

    operation = expected[0].transaction.operation

    if any(
        mutation.transaction.operation != operation
        for mutation in expected
    ):
        raise ValueError("Mixed operation identities")

    candidates = {}

    for fault in profile.fault_types:
        indices = [
            index
            for index, mutation in enumerate(expected)
            if applicable(mutation, fault)
        ]

        if indices:
            candidates[fault] = indices

    if not candidates:
        return normal

    if rng.random() >= profile.probability:
        return normal

    fault = rng.choice(tuple(candidates))
    index = rng.choice(candidates[fault])

    original = expected[index]
    actual = list(expected)

    if fault == FaultType.EXP_EXCESS:
        actual[index] = replace(
            original,
            delta=original.delta * rng.randint(2, 10),
        )

    elif fault == FaultType.GOLD_EXCESS:
        actual[index] = replace(
            original,
            delta=original.delta + rng.randint(10, 1000),
        )

    elif fault == FaultType.ITEM_EXCESS:
        actual[index] = replace(
            original,
            delta=original.delta + rng.randint(1, 10),
        )

    elif fault == FaultType.DUPLICATE:
        next_index = max(
            mutation.transaction.transaction_index
            for mutation in expected
        ) + 1

        actual.append(
            replace(
                original,
                transaction=TransactionIdentity(
                    operation,
                    next_index,
                ),
            )
        )

    elif fault == FaultType.MISSING:
        actual.pop(index)

    elif fault == FaultType.UNREGISTERED:
        if (
            type(reserved_operation_id) is not int
            or reserved_operation_id <= 0
            or reserved_operation_id == operation.operation_id
        ):
            raise ValueError(
                "Reserved unregistered operation ID required"
            )

        unknown_operation = replace(
            operation,
            operation_id=reserved_operation_id,
        )

        actual.append(
            replace(
                original,
                transaction=TransactionIdentity(
                    unknown_operation,
                    0,
                ),
            )
        )

    elif fault == FaultType.COST_MISMATCH:
        reduced_cost = abs(original.delta) // 2

        if reduced_cost == 0:
            actual.pop(index)
        else:
            actual[index] = replace(
                original,
                delta=-reduced_cost,
            )

    return FaultResult(
        profile.model_id,
        fault,
        expected,
        tuple(actual),
    )
