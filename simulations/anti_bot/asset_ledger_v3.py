from dataclasses import dataclass
from collections import Counter

from .asset_identity_v3 import (
    AssetType,
    AssetIdentity,
    TransactionIdentity,
)


@dataclass(frozen=True, slots=True)
class AssetMutation:
    transaction: TransactionIdentity
    asset: AssetIdentity
    settlement_day: int
    delta: int

    def __post_init__(self):
        if not isinstance(self.transaction, TransactionIdentity):
            raise ValueError("Invalid transaction")

        if not isinstance(self.asset, AssetIdentity):
            raise ValueError("Invalid asset")

        if (
            type(self.settlement_day) is not int
            or self.settlement_day
            < self.transaction.operation.origin_day
        ):
            raise ValueError("Invalid settlement day")

        if type(self.delta) is not int or self.delta == 0:
            raise ValueError("Invalid asset delta")

        if (
            self.asset.asset_type == AssetType.EXP
            and self.delta < 0
        ):
            raise ValueError("Cumulative EXP cannot decrease")


@dataclass(frozen=True, slots=True)
class AssetLedgerEntry:
    mutation: AssetMutation
    before: int
    after: int

    @property
    def conservation_valid(self):
        return (
            self.before >= 0
            and self.after >= 0
            and self.before + self.mutation.delta == self.after
        )


class AssetLedger:

    def __init__(self, initial_balances=None):
        self._balances = dict(initial_balances or {})
        self._initial_balances = dict(self._balances)
        self._net_changes = Counter()
        self._transactions = set()

        self.applied_transactions = 0
        self.rejected_batches = 0
        self.rejection_reasons = Counter()

        for asset, balance in self._balances.items():
            if not isinstance(asset, AssetIdentity):
                raise ValueError("Invalid initial asset")

            if type(balance) is not int or balance < 0:
                raise ValueError("Invalid initial balance")

    def balance(self, asset):
        return self._balances.get(asset, 0)

    def snapshot(self):
        return dict(self._balances)

    def reject(self, reason):
        self.rejected_batches += 1
        self.rejection_reasons[reason] += 1
        raise ValueError(reason)

    def apply(self, mutation):
        return self.apply_batch((mutation,))[0]

    def apply_batch(self, mutations):
        mutations = tuple(mutations)

        staged_balances = {}
        staged_transactions = set()
        entries = []

        # 全取引を検証してから残高へ反映する
        for mutation in mutations:

            if not isinstance(mutation, AssetMutation):
                self.reject("invalid_mutation")

            transaction = mutation.transaction

            if (
                transaction in self._transactions
                or transaction in staged_transactions
            ):
                self.reject("duplicate_transaction")

            asset = mutation.asset

            before = staged_balances.get(
                asset, self.balance(asset)
            )

            after = before + mutation.delta

            if after < 0:
                self.reject("insufficient_balance")

            entry = AssetLedgerEntry(
                mutation=mutation,
                before=before,
                after=after,
            )

            if not entry.conservation_valid:
                self.reject("invalid_balance")

            entries.append(entry)

            staged_balances[asset] = after
            staged_transactions.add(transaction)

        # 全件正常な場合のみ確定
        self._balances.update(staged_balances)
        self._transactions.update(staged_transactions)

        for entry in entries:
            mutation = entry.mutation
            self._net_changes[mutation.asset] += mutation.delta

        self.applied_transactions += len(entries)

        return tuple(entries)

    @property
    def conservation_valid(self):
        assets = (
            self._balances.keys()
            | self._initial_balances.keys()
            | self._net_changes.keys()
        )

        return (
            self.applied_transactions == len(self._transactions)
            and all(
                self.balance(asset) >= 0
                and self.balance(asset)
                == self._initial_balances.get(asset, 0)
                + self._net_changes.get(asset, 0)
                for asset in assets
            )
        )
